"""HASP room-variable graphs shared by release 1.0 and December's device API."""
import re
from urllib.parse import quote

from rdflib import Literal, Namespace, RDF, RDFS, URIRef

from .affordances import MEASUREMENTS, Reading, device_view, domain, property_name, readings, service_name
from .hasp import HMAS, HTV, SEC, add_forms, artifact_url, property_url
from .semantics import HCTL, JS, QUDT, SOSA, SSN, TD, TDSOSA, UNIT, UNITS

BEIA_UNITS = {
    "temperature": "°C", "climate_temperature": "°C", "climate_current_temperature": "°C",
    "max_temperature": "°C", "min_temperature": "°C", "average_temperature": "°C",
    "alarm_threshold": "°C", "humidity": "%", "dehumidifier_humidity": "%",
    "fan_percentage": "%", "current_position": "%", "target_position": "%",
    "battery_state_of_charge": "%", "load_percentage": "%", "co2": "ppm",
    "pm25": "μg/m³", "pressure": "mbar", "noise": "dB", "illuminance": "lx",
    "power": "W", "ac_power": "W", "ac_power_a": "W", "ac_power_b": "W", "ac_power_c": "W",
    "dc_power": "W", "pv_power": "W", "battery_power": "W", "load_power": "W", "grid_power": "W",
    "energy": "kWh", "ac_energy_kwh": "kWh", "imported_kwh": "kWh", "exported_kwh": "kWh",
    "pv_energy": "kWh", "load_energy": "kWh", "grid_energy_in": "kWh",
    "dc_voltage": "V", "pv_voltage": "V", "battery_voltage": "V", "grid_voltage": "V", "ac_output_voltage": "V",
    "ac_voltage_an": "V", "ac_voltage_bn": "V", "ac_voltage_cn": "V",
    "ac_voltage_ab": "V", "ac_voltage_bc": "V", "ac_voltage_ca": "V",
    "ac_current": "A", "ac_current_a": "A", "ac_current_b": "A", "ac_current_c": "A",
    "dc_current": "A", "pv_current": "A", "battery_current": "A",
    "ac_frequency": "Hz", "grid_frequency": "Hz", "ac_output_frequency": "Hz",
    "ac_pf": "%",
}

HOME = Namespace("http://example.org/homeont/")
SAREF = Namespace("https://saref.etsi.org/core/")
SCHEMA = Namespace("https://schema.org/")
QUANTITY = Namespace("http://qudt.org/vocab/quantitykind/")
WEBSUB = Namespace("https://purl.org/hmas/websub/")
JACAMO = Namespace("https://purl.org/hmas/jacamo/")
ROOMS = {name.lower(): name for name in (
    "Balcony Bathroom Bedroom Corridor DiningRoom Foyer Garage GuestBedroom KidsRoom Kitchen LivingRoom "
    "MasterBedroom Office StoreRoom StudyRoom UtilityRoom").split()}
ROOMS.update(lab308="StudyRoom", study="StudyRoom", hallway="Corridor")
CLASSES = {"timed_cover": "WindowCoveringController", "person_counter": "OccupancySensor",
           "illuminance_sensor": "LightSensor", "pm10_sensor": "AirQualitySensor",
           "weather_station": "WeatherStation", "multisensor": "Multisensor",
           "smart_plug": "SmartPlug", "ir_blaster": "InfraredBlaster",
           "radio_bridge": "RadioBridge", "hub": "HomeAutomationHub",
           "thermal_camera": "ThermalCamera", "flood_sensor": "FloodSensor",
           "hybrid_inverter": "HybridInverter", "solar_inverter": "SolarInverter"}
COMMANDS = {"turn_on": "OnCommand", "turn_off": "OffCommand", "toggle": "ToggleCommand",
            "open_cover": "OpenCommand", "close_cover": "CloseCommand", "stop_cover": "StopCommand",
            "set_cover_position": "SetAbsoluteLevelCommand", "set_temperature": "SetAbsoluteLevelCommand",
            "set_percentage": "SetAbsoluteLevelCommand", "set_humidity": "SetAbsoluteLevelCommand"}
