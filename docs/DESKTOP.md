# AmI-Habitat desktop

Unzip the release and keep `ami-habitat.json` beside `AmI-Habitat.exe` (Windows), `AmI-Habitat` (Linux), or `AmI-Habitat.app` (macOS). On Linux, preserve executable permissions or run `chmod +x AmI-Habitat` after extraction.

The launcher also recognizes `realhome.json` from older versions if `ami-habitat.json` is absent. To reuse an existing configuration, copy it over the new `ami-habitat.json` or pass its path with `--config`.

To configure all current and future releases once, save `ami-habitat.json` in the AmI-Habitat data directory listed under [logs](#logs-and-shared-configuration). When it exists, packaged apps use it instead of the file beside them; use an absolute `simuhome_dir` there. `--config` overrides both. Releases up to 0.1.15 do not read the shared file.

The default configuration looks for a SimuHome folder next to the unpacked release directory.

```json
{
  "port": 8088,
  "simuhome_dir": "../SimuHome"
}
```

`simuhome_dir` points to a SimuHome source checkout containing `src/simulator/domain/home.py`. You can use an absolute path. Relative paths are resolved against the JSON file's directory, regardless of your terminal directory or whether you launch through Finder. Windows JSON paths can use forward slashes (`C:/Projects/SimuHome`) or escaped backslashes (`C:\\Projects\\SimuHome`).

Optional `hasp_variant` selects `latest` (default), `release-1.0`, or `legacy`. Optional `hasp_profile` points to a YAML deployment profile, relative to this JSON file or absolute. The profile's area filter must match the loaded scenario's room IDs. AmI-Habitat uses its JSON port and local simulator for every variant. Check `GET /api/health` for the active format and `GET /_clock` for simulation time.

The release contains its Python runtime, HASP server, Godot runtime, frontend resources, and a fallback SimuHome core inside one executable. A valid configured directory supplies the actual simulator code and scenarios. If the directory is missing or does not contain the simulator core, the app starts with the bundled core and Lab308 remains fully usable; a notice in the app shows the missing path and which configuration file to edit. No external benchmark episodes are bundled; additional scenarios appear when their configured directory is available. You do not need to install Python, Godot, Home Assistant, or SimuHome to run a release. If a different external SimuHome revision introduces third-party dependencies, rebuild with that checkout so its dependencies are included.

Double-click the executable or app. It starts a local HASP server, waits for successful startup, and opens the 3D frontend. The frontend receives the configured port automatically. Closing the Godot window stops the server. Internally the launcher extracts its bundled resources to a temporary directory and runs Godot as a child process; the distribution has one executable and one editable configuration file. A Windows console accompanies this initial desktop launcher.

Switch between daylight and evening with the moon or sun button next to the simulation clock. This changes only the view. The focus button resets the camera. Click **Controls** to see all movement and camera shortcuts. The device list shows live readings. Select a row or click a device in the scene to inspect it.

Move with WASD or arrow keys. When the resident is near and facing a controllable object, an action menu appears above it. Press **F** for the first action or click a button. Lights offer **Turn on/Turn off** based on their current state; blinds offer **Open/Close/Stop** as appropriate. Walls and obstacles block interaction. Read-only sensors have no action menu. Only actions supported by the current backend are shown.

The backend binds to `127.0.0.1`. Agents on this computer connect with:

```sh
export YGGDRASIL_URL="http://127.0.0.1:8088/"
export BASE_WS_URI="$YGGDRASIL_URL"
export HASP_URL="$YGGDRASIL_URL"
```

Use your configured port. If the port is occupied, startup reports the conflict instead of attaching the frontend to an unrelated server. Stop a separately launched development backend or choose another port.

Lab308 loads by default. Additional episodes come from `<simuhome_dir>/data/benchmark`. An optional `scenario_dir` setting selects another directory of SimuHome episode JSON files. Missing scenario directories are allowed and simply supply no extra episodes. JSON types, non-empty path settings, and the port are validated at startup. Restart after changing settings or restoring a missing SimuHome checkout to switch back to the external core.

## Logs and shared configuration

Logs (`ami-habitat.log`, `godot.log`), graph exports and the optional shared `ami-habitat.json` are stored in:

- Windows: `%LOCALAPPDATA%/AmI-Habitat`
- macOS: `~/Library/Application Support/AmI-Habitat`
- Linux: `$XDG_STATE_HOME/ami-habitat`, default `~/.local/state/ami-habitat`

## Command line

```sh
AmI-Habitat --config /path/to/ami-habitat.json
AmI-Habitat --version
AmI-Habitat --config /path/to/ami-habitat.json --smoke-test --data-dir /path/to/test-logs
```

On macOS the command-line binary is `AmI-Habitat.app/Contents/MacOS/AmI-Habitat`. Smoke mode starts a fresh Lab308 world, opens the actual bundled Godot frontend headlessly, verifies the seven-device scene and TD-SOSA queries, then checks normal shutdown. Use an unused port. `--data-dir` overrides the log/export directory.

macOS builds are ad-hoc signed locally, not notarized. Windows builds are unsigned. Public distribution with verified publisher identity requires your platform signing credentials. Linux requires the usual desktop graphics libraries; the one-file runtime needs an executable temporary filesystem.
