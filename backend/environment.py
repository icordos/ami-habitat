"""Shared simulated clock, outdoor weather and controls for every scenario.

`EnvironmentHome` drives ordinary SimuHome episodes and Lab 308. BEIA has its own
site physics and reuses the clock, weather and control parsing from here.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from time import perf_counter

from src.simulator.domain.home import Home
from src.simulator.domain.result import ErrorCode, Result

SITE_LAT = 44.43
SITE_LON = 26.10

# Control name -> (world key, minimum, maximum, pinned against auto weather when set)
WEATHER_NUMBERS = {
    "cloud_cover": ("cloud", 0.0, 100.0, True),
    "outdoor_temperature": ("t_out", -30.0, 45.0, True),
    "outdoor_humidity": ("h_out", 0.0, 100.0, True),
    "outdoor_pm25": ("pm25_out", 0.0, 500.0, True),
}
ENVIRONMENT_NUMBERS = {
    "speed": ("speed", 1.0, 360.0, False),
    "clock_hour": ("clock_h", 0.0, 23.99, False),
    **WEATHER_NUMBERS,
}
ENVIRONMENT_SWITCHES = {"running": "running", "auto_weather": "auto_weather"}

# How strongly rooms follow changes outdoors, relative to the scenario's starting point.
ROOM_TEMPERATURE_COUPLING = 0.3
ROOM_HUMIDITY_COUPLING = 0.4
ROOM_PM10_COUPLING = 0.75     # PM10 per outdoor PM2.5: about 1.5x the mass, half gets in
ROOM_DAYLIGHT_MAX = 1500.0    # lux a room gains at most per unit of daylight
OUTDOOR_DAYLIGHT_MAX = 50000.0


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def number(value, low, high, name, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if not low <= value <= high or (integer and int(value) != value):
        raise ValueError(f"{name} must be {'an integer ' if integer else ''}between {low} and {high}")
    return int(value) if integer else float(value)


def require_string(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def require_bool(value, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("on", "true", "1", "off", "false", "0"):
        return value.strip().lower() in ("on", "true", "1")
    raise ValueError(f"{name} must be a boolean")


def site_offset_hours(epoch: float) -> float:
    """UTC offset in Bucharest (EU DST rule; computed so Windows needs no tz database)."""
    year = datetime.fromtimestamp(epoch, timezone.utc).year

    def last_sunday(month: int) -> float:
        end = datetime(year, month, 31, 1, tzinfo=timezone.utc)
        return (end - timedelta(days=(end.weekday() + 1) % 7)).timestamp()

    return 3.0 if last_sunday(3) <= epoch < last_sunday(10) else 2.0


def site_moment(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, timezone(timedelta(hours=site_offset_hours(epoch))))


def site_epoch(local: datetime) -> float:
    """Epoch of a naive Bucharest wall-clock time, whatever the host's time zone."""
    winter = local.replace(tzinfo=timezone(timedelta(hours=2))).timestamp()
    summer = winter - 3600.0
    return summer if site_offset_hours(summer) == 3.0 else winter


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
    return math.degrees(math.asin(clamp(sin_el, -1.0, 1.0)))


def pv_fraction(elevation_deg: float, cloud_pct: float) -> float:
    """Share of an array's peak power produced now (tilted array, losses included)."""
    if elevation_deg <= 0:
        return 0.0
    clear = math.sin(math.radians(elevation_deg)) ** 0.8
    return 0.88 * clear * (1.0 - 0.75 * (cloud_pct / 100.0) ** 1.5)


def daylight_fraction(elevation_deg: float, cloud_pct: float) -> float:
    """Relative daylight, 0..~0.9. Twilight holds until direct sun outshines it."""
    twilight = 0.015 * clamp((elevation_deg + 6.0) / 6.0, 0.0, 1.0)
    return max(pv_fraction(elevation_deg, cloud_pct), twilight)


def _rush_hour(local_hour: float, peak: float, width: float) -> float:
    """Bell curve around a daily peak, using circular distance so midnight is seamless."""
    distance = (local_hour - peak + 12.0) % 24.0 - 12.0
    return math.exp(-(distance / width) ** 2)


def hour_of_day(moment: datetime) -> float:
    return moment.hour + moment.minute / 60.0 + moment.second / 3600.0


