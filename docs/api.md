# HTTP API

Use the local origin `http://127.0.0.1:8088` or the configured desktop port. The [HASP guide](hasp-contract.md) covers discovery, agent settings, and example requests.

| Endpoint | Behavior |
|---|---|
| `GET /api/scenarios` | Built-in and dynamic scenario IDs, names, `source`, `is_default` |
| `POST /api/scenarios/load` | Load `{"scenario_id":"lab308"}` or a discovered JSON episode ID |
| `GET /api/state` | Live SimuHome snapshot, revision, query |
| `GET /api/environment`, `POST /api/environment` | Read or change the [simulated clock, weather and speed](ENVIRONMENT.md) |
| `POST /api/character/presence` | Report `actor_id`, nullable `room_id`, and current `revision` |
| `GET /api/health` | Service and compatibility profile |
| `GET /`, `/workspaces` | HMAS platform/workspace discovery, Turtle |
| `GET /workspaces/{room}` | Workspace resource profile, Turtle |
| `GET /workspaces/{room}/artifacts` | Artifact discovery, Turtle |
| `GET /workspaces/{room}/artifacts/{device}` | WoT property affordances, Turtle |
| `GET /workspaces/{room}/artifacts/{device}/properties/{attribute}` | Typed JSON value |
| `POST /workspaces/{room}/artifacts/{device}/actions/{action}` | Invoke a discovered action |
| `GET /_clock` | Read the simulation time for the plan clock |
| `GET /workspaces/{room}/properties/{variable}` | Read a room variable such as `illuminance` |
| `POST /workspaces/{room}/focus`, `POST /hub/` | Subscribe to workspace or artifact changes |
| `POST /_graph/query/actions-affecting-observable-property` | Find actions by workspace and semantic property token/URI |
| `POST /_graph/query/action-effects` | Find effects by workspace and action target/affordance URI |
| `GET /_graph` | Complete current discovery and TD-SOSA graph, Turtle |
| `POST /_graph/refresh-states` | Synchronize with the live simulator; queries already use fresh snapshots |
| `POST /_graph/snapshot` | Save the complete graph as Turtle or RDF/XML |

See [HASP versions, agent settings and examples](hasp-contract.md) for the current format. The [legacy TD-SOSA format](td-sosa.md) retains device-level effects and settling times.

Each room is a workspace. For dynamic SimuHome episodes, imported device IDs and raw Matter properties remain unchanged, e.g. `1.OnOff.OnOff`. AmI-Habitat measurement sensors are separate entries in the snapshot's `devices` list, with `source: realhome_sensor`, a specific `device_type`, and `state`/`unit` properties. IDs use `{room}_{measurement}_sensor`, with a leading underscore added on collisions. For example, `/workspaces/study/artifacts/study_temperature_sensor/properties/state` returns degrees Celsius and `/properties/unit` returns `°C`. Humidity is percent, light is lux, and PM10 is μg/m³. These replace the former `__environment_*` artifacts for these four measurements; discover the current sensor URLs from the workspace profile. SimuHome's internal room state remains in native units for its physics; readings are converted once by the Python sensor adapter.

For dynamic SimuHome episodes, AmI-Habitat adds a `__presence` artifact to every room with `state` (boolean) and `people_count` (integer), e.g. `GET /workspaces/living_room/artifacts/__presence/properties/state`. These are backend-owned spatial sensor values derived from character room reports, separate from native SimuHome devices. Discover artifact URLs from the room profile: an extra underscore is prepended if a scenario already uses that ID. The viewer reports transitions immediately and refreshes its six-second lease every second. Stale scenario revisions return HTTP 409; unknown rooms return 422. Subscribe to the presence artifact to receive transitions.
