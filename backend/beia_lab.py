"""BEIA Living Lab simulation model for AmI-Habitat.

Faithfully mirrors the five areas, 22 devices, actions, and coupled site physics
from aimas-upb/beia-living-lab-simulator and aimas-upb/llm-agents-for-ami
(BEIA-prototype branch: beia.yaml).
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import math

from src.simulator.domain.clusters.basic_information import BasicInformationCluster
from src.simulator.domain.devices.base import Device
from src.simulator.domain.home import Home
from src.simulator.domain.result import ErrorCode, Result

from .virtual_devices import number

SITE_LAT = 44.43
SITE_LON = 26.10

SE_AC_MAX_W = 6000.0
SE_DC_ARRAY_WP = 7500.0
SE_DC_V = 750.0
SE_EFFICIENCY = 0.975

EFFEKTA_RATED_W = 5000.0
EFFEKTA_PV_WP = 3000.0
EFFEKTA_BATTERY_WH = 10000.0
EFFEKTA_BACK_TO_GRID = 20.0
EFFEKTA_BACK_TO_BATTERY = 50.0

DEHUM_RATE = 0.5      # %RH removed per simulated minute
DEHUM_FLOOR = 30.0
W1_DURATION = 10.0    # Peroni 22 Telecontact window: 10 s full travel (10 %/s)
W2_DURATION = 20.0    # Garaj Actuator geam 2: 20 s full travel (5 %/s)

FLOOD_SENSORS = (1, 2, 3, 4, 6)
LG_MODES = ("cool", "heat", "dry", "fan", "auto")
HVAC_MODES = ("off", "cool", "heat", "dry", "fan_only", "auto")
HVAC_FAN_MODES = ("low", "medium", "high", "auto")
FAN_PRESETS = ("auto", "night")
OUTPUT_PRIORITIES = ("Solar/Battery/Utility", "Solar/Utility/Battery", "Utility/Solar/Battery")
CHARGER_PRIORITIES = ("Solar first", "Solar and utility simultaneously", "Solar only")

UNITS_BY_PROPERTY = {
    "temperature": "°C",
    "climate_temperature": "°C",
    "climate_current_temperature": "°C",
    "max_temperature": "°C",
    "min_temperature": "°C",
    "average_temperature": "°C",
    "alarm_threshold": "°C",
    "humidity": "%",
    "dehumidifier_humidity": "%",
    "fan_percentage": "%",
    "current_position": "%",
    "target_position": "%",
    "battery_state_of_charge": "%",
    "load_percentage": "%",
    "co2": "ppm",
    "pm25": "μg/m³",
    "pressure": "mbar",
    "noise": "dB",
    "illuminance": "lx",
    "power": "W",
    "ac_power": "W",
    "dc_power": "W",
    "pv_power": "W",
    "battery_power": "W",
    "load_power": "W",
    "grid_power": "W",
    "energy": "kWh",
    "ac_energy_kwh": "kWh",
    "imported_kwh": "kWh",
    "exported_kwh": "kWh",
    "pv_energy": "kWh",
    "load_energy": "kWh",
    "grid_energy_in": "kWh",
    "dc_voltage": "V",
    "pv_voltage": "V",
    "battery_voltage": "V",
    "grid_voltage": "V",
    "ac_output_voltage": "V",
    "ac_current": "A",
    "dc_current": "A",
    "pv_current": "A",
    "battery_current": "A",
    "ac_frequency": "Hz",
    "grid_frequency": "Hz",
    "ac_output_frequency": "Hz",
}


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def sun_elevation(day_of_year: int, local_hour: float, utc_offset: float) -> float:
    """Solar elevation in degrees over Bucharest (44.43 N, 26.10 E)."""
    g = 2 * math.pi / 365 * (day_of_year - 1 + (local_hour - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eot = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    solar_time = local_hour * 60 + eot + 4 * SITE_LON - 60 * utc_offset
    hour_angle = math.radians(solar_time / 4 - 180)
    lat = math.radians(SITE_LAT)
    sin_el = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(hour_angle)
    return math.degrees(math.asin(_clamp(sin_el, -1.0, 1.0)))


def pv_fraction(elevation_deg: float, cloud_pct: float) -> float:
    """Share of an array's peak power produced now (tilted array, losses included)."""
    if elevation_deg <= 0:
        return 0.0
    clear = math.sin(math.radians(elevation_deg)) ** 0.8
    return 0.88 * clear * (1.0 - 0.75 * (cloud_pct / 100.0) ** 1.5)


