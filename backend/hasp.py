"""HASP discovery, executable WoT affordances, and TD-SOSA descriptions."""
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, RDF, URIRef

from .semantics import add_semantics, bind_namespaces

HMAS = Namespace("https://purl.org/hmas/")
TD = Namespace("https://www.w3.org/2019/wot/td#")
HCTL = Namespace("https://www.w3.org/2019/wot/hypermedia#")
HTV = Namespace("http://www.w3.org/2011/http#")
JS = Namespace("https://www.w3.org/2019/wot/json-schema#")
SEC = Namespace("https://www.w3.org/2019/wot/security#")


def artifacts(room):
    """Expose appliances and sensor devices; keep unknown room metrics discoverable."""
    items = {d["device_id"]: {"title": d.get("name", d["device_id"]), "properties": d["attributes"],
                              "actions": d.get("actions", {}), "device": d}
             for d in room.get("devices", [])}
    if room.get("exact_devices"):
        return items
    measured = {d["measurement"] for d in room.get("devices", []) if d.get("source") == "realhome_sensor"}
    for metric, value in room.get("state", {}).items():
        if metric in measured:
            continue
        slug = f"__environment_{metric}"
        while slug in items:
            slug = "_" + slug
        items[slug] = {"title": f"Room {metric}", "properties": {"state": value}}
    if "presence" in room:
        slug = "__presence"
        while slug in items:
            slug = "_" + slug
        items[slug] = {"title": "People presence sensor", "properties": room["presence"],
                       "device": {"source": "presence"}}
    return items


def artifact_url(base, room_id, artifact_id):
    return f"{base}/workspaces/{quote(room_id, safe='')}/artifacts/{quote(artifact_id, safe='')}"


def property_url(base, room_id, artifact_id, name):
    return f"{artifact_url(base, room_id, artifact_id)}/properties/{quote(name, safe='')}"


def build_graph(base, snapshot, room_id=None, artifact_id=None, *, full=False, ranges=None,
                variant="legacy", semantic=None):
    base = base.rstrip("/")
    g = Graph()
    for prefix, ns in (("hmas", HMAS), ("td", TD), ("hctl", HCTL), ("htv", HTV), ("js", JS), ("wotsec", SEC)):
        g.bind(prefix, ns)
    bind_namespaces(g)

    def thing(url, fragment, kind, title):
        subject = URIRef(f"{url}#{fragment}")
        g.add((subject, RDF.type, kind))
        g.add((subject, RDF.type, TD.Thing))
        g.add((subject, TD.title, Literal(title)))
        g.add((URIRef(url), RDF.type, HMAS.ResourceProfile))
        g.add((URIRef(url), HMAS.isProfileOf, subject))
        security = URIRef(f"{url}#nosec")
        g.add((subject, TD.hasSecurityConfiguration, security))
        g.add((security, RDF.type, SEC.NoSecurityScheme))
        return subject

    platform = thing(base + "/", "platform", HMAS.HypermediaMASPlatform, "AmI-Habitat")
    g.add((URIRef(base), HMAS.isProfileOf, platform))
    g.add((URIRef(base), RDF.type, HMAS.ResourceProfile))
    for rid, room in snapshot["rooms"].items():
        if room_id is not None and rid != room_id:
            continue
        ws_url = f"{base}/workspaces/{quote(rid, safe='')}"
        ws = thing(ws_url, "workspace", HMAS.Workspace, rid.replace("_", " ").title())
        g.add((platform, HMAS.hosts, ws))
        g.add((ws, HMAS.isHostedOn, platform))
        items = artifacts(room)
        if variant != "legacy":
            from .homeont import describe_workspace
            describe_workspace(g, base, rid, ws, items, artifact_id, full, ranges or {}, variant, semantic or {})
            continue
        for aid, item in items.items():
            if artifact_id is not None and aid != artifact_id:
                continue
            url = artifact_url(base, rid, aid)
            art = thing(url, "artifact", HMAS.Artifact, item["title"])
            g.add((ws, HMAS.contains, art))
            if artifact_id is None and not full:
                continue
            add_forms(g, base, rid, aid, item, art, url)
            add_semantics(g, base, rid, aid, item, ranges or {})
    return g


def graph_for(base, snapshot, room_id=None, artifact_id=None, *, ranges=None):
    return build_graph(base, snapshot, room_id, artifact_id, ranges=ranges).serialize(format="turtle")


def add_forms(g, base, rid, aid, item, art, url, targets=None):
    for name, inputs in item.get("actions", {}).items():
        target = targets[name] if targets else url + "/actions/" + quote(name, safe='')
        action, form, schema = [URIRef(target + suffix) for suffix in ("#action", "#form", "#input")]
        g.add((art, TD.hasActionAffordance, action))
        g.add((action, RDF.type, TD.ActionAffordance))
        g.add((action, TD.name, Literal(name)))
        g.add((action, TD.hasForm, form))
        g.add((form, HTV.methodName, Literal("POST")))
        g.add((form, HCTL.hasTarget, URIRef(target)))
        g.add((form, HCTL.forContentType, Literal("application/json")))
        g.add((form, HCTL.hasOperationType, TD.invokeAction))
        g.add((action, TD.hasInputSchema, schema))
        g.add((schema, RDF.type, JS.ObjectSchema))
        for field, spec in inputs.items():
            prop = URIRef(target + "#input-" + field)
            g.add((schema, JS.properties, prop))
            g.add((prop, JS.propertyName, Literal(field)))
            g.add((prop, RDF.type, JS[spec["type"].capitalize() + "Schema"]))
            if spec.get("required"):
                g.add((schema, JS.required, Literal(field)))
            for value in spec.get("enum", []):
                g.add((prop, JS.enum, Literal(value)))
            for key in ("minimum", "maximum", "minItems", "maxItems"):
                if key in spec:
                    g.add((prop, JS[key], Literal(spec[key])))
            if "items" in spec:
                element = URIRef(str(prop) + "-item")
                g.add((prop, JS.items, element))
                g.add((element, RDF.type, JS.NumberSchema))
    for name, value in item["properties"].items():
        target = property_url(base, rid, aid, name)
        prop, form, schema = [URIRef(target + suffix) for suffix in ("#property", "#form", "#schema")]
        g.add((art, TD.hasPropertyAffordance, prop))
        g.add((prop, RDF.type, TD.PropertyAffordance))
        g.add((prop, TD.name, Literal(name)))
        g.add((prop, TD.title, Literal(name)))
        g.add((prop, TD.isObservable, Literal(False)))
        g.add((prop, TD.hasForm, form))
        g.add((form, HTV.methodName, Literal("GET")))
        g.add((form, HCTL.hasTarget, URIRef(target)))
        g.add((form, HCTL.forContentType, Literal("application/json")))
        g.add((form, HCTL.hasOperationType, TD.readProperty))
        kind = ("BooleanSchema" if isinstance(value, bool) else
                "IntegerSchema" if isinstance(value, int) else
                "NumberSchema" if isinstance(value, float) else
                "ObjectSchema" if isinstance(value, dict) else
                "ArraySchema" if isinstance(value, list) else
                "NullSchema" if value is None else "StringSchema")
        g.add((prop, TD.hasOutputSchema, schema))
        g.add((schema, RDF.type, JS[kind]))
