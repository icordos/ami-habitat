"""TD-SOSA vocabulary and queries matching the AmI HASP consumer contract.

Effects describe implemented device behavior, not inferred room physics. Queries
traverse RDF terms, so user strings are never interpolated into SPARQL source.
"""
import json
import math
import os
from urllib.parse import quote

from rdflib import Literal, Namespace, RDF, URIRef, XSD
from rdflib.namespace import DCTERMS

SOSA = Namespace("http://www.w3.org/ns/sosa/")
SSN = Namespace("http://www.w3.org/ns/ssn/")
TDSOSA = Namespace("https://example.org/hmas/td-sosa-ext#")
QUDT = Namespace("http://qudt.org/schema/qudt/")
UNIT = Namespace("http://qudt.org/vocab/unit/")
TIME = Namespace("http://www.w3.org/2006/time#")
TD = Namespace("https://www.w3.org/2019/wot/td#")
HCTL = Namespace("https://www.w3.org/2019/wot/hypermedia#")
JS = Namespace("https://www.w3.org/2019/wot/json-schema#")
RH = Namespace("https://example.org/realhome/semantics#")

UNITS = {"°C": UNIT.DEG_C, "degC": UNIT.DEG_C, "%": UNIT.PERCENT, "lx": UNIT.LUX,
         "lux": UNIT.LUX, "μg/m³": UNIT["MicroGM-PER-M3"], "µg/m³": UNIT["MicroGM-PER-M3"],
         "ppm": UNIT.PPM, "mbar": UNIT.MilliBAR, "dB": UNIT.DeciB,
         "W": UNIT.W, "kWh": UNIT["KiloW-HR"], "V": UNIT.V, "A": UNIT.A, "Hz": UNIT.HZ,
         "persons": UNIT.NUM, "count": UNIT.NUM, "1": UNIT.UNITLESS}
METRICS = {"illuminance": "luminosity", "temperature": "thermal_comfort",
           "humidity": "humidity", "pm10": "air_quality_pm10"}


def bind_namespaces(graph):
    for name, ns in (("sosa", SOSA), ("ssn", SSN), ("tdsosa", TDSOSA),
                     ("qudt", QUDT), ("unit", UNIT), ("time", TIME), ("realhome", RH)):
        graph.bind(name, ns)


def property_uri(base, workspace, token):
    if token.startswith(("http://", "https://")):
        return URIRef(token)
    return URIRef(f"{base.rstrip('/')}/workspaces/{quote(workspace, safe='')}/environment/{quote(token, safe='')}")


def load_ranges(overrides=None):
    """Optional desired targets, using HASP's TD_SOSA_PROPERTY_RANGES setting.

    These are policy targets, not the physical limits of an actuator or sensor.
    Bad configuration fails startup instead of publishing misleading metadata.
    """
    ranges = json.loads(os.environ.get("TD_SOSA_PROPERTY_RANGES", "{}"))
    if not isinstance(ranges, dict):
        raise ValueError("TD_SOSA_PROPERTY_RANGES must be an object")
    ranges.update(overrides or {})
    for token, spec in ranges.items():
        if not token.strip() or not isinstance(spec, dict) or set(spec) - {"min", "max", "unit"}:
            raise ValueError("Invalid TD-SOSA property range")
        for key in ("min", "max"):
            if key in spec and (isinstance(spec[key], bool) or not isinstance(spec[key], (int, float))
                                or not math.isfinite(spec[key])):
                raise ValueError("TD-SOSA range bounds must be finite numbers")
        if "min" in spec and "max" in spec and spec["min"] > spec["max"]:
            raise ValueError("TD-SOSA range min exceeds max")
        if "unit" in spec and (not isinstance(spec["unit"], str) or not spec["unit"].strip()):
            raise ValueError("TD-SOSA range unit must be a non-empty string")
    return ranges


def descriptors(aid, item):
    """Map real readings by source/platform, keeping independent sensors distinct."""
    device = item.get("device", {})
    attrs = item["properties"]
    source = device.get("source")
    platform = device.get("platform")
    if source == "realhome_sensor":
        return {"state": {"token": METRICS[device["measurement"]], "unit": attrs["unit"], "room": True}}
    if source == "presence":
        return {"state": {"token": "presence", "room": True},
                "people_count": {"token": "occupancy_presence", "unit": "persons", "room": True}}
    if source == "virtual_yaml" and platform == "sensor":
        return {"state": {"token": f"{aid}_state", "unit": attrs.get("unit_of_measurement")}}
    if source == "virtual_yaml" and platform == "light":
        return {"state": {}, "brightness": {"unit": "1", "min": 0, "max": 255}, "hs_color": {}}
    if source == "virtual_yaml" and platform == "cover":
        return {"state": {}, "current_position": {"unit": "%", "min": 0, "max": 100},
                "target_position": {"unit": "%", "min": 0, "max": 100}}
    # Unknown native Matter values retain their own identity and native scale.
    return {name: {} for name in attrs}