DIRECTIONS = {"turn_on": "increase", "open_cover": "increase", "turn_off": "decrease",
              "close_cover": "decrease", "set_cover_position": "", "set_hvac_mode": "",
              "set_percentage": "", "set_temperature": ""}
POSITION_HELP = Literal("Percent open: 0 is fully closed, 100 is fully open.")
NATIVE_EFFECTS = {"dimmable_light": "illuminance", "on_off_light": "illuminance",
                  "air_purifier": "pm10_mass_concentration", "fan": "air_temperature",
                  "air_conditioner": "air_temperature", "humidifier": "relative_humidity",
                  "dehumidifier": "relative_humidity"}


def term(value):
    prefix, _, local = value.partition(":")
    return {"homeont": HOME, "saref": SAREF}[prefix][local]


def form(g, subject, name, target, verb="GET"):
    node = URIRef(f"{subject}-form")
    g.add((subject, TD.name, Literal(name)))
    g.add((subject, TD.title, Literal(name)))
    g.add((subject, TD.hasForm, node))
    g.add((node, HTV.methodName, Literal(verb)))
    g.add((node, HCTL.hasTarget, URIRef(target)))
    g.add((node, HCTL.forContentType, Literal("application/json")))
    g.add((node, HCTL.hasOperationType, TD.readProperty if verb == "GET" else TD.invokeAction))


def protocol(g, owner, name, cls, target):
    action = URIRef(f"{owner}-{name}")
    g.add((owner, TD.hasActionAffordance, action))
    g.add((action, RDF.type, TD.ActionAffordance))
    g.add((action, RDF.type, cls))
    form(g, action, name, target, "POST")


def measure(g, node, var):
    g.add((node, RDF.type, HOME[var.cls]))
    g.add((node, RDF.type, TDSOSA.ObservablePropertyAffordance))
    g.add((node, RDF.type, SOSA.ObservableProperty))
    if var.quantity:
        g.add((node, QUDT.hasQuantityKind, QUANTITY[var.quantity]))
    if var.unit:
        g.add((node, QUDT.unit, UNIT[var.unit]))
        g.add((g.value(node, TD.hasOutputSchema), QUDT.unit, UNIT[var.unit]))


def environment(ws_url, var):
    return URIRef(ws_url + ("#environment" if var.environment == "room" else f"#{var.environment}_environment"))


def variable(g, ws_url, var, ranges, semantic, readable):
    node = URIRef(f"{ws_url}#{quote(var.name, safe='')}")
    env = environment(ws_url, var)
    g.add((env, RDF.type, HOME.Environment))
    g.add((env, RDF.type, SOSA.FeatureOfInterest))
    if var.environment != "room":
        label = semantic.get("environments", {}).get(var.environment, {}).get("label")
        g.add((env, RDFS.label, Literal(label or var.environment.capitalize() + " environment")))
    g.add((env, SSN.hasProperty, node))
    g.add((node, SSN.isPropertyOf, env))
    g.add((node, RDF.type, TD.PropertyAffordance))
    g.add((node, TD.isObservable, Literal(readable)))
    schema = URIRef(f"{node}-schema")
    g.add((node, TD.hasOutputSchema, schema))
    g.add((schema, RDF.type, JS.BooleanSchema if var.cls == "Occupancy" else JS.NumberSchema))
    measure(g, node, var)
    if readable:
        form(g, node, var.name, f"{ws_url}/properties/{quote(var.name, safe='')}")
    else:
        g.add((node, TD.name, Literal(var.name)))
        g.add((node, TD.title, Literal(var.name)))
    bounds = ranges.get(str(node), ranges.get(var.name, {}))
    for key, pred in (("min", TDSOSA.targetMinValue), ("max", TDSOSA.targetMaxValue), ("unit", TDSOSA.targetUnit)):
        if key in bounds:
            g.add((node, pred, Literal(bounds[key])))
    return node


