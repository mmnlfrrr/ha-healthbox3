"""Async API client for the Renson Healthbox 3 local API."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import logging
from typing import Any, overload, override

import aiohttp

from .const import (
    API_KEY_STATE_VALID,
    API_KEY_STATE_VALIDATING,
    API_RENSON_CORE_V1_WIFI_STATUS,
    API_RENSON_CORE_V2_GLOBAL,
    API_V1_BOOST,
    API_V1_DATA_CURRENT,
    API_V1_DECISION,
    API_V1_DEVICE,
    API_V1_ERROR,
    API_V2_API_KEY,
    API_V2_API_KEY_STATUS,
    API_V2_DATA_CURRENT,
    API_V2_DECISION,
    API_V2_DECISION_BREEZE,
    API_V2_DECISION_ROOM,
    API_V2_PROFILE_NAME,
    COLLECTOR_PRIMARY_KEY,
    DISCOVERY_MESSAGE,
    DISCOVERY_PORT,
    DISCOVERY_TIMEOUT,
    MAX_CONCURRENT_REQUESTS,
    PROFILES,
    ROOM_PARAM_ICON,
    ROOM_PARAM_LEGISLATION_CODE,
    ROOM_PARAM_VALVE,
    SILENT_WEEKDAYS,
)

_LOGGER = logging.getLogger(__name__)

_REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)


class Healthbox3Error(Exception):
    """Base exception for Healthbox3 API errors."""


class Healthbox3ConnectionError(Healthbox3Error):
    """Raised when the device cannot be reached."""


class Healthbox3AuthenticationError(Healthbox3Error):
    """Raised when the API key was rejected."""


class Healthbox3InvalidResponseError(Healthbox3Error):
    """Raised when the device returned a response we can't parse."""


@dataclass
class Parameter:
    """A single named value/unit pair, as found in every "parameter" block."""

    value: bool | float | str | None
    unit: str = ""


@dataclass
class Actuator:
    """An actuator (e.g. an air valve) attached to a room."""

    basic_id: int
    name: str
    type: str
    parameters: dict[str, Parameter] = field(default_factory=dict)


@dataclass
class Sensor:
    """A sensor attached to a room, or the global air quality sensor.

    `parameters` can legitimately be empty (confirmed on real hardware for a
    CO2 sensor that hasn't reported yet) - that means "not available", not
    an error.
    """

    basic_id: int
    name: str
    type: str
    parameters: dict[str, Parameter] = field(default_factory=dict)

    @property
    def is_available(self) -> bool:
        """Return whether this sensor has reported any data."""
        return bool(self.parameters)


@dataclass
class Room:
    """A single room/zone."""

    id: int
    name: str
    type: str
    parameters: dict[str, Parameter] = field(default_factory=dict)
    actuators: list[Actuator] = field(default_factory=list)
    sensors: list[Sensor] = field(default_factory=list)
    profile_name: str | None = None  # only present via the v2 API


@dataclass
class HealthboxData:
    """Parsed result of a v1 or v2 `data/current` call."""

    device_type: str
    description: str
    serial: str
    warranty_number: str
    global_parameters: dict[str, Parameter] = field(default_factory=dict)
    rooms: list[Room] = field(default_factory=list)
    global_sensors: list[Sensor] = field(default_factory=list)


@dataclass
class BoostStatus:
    """State of a room's boost function.

    `default_level`/`default_timeout` are returned by real hardware but are
    not documented in the Renson API PDF.
    """

    enable: bool
    level: float
    timeout: int
    remaining: int
    default_level: float | None = None
    default_timeout: int | None = None


@dataclass
class ApiKeyStatus:
    """Result of a `/v2/api/api_key/status` call."""

    state: str
    disable_telemetry_data_allowed: bool
    local_sensor_data_allowed: bool

    @property
    def is_valid(self) -> bool:
        """Return whether privileged v2 access is currently active."""
        return self.state == API_KEY_STATE_VALID

    @property
    def is_pending(self) -> bool:
        """Return whether the device is still deciding about the key.

        Distinct from `not is_valid`: a pending key is one the device has
        accepted for checking and is currently verifying against Renson's
        servers. It is not a rejection, and must not be reported as one.
        """
        return self.state == API_KEY_STATE_VALIDATING


@dataclass
class SilentSettings:
    """Silent (reduced-noise) schedule settings, from `/v1/decision`'s
    `silent` block.

    The real per-weekday arrays (`monday`..`sunday`) are each a pair of
    `{silent, time}` entries - a `silent: true` entry marking when the
    schedule starts, a `silent: false` entry marking when it stops. This
    client only supports a single shared start/stop pair applied
    uniformly across every day (matching how the Renson app itself
    presents it, not a genuinely per-day schedule), so only `monday`'s
    array is ever read; every other weekday is assumed - and always
    written - to match it exactly.
    """

    enable: bool
    reduction: float
    start_time: str  # "HH:MM:SS", the silent:true entry
    stop_time: str  # "HH:MM:SS", the silent:false entry


def _parse_silent(raw: dict[str, Any]) -> SilentSettings:
    schedule = {entry["silent"]: entry["time"] for entry in raw["monday"]}
    return SilentSettings(
        enable=raw["enable"],
        reduction=raw["reduction"],
        start_time=schedule[True],
        stop_time=schedule[False],
    )


