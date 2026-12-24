"""Read-only sensor devices sampling the live SimuHome room physics."""

SENSORS = {
    "temperature": ("Temperature sensor", "°C", 100.0),
    "humidity": ("Humidity sensor", "%", 100.0),
    "illuminance": ("Light sensor", "lux", 1.0),
    "pm10": ("PM10 sensor", "μg/m³", 1.0),
}


def add_sensor_devices(rooms):
    # Simulator device IDs remain untouched, including IDs resembling sensors.
    used = {d["device_id"] for room in rooms.values() for d in room.get("devices", [])}
    for rid, room in rooms.items():
        if room.get("exact_devices"):
            continue
        devices = list(room.get("devices", []))
        for metric, (name, unit, divisor) in SENSORS.items():
            if metric not in room.get("state", {}):
                continue
            device_id = f"{rid}_{metric}_sensor"
            while device_id in used:
                device_id = "_" + device_id
            used.add(device_id)
            devices.append({
                "device_id": device_id,
                "device_type": f"{metric}_sensor",
                "name": name,
                "source": "realhome_sensor",
                "measurement": metric,
                "attributes": {"state": room["state"][metric] / divisor, "unit": unit},
            })
        room["devices"] = devices
