# Legacy TD-SOSA API

Use `HASP_VARIANT=legacy` or the `X-HASP-Variant: legacy` header for the graph documented here. The default [current HASP API](hasp-contract.md) uses room variables and SAREF commands.

AmI-Habitat implements the extension used by the local AmI/HASP code, whose namespace is **`https://example.org/hmas/td-sosa-ext#`**. This is the project's extension vocabulary, not a claim of universal TD-SOSA standard conformance.

Artifact Turtle profiles include `ObservablePropertyAffordance`, `ActuatablePropertyAffordance` for affected readings, `affordsProperty`, SOSA properties/features of interest, SSN property links, QUDT units, action `hasEffectActuation` links, directions, and OWL-Time settling durations. Units and numeric limits retain the actual reading's scale. No effect amount is invented. Legacy discovery keeps `isObservable=false` for older clients. The server also accepts direct focus and WebSub registrations.

## Property identities and effects

Semantic property URIs are rooted at `/workspaces/{room}/environment/`. Discover exact URIs through `tdsosa:affordsProperty` in artifact profiles.

| Source | Property tokens | Behavior |
|---|---|---|
| Lab light | `lights_308_state`, `lights_308_brightness`, `lights_308_hs_color` | On/off/toggle affect state; `turn_on` can set brightness/color when supplied |
| Lab blinds | `blinds_308_state`, `blinds_308_current_position`, `blinds_308_target_position` | Open increases position, close decreases it, a setpoint has no fixed direction |
| Lab sensors | `{original_device_id}_state` | Distinct readings, including modeled indoor lux, external lux, temperature, people count, clock |
| Dynamic room sensors | `luminosity`, `thermal_comfort`, `humidity`, `air_quality_pm10` | Room measurements from SimuHome, with converted sensor units |
| Dynamic presence | `presence`, `occupancy_presence` | Boolean presence and integer people count, respectively |
| Other native properties | `{device_id}_{attribute_name}` | Original values, with no guessed units or unimplemented actions |

Lab sensor properties remain distinct. Queries for `internal_light_sensing_308_state` return lamp on/off/toggle and blind open/close/set-position actions, following the episode's sensor model. Lamp-off decreases indoor lux; blind opening increases it and closing decreases it. Lamp-on has no fixed direction because its optional brightness can lower an already-on lamp's output. Lamp effects settle immediately; blind effects settle within the full travel time (30 simulation seconds in Lab308). External lux and temperature have no actuator effects. Dynamic native device actions remain unimplemented, so no action effects are advertised for them.

Effect links describe potential outcomes of invoking an action. Repeating an already satisfied command may do nothing. Optional brightness/color inputs are annotated with `realhome:requiresInput`; their direction depends on the input. String-valued state changes and toggle/setpoint actions have an empty direction rather than a false increase/decrease claim. Stopping a blind affects its state and target, not its current position.

The blind's position and final state settle within 30 simulation seconds for a full move; partial moves finish sooner. Durations are conservative bounds computed from travel duration and update interval. Light changes and blind target updates are immediate. These are simulation-time durations; accelerated simulations need not take the same wall-clock time.

## Query examples

```sh
export YGGDRASIL_URL="http://127.0.0.1:8088/"
export BASE_WS_URI="$YGGDRASIL_URL"
export HASP_URL="$YGGDRASIL_URL"

curl -sS "${HASP_URL}_graph/query/actions-affecting-observable-property" \
  -H 'Content-Type: application/json' \
  -d '{"workspace_id":"lab308","observable_property":"blinds_308_current_position"}'

curl -sS "${HASP_URL}_graph/query/action-effects" \
  -H 'Content-Type: application/json' \
  -d '{"workspace_id":"lab308","action_url":"http://127.0.0.1:8088/workspaces/lab308/artifacts/blinds_308/actions/open_cover"}'
```

The first query also accepts `property_uri` instead of `observable_property`. Either field accepts a short token or full URI. The second accepts the executable target or its `#action` affordance URI. Use the same origin when discovering and querying absolute URIs.

Responses match the reference HASP dictionaries: workspace/property identifiers, `target_min`, `target_max`, `target_unit`, and `actions`; or workspace/action identifiers and `effects`. Each result includes artifact identity/title, action name/target, actuation/property URI, direction, and settling time/unit. Effect results also include `action_uri` and `property_name`.

Malformed or missing arguments return 400; unknown workspaces return 404; valid queries with no matches return 200 and an empty list. Queries are workspace-scoped, use RDF term traversal instead of interpolated SPARQL, and rebuild from a coherent current snapshot. Scenario replacement therefore removes old semantic data immediately.

## Desired ranges and graph export

Physical position/brightness limits are JSON-schema bounds, not desired policy targets. `target_min` and `target_max` default to null. Set explicit targets before starting the backend:

```sh
export TD_SOSA_PROPERTY_RANGES='{"blinds_308_current_position":{"min":20,"max":60,"unit":"%"}}'
```

Keys may be property tokens or full URIs; full URIs take priority. Bounds must be finite and ordered. Use the reading's units: the backend does not convert configured policy targets. Changing this configuration requires a restart.

`GET /_graph` returns all current profiles and their semantics. `POST /_graph/refresh-states` samples live state and returns `{"status":"ok"}`; graphs already use fresh snapshots on every request. `POST /_graph/snapshot` takes `{"filename":"lab308.ttl","format":"turtle"}` and returns the saved path/name/format. Supported aliases are `ttl`, `turtle`, `xml`, `rdf/xml`, and `rdfxml`. Exports contain descriptions and forms; read property endpoints for current values. Files are atomically replaced under `GRAPH_SNAPSHOT_DIR` (default `graph_snapshots/`); filenames cannot contain path components.