@dataclass
class DeviceDecision:
    """Device-wide ventilation decision settings, from `/v1/decision`.

    The real response also has `room`, `breeze`, `profile`, `cdd_*`,
    `cooking_hood`, and `fire_protect` keys - deliberately not parsed
    here. `room` in particular has a *different*, incompatible shape for
    CO2 demand data than the dedicated `/v2/decision/room` endpoint
    (confirmed on real hardware: same field ends up as
    `offset`+`coefficients` here vs `minimum`+`maximum` there) -
    `/v2/decision/room` is what the device's own web UI actually reads and
    writes, so that's the only source ever used for room-level decision
    data in this client. `breeze` is likewise available here too, but
    `/v2/decision/breeze` is used instead to avoid maintaining two parsing
    paths for the same setting. `fire_protect` (`close`/`enable`/
    `rel_hum_threshold`/`temp_threshold`) is deliberately never parsed or
    exposed at all: it isn't surfaced anywhere in Renson's own app, which
    is a meaningful signal it's internal/calibration-only or genuinely
    risky to write to - `fire_protect.close` in particular reads as a
    real physical safety interlock, not a setting worth exposing for the
    sake of completeness.

    `program_enabled` is the raw `program.enable` field, deliberately
    named after it rather than "demand_control_enabled": confirmed on
    real hardware that this field tracks whether the clock/schedule
    fallback program is active, the *opposite* concept from "demand
    control is active" - a fresh `/v1/decision` fetch showed
    `program.enable: false` while the Renson app displayed demand control
    as ON at that same moment. switch.py's Healthbox3DemandControlSwitch
    presents/writes this field's negation as "demand control", so this
    raw value is intentionally never surfaced as-is.
    """

    program_enabled: bool
    global_minimum: float
    global_ventilation_level: float
    silent: SilentSettings


def _parse_decision(raw: dict[str, Any]) -> DeviceDecision:
    return DeviceDecision(
        program_enabled=raw["program"]["enable"],
        global_minimum=raw["minimum"],
        global_ventilation_level=raw["global_ventilation_level"],
        silent=_parse_silent(raw["silent"]),
    )


@dataclass
class BreezeSettings:
    """Breeze (temperature-triggered night cooling) settings, from
    `/v2/decision/breeze`.

    The real response also has `enable`, `min_hold_time`, and `ramp_time`
    - all deliberately not parsed or exposed. `enable` was originally
    read/written by a switch entity, removed after confirming (both
    against home_rest.js's configBreeze(), which only ever touches
    `average_temp`, and against zero mentions of "breeze" anywhere in
    either official Renson API PDF) that Breeze on/off is never surfaced
    in any Renson-authored UI, the same signal that keeps fire_protect
    and Qmin/Qnom/Offset unexposed - see CHANGELOG. `min_hold_time`/
    `ramp_time` (confirmed present, both times in seconds) are internal
    tuning parameters, not something a typical user would want to adjust.
    """

    average_temp: float


def _parse_breeze(raw: dict[str, Any]) -> BreezeSettings:
    return BreezeSettings(
        average_temp=raw["average_temp"],
    )


@dataclass
class RoomCO2Demand:
    """A room's static CO2 demand-control thresholds, from the
    `demand.CO2.static` block of `/v2/decision/room`.

    `enable` gates whether this room supports CO2-threshold configuration
    at all - confirmed on real hardware to vary per room and NOT be tied
    to room type (e.g. Kitchen), reversing what the reference web UI's own
    JS appears to gate on. `coefficients` is confirmed present but
    deliberately not parsed/exposed (internal tuning). The dynamic demand
    block, and the other demand types (DVOC/VOC/absolute_humidity/
    relative_humidity), are likewise out of scope for this client.
    """

    enable: bool
    minimum: float
    maximum: float


@dataclass
class RoomDecision:
    """A single room's entry in `/v2/decision/room`.

    The real per-room object also has minimum/nominal/offset (Qmin/Qnom/
    Offset) and profile (an index, not the string-based profile_name this
    client already writes via /v2/api/data/current/room/{id}/
    profile_name) - deliberately not parsed here. Qmin/Qnom/Offset in
    particular are never surfaced anywhere in Renson's own app, the same
    signal that keeps DeviceDecision's fire_protect block untouched - not
    worth the risk of writing to fields the vendor deliberately doesn't
    expose to end users, for a feature nobody asked for.

    A further reason `profile`'s index is never parsed: its indexing
    convention has already changed between firmware versions once -
    firmware 1.11.1 was 1-indexed (the web UI's own JS converted to/from
    a 0-indexed dropdown), firmware 2.6.9 is 0-indexed with no conversion
    at all. If this index were ever parsed, a future OS/App update could
    silently flip that convention again with no error - just a wrong
    profile reading - which is a large part of why the string-based
    profile_name endpoint is used instead everywhere in this client.
    """

    co2: RoomCO2Demand


def _parse_room_decisions(raw: dict[str, Any]) -> dict[int, RoomDecision]:
    result: dict[int, RoomDecision] = {}
    for room_id, r in raw.items():
        static = r["demand"]["CO2"]["static"]
        result[int(room_id)] = RoomDecision(
            co2=RoomCO2Demand(
                enable=static["enable"],
                minimum=static["minimum"],
                maximum=static["maximum"],
            )
        )
    return result


@dataclass
class DecisionTree:
    """Everything `GET /v2/decision` answers, in one response.

    The device-wide settings are the same object `/v1/decision` returns,
    `breeze` and `room` are what `/v2/decision/breeze` and
    `/v2/decision/room` return when asked for on their own, and each
    room's block carries the same boost object as `/v1/api/boost/{id}`.
    One read where there used to be three endpoints plus one request per
    room - see const.py's API_V2_DECISION.

    Only `decision` is required. The rest degrade to None/{} rather than
    failing the read: they are separate features, and losing Breeze (or
    one room's boost) to a firmware that shapes its block differently
    should not also cost demand control, the silent schedule and the
    minimum ventilation level, which all ride on the same response.
    """

    decision: DeviceDecision
    breeze: BreezeSettings | None = None
    room_decisions: dict[int, RoomDecision] = field(default_factory=dict)
    boost: dict[int, BoostStatus] = field(default_factory=dict)


def _parse_decision_tree(raw: dict[str, Any]) -> DecisionTree:
    """Parse one `/v2/decision` response into its four parts.

    Each optional part is parsed defensively and on its own, so that the
    single read degrades the way the four separate ones did: a failure
    used to cost that endpoint only.
    """
    rooms = raw.get("room")
    if not isinstance(rooms, dict):
        rooms = {}

    boost: dict[int, BoostStatus] = {}
    for room_id, room in rooms.items():
        try:
            boost[int(room_id)] = _parse_boost(room["boost"])
        except (KeyError, TypeError, ValueError):
            # Per room, as the per-room endpoint was: one room's boost
            # entity goes unavailable, the others do not follow it.
            _LOGGER.debug("Ignoring unparseable boost block for room %r", room_id)

    try:
        room_decisions = _parse_room_decisions(rooms)
    except (KeyError, TypeError, ValueError):
        _LOGGER.debug("Ignoring unparseable room decision data")
        room_decisions = {}

    breeze_raw = raw.get("breeze")
    try:
        breeze = _parse_breeze(breeze_raw) if isinstance(breeze_raw, dict) else None
    except (KeyError, TypeError):
        _LOGGER.debug("Ignoring unparseable breeze data")
        breeze = None

    return DecisionTree(
        decision=_parse_decision(raw),
        breeze=breeze,
        room_decisions=room_decisions,
        boost=boost,
    )