def default_world() -> dict:
    return {
        # Outdoor weather & solar conditions
        "cloud": 20.0,
        "t_out": 15.0,
        "h_out": 60.0,
        "pm25_out": 15.0,
        "pressure": 1013.0,
        # Garaj indoor state
        "t_in": 19.0,
        "h_in": 45.0,
        "co2": 600.0,
        "pm25": 25.0,
        "illuminance": 300.0,
        # Peroni 22 indoor state
        "t_peroni": 20.0,
        # Thermal cameras & plugs
        "hotspot1": 22.0,
        "hotspot2": 22.0,
        "threshold1": 60.0,
        "threshold2": 60.0,
        "plug_load": 60.0,
        "hm_energy": 0.0,
        # Connectivity & alarms
        "netatmo_online": True,
        "ccu3_online": True,
        "ccu3_alarm": False,
        "ccu3_service": False,
        **{f"flood{n}": False for n in FLOOD_SENSORS},
        # Actuators
        "tv": False,
        "hm_plug": False,
        "fibaro_plug": False,
        "fibaro_energy": 0.0,
        "w1_pos": 0.0,
        "w1_target": 0.0,
        "w2_pos": 0.0,
        "w2_target": 0.0,
        "fan": False,
        "fan_pct": 50,
        "fan_preset": "None",
        "dehum": False,
        "dehum_target": 50,
        # LG Garaj HVAC (mains via Fibaro plug, IR via Broadlink)
        "lg_power": False,
        "lg_mode": "cool",
        "lg_target": 22.0,
        "lg_fan": "auto",
        "lg_watts": 0.0,
        "lg_active": False,
        # SolarEdge SE6K + M1 meter
        "base_load": 1500.0,
        "se_energy": 18432.5,
        "m_import": 9876.4,
        "m_export": 7654.3,
        "se_dc": 0.0,
        "se_ac": 0.0,
        "se_status": "Sleeping",
        "meter_w": 0.0,
        "sun_el": 0.0,
        # SolarAssistant Effekta AX M1 5000-48
        "effekta_load": 800.0,
        "soc": 70.0,
        "e_mode": "Solar/Battery",
        "out_prio": "Solar/Battery/Utility",
        "chg_prio": "Solar first",
        "e_pv": 0.0,
        "e_batt": 0.0,
        "e_grid": 0.0,
        "e_pv_energy": 2345.6,
        "e_load_energy": 3456.7,
        "e_grid_in": 1234.5,
        # Last IR / RF commands
        "ir_last": "",
        "rf_sent": "",
        "rf_last_rx": "",
    }


def _cover_state(pos: float, target: float) -> str:
    if target > pos + 0.01:
        return "opening"
    if target < pos - 0.01:
        return "closing"
    return "closed" if pos <= 0.0 else "open"


