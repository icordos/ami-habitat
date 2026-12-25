"""One entry point owning the HASP server and its Godot child process."""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from .version import version


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    port: StrictInt = Field(default=8088, ge=1, le=65535)
    simuhome_dir: StrictStr = "../SimuHome"
    scenario_dir: StrictStr | None = None
    hasp_variant: Literal["latest", "release-1.0", "legacy"] | None = None
    hasp_profile: StrictStr | None = None


def application_directory():
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[1]
    executable = Path(sys.executable).resolve()
    # Finder starts an app with an unrelated working directory. Keep configuration
    # outside the signed bundle, beside AmI-Habitat.app rather than inside extraction.
    if executable.parent.name == "MacOS" and executable.parent.parent.name == "Contents":
        return executable.parents[3]
    return executable.parent


def default_config():
    # Packaged releases each ship a fresh portable config, so one shared file in the
    # user's data directory takes precedence and survives upgrades.
    shared = user_data_directory() / "ami-habitat.json"
    if getattr(sys, "frozen", False) and shared.is_file():
        return shared
    directory = application_directory()
    local = directory / "ami-habitat.json"
    legacy = directory / "realhome.json"
    if not local.exists() and legacy.is_file():
        return legacy
    if not getattr(sys, "frozen", False) and not local.exists():
        return directory / "ami-habitat.example.json"
    return local


def load_settings(path):
    path = Path(path).expanduser().resolve()
    if not path.exists():
        raise ValueError(f"Configuration file not found: {path}. Copy ami-habitat.json beside the app or use --config PATH.")
    try:
        settings = Settings.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, UnicodeError) as exc:
        raise ValueError(f"Invalid configuration in {path}: {exc}") from exc
    if not settings.simuhome_dir.strip():
        raise ValueError("simuhome_dir must not be empty")

    def resolve(value):
        return (path.parent / Path(value).expanduser()).resolve()

    simulator = resolve(settings.simuhome_dir)
    scenarios = resolve(settings.scenario_dir) if settings.scenario_dir else simulator / "data/benchmark"
    if settings.scenario_dir is not None and not settings.scenario_dir.strip():
        raise ValueError("scenario_dir must not be empty")
    return settings, simulator, scenarios


def user_data_directory():
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local")) / "AmI-Habitat"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/AmI-Habitat"
    return Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "ami-habitat"


def child_environment(port, config=None):
    env = os.environ.copy()
    if config is not None:
        env["AMI_HABITAT_CONFIG"] = str(Path(config).expanduser().resolve())
    env["AMI_HABITAT_API_URL"] = f"http://127.0.0.1:{port}"
    env["REALHOME_API_URL"] = env["AMI_HABITAT_API_URL"]
    # An independently built Godot must not load PyInstaller's Python libraries.
    if getattr(sys, "frozen", False):
        for key in ("LD_LIBRARY_PATH", "LIBPATH"):
            original = env.get(key + "_ORIG")
            if original is None:
                env.pop(key, None)
            else:
                env[key] = original
    return env