# Maps a 5-digit error code's first 3 digits to a short category name.
# First sourced from Renson's public help-center/FAQ error-code index
# (faqs.ri4stat.eu), then confirmed twice over: by the error-code index
# inside Renson's own consumer app, and by the error catalogue shipped
# with Renson Installer 5.1.1, which carries all sixteen codes with a
# subsystem and a one-line title each, in eight languages. All three
# sources agree on every prefix.
#
# The codes themselves are five digits. Every code in Renson's own
# catalogue ends in `99`, and the subsystem is carried entirely by the
# first three digits - hence categorising on the prefix rather than the
# whole code. The obvious reading of the trailing pair is "which valve",
# with 99 meaning "none in particular", but nothing confirms that and
# nothing here depends on it.
#
# /v1/error has still only ever been observed empty on real hardware
# (see DeviceError's docstring), so this remains a label attached to a
# code rather than something checked against a real populated response.
#
# The per-code *titles* live in strings.json, as one repair-issue
# translation key per prefix (see `error_issue_key`) - that is what puts
# Renson's own wording, in Renson's own translations, in front of the
# user. Their troubleshooting prose is deliberately not reproduced: it is
# several pages of Renson's own copyrighted documentation, and the app it
# comes from is a tap away.
_ERROR_CATEGORIES: dict[str, str] = {
    "100": "Control valves",
    "101": "Control valves",
    "102": "Valve collectors",
    "103": "Power",
    "104": "Valve collectors",
    "105": "Air leaks",
    "106": "Kitchen control valve",
    "107": "Kitchen control valve",
    "108": "Fan and main PCB",
    "109": "Control valves",
    "110": "Control valves",
    "111": "Control valves",
    "112": "Measurement error",
    "113": "Control valves",
    "300": "Fire protection mode",
    "301": "Clock failure",
}


def _categorize_error_code(code: str) -> str:
    """Map an error code's first 3 digits to a short category name.

    Falls back to "Unknown" for any prefix not in `_ERROR_CATEGORIES`
    (including codes shorter than 3 characters) - deliberately never
    raises, since this is a best-effort label layered on top of the
    always-available raw code, not something anything else depends on.
    """
    return _ERROR_CATEGORIES.get(code[:3], "Unknown")


def error_issue_key(code: str) -> str:
    """Return the repair-issue translation key to raise this code under.

    A known prefix gets its own key, whose title is Renson's own one-line
    description of that fault in the user's own language - "The fan
    cannot be controlled" rather than "Healthbox reported a critical
    error". Anything else falls back to the generic key, which says only
    what the device said.

    Keyed off the same table as the category: a prefix has a title in
    strings.json exactly when it has a category here, and both are
    generated from the same sixteen-code catalogue.
    """
    prefix = code[:3]
    if prefix in _ERROR_CATEGORIES:
        return f"device_error_{prefix}"
    return "device_error"


@dataclass
class DeviceError:
    """A single device-reported error/fault, from `/v1/error`.

    Confirmed real shape from errors_rest.js - never actually seen
    populated on real hardware, only the empty-array case has been
    observed. `code`'s JSON type is unconfirmed (string vs number) - both
    it and `association_id` are coerced to `str` here since neither is
    ever compared or computed on, only displayed. `severity` is confirmed
    to be either "critical" or "warning".

    `category` is derived from `code` via `_categorize_error_code` - see
    `_ERROR_CATEGORIES`'s comment for why it's a best-effort label, not a
    confirmed fact.
    """

    code: str
    time: str  # ISO8601
    description: str
    association_id: str
    severity: str
    category: str


def _parse_errors(raw: list[dict[str, Any]]) -> list[DeviceError]:
    return [
        DeviceError(
            code=str(e["code"]),
            time=e["time"],
            description=e["description"],
            association_id=str(e["association_id"]),
            severity=e["severity"],
            category=_categorize_error_code(str(e["code"])),
        )
        for e in raw
    ]


@dataclass
class FanTelemetry:
    """The fan's own live readings, from `/v1/device`'s `fan` block.

    Every field is optional: the block is present on all firmware seen so
    far, but an individual reading going missing is treated as "that one
    sensor is unavailable" rather than an error, matching how room
    sensors are handled elsewhere in this module.
    """

    voltage: float | None = None
    pressure: float | None = None
    flow: float | None = None
    power: float | None = None
    rpm: float | None = None


@dataclass
class DeviceTelemetry:
    """Parsed result of `/v1/device`.

    Two distinct power figures are reported and they are NOT the same
    number: `fan.power` is the fan alone, while the top-level `power` is
    higher and tracks it (6.20 W vs 11.24 W in
    docs/fixtures/v1-device.json). The obvious reading is that the
    top-level figure is the whole appliance and the difference is the
    electronics' own baseline draw, but no Renson document confirms that
    composition, so both are surfaced separately and left for the user to
    interpret rather than one being derived from the other.

    `c_mode_power` is deliberately not exposed: it only has a meaningful
    value while the device is running its calibration sweep, so as a
    permanently-present entity it would read as a misleading constant.

    Each collector entry carries two conductances, not one: `c_ij` is the
    duct itself and `c_ai` the branch's other resistance in series with
    it (10000 on hardware seen so far, i.e. all but negligible). The
    device's own published pressures are the *series* combination of the
    two - see aeraulic.py's `series_conductance`, which reproduces them
    exactly - so both are parsed, and `c_ai` is not dropped as noise just
    because it is small.

    `conductance` and `pressures` hold the device's calibrated duct model
    (see README): conductance C in the solver's Q = C x sqrt(dP). Both are
    keyed by collector PORT number, not room id - see ROOM_PARAM_VALVE.

    The two are not equally dependable, though they arrive together. The
    conductances are a standing property of the ducts and a real unit
    always carries them; the pressures come from `cmode_pressures`,
    which a unit outside a calibration sweep answers entirely zeroed -
    see `_reported_pressure`, which turns those zeros back into "not
    reported" so they never reach an entity as a reading.
    """

    fan: FanTelemetry = field(default_factory=FanTelemetry)
    power: float | None = None
    conductance_out: float | None = None
    conductance_leak: float | None = None
    pressure_total: float | None = None
    pressure_exhaust: float | None = None
    valve_conductance: dict[int, float] = field(default_factory=dict)
    valve_inlet_conductance: dict[int, float] = field(default_factory=dict)
    valve_pressure: dict[int, float] = field(default_factory=dict)


