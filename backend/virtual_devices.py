"""Local SimuHome device extensions for the embedded Lab 308 virtual YAML.

Optional scenario sensor models connect imported readings to actuator state.
"""
from copy import deepcopy
import math

from src.simulator.domain.devices.base import Device
from src.simulator.domain.clusters.basic_information import BasicInformationCluster
from src.simulator.domain.result import Result, ErrorCode

from .environment import OUTDOOR_DAYLIGHT_MAX, ROOM_TEMPERATURE_COUPLING, EnvironmentHome, number


class VirtualDevice(Device):
    def __init__(self, device_id, config, home):
        self.config = deepcopy(config)
        self.home = home
        self.platform = config["platform"]
        self.sensor_class = config.get("class")
        self.is_counter = config.get("unit_of_measurement") == "persons"
        device_type = {"light": "color_light", "cover": "timed_cover"}.get(self.platform)
        if device_type is None:
            device_type = ("person_counter" if self.is_counter else
                           {"illuminance": "illuminance_sensor", "temperature": "temperature_sensor",
                            "timestamp": "clock_sensor"}[self.sensor_class])
        super().__init__(device_id, device_type, BasicInformationCluster("AmI-Habitat", 0, device_id, 0))
        self.values = {}
        self.actions = {}
        self.position = 0.0
        self.target = 0.0
        self.accumulator = 0.0
        self.moving = False
        if self.platform == "light":
            self.values = {"state": config["initial_value"], "brightness": config["initial_brightness"],
                           "hs_color": [0.0, 0.0], "support_brightness": config["support_brightness"],
                           "support_color": config["support_color"]}
            self.actions = {"turn_on": {"brightness": {"type": "integer", "minimum": 0, "maximum": 255},
                                        "hs_color": {"type": "array", "minItems": 2, "maxItems": 2,
                                                     "items": {"type": "number"}}},
                            "turn_off": {}, "toggle": {}}
        elif self.platform == "cover":
            self.position = 0.0 if config["initial_value"] == "closed" else 100.0
            self.target = self.position
            self.values = {"state": config["initial_value"], "current_position": int(self.position),
                           "target_position": int(self.target), "open_close_duration": config["open_close_duration"],
                           "open_close_tick": config["open_close_tick"]}
            self.actions = {"open_cover": {}, "close_cover": {}, "stop_cover": {},
                            "set_cover_position": {"position": {"type": "integer", "minimum": 0, "maximum": 100, "required": True}}}
        else:
            self.values = {"state": config.get("initial_value"), "name": config["name"]}
            if self.sensor_class:
                self.values["device_class"] = self.sensor_class
            if "unit_of_measurement" in config:
                self.values["unit_of_measurement"] = config["unit_of_measurement"]

    @property
    def is_time_aware(self):
        return self.platform == "cover"

    def has_batch_blocking_tick_work(self):
        return self.moving

    def on_time_tick(self):
        if not self.moving:
            return
        self.accumulator += self.tick_interval
        step_time = self.config["open_close_tick"]
        while self.accumulator + 1e-9 >= step_time and self.moving:
            self.accumulator -= step_time
            step = 100.0 * step_time / self.config["open_close_duration"]
            if self.target > self.position:
                self.position = min(self.target, self.position + step)
            else:
                self.position = max(self.target, self.position - step)
            if abs(self.target - self.position) < 1e-7:
                self.position = self.target
                self.moving = False
            self.values["current_position"] = round(self.position, 6)
            self.values["state"] = ("opening" if self.target > self.position else "closing") if self.moving else ("closed" if self.position == 0 else "open")

    def get_all_attributes(self):
        attrs = deepcopy(self.values)
        if self.sensor_class == "timestamp":
            attrs["state"] = self.home.sim_moment().isoformat(timespec="seconds")
        if self.is_counter:
            attrs["state"] = self.home.people_provider().get("lab308", {}).get("people_count", 0)
        if self.device_id in self.home.sensor_models:
            attrs["state"] = self.home.illuminance(self.device_id)
        return attrs

    def execute_command(self, endpoint_id, cluster_id, command_id, **args):
        if command_id not in self.actions:
            return Result.fail(ErrorCode.VALIDATION_ERROR, "Unsupported action")
        try:
            if set(args) - set(self.actions[command_id]):
                raise ValueError("Unexpected action argument")
            if self.platform == "light":
                brightness = self.values["brightness"]
                color = self.values["hs_color"]
                if "brightness" in args:
                    brightness = number(args["brightness"], 0, 255, "brightness", integer=True)
                if "hs_color" in args:
                    raw = args["hs_color"]
                    if not isinstance(raw, list) or len(raw) != 2:
                        raise ValueError("hs_color must contain hue and saturation")
                    color = [number(raw[0], 0, 360, "hue"), number(raw[1], 0, 100, "saturation")]
                state = ("off" if self.values["state"] == "on" else "on") if command_id == "toggle" else ("on" if command_id == "turn_on" else "off")
                self.values.update(state=state, brightness=brightness, hs_color=color)
            else:
                if command_id == "stop_cover":
                    self.target = self.position
                elif command_id == "set_cover_position":
                    self.target = number(args.get("position"), 0, 100, "position", integer=True)
                else:
                    self.target = 100.0 if command_id == "open_cover" else 0.0
                self.accumulator = 0.0
                self.moving = abs(self.target - self.position) > 1e-7
                self.values["target_position"] = self.target
                self.values["state"] = ("opening" if self.target > self.position else "closing") if self.moving else ("closed" if self.position == 0 else "open")
            return Result.ok(self.get_all_attributes())
        except ValueError as exc:
            return Result.fail(ErrorCode.VALIDATION_ERROR, str(exc))