def update_weather(w: dict, epoch: float, pinned: set[str]) -> None:
    """Set the sun and, unless auto weather is off, every unpinned outdoor value."""
    moment = site_moment(epoch)
    doy = moment.timetuple().tm_yday
    local_hour = hour_of_day(moment)
    w["sun_el"] = sun_elevation(doy, local_hour, moment.utcoffset().total_seconds() / 3600.0)
    if not w["auto_weather"]:
        return

    # Weather runs on absolute time, so calendar and DST boundaries cause no jumps.
    total_hours = epoch / 3600.0
    phase = 2.0 * math.pi * (total_hours + 3.0 - 9.0) / 24.0  # trough ~03:00, peak ~15:00 (UTC+3)
    # -1 in late January .. +1 in late July, about +0.5 on the default 24 September.
    season = math.cos(2.0 * math.pi * (doy + local_hour / 24.0 - 208.0) / 365.25)
    swing = 6.9 + 3.0 * season  # clear summer days swing more than winter ones

    if "cloud" not in pinned:
        cloud = 22.0 + 18.0 * math.sin(2.0 * math.pi * total_hours / 19.0) + 10.0 * math.cos(2.0 * math.pi * total_hours / 7.5)
        w["cloud"] = clamp(cloud, 5.0, 85.0)

    if "t_out" not in pinned:
        # Bucharest climate: ~-5..3 C in January, ~10..27 C late September, ~14..34 C in July.
        w["t_out"] = clamp(12.0 + 12.5 * season + swing * math.sin(phase) - 2.5 * (w["cloud"] / 100.0), -30.0, 45.0)

    if "h_out" not in pinned:
        # Humidity mirrors temperature: highest at dawn, in winter, and under clouds.
        w["h_out"] = clamp(66.0 - 11.0 * season - 2.1 * swing * math.sin(phase) + 12.0 * (w["cloud"] / 100.0), 20.0, 95.0)

    if "pm25_out" not in pinned:
        # Urban background + morning (~08:30) and evening (~19:30) traffic peaks.
        morning_rush = 18.0 * _rush_hour(local_hour, 8.5, 2.2)
        evening_rush = 20.0 * _rush_hour(local_hour, 19.5, 2.5)
        w["pm25_out"] = clamp(12.0 + morning_rush + evening_rush, 2.0, 500.0)

    if "pressure" not in pinned:
        w["pressure"] = clamp(
            1013.2 + 3.5 * math.sin(2.0 * math.pi * total_hours / 36.0)
            + 1.0 * math.cos(2.0 * phase),
            950.0, 1060.0,
        )


def parse_controls(updates: dict, numbers: dict, switches: dict, texts: tuple[str, ...] = ()):
    """Validate a whole control request up front, so a rejected one has no effect."""
    if not isinstance(updates, dict):
        raise ValueError("Simulator update payload must be a JSON object")
    normalized = {}
    for raw_key, value in updates.items():
        key = str(raw_key).strip()
        for prefix in ("number.sim_", "switch.sim_", "text.sim_", "button.sim_"):
            if key.startswith(prefix):
                key = key[len(prefix):]
                break
        normalized["inject_rf_code" if key == "inject_rf" else key] = value
    unknown = set(normalized) - set(numbers) - set(switches) - set(texts) - {"reset"}
    if unknown:
        raise ValueError(f"Unknown simulator control(s): {sorted(unknown)}")
    return (
        {key: number(normalized[key], lo, hi, key)
         for key, (_, lo, hi, _) in numbers.items() if key in normalized},
        {key: require_bool(normalized[key], key) for key in switches if key in normalized},
        {key: require_string(normalized[key], key) for key in texts if key in normalized},
        "reset" in normalized and require_bool(normalized["reset"], "reset"),
    )


def epoch_at_hour(epoch: float, hour: float) -> float:
    """The same site-local day at the given hour."""
    midnight = site_moment(epoch).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    return site_epoch(midnight + timedelta(hours=hour))


def pinned_controls(numbers: dict, pinned: set[str]) -> list[str]:
    return sorted(key for key, spec in numbers.items() if spec[0] in pinned)


class ControlledHome(Home):
    """A home whose simulator controls run on the simulation queue like any other command."""

    def sim_state(self) -> dict | None:
        return None

    def apply_sim_controls(self, updates: dict) -> dict:
        raise NotImplementedError

    # Single-underscore names below override SimuHome's private (name-mangled) loop steps.
    def _Home__process_api(self, api):
        if api["api_type"] == "get_environment":
            return Result.ok(self.sim_state())
        if api["api_type"] == "update_environment":
            try:
                return Result.ok(self.apply_sim_controls(api["args"]["updates"]))
            except ValueError as exc:
                return Result.fail(ErrorCode.VALIDATION_ERROR, str(exc))
        return super()._Home__process_api(api)


