"""Own one SimuHome world; all live access goes through its simulation queue."""
from __future__ import annotations

import importlib
import json
import logging
import os
from pathlib import Path
import sys
from threading import RLock
from time import monotonic

from .scenarios import builtin_catalog, builtin_episode
from .sensors import add_sensor_devices
from .affordances import native_command


class ScenarioError(ValueError):
    pass


class StaleScenarioError(ValueError):
    pass


class Runtime:
    PRESENCE_LEASE_SECONDS = 6.0

    def __init__(self, simulator_root: Path | None = None, scenario_dir: Path | None = None, *, clock=monotonic):
        self.simulator_root = (simulator_root or Path(os.getenv(
            "SIMUHOME_ROOT", str(Path(__file__).resolve().parents[2] / "SimuHome")
        ))).resolve()
        configured_root = self.simulator_root
        self.configured_simulator_root = configured_root
        self.using_bundled_simulator = not all((configured_root / file).is_file() for file in (
            "src/simulator/domain/home.py", "src/simulator/application/home_initializer.py"))
        if self.using_bundled_simulator:
            self.simulator_root = Path(__file__).parent / "resources/simuhome.zip"
            if not self.simulator_root.is_file():
                raise RuntimeError("SimuHome core missing. Set SIMUHOME_ROOT or simuhome_dir to a checkout, or generate backend/resources/simuhome.zip as described in README.md.")
            logging.getLogger(__name__).warning("SimuHome checkout unavailable at %s; using bundled core", configured_root)
        # The upstream package is named `src`; import it once at process startup.
        sys.path.insert(0, str(self.simulator_root))
        from .environment import EnvironmentHome  # needs SimuHome on the path
        self.Home = EnvironmentHome
        init = importlib.import_module("src.simulator.application.home_initializer")
        self.Config = init.SimulationConfig
        self.initialize = init.initialize_home_from_config
        self.scenario_dir = (scenario_dir or Path(os.getenv(
            "SCENARIO_DIR", str(configured_root / "data/benchmark")
        ))).resolve()
        self.lock = RLock()
        self.home = None
        self.scenario_id = None
        self.query = ""
        self.revision = 0
        self._clock = clock
        self._occupants = {}
        self._virtual_presence = {}
        self.scenario_semantics = {}
        self.scenario_ranges = {}

    def catalog(self):
        return builtin_catalog() + [{"id": p.relative_to(self.scenario_dir).as_posix(), "name": p.stem,
                                     "source": "file", "is_default": False}
                for p in sorted(self.scenario_dir.rglob("*.json"))
                if p.resolve().is_relative_to(self.scenario_dir)]

    def load(self, scenario_id: str):
        payload = builtin_episode(scenario_id)
        if payload is None:
            path = (self.scenario_dir / scenario_id).resolve()
            if not path.is_relative_to(self.scenario_dir) or path.suffix != ".json" or not path.is_file():
                raise ScenarioError("Scenario must be built-in or a JSON file inside SCENARIO_DIR")
        try:
            if payload is None:
                payload = json.loads(path.read_text())
            config = self.Config.model_validate(payload["initial_home_config"])
            ids = [d.device_id for r in (config.rooms or {}).values() for d in r.devices]
            if len(ids) != len(set(ids)):
                raise ScenarioError("Device IDs must be unique across rooms")
            # Build and validate before touching the active world.
            scenario_semantics = {}
            scenario_ranges = {}
            if payload.get("hasp_profile"):
                from .profiles import Semantics
                from .semantics import load_ranges
                profile_semantic = payload["hasp_profile"].get("semantic") or {}
                scenario_semantics = Semantics.model_validate(profile_semantic).model_dump(
                    by_alias=True, exclude_none=True, exclude_unset=True)
                scenario_ranges = load_ranges(scenario_semantics.get("ranges", {}))
            if payload.get("beia_lab"):
                from .beia_lab import BeiaHome
                candidate = BeiaHome(self._presence,
                                     tick_interval=config.tick_interval, base_time=config.base_time)
            elif "virtual_devices" in payload:
                from .virtual_devices import VirtualHome
                candidate = VirtualHome(payload["virtual_devices"], lambda: self._virtual_presence,
                                        sensor_models=payload.get("sensor_models", {}),
                                        tick_interval=config.tick_interval, base_time=config.base_time)
            else:
                candidate = self.Home(tick_interval=config.tick_interval,
                                  enable_aggregators=config.enable_aggregators,
                                  max_ticks=config.max_ticks, fast_forward=config.fast_forward,
                                  base_time=config.base_time)
            if config.tick_interval <= 0:
                raise ScenarioError("tick_interval must be positive")
            if not payload.get("beia_lab") and "virtual_devices" not in payload:
                result = self.initialize(candidate, config)
                if not result.success:
                    raise ScenarioError(result.error_detail or result.error_message)
            if hasattr(candidate, "start_environment"):
                candidate.start_environment()
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ScenarioError(str(exc)) from exc
        with self.lock:
            if self.home is not None:
                self.home.stop_simulation()
            self.home = candidate
            self.scenario_id = scenario_id
            self.query = str(payload.get("query", ""))
            self.scenario_semantics = scenario_semantics
            self.scenario_ranges = scenario_ranges
            self.revision += 1
            self._occupants = {}
            self.home.start_simulation()
            return self.snapshot()

    def _active_occupants(self):
        # BEIA reads leases on its simulation thread, even between API requests.
        # Writers replace the mapping so readers never need the runtime lock
        # while a request is waiting for the simulation queue.
        now = self._clock()
        return {actor: entry for actor, entry in self._occupants.items()
                if now - entry["updated_at"] < self.PRESENCE_LEASE_SECONDS}

    def _presence(self):
        room_ids = self.home.devices_by_room.keys() | self.home.aggregators_by_room.keys() if self.home else set()
        counts = {rid: 0 for rid in room_ids}
        for entry in self._active_occupants().values():
            counts[entry["room_id"]] += 1
        return {rid: {"state": count > 0, "people_count": count} for rid, count in counts.items()}

    def update_presence(self, actor_id: str, room_id: str | None, revision: int):
        """Apply a viewer's room transition atomically; hallway/outdoors use null."""
        with self.lock:
            if self.home is None or revision != self.revision:
                raise StaleScenarioError("Scenario changed; refresh state before updating presence")
            presence = self._presence()
            if room_id is not None and room_id not in presence:
                raise ScenarioError("Unknown room")
            occupants = self._active_occupants()
            if room_id is None:
                occupants.pop(actor_id, None)
            else:
                occupants[actor_id] = {"room_id": room_id, "updated_at": self._clock()}
            self._occupants = occupants
            self._virtual_presence = self._presence()
            return {"revision": self.revision, "rooms": self._virtual_presence,
                    "lease_seconds": self.PRESENCE_LEASE_SECONDS}

    def snapshot(self):
        with self.lock:
            if self.home is None:
                return {"revision": self.revision, "scenario_id": None, "query": "", "rooms": {}}
            self._virtual_presence = self._presence()
            result = self.home.queue_api("get_home_state")
            if not result.success:
                raise RuntimeError(result.error_detail or result.error_message)
            presence = self._virtual_presence
            for room_id, room in result.data["rooms"].items():
                room["presence"] = presence[room_id]
            add_sensor_devices(result.data["rooms"])
            return {**result.data, "revision": self.revision,
                    "scenario_id": self.scenario_id, "query": self.query}

    def execute_action(self, room_id, device_id, action, args, revision=None):
        with self.lock:
            if revision is not None and revision != self.revision:
                raise StaleScenarioError("Scenario changed; refresh before invoking an action")
            devices = self.home.devices_by_room.get(room_id, {}) if self.home else {}
            device = devices.get(device_id)
            if device is None:
                raise KeyError("Action not found")
            if hasattr(device, "actions"):
                if action not in device.actions:
                    raise KeyError("Action not found")
                cluster, command, params = "Virtual", action, args
            else:
                # Read attributes through the simulation queue, like state requests.
                attrs = self.home.queue_api("get_all_attributes", device_id=device_id).data
                try:
                    cluster, command, params = native_command(device.device_type, attrs, action, args)
                except ValueError as exc:
                    raise ScenarioError(str(exc)) from exc
            if command is None:
                result = self.home.queue_api("write_attribute", device_id=device_id, endpoint_id=1,
                                             cluster_id=cluster, **params)
            else:
                result = self.home.queue_api("execute_command", device_id=device_id, endpoint_id=1,
                                             cluster_id=cluster, command_id=command, args=params)
            if not result.success:
                raise ScenarioError(result.error_detail or result.error_message)
            return {"revision": self.revision, "device_id": device_id, "attributes": result.data}

    def _environment(self, api_type, **args):
        with self.lock:
            if self.home is None:
                raise KeyError("No scenario is loaded")
            result = self.home.queue_api(api_type, **args)
            if not result.success:
                raise ScenarioError(result.error_detail or result.error_message)
            return result.data

    def get_environment(self):
        return self._environment("get_environment")

    def update_environment(self, updates: dict):
        return self._environment("update_environment", updates=updates)

    def close(self):
        with self.lock:
            if self.home is not None:
                self.home.stop_simulation()
                self.home = None
            self._occupants = {}
