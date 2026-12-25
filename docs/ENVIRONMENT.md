# Simulated environment

Every scenario (Lab 308, BEIA and all SimuHome episodes) has a simulated clock and outdoor weather. `backend/environment.py` implements it; Godot only displays it and sends control changes.

## What changes over time

Sun, cloud cover, outdoor temperature, humidity, PM2.5 and pressure follow the simulated date and time, using approximate curves for Bucharest. All scenario times are read as Bucharest local time, whatever the host's time zone.

Rooms start **exactly** at the scenario's own values and then follow *changes* outdoors:

| Reading | Follows |
|---|---|
| Room temperature | 30% of the outdoor change |
| Room humidity | 40% of the outdoor change |
| Room PM10 | 0.75 × the outdoor PM2.5 change |
| Room light | daylight, plus any lamps that are on |

For SimuHome episodes these move the *baseline* that a room returns to. SimuHome's own physics (air conditioners, purifiers, lamps and its gradual return to the baseline) is unchanged. In Lab 308 the outdoor light and temperature sensors follow directly, and the indoor light sensor still combines daylight, blinds and lamp. BEIA has its own [site physics](beia-mapping.md).

To run an episode against fixed conditions, for example for a benchmark, switch auto weather off right after loading it.

## Controls

The **Environment** panel offers the time of day, pause, reset, speed, auto weather and the outdoor values. Click its heading to collapse it. The same controls are available over HTTP:

```sh
curl -fsS http://127.0.0.1:8088/api/environment
curl -fsS -X POST -H 'Content-Type: application/json' \
  -d '{"clock_hour":20.5,"speed":60}' http://127.0.0.1:8088/api/environment
curl -fsS -X POST -H 'Content-Type: application/json' \
  -d '{"auto_weather":false}' http://127.0.0.1:8088/api/environment
```

| Control | Values |
|---|---|
| `clock_hour` | 0–23.99, on the current simulated day |
| `speed` | 1–360 simulated minutes per real minute (BEIA: 0.1–360, starts at 10) |
| `running` | `false` pauses the simulation |
| `auto_weather` | `false` freezes the weather; `true` also releases pinned values |
| `outdoor_temperature`, `outdoor_humidity`, `outdoor_pm25`, `cloud_cover` | pins the value while auto weather is on |
| `reset` | returns the clock, weather and room readings to the start |

A request with any invalid value changes nothing. Speed accelerates the whole simulation, including appliance programs and Lab 308's blinds; only BEIA's window motors stay in real time. Pausing also freezes appliances, though commands are still accepted. Reset leaves device states alone, except in BEIA, where it resets the whole site. The current values are also in `GET /api/state` under `simulator`.
