# AmI-Habitat

**Walk through a simulated smart home and give an agent the keys to the same devices.** AmI-Habitat pairs an isometric Godot scene with a Python server that runs [SimuHome](https://github.com/holi-lab/SimuHome). A resident can switch on a lamp in the room, an agent can open the blinds over HASP, and both see the same indoor light reading.

![Lab 308 in the evening, with the resident at the entrance and live device readings on the right](docs/lab308-evening.png)

[Run from source](#run-from-source) · [Desktop builds](docs/BUILDING.md) · [HASP for agents](docs/hasp-contract.md) · [HTTP API](docs/api.md) · [Contributing](CONTRIBUTING.md)

## Try Lab 308

AmI-Habitat starts in [Lab 308](docs/lab308-mapping.md), a single room with a color light, motorized blinds and five sensors. No Home Assistant installation, API key or language model is required.

1. Walk inside with **WASD** or the arrow keys. Watch the people counter change.
2. Approach the lamp, face it and press **F**. Use the inspector to set full brightness. With the blinds closed, indoor light rises from **250 to 750 lux**.
3. Open the blinds. The light sensor follows their position over **30 simulation seconds**, reaching **1,500 lux** with the lamp still at full power.
4. Pick a SimuHome JSON episode and select **Load home** to explore a different layout. AmI-Habitat generates the rooms, devices and sensors from the selected episode.

![A furnished multi-room home generated from a SimuHome episode](docs/house-preview.png)

## Run from source

Install Git, [uv](https://docs.astral.sh/uv/) and [Godot 4.3](https://godotengine.org/download/archive/4.3-stable/) or a compatible Godot 4 release. From the root of this repository, put the tested SimuHome revision in a sibling folder. Skip the clone if you already have that checkout.

```sh
git clone https://github.com/holi-lab/SimuHome.git ../SimuHome
git -C ../SimuHome checkout --detach 83d28837b69f0cbf1bc02ed5334cb8b561a9d54d
uv sync --locked --python 3.13
uv run --locked python tools/bundle_simulator.py ../SimuHome backend/resources/simuhome.zip
uv run --locked python -m backend.desktop --godot /path/to/godot
```

Replace `/path/to/godot` with the editor executable. On macOS this is typically `/Applications/Godot.app/Contents/MacOS/Godot`. The launcher starts the local server and opens Godot. Closing the window stops both.

The [example configuration](ami-habitat.example.json) uses port `8088` and `../SimuHome`. To override it, copy the example to `ami-habitat.json` and edit the copy. Relative paths resolve from the configuration file. The [generated fallback](backend/resources/README.md) keeps Lab 308 available if the checkout moves. Extra episodes come from the checkout's `data/benchmark` folder or your configured `scenario_dir`.

For a packaged Windows, Linux or macOS build, unpack the ZIP and open AmI-Habitat with `ami-habitat.json` alongside it. See [desktop configuration](docs/DESKTOP.md) and [building from source](docs/BUILDING.md).

## Run the API alone

After source setup, use the following command when the desktop launcher is closed.

```sh
uv run --locked uvicorn backend.app:app --host 127.0.0.1 --port 8088
```

With either launcher running, try this in a second terminal. The action changes the live simulation.

```sh
curl -fsS http://127.0.0.1:8088/api/health
curl -fsS http://127.0.0.1:8088/workspaces/lab308/artifacts/lights_308/actions/light_turn_on \
  -H 'Content-Type: application/json' -d '{"brightness":255}'
curl -fsS http://127.0.0.1:8088/workspaces/lab308/properties/illuminance
```

The last request returns about `750` in a freshly loaded lab; daylight then [changes with the simulated time](docs/ENVIRONMENT.md). Read `/_graph` for the RDF description of the current home. The [agent guide](docs/hasp-contract.md) covers the `latest`, `release-1.0` and `legacy` discovery formats, subscriptions and effect queries. The server is designed for local experiments and has no authentication. Keep it on loopback.

## Explore the project

| Goal | Start here |
| --- | --- |
| Move the resident, inspect devices or load scenarios | [Interactive guide](docs/guide.md) |
| Understand sensor readings and device mappings | [Lab 308 model](docs/lab308-mapping.md) |
| Change the time of day, weather or simulation speed | [Simulated environment](docs/ENVIRONMENT.md) |
| Connect an agent or script | [HASP](docs/hasp-contract.md) · [Endpoints](docs/api.md) · [Legacy TD-SOSA](docs/td-sosa.md) |
| Change the scene or the simulator | [Godot client](godot/) · [Python backend](backend/) |
| Run tests or package the desktop app | [Contributing](CONTRIBUTING.md) · [Build guide](docs/BUILDING.md) |

See [third-party components and references](THIRD_PARTY.md) for SimuHome, the original Lab 308 configuration and desktop dependencies.
