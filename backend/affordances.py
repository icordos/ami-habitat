"""Translate a simulator snapshot into HASP device keys and live values."""
from dataclasses import dataclass
import re

VARIANTS = ("latest", "release-1.0", "legacy")
ALIASES = {"luminosity": "illuminance", "desk_luminosity": "desk_illuminance",
           "outdoor_luminosity": "outdoor_illuminance", "thermal_comfort": "air_temperature",
           "humidity": "relative_humidity", "air_quality": "carbon_dioxide_concentration",
           "occupancy_presence": "occupancy", "air_quality_pm10": "pm10_mass_concentration"}
DOMAINS = {"on_off_light": "light", "dimmable_light": "light", "window_covering_controller": "cover",
           "air_conditioner": "climate", "humidifier": "humidifier", "dehumidifier": "humidifier",
           "air_purifier": "fan", "fan": "fan", "tv": "media_player"}
POWER = {"turn_on": "On", "turn_off": "Off", "toggle": "Toggle"}
COVER = {"open_cover": "UpOrOpen", "close_cover": "DownOrClose", "stop_cover": "StopMotion",
         "set_cover_position": "GoToLiftPercentage"}
LEVEL = "1.LevelControl.CurrentLevel"
POSITION = "1.WindowCovering.CurrentPositionLiftPercent100ths"
TARGET = "1.WindowCovering.TargetPositionLiftPercent100ths"
ON = "1.OnOff.OnOff"
MODE = "1.Thermostat.SystemMode"
MODES = {"off": 0, "auto": 1, "cool": 3, "heat": 4}
SPEED = "1.FanControl.PercentSetting"


def native_actions(kind, attrs):
    if kind == "window_covering_controller" and POSITION in attrs:
        return {name: ({"position": {"type": "integer", "minimum": 0, "maximum": 100, "required": True}}
                       if name == "set_cover_position" else {}) for name in COVER}
    if kind not in DOMAINS or ON not in attrs:
        return {}
    actions = {key: {} for key in POWER}
    if kind == "dimmable_light" and LEVEL in attrs:
        actions["turn_on"]["brightness"] = {"type": "integer", "minimum": 0, "maximum": 255}
    if SPEED in attrs:
        actions["set_percentage"] = {"percentage": {"type": "integer", "minimum": 0, "maximum": 100, "required": True}}
    if kind == "air_conditioner" and MODE in attrs:
        actions["set_hvac_mode"] = {"hvac_mode": {"type": "string", "enum": list(MODES), "required": True}}
        actions["set_temperature"] = {"temperature": {"type": "number", "minimum": 7, "maximum": 32, "required": True}}
        actions["get_state"] = {}
    return actions


def native_command(kind, attrs, action, args):
    schema = native_actions(kind, attrs).get(action)
    if schema is None:
        raise KeyError(action)
    if args.keys() - schema.keys():
        raise ValueError("Unexpected action argument")
    for field, spec in schema.items():
        if field in args or spec.get("required"):
            value = args.get(field)
            if "enum" in spec:
                valid = value in spec["enum"]
            else:
                types = (int, float) if spec["type"] == "number" else (int,)
                valid = type(value) in types and spec["minimum"] <= value <= spec["maximum"]
            if not valid:
                raise ValueError(f"Invalid {field}")
    if action == "set_hvac_mode":
        return "Thermostat", None, {"attribute_id": "SystemMode", "value": MODES[args["hvac_mode"]]}
    if action == "set_temperature":
        if attrs[MODE] not in (3, 4):
            raise ValueError("Select cool or heat before setting the temperature")
        field = "OccupiedHeatingSetpoint" if attrs[MODE] == 4 else "OccupiedCoolingSetpoint"
        return "Thermostat", None, {"attribute_id": field, "value": round(args["temperature"] * 100)}
    if action == "set_percentage":
        return "FanControl", None, {"attribute_id": "PercentSetting", "value": args["percentage"]}
    if action in COVER:
        params = {"lift_percent_100ths": (100 - args["position"]) * 100} if args else {}
        return "WindowCovering", COVER[action], params
    if "brightness" in args:
        # Matter level 1 switches the lamp off. Reserve it for brightness 0.
        level = 1 if not args["brightness"] else max(2, round(args["brightness"] * 254 / 255))
        return "LevelControl", "MoveToLevelWithOnOff", {"Level": level, "TransitionTime": 0}
    return "OnOff", POWER[action], {}