def command_class(service):
    if service in ("set_hvac_mode", "climate_set_hvac_mode", "fan_set_preset_mode", "climate_set_fan_mode") or service.endswith("_select_option"):
        return HOME.SetModeCommand
    if service in COMMANDS:
        return SAREF[COMMANDS[service]]
    for prefix in ("fan_", "dehumidifier_", "climate_", "cover_", "switch_", "light_"):
        if service.startswith(prefix):
            tail = service[len(prefix):]
            if tail in COMMANDS:
                return SAREF[COMMANDS[tail]]
    if service.endswith("_set_value"):
        return SAREF.SetAbsoluteLevelCommand
    return SAREF.Command


def device_classes(d, override):
    configured = override.get("device_class")
    if configured:
        return [term(c) for c in (configured if isinstance(configured, list) else [configured])]
    kind = d.get("device_type")
    if d.get("source") == "presence":
        return [HOME.OccupancySensor]
    # A generic cover can also be a curtain or window. Advertise the specific
    # type only for named blinds, retaining the parent for clients without RDFS.
    if kind in ("timed_cover", "window_covering_controller"):
        if re.search(r"(?:^|[_.-])blinds?(?:$|[_.-])", d.get("device_id", ""), re.IGNORECASE):
            return [HOME.Blinds, HOME.WindowCoveringController]
        if re.search(r"(?:^|[_.-])(geam|window)(?:$|[_.-])", d.get("device_id", ""), re.IGNORECASE):
            return [HOME.Window, HOME.WindowCoveringController]
    if not kind or kind in ("clock_sensor", "electrical_sensor"):
        return []
    return [HOME[CLASSES.get(kind, "".join(s.capitalize() for s in kind.split("_")))]]


def field_class(kind, field):
    if kind == "air_conditioner":
        classes = {"state": HOME.AirConditionerHvacMode, "climate": HOME.AirConditionerHvacMode,
                   "power": HOME.AirConditionerOnOff, "temperature": HOME.TemperatureSetpoint,
                   "climate_temperature": HOME.TemperatureSetpoint,
                   "target_temp_low": HOME.AirConditionerHeatingSetpoint,
                   "target_temp_high": HOME.AirConditionerCoolingSetpoint,
                   "current_temperature": HOME.AirTemperature,
                   "climate_current_temperature": HOME.AirTemperature}
        if field in classes:
            return classes[field]
    if field == "percentage" and kind:
        return HOME["".join(s.capitalize() for s in kind.split("_")) + "FanSpeed"]
    if field in ("state", "cover") and kind in ("timed_cover", "window_covering_controller"):
        return None
    if field == "state" and (kind in NATIVE_EFFECTS or kind in ("tv", "color_light")):
        return HOME["DimmableLightOnOff" if kind == "color_light" else
                    "".join(s.capitalize() for s in kind.split("_")) + "OnOff"]
    return {"brightness": HOME.DimmableLightBrightness, "hs_color": HOME.LightColor,
            "current_position": HOME.WindowCoveringControllerPosition,
            "target_position": HOME.WindowCoveringControllerTargetPosition,
            "pm25": HOME.Pm25MassConcentration,
            "dehumidifier": HOME.DehumidifierOnOff,
            "dehumidifier_humidity": HOME.HumiditySetpoint,
            "fan_preset_mode": HOME.AirPurifierMode}.get(field)