class EnvironmentHome(ControlledHome):
    """SimuHome world with an adjustable clock and outdoor weather that its rooms follow.

    Rooms start exactly at the scenario's values and drift with *changes* outdoors.
    Speed runs additional ordinary ticks, so appliances and timers accelerate too.
    The environment stays inert until `start_environment` is called.
    """

    def __init__(self, *, base_time: str, **kwargs):
        super().__init__(base_time=base_time, **kwargs)
        self._base_epoch = site_epoch(datetime.strptime(base_time, "%Y-%m-%d %H:%M:%S"))
        self.world: dict | None = None
        self.manual_overrides: set[str] = set()
        self._paused_at: float | None = None
        self._extra_ticks = 0.0
        self._weather_epoch = 0.0
        self._exact_ticks = False

    # -- Clock ------------------------------------------------------------------------
    @property
    def sim_epoch(self) -> float:
        return self._base_epoch + self.get_virtual_now_seconds()

    def sim_moment(self) -> datetime:
        return site_moment(self.sim_epoch)

    def get_virtual_now_seconds(self) -> float:
        if self._paused_at is not None:
            return self._paused_at
        return round(super().get_virtual_now_seconds(), 6)  # 14:30 must not read as 14:29:59

    def get_virtual_now_str(self) -> str:
        return self.sim_moment().strftime("%Y-%m-%d %H:%M:%S")

    def _set_virtual_now(self, seconds: float) -> None:
        if self._paused_at is not None:
            self._paused_at = seconds
        self.virtual_offset_seconds = seconds - self.current_tick * self.tick_interval

    def _set_running(self, running: bool) -> None:
        now = self.get_virtual_now_seconds()
        self._paused_at = None if running else now
        self.world["running"] = running
        self._set_virtual_now(now)

    # -- Environment --------------------------------------------------------------------
    def start_environment(self) -> None:
        """Anchor the initialized home to the weather at its starting time."""
        self.world = {"speed": 1.0, "running": True, "auto_weather": True,
                      "cloud": 0.0, "t_out": 0.0, "h_out": 0.0, "pm25_out": 0.0, "pressure": 0.0, "sun_el": 0.0}
        update_weather(self.world, self.sim_epoch, self.manual_overrides)
        self._start = dict(self.world)
        self._start_daylight = daylight_fraction(self.world["sun_el"], self.world["cloud"])
        self._room_starts = {
            (room_id, kind): (agg.baseline_value, agg.current_value)
            for room_id, aggregators in self.aggregators_by_room.items() for kind, agg in aggregators.items()}
        self._refresh_environment()

    def follow_daylight(self, initial: float, maximum: float) -> float:
        """Scale the scenario's starting light level with daylight, never below zero."""
        gain = min(initial / self._start_daylight, maximum) if self._start_daylight > 0.0 else maximum
        now = daylight_fraction(self.world["sun_el"], self.world["cloud"])
        return max(0.0, initial + gain * (now - self._start_daylight))

    def outdoor_change(self, key: str) -> float:
        return self.world[key] - self._start[key]

    def _refresh_environment(self) -> None:
        self._weather_epoch = self.sim_epoch
        update_weather(self.world, self.sim_epoch, self.manual_overrides)
        self._apply_environment()

    def _apply_environment(self) -> None:
        """Move each room's natural resting point; SimuHome's own physics does the rest."""
        for (room_id, kind), (baseline, _) in self._room_starts.items():
            agg = self.aggregators_by_room[room_id][kind]
            if kind == "temperature":  # hundredths of a degree
                agg.baseline_value = baseline + 100.0 * ROOM_TEMPERATURE_COUPLING * self.outdoor_change("t_out")
            elif kind == "humidity":  # hundredths of a percent
                agg.baseline_value = clamp(
                    baseline + 100.0 * ROOM_HUMIDITY_COUPLING * self.outdoor_change("h_out"), 0.0, 10000.0)
            elif kind == "pm10":
                agg.baseline_value = max(0.0, baseline + ROOM_PM10_COUPLING * self.outdoor_change("pm25_out"))
            elif kind == "illuminance":
                agg.baseline_value = self.follow_daylight(baseline, ROOM_DAYLIGHT_MAX)
                agg._recalculate()  # Upstream only re-adds lamps to the baseline on device changes.

    def _reset_environment(self) -> None:
        """Restore the starting clock, weather and room readings; devices keep their state."""
        self.manual_overrides.clear()
        self.world.update(speed=1.0, auto_weather=True)
        self._extra_ticks = 0.0
        self._set_running(True)
        self._set_virtual_now(0.0)
        for (room_id, kind), (_, current) in self._room_starts.items():
            self.aggregators_by_room[room_id][kind].current_value = current
        self._refresh_environment()

    def sim_state(self) -> dict | None:
        w = self.world
        if w is None:
            return None
        moment = self.sim_moment()
        return {
            "speed": round(w["speed"], 2),
            "running": w["running"],
            "auto_weather": w["auto_weather"],
            "manual_overrides": pinned_controls(ENVIRONMENT_NUMBERS, self.manual_overrides),
            "clock_hour": round(hour_of_day(moment), 2),
            "sim_time": moment.isoformat(timespec="seconds"),
            "sun_elevation": round(w["sun_el"], 1),
            "cloud_cover": round(w["cloud"], 1),
            "outdoor_temperature": round(w["t_out"], 1),
            "outdoor_humidity": round(w["h_out"], 1),
            "outdoor_pm25": round(w["pm25_out"], 1),
            "pressure": round(w["pressure"], 1),
        }

    def apply_sim_controls(self, updates: dict) -> dict:
        numbers, switches, _, reset = parse_controls(updates, ENVIRONMENT_NUMBERS, ENVIRONMENT_SWITCHES)
        if reset:
            self._reset_environment()
            return self.sim_state()
        if "auto_weather" in switches:
            self.world["auto_weather"] = switches["auto_weather"]
            if switches["auto_weather"]:
                self.manual_overrides.clear()
        if "running" in switches:
            self._set_running(switches["running"])
        for key, value in numbers.items():
            world_key, _, _, pinnable = ENVIRONMENT_NUMBERS[key]
            if key == "clock_hour":
                self._set_virtual_now(epoch_at_hour(self.sim_epoch, value) - self._base_epoch)
            else:
                self.world[world_key] = value
                if pinnable:
                    self.manual_overrides.add(world_key)
        self._refresh_environment()
        return self.sim_state()

    # -- Simulation loop hooks ------------------------------------------------------------
    def _follow_clock(self) -> None:
        if abs(self.sim_epoch - self._weather_epoch) >= 1.0:
            self._refresh_environment()

    def _Home__process_time_aware_devices(self, room_ids=None):
        if self.world is None:
            return super()._Home__process_time_aware_devices(room_ids)
        if not self.world["running"]:
            return
        if not self._exact_ticks:
            # Run whole extra ticks. If the machine cannot keep up, drop the rest so the
            # API stays responsive; the clock then honestly advances more slowly.
            deadline = perf_counter() + 0.7 * self.tick_interval
            self._extra_ticks += self.world["speed"] - 1.0
            while self._extra_ticks >= 1.0:
                self._follow_clock()
                super()._Home__process_time_aware_devices(room_ids)
                super()._Home__process_aggregators(room_ids)
                self.current_tick += 1
                self._extra_ticks -= 1.0
                if perf_counter() > deadline:
                    self._extra_ticks = 0.0
        self._follow_clock()
        super()._Home__process_time_aware_devices(room_ids)

    def _Home__process_aggregators(self, room_ids=None):
        if self.world is None or self.world["running"]:
            super()._Home__process_aggregators(room_ids)

    def _Home__has_batch_blocking_tick_work_in_rooms(self, room_ids):
        # SimuHome's batch shortcut would skip the changing environment.
        return self.world is not None or super()._Home__has_batch_blocking_tick_work_in_rooms(room_ids)

    def _fast_forward_to(self, to_tick, room_ids=None):
        self._exact_ticks = True  # Callers ask for a number of simulated ticks, not real ones.
        try:
            return super()._fast_forward_to(to_tick, room_ids)
        finally:
            self._exact_ticks = False

    def _get_home_state(self):
        result = super()._get_home_state()
        if self.world is not None:
            result.data["simulator"] = self.sim_state()
        return result
