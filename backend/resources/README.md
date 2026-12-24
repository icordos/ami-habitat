# SimuHome fallback

`simuhome.zip` contains a source-only snapshot of the sibling SimuHome's
`src/simulator/domain` and `src/simulator/application` packages. It is loaded only
when the configured checkout is unavailable. This keeps Lab308, its actions,
presence sensing, and virtual clock functional without an external directory.
No benchmark/scenario data is bundled. Existing upstream package initializers
are preserved; empty initializers are added for zipimport's package discovery.

The ZIP is generated locally and excluded from Git. From the repository root, run

```sh
uv run --locked python tools/bundle_simulator.py ../SimuHome backend/resources/simuhome.zip
```

Release builds regenerate their own fallback from the selected SimuHome checkout
and record its SHA-256 in `build.json`. A valid configured checkout takes priority.
External and bundled cores are selected at process startup; restart the app after
changing the directory. Do not switch simulator implementations inside a running
Python process because the upstream imports share the `src` package namespace.