def _optional_float(value: Any) -> float | None:
    """Return `value` as a float, or None if it isn't a usable number.

    Booleans are rejected explicitly: `isinstance(True, int)` is True in
    Python, and a stray boolean silently becoming 1.0 would be worse than
    the reading simply going unavailable.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _reported_pressure(value: Any) -> float | None:
    """Return a `cmode_pressures` reading, or None when there isn't one.

    A real unit, freshly recommissioned and running normally, answers
    that block with the structure intact and every number zeroed -
    `p_tot`, `p_exh` and every port at 0.0 - while the `conductance`
    block beside it stays fully populated.

    Not a separate measurement lost, as the `cmode_` ("calibration
    mode") prefix first suggested: on a unit that does fill the block in,
    every one of its numbers is the duct model evaluated at nominal flow,
    reproducible to the last digit from the conductances alone (see
    aeraulic.py). The device is precomputing what it otherwise leaves us
    to work out, and publishing zeros when it has nothing to precompute
    from - which is why nothing is exposed from here any more.

    Zero is not a pressure. That unit was moving 66 m3/h through those
    ducts as it answered 0.0 Pa across all of them, and air does not flow
    through a duct with no pressure drop across it: 0.0 is the device
    saying it has nothing to report, not a measurement of nothing.

    Publishing it anyway would put a precise-looking, physically
    impossible constant on a graph, which is worse than an entity that
    admits it doesn't know - a flat zero line reads as data. So a zero
    becomes "unknown" and the entity goes unavailable, while a unit that
    does carry a sweep's results publishes them unchanged.
    """
    pressure = _optional_float(value)
    if pressure is None or pressure == 0.0:
        return None
    return pressure


def _parse_collector_block(
    raw: Any,
    extract: Callable[[Any], Any],
    convert: Callable[[Any], float | None] = _optional_float,
) -> dict[int, float]:
    """Parse one of `/v1/device`'s per-valve blocks into {port: value}.

    Ports whose value is missing, non-numeric, or whose key isn't an
    integer are skipped rather than raising: an unbuilt or uncalibrated
    port is a normal state, not a malformed response. `convert` is what
    decides "usable" - the pressure block passes `_reported_pressure`,
    which also skips zeros.
    """
    if not isinstance(raw, dict):
        return {}
    parsed: dict[int, float] = {}
    for port, entry in raw.items():
        try:
            port_number = int(port)
        except (TypeError, ValueError):
            continue
        value = convert(extract(entry))
        if value is not None:
            parsed[port_number] = value
    return parsed


def _parse_device(raw: dict[str, Any]) -> DeviceTelemetry:
    fan = raw.get("fan") or {}
    conductance = raw.get("conductance") or {}
    pressures = raw.get("cmode_pressures") or {}
    return DeviceTelemetry(
        fan=FanTelemetry(
            voltage=_optional_float(fan.get("voltage")),
            pressure=_optional_float(fan.get("pressure")),
            flow=_optional_float(fan.get("flow")),
            power=_optional_float(fan.get("power")),
            rpm=_optional_float(fan.get("rpm")),
        ),
        power=_optional_float(raw.get("power")),
        conductance_out=_optional_float(conductance.get("c_out")),
        conductance_leak=_optional_float(conductance.get("c_leak")),
        pressure_total=_reported_pressure(pressures.get("p_tot")),
        pressure_exhaust=_reported_pressure(pressures.get("p_exh")),
        valve_conductance=_parse_collector_block(
            conductance.get("c_collector"),
            lambda entry: (entry or {}).get("c_ij", {}).get(COLLECTOR_PRIMARY_KEY),
        ),
        valve_inlet_conductance=_parse_collector_block(
            conductance.get("c_collector"),
            lambda entry: (entry or {}).get("c_ai"),
        ),
        valve_pressure=_parse_collector_block(
            pressures.get("p_collector"),
            lambda entry: (entry or {}).get(COLLECTOR_PRIMARY_KEY),
            _reported_pressure,
        ),
    )


@dataclass
class WifiStatus:
    """Parsed result of `/renson_core/v1/wifi/client/status`.

    A device wired over Ethernet still answers this endpoint, reporting a
    non-connected status - so "not connected" here means "not on Wi-Fi",
    which is not the same as "offline".
    """

    status: str | None = None
    ssid: str | None = None
    internet_connection: bool | None = None
    connection_error: str | None = None


@dataclass
class GlobalInfo:
    """Parsed result of `/renson_core/v2/global`.

    The device's identity and network position in one response. Only
    `firmware_version` is required: it's the one field this endpoint has
    always been called for, and a response without it means the response
    isn't what we think it is.

    `interface_type` is the device's own answer to "how am I attached to
    the network" ("WIFI"/"ETHERNET" on hardware seen so far) - worth
    having next to WifiStatus, which reports "not connected" on a wired
    unit and reads like a fault when it isn't one.
    """

    firmware_version: str
    mac: str | None = None
    ip: str | None = None
    interface_type: str | None = None
    serial: str | None = None
    warranty_number: str | None = None


def _optional_str(value: Any) -> str | None:
    """Return a non-empty string, or None. The device uses "" for absent."""
    return value if isinstance(value, str) and value else None


def _parse_wifi(raw: dict[str, Any]) -> WifiStatus:
    internet = raw.get("internet_connection")
    return WifiStatus(
        status=_optional_str(raw.get("status")),
        ssid=_optional_str(raw.get("ssid")),
        internet_connection=internet if isinstance(internet, bool) else None,
        connection_error=_optional_str(raw.get("connection_error")),
    )


def room_symbol(room: Room) -> str | None:
    """Return the pictogram key the device picked for a room.

    Prefers the device's own `icon` parameter and falls back to the room's
    `type` when it's blank - which it often is. The two are different
    fields and can disagree (a "BedRoom" carrying the "StudioFlat" icon),
    so `icon` wins wherever it says anything at all.

    Returned verbatim, in Renson's own spelling. No attempt is made to
    guarantee that a matching symbol exists: `type` values like
    "ClosedKitchen" have no single counterpart in Renson's sprite, and
    inventing a substitution here would hide that from the caller instead
    of letting it decide.
    """
    parameter = room.parameters.get(ROOM_PARAM_ICON)
    if parameter is not None and isinstance(parameter.value, str):
        if icon := parameter.value.strip():
            return icon
    return room.type.strip() or None


def room_legislation_code(room: Room) -> str | None:
    """Return a room's regulatory destination code, if reported.

    An empty string is treated as "not reported": rooms on real hardware
    carry blank parameters as often as absent ones (`icon` and `subzone`
    both show this in docs/fixtures/v2-data-current.json), and a blank
    code is not a code.
    """
    parameter = room.parameters.get(ROOM_PARAM_LEGISLATION_CODE)
    if parameter is None or not isinstance(parameter.value, str):
        return None
    return parameter.value.strip() or None


def as_float(value: bool | float | str | None) -> float | None:
    """Narrow a Parameter's value to a float, or None if it isn't one.

    Parameter.value is a bool/float/str/None union covering every
    parameter type across the whole API - real hardware has only ever
    sent a float for nominal/flow_rate specifically, but nothing in the
    schema actually guarantees that. A graceful "treat it as not
    reporting" fallback here, not a silent cast, matches how an empty/
    unexpected CO2 reading is already treated as unavailable rather than
    crashing - this project has been burned by "trust the device"
    assumptions before (the profile index's cross-firmware convention
    change, boost's restart-not-adjust behavior), so a real, if currently
    theoretical, type mismatch here is worth handling the same way.
    """
    return value if isinstance(value, float) else None


@overload
def round_reading(value: float | None, digits: int | None) -> float | None: ...
@overload
def round_reading(
    value: bool | float | str | None, digits: int | None
) -> bool | float | str | None: ...
def round_reading(
    value: bool | float | str | None, digits: int | None
) -> bool | float | str | None:
    """Round a float reading to `digits` decimals; pass anything else through.

    The device reports its readings with every digit of its own
    arithmetic (a humidity of 43.1250476844434, a power of
    8.06246587382937). suggested_display_precision only shapes the
    frontend's formatting: the state, the recorder and every template
    reading it would carry all of them, and each meaningless wobble in the
    13th decimal is a new state to store. Rounded here, at the entity,
    so the duct model and every other calculation keep full precision.

    Only floats are rounded: a bool, a string, an int (a port number) or
    None goes through untouched, and so does everything when `digits` is
    None.
    """
    if digits is None or not isinstance(value, float):
        return value
    return round(value, digits)


def room_valve_port(room: Room) -> int | None:
    """Return the collector port a room's valve is wired to, if reported.

    Reported as a string on the wire (e.g. "1"); rooms without a valve
    parameter, or with a non-numeric one, return None so callers can skip
    them rather than guess.
    """
    parameter = room.parameters.get(ROOM_PARAM_VALVE)
    if parameter is None or isinstance(parameter.value, bool):
        return None
    try:
        return int(parameter.value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


# AQI qualification bands, per Renson's own official reply (via their
# support contact) to a direct inquiry about the index's scale - unlike
# _ERROR_CATEGORIES above, this is first-party guidance, not a
# third-party/community source, so it's safe to build in and reference
# directly rather than treating it as a best-evidenced guess.
#
# Confirmed by Renson: this is not a fixed 0-100 scale - higher is worse,
# and values above 100 are genuinely possible (matches real captures
# already seen, e.g. a Bedroom sensor at 71.4+). Renson's own reply had
# slightly overlapping boundary wording ("71-100: slecht" alongside
# "100: zeer slecht") - resolved here as closed lower-bound bands with
# exactly 100 falling into the worst band, almost certainly just
# imprecise phrasing on their end rather than a deliberate overlap.
# Renson also explicitly recommends never showing the raw number alone,
# always paired with a qualification label - hence this being surfaced
# as an attribute alongside, not instead of, the raw AQI value.
#
# Cross-checked against Renson's own Android app, which shows only four
# air-quality labels (its resources are label_pollution_excellent /
# _good / _moderate / _bad). That is a naming difference, not a rival
# scale: the app never derives a level from a number - its
# PollutionLevelJsonConversion reads the level as a *string* straight out
# of the cloud response (PollutionLevel_Conversions::strToPollutionLevel,
# ::getPollutionLevel(Json::Value)), so it carries no thresholds at all
# and cannot contradict the boundaries above. The four names it does use
# are adopted as our display labels, the app's "excellent" included; the
# fifth band keeps the "very bad" of Renson's own reply, since a value
# past 100 has to land somewhere and the app has never been observed
# showing one.
#
# Two caveats Renson also raised, not encoded in this function since
# they're about cross-value comparison rather than a single value's
# label - see README's Known limitations: the index is built per-room
# from whatever sensors that room actually has, so values aren't
# strictly 1:1 comparable between rooms with different sensor types; and
# the whole-house index is a separate aggregation, not guaranteed equal
# to whichever room is currently flagged as the dominant
# (main_pollutant/room) source.
_AQI_QUALIFICATION_BANDS: tuple[tuple[float, str], ...] = (
    (20, "very_good"),
    (40, "good"),
    (70, "moderate"),
    (99, "poor"),
)
_AQI_QUALIFICATION_FALLBACK = "very_poor"

AQI_QUALIFICATION_LEVELS: tuple[str, ...] = tuple(
    label for _, label in _AQI_QUALIFICATION_BANDS
) + (_AQI_QUALIFICATION_FALLBACK,)
"""Every `categorize_aqi_quality` return value, best-to-worst - the AQI
level sensors' `options` list is derived from this rather than a
separately hand-maintained literal, so the two can't drift apart.
"""


def categorize_aqi_quality(value: float) -> str:
    """Map an AQI value to one of Renson's 5 qualification bands.

    Returns one of "very_good"/"good"/"moderate"/"poor"/"very_poor" - a
    stable key, not a display label, so callers can look up a translated
    string for it (see strings.json's per-sensor `state_attributes`, and
    the `room_aqi_level`/`global_aqi_level` entities' own `state`).
    """
    for upper_bound, label in _AQI_QUALIFICATION_BANDS:
        if value <= upper_bound:
            return label
    return _AQI_QUALIFICATION_FALLBACK


@dataclass
class DiscoveryInfo:
    """Parsed UDP discovery response.

    `subtype` is returned by real hardware but not documented in the PDF.
    `local_api_version` is documented but hasn't been observed on real
    hardware.
    """

    device: str
    firmware_version: str
    ip: str
    mac: str
    serial: str
    warranty_number: str
    scope: str
    description: str
    subtype: str = ""
    local_api_version: str | None = None


def _basic_id(raw: dict[str, Any]) -> int:
    """Return the basic id, normalizing v1's "basic id" and v2's "basic_id"."""
    if "basic_id" in raw:
        return raw["basic_id"]
    return raw["basic id"]


def _parse_parameters(raw: dict[str, Any] | None) -> dict[str, Parameter]:
    if not raw:
        return {}
    return {
        name: Parameter(value=p.get("value"), unit=p.get("unit", ""))
        for name, p in raw.items()
    }


def _parse_actuators(raw: list[dict[str, Any]] | None) -> list[Actuator]:
    return [
        Actuator(
            basic_id=_basic_id(a),
            name=a["name"],
            type=a["type"],
            parameters=_parse_parameters(a.get("parameter")),
        )
        for a in raw or []
    ]


def _parse_sensors(raw: list[dict[str, Any]] | None) -> list[Sensor]:
    return [
        Sensor(
            basic_id=_basic_id(s),
            name=s["name"],
            type=s["type"],
            parameters=_parse_parameters(s.get("parameter")),
        )
        for s in raw or []
    ]


def _room_name(raw: Any) -> str:
    """Return a room name with its whitespace tidied.

    The name is whatever was typed into Renson's app, stray spaces
    included, and it ends up inside the device name ("Healthbox - {room}")
    and every entity name built on it - so " Toilettes" showed as
    "Healthbox -  Toilettes". Leading and trailing whitespace goes, and
    runs of it collapse to one space.
    """
    return " ".join(str(raw).split())


def _parse_v1_data(raw: dict[str, Any]) -> HealthboxData:
    rooms = [
        Room(
            id=r["id"],
            name=_room_name(r["name"]),
            type=r["type"],
            parameters=_parse_parameters(r.get("parameter")),
            actuators=_parse_actuators(r.get("actuator")),
        )
        for r in raw.get("room", [])
    ]
    return HealthboxData(
        device_type=raw["device_type"],
        description=raw["description"],
        serial=raw["serial"],
        warranty_number=raw["warranty_number"],
        global_parameters=_parse_parameters(raw.get("global", {}).get("parameter")),
        rooms=rooms,
        global_sensors=_parse_sensors(raw.get("sensor")),
    )


def _parse_v2_data(raw: dict[str, Any]) -> HealthboxData:
    rooms = [
        Room(
            id=int(room_id),
            name=_room_name(r["name"]),
            type=r["type"],
            parameters=_parse_parameters(r.get("parameter")),
            actuators=_parse_actuators(r.get("actuator")),
            sensors=_parse_sensors(r.get("sensor")),
            profile_name=r.get("profile_name"),
        )
        for room_id, r in raw.get("room", {}).items()
    ]
    return HealthboxData(
        device_type=raw["device_type"],
        description=raw["description"],
        serial=raw["serial"],
        warranty_number=raw["warranty_number"],
        global_parameters=_parse_parameters(raw.get("global", {}).get("parameter")),
        rooms=rooms,
        global_sensors=_parse_sensors(raw.get("sensor")),
    )


def _parse_boost(raw: dict[str, Any]) -> BoostStatus:
    return BoostStatus(
        enable=raw["enable"],
        level=raw["level"],
        timeout=raw["timeout"],
        remaining=raw["remaining"],
        default_level=raw.get("default_level"),
        default_timeout=raw.get("default_timeout"),
    )


def _parse_discovery(raw: dict[str, Any]) -> DiscoveryInfo:
    return DiscoveryInfo(
        device=raw["Device"],
        firmware_version=raw["Firmwareversion"],
        ip=raw["IP"],
        mac=raw["MAC"],
        serial=raw["serial"],
        warranty_number=raw["warranty_number"],
        scope=raw["scope"],
        description=raw["Description"],
        subtype=raw.get("subtype", ""),
        local_api_version=raw.get("local API version"),
    )


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    """Datagram protocol that resolves a future with the first response."""

    def __init__(self, response_future: asyncio.Future[bytes]) -> None:
        self._response_future = response_future

    @override
    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if not self._response_future.done():
            self._response_future.set_result(data)

    @override
    def error_received(self, exc: Exception) -> None:
        if not self._response_future.done():
            self._response_future.set_exception(exc)


async def _async_udp_discover(host: str, timeout: float) -> dict[str, Any]:
    """Send a unicast discovery request to `host` and return the decoded JSON.

    Broadcast to 255.255.255.255 is documented but was unreliable on real
    networks (AP client isolation / IGMP snooping / VLANs); unicast directly
    to a known IP is confirmed to work.
    """
    loop = asyncio.get_running_loop()
    response_future: asyncio.Future[bytes] = loop.create_future()

    transport, _ = await loop.create_datagram_endpoint(
        lambda: _DiscoveryProtocol(response_future),
        remote_addr=(host, DISCOVERY_PORT),
    )
    try:
        transport.sendto(DISCOVERY_MESSAGE)
        try:
            data = await asyncio.wait_for(response_future, timeout=timeout)
        except (TimeoutError, asyncio.TimeoutError) as err:
            raise Healthbox3ConnectionError(
                f"No discovery response from {host}"
            ) from err
        except OSError as err:
            raise Healthbox3ConnectionError(
                f"Discovery request to {host} failed: {err}"
            ) from err
    finally:
        transport.close()

    try:
        return json.loads(data.decode())
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        raise Healthbox3InvalidResponseError(
            "Invalid discovery JSON response"
        ) from err


class _BroadcastDiscoveryProtocol(asyncio.DatagramProtocol):
    """Datagram protocol that collects every response received during a
    fixed listening window.

    Unlike `_DiscoveryProtocol` (a single future resolved by the first
    reply from one known host), a broadcast can draw replies from multiple
    devices - or none at all - so there's no single "the" response to
    resolve early on; the caller just lets the window run out.
    """

    def __init__(self) -> None:
        self.responses: list[bytes] = []

    @override
    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.responses.append(data)

    @override
    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("Broadcast discovery socket error: %s", exc)


async def _async_udp_discover_broadcast(timeout: float) -> list[dict[str, Any]]:
    """Broadcast a discovery request and collect all responses received
    within `timeout` seconds.

    An empty result is a normal outcome, not an error - broadcast delivery
    is confirmed unreliable on some networks (AP client isolation, IGMP
    snooping, VLAN segmentation), so "nobody answered" must be as
    unsurprising to callers as "one or more devices answered".
    """
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        _BroadcastDiscoveryProtocol,
        local_addr=("0.0.0.0", 0),  # unbound source port; broadcast needs no specific interface
        allow_broadcast=True,
    )
    try:
        transport.sendto(DISCOVERY_MESSAGE, ("255.255.255.255", DISCOVERY_PORT))
        await asyncio.sleep(timeout)
    finally:
        transport.close()

    results = []
    for data in protocol.responses:
        try:
            results.append(json.loads(data.decode()))
        except (json.JSONDecodeError, UnicodeDecodeError):
            _LOGGER.debug("Ignoring malformed broadcast discovery response: %r", data)
    return results


async def async_discover_broadcast(
    timeout: float = DISCOVERY_TIMEOUT,
) -> list[DiscoveryInfo]:
    """Broadcast-discover Healthbox 3 devices on the local network.

    Returns an empty list - not an error - if no devices respond. Callers
    (the config flow) must fall back to manual entry rather than treating
    an empty result as a failure.
    """
    raw_responses = await _async_udp_discover_broadcast(timeout)
    devices: dict[str, DiscoveryInfo] = {}
    for raw in raw_responses:
        try:
            info = _parse_discovery(raw)
        except (KeyError, TypeError):
            _LOGGER.debug("Ignoring discovery response with unexpected shape: %r", raw)
            continue
        devices[info.serial] = info  # de-dupe repeat replies from the same device
    return list(devices.values())


class Healthbox3ApiClient:
    """Client for the Healthbox 3 local v1/v2 HTTP API."""

    def __init__(self, host: str, session: aiohttp.ClientSession) -> None:
        """Initialize the client. `session` should be HA's shared client session."""
        self._host = host
        self._session = session
        self._base_url = f"http://{host}"
        self._in_flight = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> Any:
        url = f"{self._base_url}{path}"
        try:
            async with self._in_flight, self._session.request(
                method, url, timeout=_REQUEST_TIMEOUT, **kwargs
            ) as resp:
                if resp.status in (401, 403):
                    raise Healthbox3AuthenticationError(
                        f"{method} {path} returned HTTP {resp.status}"
                    )
                if resp.status != 200:
                    raise Healthbox3InvalidResponseError(
                        f"{method} {path} returned HTTP {resp.status}"
                    )
                text = await resp.text()
        except TimeoutError as err:
            raise Healthbox3ConnectionError(
                f"Timeout connecting to {self._host}"
            ) from err
        except aiohttp.ClientError as err:
            raise Healthbox3ConnectionError(
                f"Error connecting to {self._host}: {err}"
            ) from err

        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as err:
            raise Healthbox3InvalidResponseError(
                f"Invalid JSON response from {method} {path}"
            ) from err

    async def async_get_v1_data_current(self) -> HealthboxData:
        """Fetch and parse `/v1/api/data/current`."""
        raw = await self._request("GET", API_V1_DATA_CURRENT)
        try:
            return _parse_v1_data(raw)
        except (KeyError, TypeError, AttributeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected v1 data/current response shape"
            ) from err

    async def async_get_v2_data_current(self) -> HealthboxData:
        """Fetch and parse `/v2/api/data/current`."""
        raw = await self._request("GET", API_V2_DATA_CURRENT)
        try:
            return _parse_v2_data(raw)
        except (KeyError, TypeError, AttributeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected v2 data/current response shape"
            ) from err

    async def async_get_device(self) -> DeviceTelemetry:
        """Fetch and parse `/v1/device`."""
        raw = await self._request("GET", API_V1_DEVICE)
        try:
            return _parse_device(raw)
        except (KeyError, TypeError, AttributeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected device response shape"
            ) from err

    async def async_get_wifi_status(self) -> WifiStatus:
        """Fetch and parse `/renson_core/v1/wifi/client/status`."""
        raw = await self._request("GET", API_RENSON_CORE_V1_WIFI_STATUS)
        try:
            return _parse_wifi(raw)
        except (KeyError, TypeError, AttributeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected Wi-Fi status response shape"
            ) from err

    async def async_get_boost(self, room_id: int) -> BoostStatus:
        """Fetch the boost status for a room."""
        raw = await self._request("GET", API_V1_BOOST.format(room_id=room_id))
        try:
            return _parse_boost(raw)
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected boost response shape"
            ) from err

    async def async_set_boost(
        self, room_id: int, *, enable: bool, level: float, timeout: int
    ) -> BoostStatus:
        """Set the boost status for a room."""
        payload = {"enable": enable, "level": level, "timeout": timeout}
        raw = await self._request(
            "PUT", API_V1_BOOST.format(room_id=room_id), json=payload
        )
        try:
            return _parse_boost(raw)
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected boost response shape"
            ) from err

    async def async_activate_api_key(self, api_key: str) -> None:
        """Upload and activate an API key for privileged v2 access."""
        await self._request(
            "POST",
            API_V2_API_KEY,
            data=json.dumps(api_key),
            headers={"Content-Type": "application/json"},
        )

    async def async_get_api_key_status(self) -> ApiKeyStatus:
        """Check whether privileged v2 access is currently active."""
        raw = await self._request("GET", API_V2_API_KEY_STATUS)
        try:
            options = raw["options"]
            return ApiKeyStatus(
                state=raw["state"],
                disable_telemetry_data_allowed=options[
                    "disable_telemetry_data_allowed"
                ],
                local_sensor_data_allowed=options["local_sensor_data_allowed"],
            )
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected api_key/status response shape"
            ) from err

    async def async_set_profile(self, room_id: int, profile_name: str) -> None:
        """Set a room's ventilation profile. Requires an active API key."""
        if profile_name not in PROFILES:
            raise ValueError(f"Invalid profile_name: {profile_name}")
        await self._request(
            "PUT",
            API_V2_PROFILE_NAME.format(room_id=room_id),
            data=json.dumps(profile_name),
            headers={"Content-Type": "application/json"},
        )

    async def async_discover(
        self, timeout: float = DISCOVERY_TIMEOUT
    ) -> DiscoveryInfo:
        """Query this device's discovery endpoint (unicast)."""
        raw = await _async_udp_discover(self._host, timeout=timeout)
        try:
            return _parse_discovery(raw)
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected discovery response shape"
            ) from err

    async def async_get_decision_tree(self) -> DecisionTree:
        """Fetch and parse `/v2/decision`. Requires an active API key.

        One read for the device-wide decision settings, Breeze, every
        room's CO2 demand and every room's boost status - see
        DecisionTree and const.py's API_V2_DECISION for why they come
        together rather than from four places.
        """
        raw = await self._request("GET", API_V2_DECISION)
        try:
            return _parse_decision_tree(raw)
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected decision response shape"
            ) from err

    async def async_set_program_enable(self, enable: bool) -> None:
        """Set the device's raw `program.enable` field. Requires an active
        API key.

        Deliberately named after the raw field, not "demand control" -
        see DeviceDecision.program_enabled's docstring for why callers
        (switch.py's Healthbox3DemandControlSwitch) must pass the
        negation of what they want "demand control" to mean.
        """
        await self._request(
            "PUT", API_V1_DECISION, json={"program": {"enable": enable}}
        )

    async def async_set_global_minimum(self, value: float) -> None:
        """Set the device-wide minimum ventilation level. Requires an active API key."""
        await self._request("PUT", API_V1_DECISION, json={"minimum": value})

    async def async_set_breeze_temp(self, value: float) -> None:
        """Set Breeze's trigger average outdoor temperature. Requires an active API key."""
        await self._request(
            "PUT", API_V2_DECISION_BREEZE, json={"average_temp": value}
        )

    async def async_set_room_co2_threshold(
        self, room_id: int, *, minimum: float, maximum: float
    ) -> None:
        """Set a room's CO2 static demand thresholds. Requires an active API key."""
        await self._request(
            "PUT",
            API_V2_DECISION_ROOM,
            json={
                str(room_id): {
                    "demand": {"CO2": {"static": {"minimum": minimum, "maximum": maximum}}}
                }
            },
        )

    async def async_set_silent_enable(self, enable: bool) -> None:
        """Enable/disable the silent schedule. Requires an active API key."""
        await self._request(
            "PUT", API_V1_DECISION, json={"silent": {"enable": enable}}
        )

    async def async_set_silent_reduction(self, value: float) -> None:
        """Set the silent schedule's ventilation reduction. Requires an active API key."""
        await self._request(
            "PUT", API_V1_DECISION, json={"silent": {"reduction": value}}
        )

    async def async_set_silent_schedule(self, *, start_time: str, stop_time: str) -> None:
        """Set the silent schedule's start/stop times ("HH:MM:SS"), applied
        uniformly to every weekday - the single shared pair this client
        supports (see SilentSettings' docstring). Requires an active API key.
        """
        day_schedule = [
            {"silent": True, "time": start_time},
            {"silent": False, "time": stop_time},
        ]
        payload = {"silent": {day: day_schedule for day in SILENT_WEEKDAYS}}
        await self._request("PUT", API_V1_DECISION, json=payload)

    async def async_get_global(self) -> GlobalInfo:
        """Fetch the device's identity and network position.

        Requires an active API key. Note the firmware field is literally
        `"firmware version"` (with a space) on this endpoint - confirmed
        from a real capture - not `"Firmwareversion"` like the unrelated
        discovery response uses for the same concept.

        MAC/IP/serial/warranty are also in DiscoveryInfo, but that only
        exists for a device found by UDP broadcast: a unit configured by
        hand, or one whose discovery reply never arrived, has none of it.
        This endpoint answers for every configured device, which is what
        makes it the dependable source for the network entities.

        Only the firmware version is required. Every other field is
        optional, so a firmware that drops or renames one degrades to "not
        reported" instead of taking the whole fetch down.
        """
        raw = await self._request("GET", API_RENSON_CORE_V2_GLOBAL)
        try:
            return GlobalInfo(
                firmware_version=raw["firmware version"],
                mac=_optional_str(raw.get("MAC")),
                ip=_optional_str(raw.get("IP")),
                interface_type=_optional_str(raw.get("IFTYPE")),
                serial=_optional_str(raw.get("serial")),
                warranty_number=_optional_str(raw.get("warranty_number")),
            )
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected renson_core/v2/global response shape"
            ) from err

    async def async_get_errors(self) -> list[DeviceError]:
        """Fetch and parse `/v1/error`. Requires an active API key.

        No clear-errors method exists on this client - see API_V1_ERROR's
        comment in const.py for why DELETE /v1/error/clear is
        deliberately never called from here.
        """
        raw = await self._request("GET", API_V1_ERROR)
        try:
            return _parse_errors(raw)
        except (KeyError, TypeError) as err:
            raise Healthbox3InvalidResponseError(
                "Unexpected error response shape"
            ) from err
