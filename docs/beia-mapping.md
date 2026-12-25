# BEIA Living Lab: built-in scenario

The **BEIA Living Lab** built-in scenario (`beia`) models the HRIA-BEIA living lab from [beia.yaml on the BEIA-prototype branch](https://github.com/aimas-upb/llm-agents-for-ami/blob/BEIA-prototype/ami_agents/environment/integration/HomeAssistant/beia.yaml) and [beia-living-lab-simulator](https://github.com/aimas-upb/beia-living-lab-simulator).

Load it from the Godot scenario picker (**BEIA Living Lab (built-in)**) or over HTTP:

```sh
curl -fsS -X POST -H 'Content-Type: application/json' \
  -d '{"scenario_id":"beia"}' http://127.0.0.1:8088/api/scenarios/load
```

## Areas and semantics

`BEIA_PROFILE_YAML` in `backend/scenarios.py` embeds the HomeOnt area classifications, device/property/command overrides, and comfort ranges from `beia.yaml`, applied automatically whenever `beia` is active (and still overridable via `HASP_PROFILE`):

| Area ID | HomeOnt classification | Devices |
|---|---|---|
| `garaj` | `homeont:Garage` | `blue_air_garage`, `lg_garaj_hvac`, `actuator_geam_2`, `weather_station_70_ee_50_2e_da_88`, `optix_lg`, `priza_inteligenta_fibaro`, `broadlink_rm4_pro_garaj`, `rfbridge433`, `homematic_ccu3`, `camera_termica_1`, `camera_termica_2`, `televizor_samsung_qe75q800tatxxh` |
| `peroni_22` | `homeont:Kitchen` | `deschidere_inchidere_geam_telecontact`, `flood_sensor_1`, `flood_sensor_2`, `flood_sensor_3`, `flood_sensor_4`, `flood_sensor_6` |
| `telemetrie` | `homeont:DeviceGroup` | `smart_plug_0001dbe9a623ca` |
| `invertoare` | `homeont:DeviceGroup` | `solarassistant_effekta` |
| `solaredge` | `homeont:DeviceGroup` | `solaredge_i4`, `solaredge_i4_m1` |

Comfort targets from `beia.yaml`:
- `air_temperature`: `16`–`26 degC`
- `carbon_dioxide_concentration`: max `1000 ppm`
- `pm25_mass_concentration`: max `25 μg/m³`

## Coupled site physics & time-evolving simulator

`backend/beia_lab.py` implements `BeiaHome` on an accelerated simulated clock (`speed` simulated minutes per real minute, defaulting to `10×`; `GET /_clock` serves `sensor.sim_time` and rolls across midnight/year):

- **Diurnal environment (`auto_weather: true`):** Driven continuously by the Bucharest solar clock (44.43° N, 26.10° E): outdoor temperature, outdoor humidity, cloud cover, barometric pressure, urban PM2.5 rush-hour waves, daylight illuminance in Garaj (coupled to `actuator_geam_2`), and workday building/Effekta loads all evolve smoothly over time, including across midnight and New Year. Temperature and humidity also follow the season (about 0 °C on average in January, 24 °C in July). The clock always runs on Bucharest time, whatever the host's time zone. Setting any individual parameter manually pins that variable until `auto_weather` is re-enabled or reset.
- **Garaj** — Indoor temperature exchanges with outdoors (faster when `actuator_geam_2` is open) and responds to `lg_garaj_hvac` (powered via `priza_inteligenta_fibaro` and controllable either directly or through `broadlink_rm4_pro_garaj` IR codes).
  - Ventilation affects humidity and PM2.5. The Blue Air purifier removes particles. Its dehumidifier removes up to 0.5 percentage points of relative humidity per simulated minute while humidity exceeds its target (default 50%, adjustable from 30% to 80%). It resumes automatically if humidity rises above the target.
  - Residents trigger `optix_lg/motion` and generate CO₂. Each presence report lasts six real seconds, regardless of simulation speed. Once the last report expires, motion clears and CO₂ generation stops even if nobody polls the API. Setting `occupancy` to true keeps the room occupied independently of those reports.
- **Peroni 22:** Building heating holds 20 °C while `deschidere_inchidere_geam_telecontact` pulls room temperature toward outdoors. Five Fibaro flood sensors (`flood_sensor_1/2/3/4/6`) report moisture alarms and room temperature.
- **Solar & Grid:** Bucharest solar elevation and cloud cover drive 3-phase `solaredge_i4` production and `solarassistant_effekta` PV input / 48 V LiFePO4 battery SoC / Voltronic priority logic. `solaredge_i4_m1/ac_power` reports net grid power (positive = export, negative = import) against the live building load plus appliance draw.

The clock, weather and basic controls are shared with [every other scenario](ENVIRONMENT.md); the rest is specific to BEIA.

### Simulator controls API & Godot panel

Inspect or steer the physics simulation live via `GET /api/environment` and `POST /api/environment` (the older `/api/beia/sim` still works for this scenario; accepting short keys like `speed`, `clock_hour`, `outdoor_temperature`, `outdoor_humidity`, `outdoor_pm25`, `cloud_cover`, `base_load`, `running`, `auto_weather`, `reset`, or Home Assistant entity IDs like `number.sim_outdoor_temperature` and `switch.sim_flood1`):

```sh
curl -fsS http://127.0.0.1:8088/api/environment
curl -fsS -X POST -H 'Content-Type: application/json' \
  -d '{"speed":60,"clock_hour":14.5,"cloud_cover":10}' http://127.0.0.1:8088/api/environment
```

In Godot, the **Environment** panel lets you pause/resume, switch simulation speed (`1×`, `10×`, `60×`, `240×`), scrub the time of day, toggle diurnal auto-weather, or override outdoor conditions (overridden values are marked *pinned*) while the 3D scene lighting dynamically follows the simulated sun elevation.

Click the **Environment** heading to collapse or expand the panel. The **Time of day** slider, Pause/Resume and Reset stay available when collapsed. The chart button in the toolbar hides or shows the entire panel.

Drag **Time of day** to preview a time from 00:00 to 23:59. Release to jump within the current simulated day, keeping the current speed and pause state. The sun, automatic weather and solar production update immediately. Indoor conditions and energy counters continue from their current values without replaying the skipped hours.