def effects(item):
    device = item.get("device", {})
    if device.get("source") != "virtual_yaml":
        return {}
    if device.get("platform") == "light":
        return {"turn_on": {"state": ("", 0, None), "brightness": ("", 0, "brightness"),
                            "hs_color": ("", 0, "hs_color")},
                "turn_off": {"state": ("", 0, None)}, "toggle": {"state": ("", 0, None)}}
    if device.get("platform") == "cover":
        attrs = item["properties"]
        tick = attrs["open_close_tick"]
        # Conservative bound for any starting position, including tick rounding.
        duration = math.ceil(attrs["open_close_duration"] / tick) * tick
        result = {}
        for action, direction in (("open_cover", "increase"), ("close_cover", "decrease"),
                                  ("set_cover_position", ""), ("stop_cover", "")):
            result[action] = {"state": ("", 0 if action == "stop_cover" else duration, None),
                              "target_position": (direction, 0, None)}
            if action != "stop_cover":
                result[action]["current_position"] = (direction, duration, None)
        return result
    return {}


def add_semantics(g, base, rid, aid, item, ranges):
    url = f"{base}/workspaces/{quote(rid, safe='')}/artifacts/{quote(aid, safe='')}"
    art = URIRef(url + "#artifact")
    descriptions = descriptors(aid, item)
    action_effects = effects(item)
    affected = {name for action, props in action_effects.items() if action in item.get("actions", {}) for name in props}
    properties = {}
    for name, spec in descriptions.items():
        if name not in item["properties"]:
            continue
        token = spec.get("token", f"{aid}_{name}")
        env = property_uri(base, rid, token)
        properties[name] = env
        prop = URIRef(url + "/properties/" + quote(name, safe='') + "#property")
        foi = URIRef(f"{base}/workspaces/{quote(rid, safe='')}#room" if spec.get("room") else url + "/environment#foi")
        g.add((foi, RDF.type, SOSA.FeatureOfInterest))
        g.add((foi, SSN.hasProperty, env))
        g.add((env, SSN.isPropertyOf, foi))
        g.add((env, RDF.type, SOSA.ObservableProperty))
        g.add((env, TD.title, Literal(token)))
        g.add((prop, RDF.type, TDSOSA.ObservablePropertyAffordance))
        g.add((prop, TDSOSA.affordsProperty, env))
        g.add((art, SOSA.observes, env))
        if name in affected:
            g.add((env, RDF.type, SOSA.ActuatableProperty))
            g.add((prop, RDF.type, TDSOSA.ActuatablePropertyAffordance))
            g.add((art, RDF.type, SOSA.Actuator))
            g.add((art, SOSA.actsOnProperty, env))
        unit = spec.get("unit")
        if unit:
            g.add((env, QUDT.unit, UNITS.get(unit, Literal(unit))))
            g.add((env, TDSOSA.targetUnit, Literal(unit)))
        for key, predicate in (("min", JS.minimum), ("max", JS.maximum)):
            if key in spec:
                schema = URIRef(url + "/properties/" + quote(name, safe='') + "#schema")
                g.add((schema, predicate, Literal(spec[key])))
        target = ranges.get(str(env), ranges.get(token, {}))
        for key, predicate in (("min", TDSOSA.targetMinValue), ("max", TDSOSA.targetMaxValue), ("unit", TDSOSA.targetUnit)):
            if key in target:
                g.set((env, predicate, Literal(target[key])))
    device = item.get("device", {})
    if device.get("platform") == "sensor" or device.get("source") in {"realhome_sensor", "presence"}:
        g.add((art, RDF.type, SOSA.Sensor))
    # Cross-device effects use the same observable URI as the sensor's read form.
    # Include its identity in leaf profiles too, so agent discovery is sufficient.
    for relationship in device.get("sensor_effects", []):
        sensor_id = relationship["sensor_id"]
        token = f"{sensor_id}_state"
        env = property_uri(base, rid, token)
        properties[token] = env
        foi = URIRef(f"{base}/workspaces/{quote(rid, safe='')}/artifacts/{quote(sensor_id, safe='')}/environment#foi")
        g.add((foi, RDF.type, SOSA.FeatureOfInterest))
        g.add((foi, SSN.hasProperty, env))
        g.add((env, SSN.isPropertyOf, foi))
        g.add((env, RDF.type, SOSA.ObservableProperty))
        g.add((env, RDF.type, SOSA.ActuatableProperty))
        g.add((env, TD.title, Literal(token)))
        g.add((env, QUDT.unit, UNIT.LUX))
        g.add((env, TDSOSA.targetUnit, Literal("lx")))
        target = ranges.get(str(env), ranges.get(token, {}))
        for key, predicate in (("min", TDSOSA.targetMinValue), ("max", TDSOSA.targetMaxValue), ("unit", TDSOSA.targetUnit)):
            if key in target:
                g.set((env, predicate, Literal(target[key])))
        g.add((art, RDF.type, SOSA.Actuator))
        g.add((art, SOSA.actsOnProperty, env))
        for action_name, effect in relationship["actions"].items():
            action_effects.setdefault(action_name, {})[token] = effect
    for name, props in action_effects.items():
        if name not in item.get("actions", {}):
            continue
        action = URIRef(url + "/actions/" + quote(name, safe='') + "#action")
        for field, (direction, seconds, argument) in props.items():
            if field not in properties:
                continue
            env = properties[field]
            actuation = URIRef(url + "/actuations/" + quote(name, safe='') + "/" + quote(field, safe=''))
            g.add((action, TDSOSA.hasEffectActuation, actuation))
            g.add((actuation, RDF.type, SOSA.Actuation))
            g.add((actuation, SOSA.madeByActuator, art))
            g.add((actuation, SOSA.actsOnProperty, env))
            g.add((actuation, SOSA.hasFeatureOfInterest, g.value(env, SSN.isPropertyOf)))
            if direction:
                kind, predicate = ((TDSOSA.IncreasingActuation, TDSOSA.increasesObservableProperty) if direction == "increase"
                                   else (TDSOSA.DecreasingActuation, TDSOSA.decreasesObservableProperty))
                g.add((actuation, RDF.type, kind))
                g.add((actuation, predicate, env))
            if argument:
                g.add((actuation, RH.requiresInput, Literal(argument)))
                g.add((actuation, DCTERMS.description, Literal(f"Potential effect only when input {argument} is supplied; direction depends on its value.")))
            duration = URIRef(str(actuation) + "#settling-time")
            g.add((actuation, TDSOSA.settlingTime, duration))
            g.add((duration, RDF.type, TIME.Duration))
            g.add((duration, TIME.numericDuration, Literal(str(float(seconds)), datatype=XSD.decimal)))
            g.add((duration, TIME.unitType, TIME.unitSecond))
            if seconds:
                g.add((duration, DCTERMS.description, Literal("Upper bound in simulation seconds, including the device update interval.")))


