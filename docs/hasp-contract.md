# HASP on AmI-Habitat

AmI-Habitat serves the active SimuHome episode to the AmI agents and Godot. Both clients read and change the same simulation. Each room is a workspace and each device keeps its simulator ID as its artifact slug. The [Lab308 mapping](lab308-mapping.md) preserves the seven imported devices.

## Choosing the discovery format

| AmI-Habitat setting | Upstream reference | Light state | Light action |
|---|---|---|---|
| `latest` (default) | [BEIA-prototype](https://github.com/aimas-upb/llm-agents-for-ami/tree/077198f3dfa34558baab923c82da4fdcfe4df90e/ami_agents/environment/integration/HomeAssistant) and [ami-hmas-semantic](https://github.com/aimas-upb/llm-agents-for-ami/tree/83cd94ceaa6f3f6ca499bfd782d8bab6b21ea584/ami_agents/environment/integration/HomeAssistant) | `properties/light` | `actions/light_turn_on` |
| `release-1.0` | [ami-hmas-release/1.0](https://github.com/aimas-upb/llm-agents-for-ami/tree/713b5e0908f077a7700546ffbd1fd500b8e16414/ami_agents/environment/integration/HomeAssistant) and the identical adapter on ami-hmas-semantic-fep | `properties/lightState` | `LightTurnOn` via `ha/light/turn_on` |
| `legacy` | [Legacy API (0.1.5)](td-sosa.md) | `properties/state` | `actions/turn_on` |

Set `hasp_variant` in ami-habitat.json or `HASP_VARIANT` for the standalone server. A request can override discovery and graph queries with the `X-HASP-Variant` header. Check `GET /api/health` for the default. Clients should discover actions from their chosen format. Property and action routes from all three remain callable. Upstream service calls return HTTP 200 with `Action succeeded:`. Godot's short service names return JSON. A stale `X-AmI-Habitat-Revision` returns 409. The server still accepts `X-RealHome-Revision` from older clients. Unknown devices, actions or properties return 404.

## Connecting an agent

Use one origin for discovery, queries and callbacks. The simulation requires no Home Assistant account.

```sh
export BASE_WS_URI="http://127.0.0.1:8088/"
export HASP_URL="$BASE_WS_URI"
export YGGDRASIL_URL="$BASE_WS_URI"
export CLOCK_SOURCE=http
export CLOCK_URL="${HASP_URL}_clock"

curl -fsS "${HASP_URL}workspaces/lab308"
curl -fsS "${HASP_URL}_graph/query/actions-affecting-observable-property" \
  -H 'Content-Type: application/json' \
  -d '{"workspace_id":"lab308","observable_property":"illuminance"}'
curl -fsS "${HASP_URL}workspaces/lab308/artifacts/lights_308/actions/light_turn_on" \
  -H 'Content-Type: application/json' -d '{"brightness":255}'
curl -fsS "${HASP_URL}workspaces/lab308/properties/illuminance"
```

With the default closed blinds the last read returns 750 lux. `GET /_clock` returns the simulation's local wall time in `now`, offset-aware `iso`, and `entity_id`. Lab308 uses `sensor.clock_308`. Episodes without a clock use SimuHome time as `sensor.sim_time`. Set `CLOCK_ENTITY` to choose a timestamp entity or to an empty string to disable the clock.

## Semantic graph

The current and release formats use HomeOnt, SAREF, SOSA, SSN, QUDT and WoT. The workspace links its physical space to its environment and measurable variables. A device observes the same variable an actuator influences. Commands identify device properties through `saref:actsUpon`. Each room variable has a read form when a sensor supplies its value. Missing readings return 404. Lab 308 is a `homeont:StudyRoom`. Its `blinds_308` artifact advertises both `homeont:Blinds` and `homeont:WindowCoveringController` for opening and closing requests. The external sensor observes `#outdoor_illuminance` in its own outdoor environment. For indoor light feedback, use `/workspaces/lab308/properties/illuminance`. Upstream's specific goal planner also lists outdoor readings when matching all properties of the same class in a workspace.

`POST /_graph/query/actions-affecting-observable-property` accepts a variable name, absolute variable IRI, or alias such as `luminosity` or `thermal_comfort`. `POST /_graph/query/action-effects` takes `workspace_id` and `action_url`. It accepts a form target or its action IRI. The chosen URL identifies the variant. Current responses describe room effects only. A light-on command has the upstream default direction of increase. A lower explicit brightness on a lit lamp can still dim it. The legacy graph retains device-specific effects, optional input annotations and settling times. Legacy property tokens and action URLs continue to resolve to those effects.

`GET /_graph` and `POST /_graph/snapshot` expose the selected format. All profiles use live snapshots. `POST /_graph/refresh-states` samples the simulation immediately.

## Optional profiles

Use `HASP_PROFILE=/path/to/home.yaml` or desktop `hasp_profile` (relative to ami-habitat.json or absolute). With no profile, `SEMANTIC_CONFIG` selects semantic overrides. AmI-Habitat reads the profile's own semantic block unless `hasp.semantic_config` points to another file relative to the profile. Profile settings take precedence over `AREAS`, `CLOCK_ENTITY` and `TD_SOSA_PROPERTY_RANGES`. The desktop port stays in ami-habitat.json. The server builds links from the request origin and ignores HA connection settings. Profiles describe the active devices, so a filter containing only another home's area IDs will hide Lab308.

```yaml
hasp:
  areas: [lab308]
  clock_entity: sensor.clock_308
semantic:
  areas:
    lab308: {location_class: "homeont:StudyRoom"}
  ranges:
    illuminance: {min: 200, unit: lx}
  devices:
    external_light_sensing_308: {environment: outdoor}
```

Supported overrides include room and group classes, multiple device classes, property and command classes, descriptions, zones, environment labels, effects and ranges. Device keys are the original IDs. A device group's workspace has no physical space or room variables. Effect rules describe the advertised relationships. The simulator's sensor model determines the actual physics.

## Notifications

Send JSON to `POST /workspaces/lab308/focus` with `callbackUrl` and optional `artifactName`. Alternatively, send JSON or URL-encoded fields to `POST /hub/` with `hub.mode` (`subscribe` or `unsubscribe`), `hub.callback`, `hub.topic`, and optional positive `hub.lease_seconds` and `hub.secret`. Use the absolute workspace URL without fragment or an artifact URL ending in `#artifact`. The callback must return the exact `hub.challenge` on GET. Successful registration and removal return 202.

The default callback hosts are localhost, 127.0.0.1 and ::1. Add trusted hosts through comma-separated `HASP_CALLBACK_HOSTS`. Redirects are disabled. Notifications carry the entity, affordance, state, attributes, timestamp, workspace and artifact identifiers. A supplied secret signs the raw JSON via `X-Hub-Signature: sha256=...`. Changes are sampled after actions and presence reports, and every 250 ms while subscribed. Delivery is best effort. Successful scenario replacement clears subscriptions, so rediscover and subscribe again after loading.

## Simulator coverage

Lab308 supports the color lamp and timed blinds. The dynamic adapter exposes power commands on mapped devices with an OnOff cluster, dimmer brightness, blind movement and position, fan percentage where available, and air conditioner mode, temperature and snapshot actions. Power must be on before changing native fan or thermostat settings. Select heat or cool before setting temperature. The simulator enforces its setpoint limits. Cover percentages are open on HASP routes and closed in raw Matter hundredths. Raw attributes remain readable. Other device functions stay read-only. AmI-Habitat does not connect to live HA registries, create physical devices from profiles, or advertise placeholder artifact mutation operations.