def _require_string(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _require_choice(value, allowed: tuple[str, ...], name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{name} must be one of {list(allowed)}")
    return value


class BeiaDevice(Device):
    """One equipment artifact in the BEIA living lab, backed by shared site physics."""

    def __init__(self, device_id: str, name: str, device_type: str, manufacturer: str, model: str,
                 home: BeiaHome, *, actions: dict | None = None,
                 observed_measurements: dict[str, str] | None = None,
                 room_effects: dict[str, list[tuple[str, str]]] | None = None,
                 acts_upon: dict[str, list[str]] | None = None,
                 physics_driver: bool = False):
        super().__init__(device_id, device_type, BasicInformationCluster(manufacturer, 0, model, 0))
        self.friendly_name = name
        self.manufacturer = manufacturer
        self.model = model
        self.home = home
        self.actions = deepcopy(actions or {})
        self.observed_measurements = dict(observed_measurements or {})
        self.room_effects = {k: list(v) for k, v in (room_effects or {}).items()}
        self.acts_upon = {k: list(v) for k, v in (acts_upon or {}).items()}
        self._physics_driver = physics_driver

    @property
    def is_time_aware(self) -> bool:
        return self._physics_driver

    def has_batch_blocking_tick_work(self) -> bool:
        return self._physics_driver

    def on_time_tick(self) -> None:
        if self._physics_driver:
            self.home.step_physics(self.tick_interval)

    def get_all_attributes(self) -> dict:
        return self.home.device_attributes(self.device_id)

    def execute_command(self, endpoint_id, cluster_id, command_id, **args) -> Result:
        if command_id not in self.actions:
            return Result.fail(ErrorCode.VALIDATION_ERROR, "Unsupported action")
        try:
            if set(args) - set(self.actions[command_id]):
                raise ValueError("Unexpected action argument")
            self.home.apply_device_action(self.device_id, command_id, args)
            return Result.ok(self.get_all_attributes())
        except ValueError as exc:
            return Result.fail(ErrorCode.VALIDATION_ERROR, str(exc))


class BeiaHome(Home):
    """SimuHome World running the 5-area, 22-device BEIA Living Lab."""

    def __init__(self, people_provider, *, tick_interval: float = 0.1,
                 base_time: str = "2026-09-24 12:00:00", **kwargs):
        super().__init__(enable_aggregators=False, tick_interval=tick_interval, base_time=base_time, **kwargs)
        self.people_provider = people_provider
        self.world = default_world()
        self._register_devices()
        self._update_derived()

    def _sim_moment(self) -> datetime:
        return datetime.fromtimestamp(self.virtual_epoch_seconds + self.get_virtual_now_seconds()).astimezone()

    def _garaj_occupied(self) -> bool:
        return self.people_provider().get("garaj", {}).get("people_count", 0) > 0

    def has_moving_windows(self) -> bool:
        w = self.world
        return abs(w["w1_target"] - w["w1_pos"]) > 1e-6 or abs(w["w2_target"] - w["w2_pos"]) > 1e-6

    def _fan_effective_pct(self) -> int:
        w = self.world
        if not w["fan"]:
            return 0
        if w["fan_preset"] == "auto":
            return 70 if w["pm25"] > 12.0 else 30
        if w["fan_preset"] == "night":
            return 20
        return int(w["fan_pct"])

    def _plug_watts(self) -> float:
        w = self.world
        return w["plug_load"] if (w["hm_plug"] and w["ccu3_online"]) else 0.0

    def _battery_voltage(self) -> float:
        w = self.world
        return 48.0 + 6.4 * w["soc"] / 100.0 + 0.0004 * w["e_batt"]

    def _lg_hvac_mode(self) -> str:
        w = self.world
        if not w["fibaro_plug"] or not w["lg_power"]:
            return "off"
        return "fan_only" if w["lg_mode"] == "fan" else w["lg_mode"]

    def _lg_hvac_action(self) -> str:
        w = self.world
        if not w["fibaro_plug"] or not w["lg_power"]:
            return "off"
        if w["lg_mode"] == "fan":
            return "fan"
        if not w["lg_active"]:
            return "idle"
        if w["lg_mode"] == "dry":
            return "drying"
        if w["lg_mode"] == "heat" or (w["lg_mode"] == "auto" and w["lg_target"] > w["t_in"]):
            return "heating"
        return "cooling"

    def _update_derived(self) -> None:
        self._hvac(0.0)
        self._solar(0.0)
        self._effekta(0.0)

    def step_physics(self, dt_seconds: float) -> None:
        w = self.world
        # Window motors travel at real-time speed (W1: 10 %/s, W2: 5 %/s).
        for pos, tgt, speed in (("w1_pos", "w1_target", 100.0 / W1_DURATION),
                                ("w2_pos", "w2_target", 100.0 / W2_DURATION)):
            step = speed * dt_seconds
            if w[pos] < w[tgt]:
                w[pos] = min(w[pos] + step, w[tgt])
            elif w[pos] > w[tgt]:
                w[pos] = max(w[pos] - step, w[tgt])

        dt_min = dt_seconds / 60.0
        vent = w["w2_pos"] / 100.0
        vent_p = w["w1_pos"] / 100.0
        occupied = self._garaj_occupied()

        # Garaj temperature: outdoor exchange (faster with window open) + LG HVAC
        leak = min(dt_min * (0.01 + 0.10 * vent), 1.0)
        w["t_in"] = w["t_in"] + leak * (w["t_out"] - w["t_in"])
        self._hvac(dt_min)
        w["t_in"] = _clamp(w["t_in"], -10.0, 45.0)

        # Peroni 22 temperature: building heating holds 20 C, window pulls toward outdoors
        heat_hold = min(dt_min * 0.02, 1.0)
        leak_p = min(dt_min * 0.10 * vent_p, 1.0)
        tp = w["t_peroni"] + heat_hold * (20.0 - w["t_peroni"])
        w["t_peroni"] = _clamp(tp + leak_p * (w["t_out"] - tp), -10.0, 45.0)

        # Garaj humidity: outdoor exchange + Blue Air dehumidifier
        w["h_in"] = _clamp(w["h_in"] + min(dt_min * (0.005 + 0.08 * vent), 1.0) * (w["h_out"] - w["h_in"]),
                           0.0, 100.0)
        if w["dehum"]:
            w["h_in"] = max(DEHUM_FLOOR, w["h_in"] - DEHUM_RATE * dt_min)

        # Garaj CO2: 15 ppm per occupied minute, flushed toward 420 ppm
        gen = 15.0 * dt_min if occupied else 0.0
        flush = min(dt_min * (0.005 + 0.15 * vent), 1.0)
        w["co2"] = _clamp(w["co2"] + gen - flush * (w["co2"] - 420.0), 400.0, 5000.0)

        # Garaj PM2.5: infiltration through window, removal by Blue Air purifier
        infil = min(dt_min * (0.005 + 0.10 * vent), 1.0)
        clean = min(dt_min * 0.15 * self._fan_effective_pct() / 100.0, 1.0)
        w["pm25"] = _clamp((w["pm25"] + infil * (w["pm25_out"] - w["pm25"])) * (1.0 - clean), 0.0, 500.0)

        # Energy counters (kWh)
        w["hm_energy"] += self._plug_watts() * dt_min / 60.0 / 1000.0
        w["fibaro_energy"] += w["lg_watts"] * dt_min / 60.0 / 1000.0

        self._solar(dt_min)
        self._effekta(dt_min)

    def _hvac(self, dt_min: float) -> None:
        w = self.world
        w["lg_active"] = False
        if not w["fibaro_plug"]:
            w["lg_watts"] = 0.0
            return
        if not w["lg_power"]:
            w["lg_watts"] = 3.0
            return
        fan = {"low": 0.6, "mid": 0.8, "high": 1.0, "auto": 1.0}[w["lg_fan"]]
        mode, target, temp = w["lg_mode"], w["lg_target"], w["t_in"]
        err = target - temp
        heating = mode in ("heat", "auto") and err > 0.2
        cooling = mode in ("cool", "auto") and err < -0.2
        if heating or cooling:
            step = 0.3 * fan * dt_min
            w["t_in"] = min(temp + step, target) if heating else max(temp - step, target)
            w["lg_watts"] = 300.0 + 900.0 * min(1.0, abs(err) / 3.0) * fan
            w["lg_active"] = True
        elif mode == "dry":
            w["h_in"] = max(40.0, w["h_in"] - 0.4 * dt_min)
            w["t_in"] = temp - 0.03 * dt_min
            w["lg_watts"] = 400.0
            w["lg_active"] = True
        elif mode == "fan":
            w["lg_watts"] = 60.0 * fan
        else:
            w["lg_watts"] = 250.0

    def _solar(self, dt_min: float) -> None:
        w = self.world
        moment = self._sim_moment()
        doy = moment.timetuple().tm_yday
        local_hour = moment.hour + moment.minute / 60.0 + moment.second / 3600.0
        offset = (moment.utcoffset().total_seconds() / 3600.0) if moment.utcoffset() else 2.0
        w["sun_el"] = sun_elevation(doy, local_hour, offset)
        dc = SE_DC_ARRAY_WP * pv_fraction(w["sun_el"], w["cloud"])
        if w["sun_el"] <= -2.0:
            status = "Sleeping"
        elif dc < 40.0:
            status = "Starting"
        else:
            status = "Producing"
        ac = 0.0
        if status == "Producing":
            ac = dc * SE_EFFICIENCY
            if ac > SE_AC_MAX_W:
                ac, dc, status = SE_AC_MAX_W, SE_AC_MAX_W / SE_EFFICIENCY, "Throttled"
        else:
            dc = 0.0
        w["se_dc"], w["se_ac"], w["se_status"] = dc, ac, status
        site_load = (w["base_load"] + w["lg_watts"] + self._plug_watts()
                     + (120.0 if w["tv"] else 1.0) + 5.0 + 0.4 * self._fan_effective_pct())
        w["meter_w"] = ac - site_load
        hours = dt_min / 60.0
        w["se_energy"] += ac * hours / 1000.0
        if w["meter_w"] >= 0.0:
            w["m_export"] += w["meter_w"] * hours / 1000.0
        else:
            w["m_import"] += -w["meter_w"] * hours / 1000.0

    def _effekta(self, dt_min: float) -> None:
        w = self.world
        pv = EFFEKTA_PV_WP * pv_fraction(w["sun_el"], w["cloud"])
        load = w["effekta_load"]
        prio, soc, mode = w["out_prio"], w["soc"], w["e_mode"]
        if prio == "Utility/Solar/Battery":
            mode = "Grid"
        elif prio == "Solar/Utility/Battery":
            mode = "Solar/Battery" if pv >= load else "Grid"
        else:
            if mode == "Solar/Battery" and soc <= EFFEKTA_BACK_TO_GRID:
                mode = "Grid"
            elif mode != "Solar/Battery" and soc >= EFFEKTA_BACK_TO_BATTERY:
                mode = "Solar/Battery"
        if mode == "Solar/Battery":
            batt = _clamp(pv - load, -EFFEKTA_RATED_W, EFFEKTA_RATED_W)
            if soc >= 100.0 and batt > 0.0:
                pv, batt = load, 0.0
            if soc <= 0.0 and batt < 0.0:
                mode, batt = "Grid", 0.0
            grid = 0.0
        else:
            grid_charge = 0.0
            if soc < 100.0:
                if w["chg_prio"] == "Solar and utility simultaneously":
                    grid_charge = 1500.0
                elif w["chg_prio"] == "Solar first" and pv < 100.0:
                    grid_charge = 1000.0
            batt = (pv if soc < 100.0 else 0.0) + grid_charge
            if soc >= 100.0:
                pv = 0.0
            grid = load + grid_charge
        hours = dt_min / 60.0
        w["soc"] = _clamp(soc + batt * hours / EFFEKTA_BATTERY_WH * 100.0, 0.0, 100.0)
        w["e_mode"], w["e_pv"], w["e_batt"], w["e_grid"] = mode, pv, batt, grid
        w["e_pv_energy"] += pv * hours / 1000.0
        w["e_load_energy"] += load * hours / 1000.0
        w["e_grid_in"] += grid * hours / 1000.0

    def _apply_lg_ir(self, code: str) -> None:
        w = self.world
        if code == "lg_power_on":
            w["lg_power"] = True
        elif code == "lg_power_off":
            w["lg_power"] = False
        elif code.startswith("lg_mode_") and code[8:] in LG_MODES:
            w["lg_mode"] = code[8:]
        elif code.startswith("lg_temp_"):
            try:
                value = float(code[8:])
            except ValueError:
                return
            w["lg_target"] = _clamp(round(value * 2.0) / 2.0, 16.0, 30.0)
        elif code.startswith("lg_fan_") and code[7:] in ("low", "mid", "high", "auto"):
            w["lg_fan"] = code[7:]

    def apply_device_action(self, device_id: str, action: str, args: dict) -> None:
        w = self.world
        if device_id == "blue_air_garage":
            if action == "fan_turn_on":
                w["fan"] = True
                if "percentage" in args:
                    pct = number(args["percentage"], 0, 100, "percentage", integer=True)
                    if pct == 0:
                        w["fan"] = False
                    else:
                        w["fan_pct"] = pct
                        w["fan_preset"] = "None"
                if "preset_mode" in args:
                    w["fan_preset"] = _require_choice(args["preset_mode"], FAN_PRESETS, "preset_mode")
            elif action == "fan_turn_off":
                w["fan"] = False
            elif action == "fan_set_percentage":
                pct = number(args.get("percentage"), 0, 100, "percentage", integer=True)
                if pct == 0:
                    w["fan"] = False
                else:
                    w["fan"] = True
                    w["fan_pct"] = pct
                    w["fan_preset"] = "None"
            elif action == "fan_set_preset_mode":
                w["fan"] = True
                w["fan_preset"] = _require_choice(args.get("preset_mode"), FAN_PRESETS, "preset_mode")
            elif action == "dehumidifier_turn_on":
                w["dehum"] = True
            elif action == "dehumidifier_turn_off":
                w["dehum"] = False
            elif action == "dehumidifier_set_humidity":
                w["dehum_target"] = number(args.get("humidity"), 30, 80, "humidity", integer=True)
        elif device_id == "lg_garaj_hvac":
            if action == "climate_turn_on":
                w["fibaro_plug"] = True
                w["lg_power"] = True
                w["ir_last"] = "lg_power_on"
            elif action == "climate_turn_off":
                w["lg_power"] = False
                w["ir_last"] = "lg_power_off"
            elif action == "climate_set_hvac_mode":
                mode = _require_choice(args.get("hvac_mode"), HVAC_MODES, "hvac_mode")
                if mode == "off":
                    w["lg_power"] = False
                    w["ir_last"] = "lg_power_off"
                else:
                    w["fibaro_plug"] = True
                    w["lg_power"] = True
                    ir_mode = "fan" if mode == "fan_only" else mode
                    w["lg_mode"] = ir_mode
                    w["ir_last"] = f"lg_mode_{ir_mode}"
            elif action == "climate_set_temperature":
                temp = number(args.get("temperature"), 16, 30, "temperature")
                w["lg_target"] = round(temp * 2.0) / 2.0
                w["ir_last"] = f"lg_temp_{w['lg_target']:g}"
            elif action == "climate_set_fan_mode":
                fan_mode = _require_choice(args.get("fan_mode"), HVAC_FAN_MODES, "fan_mode")
                ir_fan = "mid" if fan_mode == "medium" else fan_mode
                w["lg_fan"] = ir_fan
                w["ir_last"] = f"lg_fan_{ir_fan}"
        elif device_id == "actuator_geam_2":
            if action == "cover_open_cover":
                w["w2_target"] = 100.0
            elif action == "cover_close_cover":
                w["w2_target"] = 0.0
            elif action == "cover_stop_cover":
                w["w2_target"] = w["w2_pos"]
        elif device_id == "deschidere_inchidere_geam_telecontact":
            if action == "cover_open_cover":
                w["w1_target"] = 100.0
            elif action == "cover_close_cover":
                w["w1_target"] = 0.0
            elif action == "cover_stop_cover":
                w["w1_target"] = w["w1_pos"]
            elif action == "cover_set_cover_position":
                w["w1_target"] = float(number(args.get("position"), 0, 100, "position", integer=True))
        elif device_id == "priza_inteligenta_fibaro":
            if action == "switch_turn_on":
                w["fibaro_plug"] = True
            elif action == "switch_turn_off":
                w["fibaro_plug"] = False
            elif action == "switch_toggle":
                w["fibaro_plug"] = not w["fibaro_plug"]
        elif device_id == "televizor_samsung_qe75q800tatxxh":
            if action == "switch_turn_on":
                w["tv"] = True
            elif action == "switch_turn_off":
                w["tv"] = False
            elif action == "switch_toggle":
                w["tv"] = not w["tv"]
        elif device_id == "smart_plug_0001dbe9a623ca":
            if w["ccu3_online"]:
                if action == "switch_turn_on":
                    w["hm_plug"] = True
                elif action == "switch_turn_off":
                    w["hm_plug"] = False
                elif action == "switch_toggle":
                    w["hm_plug"] = not w["hm_plug"]
        elif device_id == "broadlink_rm4_pro_garaj":
            code = _require_string(args.get("value"), "value")
            w["ir_last"] = code
            if code.startswith("lg_") and w["fibaro_plug"]:
                self._apply_lg_ir(code)
            elif code == "window2_open":
                w["w2_target"] = 100.0
            elif code == "window2_close":
                w["w2_target"] = 0.0
            elif code == "window2_stop":
                w["w2_target"] = w["w2_pos"]
        elif device_id == "rfbridge433":
            w["rf_sent"] = _require_string(args.get("value"), "value")
        elif device_id in ("camera_termica_1", "camera_termica_2"):
            key = "threshold1" if device_id.endswith("1") else "threshold2"
            w[key] = number(args.get("value"), 20, 300, "value")
        elif device_id == "solarassistant_effekta":
            if action == "output_source_priority_select_option":
                w["out_prio"] = _require_choice(args.get("option"), OUTPUT_PRIORITIES, "option")
            elif action == "charger_source_priority_select_option":
                w["chg_prio"] = _require_choice(args.get("option"), CHARGER_PRIORITIES, "option")
        self._update_derived()

    def device_attributes(self, device_id: str) -> dict:
        w = self.world
        occupied = self._garaj_occupied()
        onoff = lambda flag: "on" if flag else "off"

        if device_id == "blue_air_garage":
            return {
                "fan": onoff(w["fan"]),
                "fan_percentage": self._fan_effective_pct(),
                "fan_preset_mode": w["fan_preset"],
                "pm25": round(w["pm25"], 1),
                "dehumidifier": onoff(w["dehum"]),
                "dehumidifier_humidity": int(w["dehum_target"]),
            }
        if device_id == "lg_garaj_hvac":
            fan_mode = "medium" if w["lg_fan"] == "mid" else w["lg_fan"]
            return {
                "climate": self._lg_hvac_mode(),
                "climate_temperature": round(w["lg_target"], 1),
                "climate_current_temperature": round(w["t_in"], 1),
                "climate_fan_mode": fan_mode,
                "climate_hvac_action": self._lg_hvac_action(),
            }
        if device_id == "actuator_geam_2":
            return {
                "cover": _cover_state(w["w2_pos"], w["w2_target"]),
                "current_position": round(w["w2_pos"], 2),
                "target_position": round(w["w2_target"], 2),
                "open_close_duration": int(W2_DURATION),
                "open_close_tick": 1,
            }
        if device_id == "deschidere_inchidere_geam_telecontact":
            return {
                "cover": _cover_state(w["w1_pos"], w["w1_target"]),
                "current_position": round(w["w1_pos"], 2),
                "target_position": round(w["w1_target"], 2),
                "open_close_duration": int(W1_DURATION),
                "open_close_tick": 1,
            }
        if device_id == "weather_station_70_ee_50_2e_da_88":
            vent = w["w2_pos"] / 100.0
            noise = (32.0 + (12.0 if w["tv"] else 0.0) + (8.0 if occupied else 0.0) + 10.0 * vent
                     + self._fan_effective_pct() * 0.12 + (6.0 if w["lg_watts"] > 30.0 else 0.0)
                     + (5.0 if w["dehum"] else 0.0))
            return {
                "temperature": round(w["t_in"], 1),
                "humidity": round(w["h_in"], 1),
                "co2": round(w["co2"], 0),
                "pressure": round(w["pressure"], 1),
                "noise": round(noise, 0),
                "connectivity": onoff(w["netatmo_online"]),
            }
        if device_id == "optix_lg":
            return {
                "motion": onoff(occupied),
                "illuminance": round(w["illuminance"], 0),
                "temperature": round(w["t_in"], 1),
            }
        if device_id == "priza_inteligenta_fibaro":
            return {
                "switch": onoff(w["fibaro_plug"]),
                "power": round(w["lg_watts"], 1),
                "energy": round(w["fibaro_energy"], 3),
            }
        if device_id == "broadlink_rm4_pro_garaj":
            return {
                "send_command": w["ir_last"],
                "last_command_sent": w["ir_last"] or "none",
                "connectivity": "on",
            }
        if device_id == "rfbridge433":
            return {
                "send_code": w["rf_sent"],
                "last_code_received": w["rf_last_rx"] or "none",
            }
        if device_id == "homematic_ccu3":
            return {
                "connectivity": onoff(w["ccu3_online"]),
                "alarm": onoff(w["ccu3_alarm"]),
                "service_message": onoff(w["ccu3_service"]),
            }
        if device_id in ("camera_termica_1", "camera_termica_2"):
            idx = "1" if device_id.endswith("1") else "2"
            t_max = max(w[f"hotspot{idx}"], w["t_in"])
            return {
                "max_temperature": round(t_max, 1),
                "min_temperature": round(w["t_in"] - 1.5, 1),
                "average_temperature": round(w["t_in"] + 0.5, 1),
                "heat_alarm": onoff(t_max >= w[f"threshold{idx}"]),
                "alarm_threshold": round(w[f"threshold{idx}"], 1),
            }
        if device_id == "televizor_samsung_qe75q800tatxxh":
            return {"switch": onoff(w["tv"])}
        if device_id.startswith("flood_sensor_"):
            num = int(device_id.rsplit("_", 1)[1])
            return {
                "flood": onoff(w[f"flood{num}"]),
                "temperature": round(w["t_peroni"], 1),
            }
        if device_id == "smart_plug_0001dbe9a623ca":
            return {
                "switch": onoff(w["hm_plug"]),
                "power": round(self._plug_watts(), 1),
                "energy": round(w["hm_energy"], 4),
            }
        if device_id == "solarassistant_effekta":
            pv, batt, grid, load = w["e_pv"], w["e_batt"], w["e_grid"], w["effekta_load"]
            pv_v = 280.0 + 20.0 * min(pv / EFFEKTA_PV_WP, 1.0) if pv > 5.0 else 0.0
            bv = self._battery_voltage()
            temp = 25.0 + 20.0 * (load + abs(batt)) / EFFEKTA_RATED_W
            return {
                "device_mode": w["e_mode"],
                "pv_power": round(pv, 0),
                "pv_voltage": round(pv_v, 1),
                "pv_current": round(pv / pv_v if pv_v else 0.0, 1),
                "battery_state_of_charge": round(w["soc"], 0),
                "battery_voltage": round(bv, 2),
                "battery_current": round(batt / bv, 1),
                "battery_power": round(batt, 0),
                "load_power": round(load, 0),
                "load_percentage": round(100.0 * load / EFFEKTA_RATED_W, 0),
                "grid_power": round(grid, 0),
                "grid_voltage": 230.0,
                "grid_frequency": 50.0,
                "ac_output_voltage": 230.0,
                "ac_output_frequency": 50.0,
                "temperature": round(temp, 1),
                "pv_energy": round(w["e_pv_energy"], 3),
                "load_energy": round(w["e_load_energy"], 3),
                "grid_energy_in": round(w["e_grid_in"], 3),
                "output_source_priority": w["out_prio"],
                "charger_source_priority": w["chg_prio"],
            }
        if device_id == "solaredge_i4":
            ac, dc = w["se_ac"], w["se_dc"]
            producing = w["se_status"] in ("Producing", "Throttled", "Starting")
            v_ln = 230.0 + 2.0 * ac / SE_AC_MAX_W
            i_ph = ac / 3.0 / v_ln
            dc_v = SE_DC_V if producing else 0.0
            temp = w["t_out"] + (8.0 + 22.0 * ac / SE_AC_MAX_W if producing else 0.0)
            return {
                "ac_power": round(ac, 0),
                "ac_current": round(i_ph * 3.0, 2),
                "ac_frequency": 50.0,
                "ac_energy_kwh": round(w["se_energy"], 3),
                "dc_voltage": round(dc_v, 1),
                "dc_current": round(dc / dc_v if dc_v else 0.0, 2),
                "dc_power": round(dc, 0),
                "temperature": round(temp, 1),
                "status": w["se_status"],
            }
        if device_id == "solaredge_i4_m1":
            return {
                "ac_power": round(w["meter_w"], 0),
                "ac_frequency": 50.0,
                "imported_kwh": round(w["m_import"], 3),
                "exported_kwh": round(w["m_export"], 3),
            }
        raise KeyError(device_id)

    def _add(self, room_id: str, device: BeiaDevice) -> None:
        result = self._add_device(room_id, device)
        if not result.success:
            raise ValueError(result.error_message)

    def _register_devices(self) -> None:
        switch_actions = {"switch_turn_on": {}, "switch_turn_off": {}, "switch_toggle": {}}
        switch_upon = {k: ["switch"] for k in switch_actions}

        # -- Garaj (12 devices) -----------------------------------------------------
        self._add("garaj", BeiaDevice(
            "blue_air_garage", "Blue Air Garage", "air_purifier",
            "Blueair", "2-in-1 Dehumidifier + Air Purifier (D26i)", self,
            actions={
                "fan_turn_on": {
                    "percentage": {"type": "integer", "minimum": 0, "maximum": 100},
                    "preset_mode": {"type": "string", "enum": list(FAN_PRESETS)},
                },
                "fan_turn_off": {},
                "fan_set_percentage": {"percentage": {"type": "integer", "minimum": 0, "maximum": 100, "required": True}},
                "fan_set_preset_mode": {"preset_mode": {"type": "string", "enum": list(FAN_PRESETS), "required": True}},
                "dehumidifier_turn_on": {},
                "dehumidifier_turn_off": {},
                "dehumidifier_set_humidity": {"humidity": {"type": "integer", "minimum": 30, "maximum": 80, "required": True}},
            },
            observed_measurements={"pm25": "pm25"},
            room_effects={
                "fan_turn_on": [("pm25", "decrease")],
                "fan_turn_off": [("pm25", "increase")],
                "fan_set_percentage": [("pm25", "")],
                "fan_set_preset_mode": [("pm25", "")],
                "dehumidifier_turn_on": [("humidity", "decrease")],
                "dehumidifier_turn_off": [("humidity", "increase")],
                "dehumidifier_set_humidity": [("humidity", "")],
            },
            acts_upon={
                "fan_turn_on": ["fan", "fan_percentage", "fan_preset_mode"],
                "fan_turn_off": ["fan", "fan_percentage"],
                "fan_set_percentage": ["fan", "fan_percentage"],
                "fan_set_preset_mode": ["fan", "fan_preset_mode"],
                "dehumidifier_turn_on": ["dehumidifier"],
                "dehumidifier_turn_off": ["dehumidifier"],
                "dehumidifier_set_humidity": ["dehumidifier_humidity"],
            },
            physics_driver=True,
        ))
        self._add("garaj", BeiaDevice(
            "lg_garaj_hvac", "LG Garaj (HVAC)", "air_conditioner",
            "LG", "Air conditioner (IR through Broadlink, mains through Fibaro plug)", self,
            actions={
                "climate_turn_on": {},
                "climate_turn_off": {},
                "climate_set_hvac_mode": {"hvac_mode": {"type": "string", "enum": list(HVAC_MODES), "required": True}},
                "climate_set_temperature": {"temperature": {"type": "number", "minimum": 16, "maximum": 30, "required": True}},
                "climate_set_fan_mode": {"fan_mode": {"type": "string", "enum": list(HVAC_FAN_MODES), "required": True}},
            },
            observed_measurements={"climate_current_temperature": "temperature"},
            room_effects={
                "climate_turn_on": [("temperature", "")],
                "climate_turn_off": [("temperature", "")],
                "climate_set_hvac_mode": [("temperature", "")],
                "climate_set_temperature": [("temperature", "")],
            },
            acts_upon={
                "climate_turn_on": ["climate"],
                "climate_turn_off": ["climate"],
                "climate_set_hvac_mode": ["climate"],
                "climate_set_temperature": ["climate_temperature"],
                "climate_set_fan_mode": ["climate_fan_mode"],
            },
        ))
        self._add("garaj", BeiaDevice(
            "actuator_geam_2", "Actuator geam 2", "timed_cover",
            "Etral", "KS30/40 window actuator (RF, via Broadlink)", self,
            actions={"cover_open_cover": {}, "cover_close_cover": {}, "cover_stop_cover": {}},
            room_effects={
                "cover_open_cover": [("temperature", ""), ("humidity", ""), ("carbon_dioxide", ""), ("pm25", "")],
                "cover_close_cover": [("temperature", ""), ("humidity", ""), ("carbon_dioxide", ""), ("pm25", "")],
            },
            acts_upon={
                "cover_open_cover": ["cover", "current_position", "target_position"],
                "cover_close_cover": ["cover", "current_position", "target_position"],
                "cover_stop_cover": ["cover", "target_position"],
            },
        ))
        self._add("garaj", BeiaDevice(
            "weather_station_70_ee_50_2e_da_88", "Weather station 70:ee:50:2e:da:88", "weather_station",
            "Netatmo", "Smart Home Weather Station", self,
            observed_measurements={"temperature": "temperature", "humidity": "humidity", "co2": "carbon_dioxide"},
        ))
        self._add("garaj", BeiaDevice(
            "optix_lg", "OPTIX LG", "multisensor",
            "Fibaro", "Multisensor (motion, light, temperature)", self,
            observed_measurements={"temperature": "temperature", "illuminance": "illuminance", "motion": "occupancy"},
        ))
        self._add("garaj", BeiaDevice(
            "priza_inteligenta_fibaro", "Priza inteligenta FIBARO", "smart_plug",
            "Fibaro", "Wall Plug with power metering", self,
            actions=switch_actions, acts_upon=switch_upon,
        ))
        self._add("garaj", BeiaDevice(
            "broadlink_rm4_pro_garaj", "Broadlink RM4 pro Garaj", "ir_blaster",
            "BroadLink", "RM4 Pro (IR + RF 433 MHz)", self,
            actions={"send_command_set_value": {"value": {"type": "string", "required": True}}},
            acts_upon={"send_command_set_value": ["send_command", "last_command_sent"]},
        ))
        self._add("garaj", BeiaDevice(
            "rfbridge433", "RFBridge433", "radio_bridge",
            "SONOFF", "RF BridgeR2 433 MHz", self,
            actions={"send_code_set_value": {"value": {"type": "string", "required": True}}},
            acts_upon={"send_code_set_value": ["send_code"]},
        ))
        self._add("garaj", BeiaDevice(
            "homematic_ccu3", "Homematic CCU3", "hub",
            "eQ-3", "CCU3 central unit", self,
        ))
        for idx in (1, 2):
            self._add("garaj", BeiaDevice(
                f"camera_termica_{idx}", f"Camera termica {idx}", "thermal_camera",
                "M5Stack", "Unit Thermal2 (MLX90640)", self,
                actions={"alarm_threshold_set_value": {"value": {"type": "number", "minimum": 20, "maximum": 300, "required": True}}},
                acts_upon={"alarm_threshold_set_value": ["alarm_threshold"]},
            ))
        self._add("garaj", BeiaDevice(
            "televizor_samsung_qe75q800tatxxh", "Televizor Samsung QE75Q800TATXXH", "tv",
            "Samsung", "QE75Q800TATXXH", self,
            actions=switch_actions, acts_upon=switch_upon,
        ))

        # -- Peroni 22 (6 devices) --------------------------------------------------
        self._add("peroni_22", BeiaDevice(
            "deschidere_inchidere_geam_telecontact", "Deschidere/Inchidere geam Telecontact", "timed_cover",
            "Olide", "Auto window opener (Tuya)", self,
            actions={
                "cover_open_cover": {},
                "cover_close_cover": {},
                "cover_stop_cover": {},
                "cover_set_cover_position": {"position": {"type": "integer", "minimum": 0, "maximum": 100, "required": True}},
            },
            room_effects={
                "cover_open_cover": [("temperature", "")],
                "cover_close_cover": [("temperature", "")],
                "cover_set_cover_position": [("temperature", "")],
            },
            acts_upon={
                "cover_open_cover": ["cover", "current_position", "target_position"],
                "cover_close_cover": ["cover", "current_position", "target_position"],
                "cover_stop_cover": ["cover", "target_position"],
                "cover_set_cover_position": ["cover", "current_position", "target_position"],
            },
        ))
        for n in FLOOD_SENSORS:
            self._add("peroni_22", BeiaDevice(
                f"flood_sensor_{n}", f"Flood sensor {n}", "flood_sensor",
                "Fibaro", "Flood Sensor FGFS-101", self,
                observed_measurements={"temperature": "temperature"},
            ))

        # -- Telemetrie (1 device) --------------------------------------------------
        self._add("telemetrie", BeiaDevice(
            "smart_plug_0001dbe9a623ca", "Smart Plug - 0001DBE9A623CA", "smart_plug",
            "eQ-3", "Smart plug with energy metering", self,
            actions=switch_actions, acts_upon=switch_upon,
        ))

        # -- Invertoare (1 device) --------------------------------------------------
        self._add("invertoare", BeiaDevice(
            "solarassistant_effekta", "SolarAssistant Effekta", "hybrid_inverter",
            "Effekta", "AX M1 5000-48 (Voltronic), via SolarAssistant", self,
            actions={
                "output_source_priority_select_option": {"option": {"type": "string", "enum": list(OUTPUT_PRIORITIES), "required": True}},
                "charger_source_priority_select_option": {"option": {"type": "string", "enum": list(CHARGER_PRIORITIES), "required": True}},
            },
            acts_upon={
                "output_source_priority_select_option": ["output_source_priority"],
                "charger_source_priority_select_option": ["charger_source_priority"],
            },
        ))

        # -- SolarEdge (2 devices) --------------------------------------------------
        self._add("solaredge", BeiaDevice(
            "solaredge_i4", "Solaredge I4", "solar_inverter",
            "SolarEdge", "SE6K-RW0TEBNN4", self,
        ))
        self._add("solaredge", BeiaDevice(
            "solaredge_i4_m1", "Solaredge I4 M1", "electrical_sensor",
            "SolarEdge", "SE-RGMTR-1D-240C-A", self,
        ))

    def _get_home_state(self):
        result = super()._get_home_state()
        for room in result.data["rooms"].values():
            room["exact_devices"] = True
            for entry in room["devices"]:
                device = self.devices_by_id[entry["device_id"]][1]
                entry.update(
                    source="beia_lab",
                    name=device.friendly_name,
                    manufacturer=device.manufacturer,
                    model=device.model,
                    actions=deepcopy(device.actions),
                    observed_measurements=dict(device.observed_measurements),
                    room_effects={k: list(v) for k, v in device.room_effects.items()},
                    acts_upon={k: list(v) for k, v in device.acts_upon.items()},
                )
        return result
