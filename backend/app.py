from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import quote
import json
import os
from pathlib import Path
import tempfile

from fastapi import FastAPI, HTTPException, Request, Body, Header
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .affordances import ALIASES, VARIANTS, climate_snapshot, device_view, domain, property_name, readings, resolve, service_name
from .hasp import artifacts, build_graph
from .profiles import load_profile
from .subscriptions import Hub
from .semantics import query_actions, query_effects
from .runtime import Runtime, ScenarioError, StaleScenarioError
from .scenarios import DEFAULT_SCENARIO_ID
from .version import version


class LoadRequest(BaseModel):
    scenario_id: str


class PresenceRequest(BaseModel):
    actor_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    room_id: str | None = Field(default=None, max_length=500)
    revision: int = Field(ge=0)


def create_app(runtime=None, *, graph_snapshot_dir=None, hasp_variant=None, hasp_profile=None):
    variant, semantic, areas, clock_entity, ranges = load_profile(hasp_variant, hasp_profile)
    snapshot_dir = Path(graph_snapshot_dir or os.getenv(
        "GRAPH_SNAPSHOT_DIR", str(Path(__file__).resolve().parents[1] / "graph_snapshots")))
    @asynccontextmanager
    async def lifespan(app):
        app.state.runtime = runtime or Runtime()
        try:
            if app.state.runtime.scenario_id is None:
                app.state.runtime.load(DEFAULT_SCENARIO_ID)
            await hub.start()
            try:
                yield
            finally:
                await hub.close()
        finally:
            app.state.runtime.close()

    app = FastAPI(title="AmI-Habitat", version=version(), lifespan=lifespan)

    def snapshot():
        try:
            return app.state.runtime.snapshot()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    def require_room(state, room_id):
        if room_id not in state["rooms"]:
            raise HTTPException(404, "Workspace not found")
        return state["rooms"][room_id]

    def published():
        state = snapshot()
        if areas:
            state["rooms"] = {k: v for k, v in state["rooms"].items() if k in areas}
        return state

    hub = Hub(published, variant)

    def selected(request):
        choice = request.headers.get("X-HASP-Variant", variant)
        if choice not in VARIANTS:
            raise HTTPException(400, "Unknown HASP variant")
        return choice

    def item_for(state, room_id, artifact_id):
        items = artifacts(require_room(state, room_id))
        try:
            aid = resolve(items, artifact_id)
        except KeyError:
            raise HTTPException(404, "Artifact not found")
        return aid, items[aid]

    def effective_semantic():
        base_sem = getattr(app.state.runtime, "scenario_semantics", None) or {}
        if not base_sem:
            return semantic
        if not semantic:
            return base_sem
        merged = {**base_sem, **semantic}
        for section in ("areas", "devices", "environments", "ranges"):
            if section in base_sem or section in semantic:
                merged[section] = {**base_sem.get(section, {}), **semantic.get(section, {})}
        return merged

    def effective_ranges():
        base_ranges = getattr(app.state.runtime, "scenario_ranges", None) or {}
        return {**base_ranges, **ranges} if base_ranges else ranges

    def document(request, room_id=None, artifact_id=None, full=False):
        state = published()
        if room_id:
            require_room(state, room_id)
        if artifact_id:
            artifact_id, _ = item_for(state, room_id, artifact_id)
        graph = build_graph(str(request.base_url), state, room_id, artifact_id, full=full,
                            variant=selected(request), semantic=effective_semantic(), ranges=effective_ranges())
        return Response(graph.serialize(format="turtle"), media_type="text/turtle",
                        headers={"Cache-Control": "no-store", "Vary": "X-HASP-Variant"})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "hasp_profile": variant, "hasp_variants": VARIANTS,
                "semantic_capabilities": {"td_sosa_supported": True, "homeont": variant != "legacy",
                                          "websub": True}, "version": version(),
                "simuhome": {"found": not app.state.runtime.using_bundled_simulator,
                             "path": str(app.state.runtime.configured_simulator_root)}}

    @app.get("/_clock")
    def clock():
        state = published()
        for room in state["rooms"].values():
            for aid, item in artifacts(room).items():
                entity = f"{domain(item)}.{aid}"
                if clock_entity is not None and clock_entity != entity:
                    continue
                if item["properties"].get("device_class") == "timestamp":
                    moment = datetime.fromisoformat(item["properties"]["state"])
                    return {"now": moment.strftime("%Y-%m-%d %H:%M:%S"), "iso": moment.isoformat(),
                            "entity_id": entity}
        if clock_entity and clock_entity != "sensor.sim_time":
            raise HTTPException(404, {"error": "clock_unavailable", "entity_id": clock_entity})
        if clock_entity == "" or not state["rooms"]:
            raise HTTPException(404, {"error": "no_clock"})
        # The simulator timestamp carries the site's own UTC offset.
        site_time = state.get("simulator", {}).get("sim_time")
        moment = datetime.fromisoformat(site_time or state["current_time"])
        if not site_time:
            moment = moment.astimezone()
        return {"now": moment.strftime("%Y-%m-%d %H:%M:%S"), "iso": moment.isoformat(),
                "entity_id": "sensor.sim_time"}

    @app.get("/api/scenarios")
    def scenarios():
        return app.state.runtime.catalog()

    @app.post("/api/scenarios/load")
    async def load(body: LoadRequest):
        try:
            async with hub.lock:
                state = await run_in_threadpool(app.state.runtime.load, body.scenario_id)
                hub.reset(state["revision"])
                return state
        except ScenarioError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/state")
    def state():
        return snapshot()

    def require_beia():
        if app.state.runtime.scenario_id != "beia":
            raise HTTPException(404, "BEIA simulator is not active")

    @app.get("/api/environment")
    def get_environment():
        try:
            return app.state.runtime.get_environment()
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/environment")
    async def update_environment(request: Request):
        payload = await json_object(request)
        try:
            result = await run_in_threadpool(app.state.runtime.update_environment, payload)
            await hub.capture()
            return result
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ScenarioError as exc:
            raise HTTPException(422, str(exc)) from exc

    # Earlier BEIA-only address of the same controls.
    @app.get("/api/beia/sim")
    def get_beia_sim():
        require_beia()
        return get_environment()

    @app.post("/api/beia/sim")
    async def update_beia_sim(request: Request):
        require_beia()
        return await update_environment(request)

    @app.post("/api/character/presence")
    async def update_presence(body: PresenceRequest):
        try:
            result = await run_in_threadpool(app.state.runtime.update_presence, body.actor_id, body.room_id, body.revision)
            await hub.capture()
            return result
        except StaleScenarioError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ScenarioError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/")
    @app.get("/workspaces")
    def platform(request: Request):
        return document(request)

    async def json_object(request):
        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise HTTPException(400, "Invalid JSON body") from exc
        if not isinstance(payload, dict):
            raise HTTPException(400, "JSON object required")
        return payload

    def required_string(payload, key):
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise HTTPException(400, f"{key} is required")
        return value.strip()

    hub.routes(app, json_object)

    def semantic_graph(request, room_id=None, style=None):
        state = published()
        if room_id is not None:
            require_room(state, room_id)
        return build_graph(str(request.base_url), state, room_id, full=True, ranges=effective_ranges(),
                           variant=style or selected(request), semantic=effective_semantic())

    @app.get("/_graph")
    def full_graph(request: Request):
        return document(request, full=True)

    @app.post("/_graph/query/actions-affecting-observable-property")
    async def actions_affecting_property(request: Request):
        payload = await json_object(request)
        workspace = required_string(payload, "workspace_id")
        token = payload.get("observable_property")
        if not isinstance(token, str) or not token.strip():
            token = required_string(payload, "property_uri")
        token = token.strip()
        style = selected(request)
        base = str(request.base_url)
        if style != "legacy":
            if "/environment/" in token or token.endswith(("_state", "_brightness", "_position", "_hs_color")):
                style = "legacy"
            elif not token.startswith(("http://", "https://")):
                token = f"{base}workspaces/{quote(workspace, safe='')}#{quote(ALIASES.get(token, token), safe='')}"
        graph = await run_in_threadpool(semantic_graph, request, workspace, style)
        return query_actions(graph, base, workspace, token)

    @app.post("/_graph/query/action-effects")
    async def action_effects(request: Request):
        payload = await json_object(request)
        workspace = required_string(payload, "workspace_id")
        action_url = required_string(payload, "action_url")
        style = selected(request)
        target = action_url.split("#")[0]
        if "/ha/" in target:
            style = "release-1.0"
        elif target.rsplit("/", 1)[-1] in ("turn_on", "turn_off", "toggle", "open_cover",
                                          "close_cover", "stop_cover", "set_cover_position"):
            style = "legacy"
        elif "/actions/" in target:
            style = "latest"
        graph = await run_in_threadpool(semantic_graph, request, workspace, style)
        return query_effects(graph, workspace, action_url)

    @app.post("/_graph/refresh-states")
    def refresh_states():
        # All graph requests already take a fresh, coherent simulation snapshot.
        snapshot()
        return {"status": "ok"}

    def save_graph(request, filename, rdf_format):
        content = semantic_graph(request).serialize(format=rdf_format)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        target = snapshot_dir / filename
        # Atomic replace also avoids following an existing target symlink.
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=snapshot_dir, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(content)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return {"path": str(target.resolve()), "filename": filename, "format": rdf_format}

    @app.post("/_graph/snapshot")
    async def graph_snapshot(request: Request):
        payload = await json_object(request)
        filename = required_string(payload, "filename")
        if filename in {".", ".."} or any(char in filename for char in ("/", "\\", "\x00")):
            raise HTTPException(400, "filename must not contain path components")
        requested = payload.get("format")
        if requested is not None and (not isinstance(requested, str) or not requested.strip()):
            raise HTTPException(400, "format must be a non-empty string")
        rdf_format = {None: "turtle", "ttl": "turtle", "turtle": "turtle", "xml": "xml",
                      "rdf/xml": "xml", "rdfxml": "xml"}.get(requested.strip().lower() if requested else None)
        if rdf_format is None:
            raise HTTPException(400, "unsupported format")
        return await run_in_threadpool(save_graph, request, filename, rdf_format)

    @app.get("/workspaces/{room_id}")
    @app.get("/workspaces/{room_id}/artifacts")
    def workspace(room_id: str, request: Request):
        return document(request, room_id)

    @app.get("/workspaces/{room_id}/artifacts/{artifact_id}")
    def artifact(room_id: str, artifact_id: str, request: Request):
        return document(request, room_id, artifact_id)

    @app.get("/workspaces/{room_id}/properties/{name}")
    def room_reading(room_id: str, name: str):
        items = artifacts(require_room(published(), room_id))
        active_semantic = effective_semantic()
        if not active_semantic.get("areas", {}).get(room_id, {}).get("group_class"):
            for var in readings(items, active_semantic):
                if var.name == ALIASES.get(name, name):
                    return device_view(items[var.aid])[0][var.field]
        raise HTTPException(404, f"No device observes '{name}' in {room_id}")

    @app.get("/workspaces/{room_id}/artifacts/{artifact_id}/properties/{name}")
    def read_property(room_id: str, artifact_id: str, name: str):
        _, item = item_for(published(), room_id, artifact_id)
        values, _ = device_view(item)
        if name in item["properties"]:
            return item["properties"][name]
        for field in values:
            if any(name == property_name(domain(item), field, style) for style in VARIANTS):
                return values[field]
        raise HTTPException(404, {"error": "unknown_property", "name": name,
                                  "available": sorted(property_name(domain(item), k, variant) for k in values)})

    @app.post("/workspaces/{room_id}/artifacts/{artifact_id}/getThermostatState")
    def thermostat(room_id: str, artifact_id: str):
        _, item = item_for(published(), room_id, artifact_id)
        values, services = device_view(item)
        if "get_state" not in services:
            raise HTTPException(404, "No climate entity on artifact")
        return climate_snapshot(values)

    @app.post("/workspaces/{room_id}/artifacts/{artifact_id}/actions/{action}")
    @app.post("/workspaces/{room_id}/artifacts/{artifact_id}/ha/{ha_domain}/{action}")
    async def invoke_action(room_id: str, artifact_id: str, action: str, request: Request,
                            args: dict = Body(default={}),
                            revision: int | None = Header(default=None, alias="X-AmI-Habitat-Revision"),
                            legacy_revision: int | None = Header(default=None, alias="X-RealHome-Revision", include_in_schema=False)):
        state = await run_in_threadpool(published)
        if any(value is not None and value != state["revision"] for value in (revision, legacy_revision)):
            raise HTTPException(409, "Scenario changed")
        aid, item = item_for(state, room_id, artifact_id)
        key = domain(item)
        values, actions = device_view(item)
        if request.path_params.get("ha_domain", key) != key:
            raise HTTPException(404, "Wrong device domain")
        command = next((svc for svc in actions if any(service_name(key, svc, v) == action for v in VARIANTS)), None)
        if not command:
            raise HTTPException(404, {"error": "unknown_action", "name": action,
                                      "available": sorted(service_name(key, k, variant) for k in actions)})
        if command == "get_state":
            return climate_snapshot(values)
        upstream = "ha_domain" in request.path_params or command != action
        if upstream:
            args.pop("entity_id", None)
            if "brightness_pct" in actions[command] and "brightness_pct" in args:
                percent = args.pop("brightness_pct")
                if type(percent) not in (float, int) or not 0 <= percent <= 100 or "brightness" in args:
                    raise HTTPException(400, "Invalid or conflicting brightness_pct")
                args["brightness"] = round(percent * 255 / 100)
        try:
            result = await run_in_threadpool(app.state.runtime.execute_action, room_id, aid, command, args, state["revision"])
            await hub.capture()
            return Response("Action succeeded:") if upstream else result
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except StaleScenarioError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ScenarioError as exc:
            raise HTTPException(400 if upstream else 422, str(exc)) from exc

    return app


app = create_app()