def effect_variables(d, service, variables, override):
    if "effects" in override:
        for rule in override["effects"]:
            services = rule.get("services", [service])
            if service not in ([services] if isinstance(services, str) else services):
                continue
            cls = rule["class"].split(":")[-1]
            info = next((m for m in MEASUREMENTS.values() if m[1] == cls), None)
            if info is None:
                continue
            env = override.get("environment", "room")
            prefix = override.get("zone") or (env if env != "room" else "")
            name = prefix + "_" + info[0] if prefix else info[0]
            direction = rule.get(service, "" if str(rule.get("direction")) == "none" else DIRECTIONS.get(service))
            if direction is not None:
                yield Reading("", "", name, *info[1:], env), direction
        return
    if d.get("source") == "beia_lab":
        for measurement, direction in d.get("room_effects", {}).get(service, []):
            info = MEASUREMENTS.get(measurement)
            if info is not None:
                yield Reading("", "", info[0], *info[1:], "room"), direction
        return
    if service not in DIRECTIONS:
        return
    for link in d.get("sensor_effects", []):
        var = variables.get((link["sensor_id"], "state"))
        if var and service in link["actions"]:
            yield var, DIRECTIONS[service]
    kind = d.get("device_type")
    if d.get("source") or kind not in NATIVE_EFFECTS:
        return
    seen = set()
    for var in variables.values():
        if var.name == NATIVE_EFFECTS[kind]:
            if var.name in seen:
                continue
            seen.add(var.name)
            direction = DIRECTIONS[service]
            if kind in ("fan", "air_conditioner"):
                direction = ""
            elif direction and kind in ("air_purifier", "dehumidifier"):
                direction = "decrease" if service == "turn_on" else "increase"
            yield var, direction


