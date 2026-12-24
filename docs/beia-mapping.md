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

## Coupled site physics

`backend/beia_lab.py` implements `BeiaHome` on SimuHome's virtual clock (`GET /_clock` serves `sensor.sim_time`):

- **Garaj:** Indoor temperature exchanges with outdoors (faster when `actuator_geam_2` is open) and responds to `lg_garaj_hvac` (powered via `priza_inteligenta_fibaro` and controllable either directly or through `broadlink_rm4_pro_garaj` IR codes). Humidity responds to ventilation and `blue_air_garage`'s dehumidifier; PM2.5 responds to ventilation and `blue_air_garage`'s purifier; CO2 and `optix_lg/motion` respond to resident presence in `garaj`.
- **Peroni 22:** Building heating holds 20 °C while `deschidere_inchidere_geam_telecontact` pulls room temperature toward outdoors.
- **Solar & Grid:** Solar elevation for Bucharest (44.43° N, 26.10° E) drives `solaredge_i4` and `solarassistant_effekta` PV production. `solaredge_i4_m1/ac_power` reports net grid power (positive = export, negative = import) against the building base load plus live appliance draw.