def domain(item):
    d = item.get("device", {})
    if d.get("source") == "beia_lab":
        return ""
    if d.get("source") == "presence":
        return "binary_sensor"
    if d.get("source") == "realhome_sensor":
        return "sensor"
    return d.get("platform") or DOMAINS.get(d.get("device_type"), "")


def service_name(key, service, variant):
    if not key:
        return service
    if variant == "release-1.0":
        if service == "get_state":
            return "getThermostatState"
        return "".join(part.capitalize() for part in (key + "_" + service).split("_"))
    return key + "_" + service if variant == "latest" else service


def property_name(key, field, variant):
    if not key or variant == "legacy" or "." in field:
        return field
    if field == "state":
        return key if variant == "latest" else key + "State"
    return key + "_" + field if variant == "latest" else field


def device_view(item):
    """Single-entity form of HASP's per-device affordance map."""
    d = item.get("device", {})
    attrs = item["properties"]
    kind = d.get("device_type")
    key = domain(item)
    actions = item.get("actions", {})
    if d.get("source") or not key:
        values = dict(attrs)
    else:
        actions = native_actions(kind, attrs)
        values = {}
        if ON in attrs:
            values["state"] = "on" if attrs[ON] else "off"
        if SPEED in attrs:
            values["percentage"] = attrs[SPEED]
        if MODE in attrs:
            mode = next((name for name, code in MODES.items() if code == attrs[MODE]), "unknown")
            values["power"] = values["state"]
            values["state"] = mode if attrs[ON] else "off"
            for name, field in (("current_temperature", "LocalTemperature"), ("target_temp_high", "OccupiedCoolingSetpoint"),
                                ("target_temp_low", "OccupiedHeatingSetpoint")):
                if attrs.get("1.Thermostat." + field) is not None:
                    values[name] = attrs["1.Thermostat." + field] / 100
            values["temperature"] = values.get("target_temp_low" if mode == "heat" else "target_temp_high")
        if key == "light" and attrs.get(LEVEL) is not None:
            values["brightness"] = round(attrs[LEVEL] * 255 / 254)
        if key == "cover" and POSITION in attrs:
            for field, path in (("current_position", POSITION), ("target_position", TARGET)):
                if attrs.get(path) is not None:
                    values[field] = 100 - attrs[path] / 100
            current = values["current_position"]
            target = values.get("target_position", current)
            values["state"] = ("opening" if target > current else "closing" if target < current
                               else "open" if current else "closed")
        # Keep native attributes addressable on their original scale.
        values.update({k: v for k, v in attrs.items() if ".BasicInformation." not in k})
    if key:
        if key == "light" and "brightness" in actions.get("turn_on", {}):
            actions = {**actions, "turn_on": {**actions["turn_on"],
                        "brightness_pct": {"type": "number", "minimum": 0, "maximum": 100}}}
        meta = {k: values.pop(k) for k in ("name", "unit_of_measurement", "device_class", "unit",
                                          "support_brightness", "support_color") if k in values}
        meta["friendly_name"] = meta.pop("name", item["title"])
        if "unit" in meta:
            meta["unit_of_measurement"] = meta.pop("unit")
        if d.get("measurement"):
            meta["device_class"] = d["measurement"]
        values["metadata"] = meta
    return values, actions