def start_frontend(command, env, output):
    kwargs = {"env": env, "stdin": subprocess.DEVNULL, "stdout": output, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    if os.name == "nt" and getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            return subprocess.Popen(command, **kwargs)
        finally:
            ctypes.windll.kernel32.SetDllDirectoryW(str(sys._MEIPASS))
    return subprocess.Popen(command, **kwargs)


def frontend_command(godot=None, smoke=False):
    if getattr(sys, "frozen", False):
        payload = Path(sys._MEIPASS) / "payload"
        engine = payload / ("Godot.exe" if os.name == "nt" else "Godot")
        command = [str(engine), "--main-pack", str(payload / "ami-habitat.pck")]
    else:
        if not godot:
            raise ValueError("Source launcher requires --godot PATH (or GODOT). Packaged releases include Godot.")
        command = [str(Path(godot).expanduser().resolve()), "--path", str(Path(__file__).resolve().parents[1] / "godot")]
    if smoke:
        command += ["--headless", "--", "--build-smoke"]
    return command


def run(config, *, godot=None, smoke=False, data_dir=None):
    import uvicorn
    from .app import create_app
    from .runtime import Runtime

    settings, simulator, scenarios = load_settings(config)
    command = frontend_command(godot, smoke)
    data_dir = Path(data_dir) if data_dir else user_data_directory()
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = data_dir / "ami-habitat.log"
    logging.basicConfig(filename=log_path, level=logging.INFO, force=True,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    runtime = None
    server = None
    worker = None
    child = None
    failures = []
    interrupted = threading.Event()
    previous_signals = {}
    # Reserve the port before constructing a world. Never reuse somebody else's
    # service or probe a health endpoint that could belong to a different app.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "nt":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        try:
            listener.bind(("127.0.0.1", settings.port))
            listener.listen(128)
        except OSError as exc:
            raise RuntimeError(f"Cannot start HASP on 127.0.0.1:{settings.port}: {exc}. Close the existing server or change port in {config}.") from exc
        runtime = Runtime(simulator_root=simulator, scenario_dir=scenarios)
        profile = Path(config).resolve().parent / settings.hasp_profile if settings.hasp_profile else None
        server = uvicorn.Server(uvicorn.Config(create_app(runtime, graph_snapshot_dir=data_dir / "graph_snapshots",
                                                          hasp_variant=settings.hasp_variant, hasp_profile=profile),
                                host="127.0.0.1", port=settings.port, loop="asyncio", http="h11",
                                ws="none", lifespan="on", log_config=None, access_log=False,
                                timeout_graceful_shutdown=5))

        def serve():
            try:
                server.run(sockets=[listener])
            except BaseException as exc:
                failures.append(exc)

        for sig in (signal.SIGINT, signal.SIGTERM):
            previous_signals[sig] = signal.signal(sig, lambda *_: interrupted.set())
        worker = threading.Thread(target=serve, name="ami-habitat-hasp", daemon=True)
        worker.start()
        deadline = time.monotonic() + 30
        while not server.started:
            if failures or not worker.is_alive():
                raise RuntimeError(f"HASP startup failed; see {log_path}: {failures}")
            if interrupted.is_set():
                return 130
            if time.monotonic() > deadline:
                raise RuntimeError(f"HASP startup timed out; see {log_path}")
            time.sleep(0.05)
        logging.info("AmI-Habitat %s ready at http://127.0.0.1:%s/; config=%s; configured SimuHome=%s; active core=%s",
                     version(), settings.port, config, simulator, runtime.simulator_root)
        with (data_dir / "godot.log").open("w", encoding="utf-8") as output:
            child = start_frontend(command, child_environment(settings.port, config), output)
            deadline = time.monotonic() + 60 if smoke else float("inf")
            while child.poll() is None:
                if interrupted.is_set():
                    return 130
                if not worker.is_alive():
                    raise RuntimeError(f"HASP stopped unexpectedly; see {log_path}")
                if time.monotonic() > deadline:
                    raise RuntimeError("Packaged frontend smoke test timed out")
                time.sleep(0.1)
            if child.returncode:
                raise RuntimeError(f"Godot exited with code {child.returncode}; see {data_dir / 'godot.log'}")
        if smoke:
            output = (data_dir / "godot.log").read_text(encoding="utf-8")
            if "BUILD_SMOKE: PASS" not in output or "SCRIPT ERROR:" in output:
                raise RuntimeError(f"Packaged frontend smoke test failed:\n{output[-4000:]}")
            print(f"BUILD_SMOKE: PASS v{version()} port={settings.port}", flush=True)
        return 0
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        if server is not None:
            server.should_exit = True
        if worker is not None:
            worker.join(timeout=10)
        if runtime is not None:
            runtime.close()
        listener.close()
        for sig, handler in previous_signals.items():
            signal.signal(sig, handler)


def show_error(message):
    if sys.stderr is not None:
        print(f"AmI-Habitat: {message}", file=sys.stderr)
    if getattr(sys, "frozen", False):
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, message, "AmI-Habitat startup failed", 0x10)
        elif sys.platform == "darwin":
            subprocess.run(["/usr/bin/osascript", "-e", 'on run argv\ndisplay alert "AmI-Habitat startup failed" message (item 1 of argv) as critical\nend run', message], check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config())
    parser.add_argument("--godot", default=os.getenv("GODOT"))
    parser.add_argument("--smoke-test", action="store_true", help="Check the bundled frontend/backend and exit")
    parser.add_argument("--data-dir", type=Path, help="Override log/export directory (useful for isolated tests)")
    parser.add_argument("--version", action="version", version=version())
    args = parser.parse_args()
    try:
        return run(args.config, godot=args.godot, smoke=args.smoke_test, data_dir=args.data_dir)
    except Exception as exc:
        if args.smoke_test:
            print(f"AmI-Habitat: {exc}", file=sys.stderr)
        else:
            show_error(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
