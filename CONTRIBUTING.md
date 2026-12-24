# Contributing to AmI-Habitat

Use the [source setup](README.md#run-from-source) with the pinned SimuHome checkout. Keep local settings in `ami-habitat.json`. Exclude credentials, device histories, generated builds and third-party checkouts from patches.

## Python tests

```sh
uv run --locked --group build pytest -q -rs
```

The suite tests discovery, device control, sensor feedback, scenario replacement, desktop startup, fallback packaging and every available benchmark episode. It creates a separate simulator ZIP for the fallback test.

Two optional compatibility checks compare the Lab 308 definition and legacy TD-SOSA queries with the [EUMAS 2026 agent revision](https://github.com/aimas-upb/llm-agents-for-ami/tree/dabcbd005b7f236e7853579988fe076403104cf9). Set `AMI_AGENTS_ROOT` to a trusted checkout of that revision to enable them. The query test executes selected functions from that checkout. No agent service or model credentials are required.

## Godot tests

Use a dedicated backend for the integration tests. They replace the current scenario and change device state. Start the server using the [API instructions](README.md#run-the-api-alone). In a second terminal, with the Godot binary on your PATH, run

```sh
godot --headless --path godot --script res://house_test.gd
godot --headless --path godot --script res://smoke_test.gd
godot --headless --path godot --script res://character_test.gd
godot --headless --path godot --script res://interaction_test.gd
```

The smoke test loads two scenarios into the running backend and checks scene replacement, sensor/appliance inspectors and 3D picking. A windowed run (omit `--headless`) also saves previews to `user://ami-habitat-house.png` and `user://ami-habitat-lab308-exact.png` in the Godot user data directory. The offline house test covers 25 visual device types, seven room styles, and bounds/overlap checks for dense layouts.

The character test checks keyboard movement, entry/exit through every room's doorway, solid walls, live HASP presence values, and occupancy reset on scenario replacement. A windowed run saves `user://ami-habitat-character.png`. Backend tests also cover multiple residents, lease expiry, RDF sensor types and stale reports.

The interaction test checks proximity, facing, obstruction, F/click actions, external state updates, blind motion controls, and stale-action cancellation against a running backend. A windowed run saves `user://ami-habitat-interaction.png`.

Set `AMI_HABITAT_TEST_SCENARIO=lab308` when running the character test to exercise the built-in lab. Backend tests verify default startup without episode files, coexistence with dynamic scenarios, and clean switching back to the built-in.

## Pull requests

Explain the change and how you tested it. For a visual change include a screenshot. For a HASP change include a request and its expected result, update the [compatibility guide](docs/hasp-contract.md), and cover the affected discovery formats in tests.