class VirtualHome(EnvironmentHome):
    def __init__(self, definition, people_provider, *, sensor_models=None, **kwargs):
        super().__init__(enable_aggregators=False, **kwargs)
        self.people_provider = people_provider
        self.sensor_models = {}
        if definition.get("version") != 1:
            raise ValueError("Unsupported virtual device definition version")
        for device_id, configs in definition["devices"].items():
            if len(configs) != 1:
                raise ValueError("Each imported device must have one platform")
            config = configs[0]
            device = VirtualDevice(device_id, config, self)
            result = self._add_device("lab308", device)
            if not result.success:
                raise ValueError(result.error_message)
        self.sensor_models = self._validate_sensor_models({} if sensor_models is None else sensor_models)

    def _validate_sensor_models(self, models):
        if not isinstance(models, dict):
            raise ValueError("sensor_models must be an object")

        def device(device_id, platform, sensor_class=None):
            pair = self.devices_by_id.get(device_id)
            if pair is None or pair[1].platform != platform or (sensor_class and pair[1].sensor_class != sensor_class):
                raise ValueError(f"Sensor model references invalid {platform}: {device_id}")
            return pair[1]

        for target, spec in models.items():
            device(target, "sensor", "illuminance")
            if not isinstance(spec, dict) or set(spec) != {"external_sensor", "cover", "closed_transmission", "open_transmission", "lights"}:
                raise ValueError("Invalid illuminance sensor model fields")
            external = device(spec["external_sensor"], "sensor", "illuminance")
            if spec["external_sensor"] in models:
                raise ValueError("Daylight inputs must be independent sensors")
            number(external.values["state"], 0, 1e9, "external illuminance")
            device(spec["cover"], "cover")
            closed = number(spec["closed_transmission"], 0, 1, "closed_transmission")
            number(spec["open_transmission"], closed, 1, "open_transmission")
            if not isinstance(spec["lights"], dict):
                raise ValueError("Sensor model lights must map device IDs to maximum lux")
            for light_id, maximum in spec["lights"].items():
                device(light_id, "light")
                number(maximum, 0, 1e9, "maximum lamp illuminance")
        return deepcopy(models)

    def _apply_environment(self):
        """Daylight and temperature sensors follow outdoors from their configured readings.

        Sensors with an illuminance model derive their value from the daylight sensor.
        """
        for device_id, (_, device) in self.devices_by_id.items():
            if device.platform != "sensor" or device_id in self.sensor_models:
                continue
            initial = device.config.get("initial_value")
            if device.sensor_class == "illuminance":
                lux = self.follow_daylight(initial, OUTDOOR_DAYLIGHT_MAX)
                # Three-digit sensor resolution: 10 lx steps in daylight, 1 lx when dim.
                device.values["state"] = int(round(lux, -1 if lux >= 1000 else 0))
            elif device.sensor_class == "temperature":
                device.values["state"] = round(initial + ROOM_TEMPERATURE_COUPLING * self.outdoor_change("t_out"), 1)

    def illuminance(self, sensor_id):
        """Evaluate on the simulation queue, using actual (not target) positions."""
        spec = self.sensor_models[sensor_id]
        external = self.devices_by_id[spec["external_sensor"]][1].values["state"]
        opening = self.devices_by_id[spec["cover"]][1].position / 100.0
        transmission = spec["closed_transmission"] + opening * (spec["open_transmission"] - spec["closed_transmission"])
        lux = external * transmission
        for light_id, maximum in spec["lights"].items():
            attrs = self.devices_by_id[light_id][1].values
            if attrs["state"] == "on":
                lux += maximum * attrs["brightness"] / 255.0
        return round(lux, 2)

    def sensor_effects(self, device_id):
        """Share model relationships with HASP without changing imported IDs."""
        result = []
        device = self.devices_by_id[device_id][1]
        for target, spec in self.sensor_models.items():
            actions = {}
            if spec["lights"].get(device_id, 0) > 0:
                # turn_on can also lower brightness on an already-on lamp.
                actions = {"turn_on": ("", 0, None), "turn_off": ("decrease", 0, None), "toggle": ("", 0, None)}
            if device_id == spec["cover"] and spec["open_transmission"] > spec["closed_transmission"]:
                tick = device.values["open_close_tick"]
                duration = math.ceil(device.values["open_close_duration"] / tick) * tick
                actions = {"open_cover": ("increase", duration, None), "close_cover": ("decrease", duration, None),
                           "set_cover_position": ("", duration, None)}
            if actions:
                result.append({"sensor_id": target, "actions": actions})
        return result

    def _get_home_state(self):
        result = super()._get_home_state()
        for room in result.data["rooms"].values():
            room["exact_devices"] = True
            for entry in room["devices"]:
                device = self.devices_by_id[entry["device_id"]][1]
                entry.update(source="virtual_yaml", platform=device.platform,
                             name=device.config.get("name", device.device_id),
                             configuration=deepcopy(device.config), actions=deepcopy(device.actions))
                entry["sensor_effects"] = self.sensor_effects(device.device_id)
                if device.device_id in self.sensor_models:
                    entry["sensor_model"] = deepcopy(self.sensor_models[device.device_id])
        return result