def effect_rows(graph):
    for art, _, action in graph.triples((None, TD.hasActionAffordance, None)):
        form = graph.value(action, TD.hasForm)
        for actuation in graph.objects(action, TDSOSA.hasEffectActuation):
            env = graph.value(actuation, SOSA.actsOnProperty)
            direction = ("increase" if (actuation, RDF.type, TDSOSA.IncreasingActuation) in graph else
                         "decrease" if (actuation, RDF.type, TDSOSA.DecreasingActuation) in graph else "")
            row = {"artifact_uri": str(art), "artifact_title": str(graph.value(art, TD.title) or ""),
                   "action_uri": str(action), "action_name": str(graph.value(action, TD.name)),
                   "action_target": str(graph.value(form, HCTL.hasTarget)), "actuation_uri": str(actuation),
                   "property_uri": str(env), "property_name": str(env).rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1],
                   "direction": direction}
            duration = graph.value(actuation, TDSOSA.settlingTime)
            if duration is not None:
                numeric = graph.value(duration, TIME.numericDuration)
                unit = graph.value(duration, TIME.unitType)
                if numeric is not None:
                    row["settling_time_seconds"] = float(numeric)
                if unit is not None:
                    row["settling_time_unit"] = str(unit)
            yield row


def query_actions(graph, base, workspace, token):
    env = property_uri(base, workspace, token)
    rows = []
    for row in effect_rows(graph):
        if row["property_uri"] == str(env):
            rows.append({k: v for k, v in row.items() if k not in {"action_uri", "property_name"}})
    low, high = graph.value(env, TDSOSA.targetMinValue), graph.value(env, TDSOSA.targetMaxValue)
    return {"workspace_id": workspace, "property_uri": str(env),
            "target_min": float(low) if low is not None else None,
            "target_max": float(high) if high is not None else None,
            "target_unit": str(graph.value(env, TDSOSA.targetUnit) or ""),
            "actions": sorted(rows, key=lambda r: (r["artifact_uri"], r["action_name"]))}


def query_effects(graph, workspace, action_url):
    return {"workspace_id": workspace, "action_url": action_url,
            "effects": sorted((r for r in effect_rows(graph) if action_url in (r["action_uri"], r["action_target"])),
                              key=lambda r: (r["property_uri"], r["artifact_uri"], r["action_name"]))}
