"""Verified focus and WebSub subscriptions, scoped to one scenario revision."""
import asyncio
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import secrets
from time import monotonic
from urllib.parse import parse_qsl, quote

from fastapi import HTTPException, Request, Response
import httpx
from starlette.concurrency import run_in_threadpool

from .affordances import device_view, domain, property_name, resolve
from .hasp import artifacts, artifact_url

logger = logging.getLogger(__name__)


def changed_values(state):
    for rid, room in state["rooms"].items():
        for aid, item in artifacts(room).items():
            values, _ = device_view(item)
            yield (rid, aid), (domain(item), values)


class Hub:
    def __init__(self, snapshot, variant):
        self.snapshot = snapshot
        self.variant = variant
        self.subscribers = {}
        self.previous = {}
        self.revision = None
        self.hosts = {"localhost", "127.0.0.1", "::1"}
        self.hosts.update(h.strip().lower() for h in os.getenv("HASP_CALLBACK_HOSTS", "").split(",") if h.strip())

    async def start(self):
        self.lock = asyncio.Lock()
        self.pending = asyncio.Queue(maxsize=512)
        self.subscribers.clear()
        self.previous.clear()
        self.client = httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False)
        self.tasks = [asyncio.create_task(self.poll()), asyncio.create_task(self.deliver())]

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.client.aclose()

    def prune(self):
        for key, sub in list(self.subscribers.items()):
            if sub["expires"] <= monotonic():
                del self.subscribers[key]

    def reset(self, revision):
        if revision != self.revision:
            self.subscribers.clear()
            self.previous.clear()
            self.revision = revision

    async def register(self, state, mode, topic, callback, scope, lease=None, secret=None):
        if mode not in ("subscribe", "unsubscribe") or not isinstance(callback, str) or not callback:
            raise HTTPException(400, "A mode and callback URL are required")
        try:
            url = httpx.URL(callback)
            if url.scheme not in ("http", "https") or url.host not in self.hosts or url.userinfo or url.fragment:
                raise ValueError()
        except (ValueError, httpx.InvalidURL):
            raise HTTPException(400, "Invalid callback URL or host outside HASP_CALLBACK_HOSTS")
        if lease is not None and (not str(lease).isascii() or not str(lease).isdigit()
                                  or len(str(lease)) > 10 or int(lease) < 1):
            raise HTTPException(400, "hub.lease_seconds must be a positive integer")
        if secret is not None and not isinstance(secret, str):
            raise HTTPException(400, "hub.secret must be a string")
        challenge = secrets.token_hex(24)
        params = {"hub.mode": mode, "hub.topic": topic, "hub.callback": callback, "hub.challenge": challenge}
        if lease:
            params["hub.lease_seconds"] = str(lease)
        try:
            response = await self.client.get(url.copy_merge_params(params))
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise HTTPException(412, "Callback verification failed") from error
        if response.text != challenge:
            raise HTTPException(409, "Callback challenge mismatch")
        async with self.lock:
            current = await run_in_threadpool(self.snapshot)
            self.reset(current["revision"])
            if state["revision"] != self.revision:
                raise HTTPException(409, "Scenario changed during callback verification")
            self.prune()
            key = (topic, callback)
            if mode == "unsubscribe":
                if self.subscribers.pop(key, None) is None:
                    raise HTTPException(404, "Subscription not found")
                return Response("Unsubscribed", 202)
            self.sample(current)
            self.subscribers[key] = {"scope": scope, "secret": secret,
                                     "expires": monotonic() + int(lease) if lease else float("inf")}
        return Response("Subscribed", 202)

    def sample(self, state):
        self.reset(state["revision"])
        self.prune()
        for (rid, aid), value in changed_values(state):
            old = self.previous.get((rid, aid))
            self.previous[rid, aid] = value
            if old is None or value == old:
                continue
            domain_key, values = value
            attrs = {**values.get("metadata", {}), **{k: v for k, v in values.items() if k not in ("state", "metadata")}}
            for key, sub in self.subscribers.items():
                if sub["scope"] not in ((rid, None), (rid, aid)):
                    continue
                topic = key[0]
                origin = topic.split("/workspaces/")[0]
                body = {"topic": topic, "workspaceId": rid, "artifactTitle": aid,
                        "artifactUri": artifact_url(origin, rid, aid) + "#artifact",
                        "affordance": property_name(domain_key, "state", self.variant),
                        "entityId": f"{domain_key}.{aid}" if domain_key else aid,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "state": values.get("state"), "attributes": attrs}
                try:
                    self.pending.put_nowait((key, sub, body))
                except asyncio.QueueFull:
                    logger.warning("Callback queue full, dropped update for %s", aid)

    async def capture(self):
        if self.subscribers:
            async with self.lock:
                self.sample(await run_in_threadpool(self.snapshot))

    async def poll(self):
        while True:
            await asyncio.sleep(0.25)
            try:
                await self.capture()
            except (RuntimeError, HTTPException):
                logger.exception("Could not sample simulator state")

    async def deliver(self):
        while True:
            key, sub, payload = await self.pending.get()
            if self.subscribers.get(key) is not sub or sub["expires"] <= monotonic():
                continue
            data = json.dumps(payload).encode()
            headers = {"Content-Type": "application/json"}
            if sub["secret"]:
                signature = hmac.new(sub["secret"].encode(), data, hashlib.sha256).hexdigest()
                headers["X-Hub-Signature"] = "sha256=" + signature
            try:
                result = await self.client.post(key[1], content=data, headers=headers)
                result.raise_for_status()
            except httpx.HTTPError:
                logger.warning("Callback failed for %s", payload["artifactTitle"])

    def routes(self, app, json_object):
        @app.post("/workspaces/{room_id}/focus")
        async def focus(room_id: str, request: Request):
            body = await json_object(request)
            state = await run_in_threadpool(self.snapshot)
            if room_id not in state["rooms"]:
                raise HTTPException(404, "Workspace not found")
            base = str(request.base_url).rstrip("/")
            topic = base + "/workspaces/" + quote(room_id, safe="")
            aid = None
            if body.get("artifactName"):
                try:
                    aid = resolve(artifacts(state["rooms"][room_id]), str(body["artifactName"]))
                except KeyError:
                    raise HTTPException(404, "Artifact not found")
                topic = artifact_url(base, room_id, aid) + "#artifact"
            await self.register(state, "subscribe", topic, body.get("callbackUrl"), (room_id, aid))
            return Response("Focus succeeded", 202)

        @app.post("/hub/")
        async def hub(request: Request):
            if "application/x-www-form-urlencoded" in request.headers.get("content-type", ""):
                body = dict(parse_qsl((await request.body()).decode("utf-8", "replace")))
            else:
                body = await json_object(request)
            topic = body.get("hub.topic") or body.get("topic")
            if not isinstance(topic, str) or not topic:
                raise HTTPException(400, "hub.topic is required")
            state = await run_in_threadpool(self.snapshot)
            base = str(request.base_url).rstrip("/")
            topics = {}
            for rid, room in state["rooms"].items():
                topics[base + "/workspaces/" + quote(rid, safe="")] = (rid, None)
                for aid in artifacts(room):
                    topics[artifact_url(base, rid, aid) + "#artifact"] = (rid, aid)
            if topic not in topics:
                raise HTTPException(404, "Unknown subscription topic")
            return await self.register(state, body.get("hub.mode") or body.get("mode"), topic,
                                       body.get("hub.callback") or body.get("callback") or body.get("callbackUrl"),
                                       topics[topic], body.get("hub.lease_seconds", body.get("lease_seconds")),
                                       body.get("hub.secret", body.get("secret")))
