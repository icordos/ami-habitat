# Desktop builds

Start with the [source setup](../README.md#run-from-source). The build wraps Godot and HASP in a single launcher, verifies tool downloads, and smoke-tests the result before creating the release ZIP.

Build on each target OS using native Python 3.13 and `uv`. Supported targets: Windows x86-64, Linux x86-64/ARM64, and macOS Apple Silicon/Intel (separate native builds). PyInstaller does not cross-compile an entire Python application. No universal macOS binary is claimed: the bundled Python runtime uses the builder's architecture.

## Windows x64 from a Mac

After the native Godot setup below, run the following command in this checkout. Apple Silicon needs Rosetta for the x86-64 Wine runtime.

```sh
uv run --locked --group build tools/build.py build-windows
```

`make build-windows` is equivalent. To reuse an existing release number across platforms and read the matching template archive from a local cache, use the following form. Omit the version to increment the patch number. The same version and target cannot be overwritten.

```sh
make build-windows BUILD_ARGS="--version 0.1.7 --downloads-dir /path/to/downloads"
```

The Mac editor exports the Windows resource pack. The builder extracts the Windows Godot runtime from the verified template archive, then runs Windows Python and PyInstaller under a dedicated Wine prefix in `.build-cache/windows-cross`. The first run downloads pinned Wine and Python archives and verifies their SHA-256 digests. The Windows dependencies come from `uv.lock`. The build runs both headless startup checks under Wine and checks which simulator core actually loaded. The manifest identifies the host and test environment. Use the Windows CI job for native Windows validation and check graphics on a Windows desktop before distribution.

The output is in `build/v<version>/Windows-x86_64/`. Unzip the package on Windows and keep `ami-habitat.json` beside `AmI-Habitat.exe`. The end user does not need Wine. To load external scenarios, set `simuhome_dir` to a Windows checkout such as `C:/Projects/SimuHome`. The bundled Lab 308 runs without an external checkout.

## Native commands

These work in PowerShell, cmd, and POSIX shells:

```sh
uv sync --locked --group build
uv run --locked --group build tools/build.py setup
uv run --locked --group build tools/build.py build --simuhome-dir ../SimuHome
uv run --locked tools/build.py version
uv run --locked --group build pytest -q
```

`make setup`, `make build`, `make version`, and `make test` are shortcuts where Make is installed. Use Python 3.13 (`uv sync --python 3.13 --group build`) to match CI. On Linux, build on the oldest distribution you intend to support; the packaged runtime cannot remove the host glibc requirement.

Setup downloads official Godot **4.3 stable** editor/export archives, checks pinned upstream SHA-512 sums, and extracts only the native tools. The complete template download is about 1 GB. To reuse previously downloaded Godot archives, run

```sh
uv run --locked --group build tools/build.py setup --downloads-dir /path/to/downloads
```

Native builds can then use the cached dependencies offline. Cache paths are `.build-cache/{OS}-{architecture}/`; the build verifies tool checksums again. Python dependencies, including PyInstaller 6.16.0, are locked in `uv.lock`. Godot imports a staging copy, with JSON resources explicitly included; editor caches and development Godot tests are excluded. The Python build includes backend dependencies and imports detected in the selected SimuHome core/application source. SimuHome's `src` package is excluded from PyInstaller's frozen module importer and bundled separately as a source ZIP. The configured external checkout takes priority; the source ZIP is used when that checkout is unavailable. Builds regenerate the ZIP from the selected checkout, and ignore any [development fallback](../backend/resources/README.md).

## Outputs and versioning

```text
build/v0.1.9/macOS-arm64/
  AmI-Habitat-v0.1.9-macOS-arm64/
    AmI-Habitat.app/
    ami-habitat.json
    README.md
    THIRD_PARTY.md
  AmI-Habitat-v0.1.9-macOS-arm64.zip
  build.json
  SHA256SUMS.txt
```

Windows uses `Windows-x86_64` / `AmI-Habitat.exe`; Linux uses `Linux-x86_64` or `Linux-arm64` / `AmI-Habitat`. The macOS bundle has one launcher executable containing the Python server, Godot runtime, and resource pack.

`VERSION` records the latest successful release. A default build increments PATCH beyond both `VERSION` and existing version directories. `--version 0.2.0` gives different native build machines the same release version. Existing version/target outputs are never overwritten, and a cross-platform file lock prevents concurrent setup/build commands in one checkout. A failed build leaves diagnostics in `build/logs/` and does not advance `VERSION`.

Publication requires the actual frozen executable to pass headless frontend/server startup checks both with the selected external SimuHome directory and with a deliberately nonexistent directory. The checks use an unused port, create isolated logs, and confirm the backend port is closed after Godot exits. macOS also verifies the ad-hoc signature. Manifests record the source fingerprint, bundled core hash, versions, architecture, archive hash, and both smoke results; `build/latest.json` points to the newest output. No Git repository is required, and the build does not create commits, tags, or push releases.

## CI

`.github/workflows/desktop-build.yml` builds and smoke-tests Windows, Linux, and macOS independently. Run it manually with a shared release version and the repository/ref of your SimuHome checkout. For a private SimuHome repository, set `SIMUHOME_TOKEN` to a token with read access. Workflow artifacts contain the ZIP, manifest, and checksums; this workflow does not publish a GitHub Release. The default inputs select the same SimuHome revision as the [test workflow](../.github/workflows/test.yml). The test workflow runs on pushes to main and pull requests.

## Source launcher

To exercise the same lifecycle without freezing:

```sh
uv run --locked python -m backend.desktop --godot /path/to/Godot
```

The existing separate `uvicorn backend.app:app` and Godot development workflows still work. JSON settings apply to the unified launcher; the separate development backend retains its environment-variable settings.

References: [Godot export packs](https://docs.godotengine.org/en/4.3/tutorials/export/exporting_projects.html), [PyInstaller operating modes](https://pyinstaller.org/en/stable/operating-mode.html), [subprocess library isolation](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html).