def climate_snapshot(values):
    return {"state": values["state"], "currentTemperature": values.get("current_temperature"),
            "targetTemperature": values.get("temperature"), "targetTemperatureLow": values.get("target_temp_low"),
            "targetTemperatureHigh": values.get("target_temp_high"), "hvacAction": None,
            "hvacModes": list(MODES), "presetMode": None, "availablePresetModes": None,
            "minTemperature": 7, "maxTemperature": 32, "targetTemperatureStep": 0.01}


def resolve(items, name):
    if name in items:
        return name
    def normal(s):
        return re.sub(r"[\W_]+", "", s.casefold())
    normalized = normal(name)
    matches = [aid for aid, item in items.items()
               if name == f"{domain(item)}.{aid}" or
               (normalized and normalized in (normal(aid), normal(item["title"])))]
    if len(matches) != 1:
        raise KeyError(name)
    return matches[0]


@dataclass(frozen=True)
class Reading:
    aid: str
    field: str
    name: str
    cls: str
    quantity: str
    unit: str
    environment: str = "room"


# Environment classes and QUDT terms from the upstream home ontology.
MEASUREMENTS = {
    "illuminance": ("illuminance", "Illuminance", "Illuminance", "LUX"),
    "temperature": ("air_temperature", "AirTemperature", "ThermodynamicTemperature", "DEG_C"),
    "humidity": ("relative_humidity", "RelativeHumidity", "RelativeHumidity", "PERCENT"),
    "pm10": ("pm10_mass_concentration", "Pm10MassConcentration", "MassConcentration", "MicroGM-PER-M3"),
    "pm25": ("pm25_mass_concentration", "Pm25MassConcentration", "MassConcentration", "MicroGM-PER-M3"),
    "persons": ("occupant_count", "OccupantCount", "Count", "NUM"),
    "occupancy": ("occupancy", "Occupancy", "", ""),
    "glare": ("glare", "Glare", "DimensionlessRatio", "PERCENT"),
    "carbon_dioxide": ("carbon_dioxide_concentration", "CarbonDioxideConcentration", "MoleFraction", "PPM"),
}


def readings(items, semantic):
    outdoor = {model["external_sensor"] for item in items.values()
               if (model := item.get("device", {}).get("sensor_model"))}
    devices_cfg = semantic.get("devices", {})
    # Prefer dedicated instruments when a thermostat reports the same variable.
    for aid, item in sorted(items.items(), key=lambda pair: (
            domain(pair[1]) == "climate" or pair[1].get("device", {}).get("device_type") == "air_conditioner")):
        d = item.get("device", {})
        attrs = item["properties"]
        if d.get("source") == "beia_lab":
            fields = dict(d.get("observed_measurements", {}))
        else:
            metric = d.get("measurement") or attrs.get("device_class")
            if attrs.get("unit_of_measurement") == "persons":
                metric = "persons"
            fields = {"state": metric}
            if d.get("source") == "presence":
                fields = {"state": "occupancy", "people_count": "persons"}
            if domain(item) == "climate" and "1.Thermostat.LocalTemperature" in attrs:
                fields = {"current_temperature": "temperature"}
        override = devices_cfg.get(aid) or devices_cfg.get(item["title"], {})
        for field, measurement in fields.items():
            rules = override.get("properties", {})
            rule = rules.get(property_name(domain(item), field, "latest"), rules.get(field))
            if rule:
                cls = rule.get("class") if isinstance(rule, dict) else rule
                measurement = next((key for key, spec in MEASUREMENTS.items() if "homeont:" + spec[1] == cls), None)
            if measurement not in MEASUREMENTS:
                continue
            name, cls, quantity, unit = MEASUREMENTS[measurement]
            environment = override.get("environment", "outdoor" if aid in outdoor else "room")
            prefix = override.get("zone") or (environment if environment != "room" else "")
            yield Reading(aid, field, f"{prefix}_{name}" if prefix else name, cls, quantity, unit, environment)