def describe_workspace(g, base, rid, ws, items, artifact_id, full, ranges, variant, semantic):
    for prefix, ns in (("homeont", HOME), ("saref", SAREF), ("quantitykind", QUANTITY),
                       ("schema", SCHEMA), ("websub", WEBSUB), ("jacamo", JACAMO)):
        g.bind(prefix, ns)
    ws_url = str(ws).split("#")[0]
    area = semantic.get("areas", {}).get(rid, {})
    group = area.get("group_class")
    place = URIRef(ws_url + ("#group" if group else "#place"))
    g.add((place, RDFS.label, Literal(rid)))
    if group:
        g.add((place, RDF.type, HOME.DeviceGroup))
        g.add((place, RDF.type, term(group)))
        g.add((place, HOME.isGroupOfWorkspace, ws))
        g.add((ws, HOME.hasGroup, place))
    else:
        room_type = area.get("location_class") or semantic.get("location_class")
        inferred = ROOMS.get(rid.lower()) or ROOMS.get(re.sub("[^a-z]", "", rid.lower()))
        if room_type or inferred:
            g.add((place, RDF.type, term(room_type) if room_type else HOME[inferred]))
        g.add((place, RDF.type, HOME.BuildingSpace))
        g.add((place, HOME.isSpaceOfWorkspace, ws))
        g.add((ws, HOME.hasSpace, place))
        env = URIRef(ws_url + "#environment")
        g.add((place, HOME.hasEnvironment, env))
        g.add((env, HOME.isEnvironmentOf, place))
        g.add((env, RDF.type, HOME.Environment))
        g.add((env, RDF.type, SOSA.FeatureOfInterest))
        g.add((env, RDFS.label, Literal(f"{rid} environment")))
        g.add((ws, TD.hasPropertyAffordance, env))
    protocol(g, ws, "subscribeToWorkspace", WEBSUB.subscribeToWorkspace, base + "/hub/")
    variables = {} if group else {(v.aid, v.field): v for v in readings(items, semantic)}
    observed = {v.name for v in variables.values()}
    if not artifact_id:
        for v in variables.values():
            variable(g, ws_url, v, ranges, semantic, True)
    devices_cfg = semantic.get("devices", {})
    for aid, item in items.items():
        if artifact_id is not None and aid != artifact_id:
            continue
        d = item.get("device", {})
        override = devices_cfg.get(aid) or devices_cfg.get(item["title"], {})
        key = domain(item)
        url = artifact_url(base, rid, aid)
        art = URIRef(url + "#artifact")
        g.add((ws, HMAS.contains, art))
        g.add((art, HMAS.isContainedIn, ws))
        g.add((art, RDF.type, HMAS.Artifact))
        g.add((art, TD.title, Literal(aid)))
        g.add((art, SCHEMA.name, Literal(item["title"])))
        classes = device_classes(d, override)
        for cls in classes:
            g.add((art, RDF.type, cls))
        if classes:
            label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(classes[0]).split("/")[-1])
            g.add((art, RDFS.label, Literal(label)))
        if not group:
            g.add((art, HOME.isLocatedIn, place))
            g.add((place, HOME.containsArtifact, art))
        values, services = device_view(item)
        effects = {}
        if not group:
            for service in services:
                effects[service] = list(effect_variables(d, service, variables, override))
                for v, _ in effects[service]:
                    variable(g, ws_url, v, ranges, semantic, v.name in observed)
        if not full and artifact_id is None:
            continue
        g.add((art, RDF.type, TD.Thing))
        g.add((URIRef(url), RDF.type, HMAS.ResourceProfile))
        g.add((URIRef(url), HMAS.isProfileOf, art))
        g.add((art, TD.hasSecurityConfiguration, URIRef(url + "#nosec")))
        g.add((URIRef(url + "#nosec"), RDF.type, SEC.NoSecurityScheme))
        for field, pred, fallback in (("VendorName", SCHEMA.manufacturer, "manufacturer"),
                                      ("ProductName", SCHEMA.model, "model")):
            text = item["properties"].get("0.BasicInformation." + field) or d.get(fallback)
            if text:
                g.add((art, pred, Literal(text)))
        fields = {field: property_name(key, field, variant) for field in values}
        names = {svc: service_name(key, svc, variant) for svc in services}
        targets = {name: url + (f"/ha/{key}/{svc}" if variant == "release-1.0" else f"/actions/{name}")
                   for svc, name in names.items()}
        if variant == "release-1.0" and "get_state" in names:
            targets[names["get_state"]] = url + "/getThermostatState"
        view = {"properties": {fields[k]: value for k, value in values.items()},
                "actions": {names[k]: schema for k, schema in services.items()}}
        add_forms(g, base, rid, aid, view, art, url, targets)
        props = {}
        for field, name in fields.items():
            prop = props[field] = URIRef(property_url(base, rid, aid, name) + "#property")
            schema = g.value(prop, TD.hasOutputSchema)
            g.set((prop, TD.isObservable, Literal(field != "metadata")))
            var = variables.get((aid, field))
            if var:
                node = variable(g, ws_url, var, ranges, semantic, True)
                g.add((art, SOSA.observes, node))
                g.add((node, SOSA.isObservedBy, art))
                g.add((art, RDF.type, SOSA.Sensor))
                if key in ("sensor", "binary_sensor"):
                    g.add((art, RDF.type, SAREF.Sensor))
                g.add((prop, SOSA.isObservedBy, art))
                g.add((prop, SSN.isPropertyOf, environment(ws_url, var)))
                measure(g, prop, var)
            rules = override.get("properties", {})
            rule = rules.get(name, rules.get(field))
            if isinstance(rule, dict):
                if rule.get("description"):
                    g.add((schema, JS.description, Literal(rule["description"])))
                rule = rule.get("class")
            cls = term(rule) if rule else field_class(d.get("device_type"), field)
            if cls:
                g.add((prop, RDF.type, cls))
            if field in ("current_temperature", "temperature", "target_temp_high", "target_temp_low"):
                g.add((schema, QUDT.unit, UNIT.DEG_C))
            if field == "percentage":
                g.add((schema, QUDT.unit, UNIT.PERCENT))
            if d.get("source") == "beia_lab" and field in BEIA_UNITS:
                unit_term = UNITS.get(BEIA_UNITS[field])
                if unit_term is not None:
                    g.add((schema, QUDT.unit, unit_term))
            if field in ("current_position", "target_position", "brightness"):
                g.add((schema, JS.minimum, Literal(0)))
                g.add((schema, JS.maximum, Literal(255 if field == "brightness" else 100)))
                if field != "brightness":
                    g.add((schema, JS.description, POSITION_HELP))
                    g.add((schema, QUDT.unit, UNIT.PERCENT))
        for service, name in names.items():
            action = URIRef(targets[name] + "#action")
            g.add((action, TD.title, Literal(name)))
            if service == "get_state":
                output = URIRef(targets[name] + "#output")
                g.add((action, TD.hasOutputSchema, output))
                g.add((output, RDF.type, JS.ObjectSchema))
                continue
            commands = override.get("commands", {})
            command = commands.get(name, commands.get(service))
            default = command_class(service)
            g.add((action, RDF.type, term(command) if command else default))
            g.add((art, RDF.type, SAREF.Actuator))
            g.add((art, RDF.type, SOSA.Actuator))
            if d.get("source") == "beia_lab":
                changed = set(d.get("acts_upon", {}).get(service, []))
            else:
                changed = set(services[service])
                if service in ("turn_on", "turn_off", "toggle", "set_hvac_mode"):
                    changed.add("state")
                if key == "climate" and service in ("turn_on", "turn_off", "toggle"):
                    changed.add("power")
                if key == "cover":
                    changed.update(("state", "current_position", "target_position"))
            for field in changed:
                if field in props:
                    g.add((action, SAREF.actsUpon, props[field]))
            if "brightness_pct" in services[service]:
                pct = URIRef(targets[name] + "#input-brightness_pct")
                g.add((pct, QUDT.unit, UNIT.PERCENT))
                g.add((pct, JS.description, Literal("Alternative to brightness. Supply only one brightness field.")))
            if service == "set_cover_position":
                g.add((URIRef(targets[name] + "#input-position"), JS.description, POSITION_HELP))
            if service in ("set_temperature", "set_percentage", "set_hvac_mode"):
                field = next(iter(services[service]))
                schema = URIRef(targets[name] + "#input-" + field)
                help_text = "Turn power on first."
                if field == "temperature":
                    g.add((schema, QUDT.unit, UNIT.DEG_C))
                    help_text += " Select cool or heat first. Cooling must be at least 0.25 °C above heating."
                if field == "percentage":
                    g.add((schema, QUDT.unit, UNIT.PERCENT))
                g.add((schema, JS.description, Literal(help_text)))
            for v, direction in effects.get(service, []):
                node = URIRef(f"{ws_url}#{quote(v.name, safe='')}")
                actuation = URIRef(url + "/actuations/" + quote(name + "_" + v.name, safe=""))
                g.add((art, SOSA.hasFeatureOfInterest, environment(ws_url, v)))
                g.add((action, TDSOSA.hasEffectActuation, actuation))
                g.add((actuation, RDF.type, SOSA.Actuation))
                g.add((actuation, SOSA.actsOnProperty, node))
                if direction:
                    increasing = direction == "increase"
                    g.add((actuation, RDF.type, TDSOSA.IncreasingActuation if increasing else TDSOSA.DecreasingActuation))
                    g.add((actuation, TDSOSA.increasesObservableProperty if increasing else TDSOSA.decreasesObservableProperty, node))
                else:
                    g.add((actuation, TDSOSA.affectsObservableProperty, node))
        protocol(g, art, "focusArtifact", JACAMO.Focus, ws_url + "/focus")
        protocol(g, art, "subscribeToArtifact", WEBSUB.subscribeToArtifact, base + "/hub/")
        protocol(g, art, "unsubscribeFromArtifact", WEBSUB.unsubscribeFromArtifact, base + "/hub/")
