# Renson Healthbox 3 for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/mmnlfrrr/ha-healthbox3.svg)](https://github.com/mmnlfrrr/ha-healthbox3/releases)
[![License](https://img.shields.io/github/license/mmnlfrrr/ha-healthbox3.svg)](LICENSE)
[![HA Quality Scale](https://img.shields.io/badge/HA%20Quality%20Scale-Platinum-9c6ade.svg)](custom_components/healthbox3/quality_scale.yaml)
[![CI](https://img.shields.io/github/actions/workflow/status/mmnlfrrr/ha-healthbox3/ci.yml?label=CI)](https://github.com/mmnlfrrr/ha-healthbox3/actions/workflows/ci.yml)
[![HACS Validate](https://img.shields.io/github/actions/workflow/status/mmnlfrrr/ha-healthbox3/hacs.yml?label=HACS%20Validate)](https://github.com/mmnlfrrr/ha-healthbox3/actions/workflows/hacs.yml)
[![hassfest](https://img.shields.io/github/actions/workflow/status/mmnlfrrr/ha-healthbox3/hassfest.yml?label=hassfest)](https://github.com/mmnlfrrr/ha-healthbox3/actions/workflows/hassfest.yml)
[![mypy](https://img.shields.io/github/actions/workflow/status/mmnlfrrr/ha-healthbox3/mypy.yml?label=mypy)](https://github.com/mmnlfrrr/ha-healthbox3/actions/workflows/mypy.yml)

A custom Home Assistant integration for the [Renson Healthbox
3](https://renson.net/gd-gb/products/ventilation/healthbox), a whole-house
demand-controlled ventilation unit. It talks directly to the device over
your local network - no cloud account required.

This is **not** the same product as Home Assistant core's built-in `renson`
integration, which targets the unrelated Renson Endura Delta ventilation
unit and speaks a completely different API. This integration's domain is
`healthbox3` and does not conflict with it.

This is an unofficial, community-maintained integration, not affiliated
with or endorsed by Renson. The icon and logo shown for this integration
are Renson's own Healthbox 3 branding, used to identify the product this
integration connects to - not an indication of official support or
endorsement.

This integration is HACS-only for now. Submitting it to Home Assistant
core isn't planned by its maintainer - that path requires extracting
`api.py` into a standalone published PyPI package, a multi-PR core
review process, and an open-ended maintenance commitment as code owner,
which is beyond what's currently on offer here. If you're interested in
taking that on, please open a GitHub issue to discuss it.

## Features

- Per-room sensors for whichever of temperature, humidity, CO2, VOC and air
  quality index your device's hardware actually reports (varies by room).
  Each air quality index reading is paired with a qualification label
  (Excellent/Good/Moderate/Bad/Very bad), on Renson's own scale - both
  as a `qualification` attribute on the numeric sensor, and as a
  standalone `AQI level` sensor whose own state is that label, for a
  dashboard tile that reads "Good" at a glance instead of a raw number -
  see [Known limitations](#known-limitations) for two comparability
  caveats.
- A whole-house air quality index sensor, and a whole-house ventilation
  level sensor - only available with an activated API key (see below).
- A per-room airflow sensor, showing current airflow as a percentage of
  that room's rated (nominal) flow - not capped at 100%, since boost can
  push it well past nominal.
- The unit's firmware version, MAC address and web interface on its own
  device page, where Home Assistant shows a device's identity - the
  firmware version being worth checking if anything undocumented starts
  behaving differently. Only available with an activated API key.
- Device-reported error/fault surfacing - each error the Healthbox itself
  reports (e.g. a sensor fault) creates a Home Assistant repair issue
  (**Settings > Repairs**) so it's not something you'd only notice by
  opening Renson's own app, plus a diagnostic sensor with the current
  error count for automations/history. Only available with an activated
  API key; see [Known limitations](#known-limitations) for how clearing
  works.
- A boost `fan` entity per room (plus one for all rooms at once), with
  percentage/preset controls and a real-level attribute - see
  [Boost control](#boost-control).
- A ventilation profile selector per room (eco/health/intense) - only
  available with an activated API key (see below).
- Automatic reauthentication prompt if your API key stops working, with a
  graceful fallback to basic (v1) functionality in the meantime rather than
  entities going unavailable.
- Automatic, silent reconnection if your Healthbox 3's IP address changes
  (e.g. a DHCP lease renewal) after setup - no notification, no action
  needed.
- A dashboard card drawing the unit and its outlets as Renson's own app
  does, with each room's readings on hover - see
  [Dashboard card](#dashboard-card). It comes with the integration; there
  is no resource to register and nothing to configure.
- Demand control, minimum ventilation level, Breeze's trigger temperature
  (temperature-triggered night cooling), per-room CO2 threshold, and
  silent schedule controls - all mirroring settings from Renson's own
  mobile app; only available with an activated API key (see below).

## Use cases

- **Whole-house air quality monitoring** - a dashboard built from the
  per-room temperature/humidity/CO2/VOC/AQI sensors, plus the whole-house
  air quality index sensor for an at-a-glance summary.
- **Targeted, humidity- or CO2-triggered boosting** - automatically boost
  a bathroom's extraction when its humidity sensor spikes, or a bedroom
  when CO2 climbs overnight, instead of relying on a fixed schedule or
  remembering to press boost manually (see [Examples](#examples)).
- **One-press "boost everywhere"** - the `Boost all` fan entity for
  situations like cooking with guests over, without needing to know which
  specific rooms need it.
- **Automated profile switching** - drive each room's eco/health/intense
  profile from presence or time-of-day automations (e.g. `health` during
  the day, `eco` overnight), rather than only through Renson's own app.

## Installation

### HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mmnlfrrr&repository=ha-healthbox3&category=integration)

Or manually:

1. In HACS, open the ⋮ menu → **Custom repositories**, add
   `https://github.com/mmnlfrrr/ha-healthbox3` with category
   **Integration**, then search for "Renson Healthbox 3" and download it.
2. Restart Home Assistant.

This fork is not in the HACS default store - only
[upstream](https://github.com/TrojanHorsePower/ha-healthbox3) is, and it
does not contain the changes listed under [This fork](#this-fork). Adding
it as a custom repository is what gets you this one.

### Manual

Copy the `custom_components/healthbox3` folder from this repository into
your Home Assistant `config/custom_components/` directory, then restart
Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=healthbox3)

Or manually: **Settings** → **Devices & Services** → **Add Integration** →
search "Renson Healthbox 3".

1. **Device IP address.** The integration first tries to find your
   Healthbox 3 automatically via a UDP broadcast; if it finds one, confirm
   it, or pick from a list if it finds more than one. If nothing answers
   within a few seconds - broadcast discovery is unreliable on some
   networks, see [Known limitations](#known-limitations) - enter the IP
   address or hostname manually instead. Either way, the integration
   validates connectivity by calling the device's basic (v1) API before
   continuing; for a manually-entered IP, it also makes a best-effort
   unicast probe afterward to show a confirmation screen with the
   device's MAC address and firmware version. If that probe doesn't
   respond, setup continues straight on regardless - connectivity was
   already verified by the required HTTP call, so this is purely extra
   detail, never a requirement.
2. **API key (optional).** You can stop here and use the integration with
   basic functionality, or unlock full sensor data, profile control, and
   the demand control/minimum ventilation/Breeze/CO2 threshold/silent
   schedule entities - see below.

### Changing the poll interval

**Settings** → **Devices & Services** → **Renson Healthbox 3** →
**Configure**. See [Data updates](#data-updates) for what one poll actually
costs before shortening it.

### Changing the IP address or API key later

If your Healthbox 3 gets a new IP (e.g. a DHCP reassignment), you usually
don't need to do anything: the integration reconnects on its own,
silently, with no action needed and no notification shown, via two
independent paths. Once it notices it can't reach the device anymore, it
actively searches the network for it; separately, Home Assistant's own
passive DHCP discovery also recognizes the device and can trigger the
same reconnect - including for an entry that's never connected
successfully even once, which the active search alone can't help with.
Neither is instant or guaranteed - see [Known limitations](#known-limitations).

If it doesn't (or you'd rather fix it immediately instead of waiting),
use **Settings → Devices & Services → Renson Healthbox 3 → Reconfigure**.
It re-validates connectivity against the new address and confirms (by
serial number) that it's still the *same* device before updating anything
in place, so your existing entities, history, and automations keep
working. The API key field is left blank by default and only changed if
you type a new value - leaving it blank keeps whatever key is already
stored.

### Getting an API key (optional, but recommended)

Out of the box, the Healthbox 3's local API only exposes basic room/valve
data and lets you control boost - this doesn't require a key. To unlock
temperature, humidity, CO2, VOC, air quality, and ventilation level
sensors, ventilation profile control, and the demand control/minimum
ventilation/Breeze/CO2 threshold/silent schedule entities, you need an
API key from Renson:

1. Find your device's **serial number** and **warranty number**. Both are
   shown in the response of a basic API call to the device - if you're
   comfortable with `curl`:
   ```
   curl http://<device-ip>/v1/api/data/current
   ```
   Look for `"serial"` and `"warranty_number"` near the top of the response.
2. Contact Renson support and request a local API key for your device,
   giving them these two numbers.
3. When you receive the key, paste it into the "API key" field during setup
   (or via Reconfigure/Reauthenticate if you're adding it later), and the
   integration will activate it with the device and verify it before
   saving - if activation fails, you'll see an error and can retry.

**Already activated the key yourself** (e.g. by POSTing it to
`/v2/api/api_key` directly, per Renson's docs, before installing this
integration)? You don't need to paste it into the integration at all -
activation is a one-time change on the device itself, not something tied
to a particular client or session. Just leave the "API key" field blank;
the integration checks `/v2/api/api_key/status` on every startup regardless
of whether you gave it a key, so it will detect the already-active key and
enable full sensor/profile functionality automatically.

**Note:** Renson-issued API keys carry a multi-year expiry (e.g. a key
issued in 2026 might read `VALID_UNTIL: 20310706`). The device itself has
no local awareness of this expiry date - it isn't exposed anywhere in the
local API - so there's no way for this integration to warn you ahead of
time. If your profile-select entities and extra sensors quietly disappear
years from now and boost control keeps working, that's very likely an
expired key, not a bug; the integration will have already fallen back to
v1-only functionality and prompted you to reauthenticate with a new key.

## Entities

| Platform | Entity | Notes |
|---|---|---|
| `sensor` | `<room> Temperature` | Only created for rooms with a temperature sensor |
| `sensor` | `<room> Humidity` | Only created for rooms with a humidity sensor |
| `sensor` | `<room> CO2` | Only created for rooms with a CO2 sensor; reads "unavailable" if the device reports it as not-yet-sampled |
| `sensor` | `<room> VOC` | Only created for rooms with a VOC sensor |
| `sensor` | `<room> Air quality index` | Only created for rooms with an air quality sensor; exposes `main_pollutant` when set, plus a `qualification` band (see [Known limitations](#known-limitations)) |
| `sensor` | `<room> AQI level` | That same qualification band (Excellent/Good/Moderate/Bad/Very bad) as its own state, for dashboards - created alongside `<room> Air quality index` |
| `sensor` | `<room> Airflow` | Current airflow as % of that room's rated (nominal) flow; not capped at 100% - only created for rooms reporting both underlying values |
| `sensor` | `Air quality index` | Whole-house AQI; exposes `main_pollutant`, `room`, and a `qualification` band (see [Known limitations](#known-limitations)) |
| `sensor` | `AQI level` | That same whole-house qualification band as its own state, for dashboards - created alongside `Air quality index` |
| `sensor` | `Ventilation level` | Whole-house current ventilation level, as a percentage; not capped at 100% - requires an active API key |
| `sensor` | `Connection type` | Ethernet or Wi-Fi. This is what decides whether the unit's Wi-Fi entities exist at all - diagnostic entity, requires an active API key |
| `sensor` | `Device errors` | Count of currently-active device-reported errors, plus the most recent one's details as attributes - diagnostic entity, requires an active API key; each active error also creates a repair issue (**Settings > Repairs**) |
| `sensor` | `Power` | Whole-device electrical power draw - requires an active API key |
| `sensor` | `Energy` | Cumulative kWh, integrated from `Power` - feeds the Energy dashboard directly, requires an active API key; see [Energy dashboard](#energy-dashboard) |
| `sensor` | `Fan power` | The fan's own power draw, lower than `Power` - requires an active API key |
| `sensor` | `Fan airflow` | Total airflow through the fan, m³/h - requires an active API key |
| `sensor` | `Fan speed` | Fan speed in rpm - requires an active API key |
| `sensor` | `Duct network pressure` | Total pressure across the duct network, Pa - diagnostic entity, **disabled by default** (see below), requires an active API key |
| `sensor` | `Fan voltage` | Fan supply voltage - diagnostic entity, requires an active API key |
| `sensor` | `Fan pressure` | Pressure measured at the fan, Pa - diagnostic entity, requires an active API key |
| `sensor` | `Exhaust pressure` | Pressure at the exhaust, Pa - diagnostic entity, **disabled by default** (see below), requires an active API key |
| `sensor` | `Outlet conductance` | The duct model's outlet conductance - diagnostic entity, **disabled by default** (see below), requires an active API key |
| `sensor` | `Network leakage` | The duct model's estimated leakage conductance - diagnostic entity, **disabled by default** (see below), requires an active API key; see [Duct model](#duct-model) |
| `sensor` | `<room> Airflow rate` | That room's current airflow in m³/h (the absolute counterpart to `<room> Airflow`'s percentage) |
| `sensor` | `<room> Boost ends` | When that room's running boost stops, as a timestamp - Home Assistant renders it as a live countdown ("in 15 minutes"). Unknown while no boost is running |
| `sensor` | `<room> Nominal airflow` | That room's rated reference airflow in m³/h - diagnostic entity |
| `sensor` | `<room> Valve pressure` | Differential pressure across that room's valve, Pa - diagnostic entity, **disabled by default** (see below), requires an active API key |
| `sensor` | `<room> Duct conductance` | That room's duct conductance - diagnostic entity, **disabled by default** (see below), requires an active API key; see [Duct model](#duct-model) |
| `sensor` | `<room> Valve port` | Which collector port on the unit that room's valve is wired to - the number printed next to the port, and what the [dashboard card](#dashboard-card) places rooms by - diagnostic entity, **disabled by default** (see below) |
| `sensor` | `<room> Legislation code` | The regulatory code the installer assigned to that outlet (C16, C22...). Which codes exist depends on the country, so the raw value is shown as-is - diagnostic entity, **disabled by default** (see below) |
| `sensor` | `<room> Room symbol` | The pictogram Renson's own app uses for that room, drawn with Renson's own icon - diagnostic entity, **disabled by default** (see below) |
| `sensor` | `Wi-Fi status` | The device's Wi-Fi client status, with SSID as an attribute. **Not created on a unit attached over Ethernet**, where it could only ever report an idle radio - diagnostic entity, requires an active API key |
| `binary_sensor` | `Problem` | On while the device reports any error - the boolean companion to `Device errors`, requires an active API key |
| `binary_sensor` | `Advanced API access` | Whether privileged (v2) access is currently working - diagnostic entity, always created |
| `binary_sensor` | `Internet connection` | Whether the device reports internet access. **Not created on a unit attached over Ethernet**: the figure comes from the Wi-Fi client's own status, which says nothing about a cable - `Connection type` answers for a wired unit instead. Diagnostic entity, requires an active API key |
| `select` | `<room> Profile` | eco/health/intense - only created with an active API key |
| `fan` | `<room> Boost` | Boost for that room - see "Boost control" below |
| `fan` | `Boost all` | Boost for every room at once, at one shared level/duration - on only when every room currently reports boost enabled |
| `switch` | `Demand control` | Toggle automatic (sensor-driven) ventilation on or off - requires an active API key |
| `switch` | `Silent` | Toggle the reduced-noise schedule on or off - requires an active API key |
| `number` | `Minimum ventilation level` | Device-wide floor ventilation, 10-30% - requires an active API key |
| `number` | `Breeze temperature` | Breeze's trigger average outdoor temperature, 15-35°C - requires an active API key |
| `number` | `<room> CO2 threshold` | CO2 concentration (ppm) that triggers this room's demand control - only created for rooms that support it, requires an active API key |
| `number` | `Silent reduction` | Ventilation reduction while the silent schedule is active, 5-25% - requires an active API key |
| `time` | `Silent start time` | Time of day the silent schedule starts, applied to every day of the week - requires an active API key, see [Known limitations](#known-limitations) |
| `time` | `Silent stop time` | Time of day the silent schedule stops, applied to every day of the week - requires an active API key, see [Known limitations](#known-limitations) |

**Disabled by default:** the installation constants - each room's symbol,
legislation code, valve port, valve pressure and duct conductance, and the
unit's duct network pressure, exhaust pressure, outlet conductance and
network leakage - describe how the unit was installed and calibrated, and
do not move between recalibrations. On a new installation they are
registered but disabled; enable any of them from its entity settings.
An installation set up before 0.3.6 keeps them enabled. The
dashboard card does not need them: it reads the installation's layout
directly, and only leaves out the regulatory code while that entity is
disabled.

### Devices and areas

A Healthbox is registered as **one device for the unit, plus one device per
ventilated room**, each linked back to the unit.

Anything describing the appliance as a whole stays on the unit device: the
whole-house air quality, ventilation level, power and fan readings, `Boost
all`, demand control, Silent and every diagnostic. Everything measured in
or applied to a single room lives on that room's device.

That split exists so **areas work**. Home Assistant assigns areas per
device, so with a single device the only way to get the kitchen's sensors
into the Kitchen area is to move them one by one - which also leaves their
entity IDs carrying whatever prefix they had at the time. One device per
room means one assignment per room, and every sensor in it follows.

It also keeps names short: a room sensor is just `Temperature`, since the
device already says which room. Rename the unit device in the UI if you'd
like something more specific than its reported description (e.g. "Basement
Healthbox"); room devices take the room names configured on the Healthbox
itself.

**Add a vent in Renson's own app and it appears here on the next poll**, no
reload needed. Remove one and its entities go unavailable rather than
vanishing - that's the honest state, since a room also stops being reported
when the API key lapses or the device reboots mid-poll, and silently
deleting a device would take its history with it. Once you're sure it's
gone for good, delete the device from its own page and it won't come back.

### Energy dashboard

The `Energy` sensor is cumulative kWh, ready to drop straight into Home
Assistant's **Energy dashboard** - no Riemann-sum helper to set up. That is
worth doing: the unit runs continuously, so even a handful of watts adds up
over a year.

**Settings > Dashboards > Energy > Individual devices > Add device**, and
pick the Healthbox `Energy` sensor.

It is integrated here from the whole-device `Power` reading, trapezoidally
between consecutive polls, and the running total survives restarts. Gaps
longer than 15 minutes are skipped rather than extrapolated: past that
point there is no way to tell "Home Assistant was down while the fan kept
running" from "the unit was off", and under-reporting beats inventing
energy that may never have been used.

`Power` (whole device) is what feeds it, not `Fan power`: the fan-only
figure leaves out the electronics' own draw and would under-report. On the
reference hardware the two read 6.2 W and 11.2 W at the same moment.

### Duct model

The device continuously calibrates a physical model of your ducting,
`Q = C x sqrt(dP)`, and this integration surfaces it: `<room> Duct
conductance` per room, plus `Outlet conductance` and `Network leakage` for
the network as a whole.

Conductance is a property of the duct itself - its length, diameter and
bends - so it stays put across profile and mode changes. That's what makes
it useful: a **sustained** downward drift in one room's conductance means
that duct or its valve is slowly fouling up, visible long before airflow
drops enough to notice.

Read it as a trend over weeks, not as a threshold. Individual readings are
noisy: recalibrating alone moves conductance by a few percent and pressure
by rather more, so a single step means nothing on its own.

### Boost control

Boost is modeled as a `fan` entity (per room, plus one "Boost all" for every
room at once) rather than a plain switch, since Home Assistant's fan
platform gets a proper more-info dialog and Tile card - a percentage slider
and a duration picker in one control, instead of three separate rows.

**Turning a boost fan off does not stop ventilation.** The Healthbox always
ventilates every room at a baseline rate determined by its eco/health/intense
profile (the `<room> Profile` select entity, unrelated to boost). "Off" on
a boost fan only means "boost cancelled - back to that normal profile-driven
rate," not "no airflow."

**The percentage slider is rescaled**, not the device's real numbers. The
Healthbox's actual boost level is a percentage of a room's nominal flow
rate, but Home Assistant's fan platform hard-requires a plain 0-100%
domain, so:
- 0% = boost off (`enable: false`) - ventilation continues at the profile rate
- 1-100% = boost on, linearly rescaled onto that room's real range

**That range is per room**, and its top is not always the 200% Renson's own
app offers. A room's ceiling is the higher of 200% and the level the device
itself stores as that room's default - because those defaults are not
always inside the app's range: a kitchen commissioned to French hygro B
regulations stores **270%**, which is its 135 m³/h peak extraction rate on
a 50 m³/h nominal. Held to 200%, Home Assistant could only ever ask that
kitchen for 100 m³/h.

Every room whose default sits inside 10-200% - which is all of them on
hardware seen so far bar that kitchen - keeps exactly the scale it had, so
a percentage already written into an automation still means what it meant.
`Boost all` also keeps the 200% range: it sends one level to every room at
once, and a level above the app's range is only known to be accepted by the
one room that stores it.

Two attributes make the slider readable: `level` is the real, unscaled
level the device received (e.g. `"150%"`), and `level_max` is what 100% on
that particular fan asks for (`"200%"`, or `"270%"` for the kitchen above).

**Duration is a preset picker**, not exact minutes: `5 min`, `10 min`,
`15 min`, `30 min`, `45 min`, `1 hour`, `2 hours`, `4 hours` - a fixed list,
not an arbitrary custom duration (5 minutes is also the shortest boost
Renson's own app offers). Pick one from the fan's preset dropdown; it's
converted to the device's native seconds-based timeout at the boundary.

"Boost all" uses one shared percentage/preset applied to every room
simultaneously when triggered, matching Renson's own app - it is *not*
"trigger every room at its own settings."

**Confirmed on real hardware:** changing the percentage or preset while a
boost fan is already on does not adjust it smoothly in place - it restarts
the boost's countdown from the new full duration. For example: a boost with
279 seconds left, nudged to a new percentage, jumps back to a fresh 900
seconds (or whatever duration is currently set), not 279. This is a device
behavior, not a bug in this integration. Watch the `remaining` attribute
after adjusting the slider mid-boost and you'll see it jump back up - that's
expected. The integration logs an info-level message each time this happens
("Restarting active boost for room(s) ...").

## Dashboard card

The integration ships a Lovelace card that draws the unit and its outlets
the way Renson's own app does: a numbered connection at each collector
port that carries a room, a blanking cap everywhere else, and the unit
centred. Hovering (or clicking, or tabbing to) an outlet opens a panel
with that room's pictogram, name, Home Assistant area, regulatory code,
airflow percentage beside the outlet number, air quality, profile and
boost; clicking opens that room's more-info dialog.

Add it from the card picker - **Edit dashboard** → **Add card** → search
"Renson Healthbox". The integration serves the card itself, so there is
no resource to register by hand, and nothing about it is per-install: it
reads the real topology from the integration, so the same card works on
any unit and in any language.

**After installing or updating this integration, restart Home Assistant
and then hard-refresh your browser before looking for the card.** The
card and the room pictograms are registered with the frontend while the
integration sets up, and the browser only picks the new module up on a
fresh page load - so a card that is "missing" right after an update is
almost always a cached page rather than a failed install.

The only option is `serial`, and only if you have more than one Healthbox:

```yaml
type: custom:healthbox-card
serial: 1234567890   # optional; defaults to the first unit configured
```

Outlets split into several branches are drawn with Renson's dotted
numbering (`1.1`, `1.2`) as a chain running away from the unit, the way
the Renson installer app draws them. An outlet is marked faulty only when
a reported error's association id is exactly one of this unit's port
numbers - `/v1/error` says nothing about what that id identifies, so
anything else is shown against the unit rather than blamed on a room.

## Examples

Entity IDs below assume the default device names - `Healthbox - Global`
for the unit, `Healthbox - <room>` for each room. Adjust the prefix if you have
renamed a device or its entities.

**Boost a room automatically when its humidity spikes** (e.g. a shower):

```yaml
alias: "Boost bathroom when humidity is high"
triggers:
  - trigger: numeric_state
    entity_id: sensor.healthbox_bathroom_humidity
    above: 70
actions:
  - action: fan.turn_on
    target:
      entity_id: fan.healthbox_bathroom_boost
    data:
      percentage: 100
      preset_mode: "30 min"
```

Give the boost a **fixed duration**, as above, rather than stopping it when
the humidity falls back under a threshold. Observed on real hardware: while
a room is boosting, the humidity the unit reports for it drops sharply -
around 45 % in a bathroom that is actually above 80 % - and jumps back to
the real figure about 30 seconds after the boost ends. An automation that
stops the boost on "humidity below X" therefore sees the room as dry, stops
it, sees the humidity again, restarts it, and oscillates on and off every
few minutes for as long as the room is wet.

**Boost every room at once when the whole-house air quality index gets
bad** - a real use for `Boost all`'s single shared level/duration rather
than triggering each room separately:

```yaml
alias: "Boost all rooms on poor whole-house air quality"
triggers:
  - trigger: numeric_state
    entity_id: sensor.healthbox_global_air_quality_index
    above: 60
actions:
  - action: fan.turn_on
    target:
      entity_id: fan.healthbox_global_boost_all
    data:
      percentage: 75
      preset_mode: "1 hour"
```

**Switch a room's ventilation profile by time of day** (requires an
active API key, since profile control needs one - see
[Getting an API key](#getting-an-api-key-optional-but-recommended)):

```yaml
alias: "Bedroom profile: health by day, eco overnight"
triggers:
  - trigger: time
    at: "07:00:00"
  - trigger: time
    at: "22:00:00"
actions:
  - action: select.select_option
    target:
      entity_id: select.healthbox_bedroom_profile
    data:
      option: "{{ 'health' if trigger.now.hour == 7 else 'eco' }}"
```

## Data updates

The integration polls the device every 30 seconds by default via a
`DataUpdateCoordinator`: `/v2/api/data/current` if an API key is active,
otherwise `/v1/api/data/current`. If the device goes offline, affected
entities go unavailable cleanly and recover automatically once it's
reachable again - no restart required.

**The interval is configurable.** **Settings** → **Devices & Services** →
**Renson Healthbox 3** → **Configure**, anywhere between 15 seconds and 10
minutes. The entry reloads itself when you change it.

Pick a shorter one knowingly: a poll is not one request. `data/current`
goes first, since it's the call that decides whether this is a v1 or a v2
poll and which rooms exist; then the rest go out together - the decision
tree, device errors, fan/duct telemetry and Wi-Fi status. **Five requests
per poll**, whatever the room count, against a small embedded unit - and
**four** on a unit attached over Ethernet, which is never asked about its
Wi-Fi after the first poll has established that it has none.

It used to be seven plus one per room - fourteen on a seven-room
installation - because boost was read one room at a time and the decision
settings, Breeze and per-room demand each had their own endpoint. All four
of those are slices of `/v2/decision`, which answers with the lot in one
response, so that is what gets read. Without an API key, boost still comes
from the per-room endpoint, which is the one thing confirmed to work
without one.

The five are issued concurrently but capped, so they overlap without
arriving all at once, and `/renson_core/v2/global` (firmware version, MAC,
IP - things that don't change between two polls) is only re-read every
tenth minute rather than every cycle.

### Units

Renson's own app has a Units screen - m³/h, cfm or l/s for airflow; Pa,
psi or inches of water column for pressure; °C or °F. Home Assistant does
the same thing itself, so this integration does not add a screen for it:

- **All at once**, from your own profile or the system settings
  (**Settings** → **System** → **General**), which set the unit system
  everything follows.
- **One reading at a time**: open the entity, press the gear, and pick
  from **Unit of measurement**. Airflow offers m³/h, ft³/min and l/s (plus
  eight more); pressure offers Pa, psi and inH₂O - Renson's own three -
  plus hPa, bar, mmHg and others; temperature offers °C and °F.

The conversion is Home Assistant's, applied to the reading as it is
displayed and recorded. The device is always read in its own units, so
nothing is written back to it and switching back and forth costs nothing.

## Known limitations

- **The pressures are the ducts' pressures at nominal flow, not live
  readings.** `Duct network pressure`, `Exhaust pressure` and each
  room's `Valve pressure` are evaluated from the device's own calibrated
  duct model rather than read back from it - the same three figures
  Renson's installer app shows, computed from the same conductances (see
  `custom_components/healthbox3/aeraulic.py`). A room throttled down to
  its minimum is not currently seeing its valve pressure; these describe
  the ducts, and move only when the ducts do or when a recommissioning
  rewrites a nominal flow.

  They go unavailable, rather than to zero, on a unit that reports no
  conductances - no API key, or a failed `/v1/device` read.

  `Fan pressure` is a different thing entirely - the fan's own live
  sensor - and is a real measurement.
- **Automatic network discovery is unreliable on some networks.** Setup
  tries a UDP broadcast first, but delivery is commonly blocked by AP
  client isolation, IGMP snooping, or VLAN segmentation - it didn't work at
  all on the author's own network during development. When that happens,
  setup falls through to manual IP entry with no error shown; this is
  expected, not a bug.
- **Automatic reconnection's active network search only applies once an
  entry has connected successfully at least once.** If your Healthbox 3's
  IP is already wrong the very first time you set up the integration,
  there's no running coordinator yet to notice a failure and go looking
  for it. Home Assistant's own passive DHCP discovery can still trigger a
  reconnect independently of that (see
  [Changing the IP address or API key later](#changing-the-ip-address-or-api-key-later)),
  but it depends on Home Assistant actually observing a matching DHCP
  lease event, which isn't instant or guaranteed - use Reconfigure or fix
  the address and retry setup instead if you'd rather not wait.
- **Without an API key**, only basic room/valve data and boost control are
  available - no temperature/humidity/CO2/VOC/air-quality/ventilation-level
  sensors, no ventilation profile control, and none of the demand
  control/minimum ventilation/Breeze/CO2 threshold/silent schedule
  entities. This is a limitation of the device's v1 API, not of this
  integration.
- **API keys expire** after a multi-year period set by Renson, with no way
  for the device (or this integration) to detect the expiry date in
  advance. See [Getting an API key](#getting-an-api-key-optional-but-recommended)
  above.
- **The silent schedule's start/stop times apply to every day of the week
  identically - there is no per-day schedule.** The device's API does
  support a genuinely different start/stop pair for each weekday (this is
  what Renson's own app lets you configure), but this integration only
  ever reads and writes a single shared pair, matching how the app
  presents the common case. If you already have different per-day times
  set via the app, changing the `Silent start time` or `Silent stop time`
  entity **once** in Home Assistant overwrites all seven days to match
  that one shared pair - your existing per-day customization is not
  preserved. If you rely on different silent hours per day, don't use
  these two time entities.
- **Device-reported errors can't be cleared from Home Assistant.** The
  device only exposes a bulk "clear everything" action, with no way to
  acknowledge a single error - wiring that up to a repair issue's "Fix"
  button would risk dismissing unrelated errors alongside the one you
  meant to act on. Use the Renson app or the device itself to acknowledge
  or resolve an error; the repair issue and the `Device errors` sensor
  both disappear/update automatically once the device stops reporting it,
  no Home Assistant-side action needed either way.
- **A device error's title and `category` come from Renson's own error
  catalogue, but have never been seen against a real fault.** The
  sixteen codes Renson documents each raise a repair issue titled with
  Renson's own one-line description of that fault, in Renson's own
  translation - "The fan cannot be controlled", not "Healthbox reported
  a critical error". The catalogue is in
  `docs/renson-error-catalogue.json` and agrees across three independent
  sources (Renson's public help centre, the error index in their
  consumer app, and the catalogue shipped with Renson Installer 5.1.1).

  What has never happened is a real device error: `/v1/error` has only
  ever returned empty on real hardware, so none of this has been checked
  against a populated response. A code outside the sixteen still raises
  an issue, titled generically. The raw code, the device's own
  description and the timestamp are always shown alongside either way.

  Renson's per-code troubleshooting steps are deliberately not
  reproduced - that is pages of their own documentation, and their app
  is where it belongs.
- **The AQI `qualification` band (and the `AQI level` sensors showing that
  same band as their state) isn't necessarily comparable across rooms, or
  between a room and the whole-house value.** Per Renson's own guidance,
  each air quality index is built from whatever sensors that particular
  room has, so two rooms with different sensor types aren't strictly 1:1
  comparable even at the same numeric value. The whole-house AQI sensor is
  a separate aggregation, not necessarily equal to the value of whichever
  room its `main_pollutant`/`room` attributes currently point at - those
  only indicate the current greatest influence, not equality.

## Troubleshooting

**Start here: Settings → System → Repairs → ⋮ → System information.** This
integration adds a row there with what it can see of the device right now -
whether it answers at all, its firmware version, whether privileged (v2)
access is active, how often it is being polled, whether the last poll
worked, and how many rooms came back. That page carries nothing
identifying, so it is safe to screenshot into a forum thread.

For the full picture, use **Download diagnostics**, which redacts the
identifying fields but is a file you attach deliberately rather than a
screen you show. Where you press it decides what you get: on a **room's
device**, that room alone - its readings, boost, boost ceiling and CO2
demand; on the **unit's device**, what describes the appliance as a whole;
on the **integration entry**, every endpoint's parsed response for every
room at once.

**Setup fails with "Failed to connect to the device."** Confirm the IP is
reachable from Home Assistant (not just from your phone/laptop - a VLAN or
firewall rule can block one but not the other), and that nothing else
(e.g. the Renson app open elsewhere) is blocking the connection. This
integration only talks over your local network; it never needs internet
access to the device itself.

**Setup or Reconfigure fails with "The API key was rejected."** Double
check the key against the device's serial and warranty number (both
retrievable via `curl http://<device-ip>/v1/api/data/current` - see
[Getting an API key](#getting-an-api-key-optional-but-recommended)). If it
was working before and suddenly isn't, see the expiry note above - keys
aren't renewable in place, you'd need a new one from Renson.

**A room's CO2 sensor shows "unavailable."** Confirmed on real hardware:
some CO2 sensors report an empty reading (not zero, genuinely no data)
until they've warmed up after a device restart. This shows as
`unavailable`, not a stale/wrong value, and should resolve on its own once
the sensor starts reporting.

**A boost fan's `remaining` attribute jumped back up after I only changed
the level or duration.** Not a bug - confirmed on real hardware, changing
a boost's percentage or preset while it's already running restarts its
countdown from the new full duration rather than adjusting smoothly in
place. See [Boost control](#boost-control) for the full explanation.

**Settings > Repairs shows a "Healthbox reported a ... error" issue.** This
is the device itself reporting a fault (e.g. a sensor problem), surfaced
as-is - not something this integration detected or can diagnose further.
See [Known limitations](#known-limitations) above for why it can't be
cleared from Home Assistant.

**Entities disappeared after previously working** (any entity that
requires an active API key - see [Known limitations](#known-limitations)
for the full list: sensors beyond basic room/valve data, ventilation
profile control, and the demand control/minimum ventilation/Breeze/CO2
threshold/silent schedule entities). Check Settings → Devices & Services
for a "reauthenticate" prompt on this integration - this is the expected
result of an API key expiring or being revoked, not an error. Boost
control keeps working in the meantime; reauthenticating with a new key
restores the rest.

## Translations

English, Dutch, and French are available (Renson is a Belgian
manufacturer). They are not equally trustworthy, and the difference is
worth knowing before you rely on a label:

- **Dutch** has been reviewed by a native speaker.
- **French** has not, but its vocabulary has been checked against the
  wording of Renson's own French app - the terms a user already reads on
  their phone. The parts with no counterpart in the app stay best-effort.

Corrections are very welcome via PR.

## Development

Tests use
[pytest-homeassistant-custom-component](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component)
and real JSON fixtures captured from a physical device (see
`docs/fixtures/`):

```
pip install -r requirements_test.txt
pytest
```

This integration satisfies every Bronze/Silver/Gold/Platinum rule of the
Home Assistant [Integration Quality
Scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
that applies to a custom (non-core) integration - the two mechanisms
core itself uses to verify a subset of these (`.strict-typing`, the
`brands` repository) have no equivalent for custom integrations, so this
is self-assessed rather than centrally verified. See
`custom_components/healthbox3/quality_scale.yaml` for the rule-by-rule
reasoning, including type-checking enforced in CI (see the mypy badge
above).

See [CONTRIBUTING.md](CONTRIBUTING.md) for the versioning scheme and
release process, and [CHANGELOG.md](CHANGELOG.md) for release history.

## This fork

This repository is a fork of
[TrojanHorsePower/ha-healthbox3](https://github.com/TrojanHorsePower/ha-healthbox3),
which is where the integration comes from and where everything up to and
including **0.3.3** was built - the config and discovery flows, the API
client, boost and profile control, the demand-control and Silent
settings, the quality-scale work. That groundwork is not restated below;
this section is only what has been added here since, and it is a summary
of [CHANGELOG.md](CHANGELOG.md)'s `[Unreleased]` section, which has the
detail and the reasoning.

**A lot more of the device is read.** Upstream stops at the rooms and
their boost status. This fork also reads `/v1/device` and
`/renson_core/v2/global`, which brings whole-device and fan power, an
`Energy` sensor wired straight into the Energy dashboard, fan speed,
voltage and pressures, the device's own calibrated duct model (per-room
valve pressure and conductance, network leakage), absolute airflow in
m³/h beside the existing percentage, Wi-Fi status, connection type, the
firmware version and MAC on the device entry itself, and each room's
valve port, regulatory code and Renson pictogram.

**Each ventilated room is its own device**, linked to the unit, instead
of every entity sitting on one. That is what makes areas usable: Home
Assistant assigns areas per device, so a room's sensors can be placed in
that room's area in one action rather than one entity at a time. Rooms
added on the device afterwards appear without a reload, and the device of
a room that no longer exists can be deleted.

**There is a dashboard card**, drawing the unit and its outlets the way
Renson's own app does, with each room's readings on hover - see
[Dashboard card](#dashboard-card). It uses Renson's own artwork and
pictograms, and the integration serves it, so there is no resource to
register.

**Polling is lighter and configurable.** A poll fans its endpoints out
concurrently instead of walking them one at a time, caps how many reach
the device at once, and stops re-reading values that do not change
between polls. The interval is a per-entry option rather than a constant.

**There is a system health page**, so "is it answering, on what firmware,
with what access, how often, did the last poll work" is one screen in
Settings rather than a diagnostics download - and one that carries nothing
identifying, so it can be screenshotted into a thread as-is. See
[Troubleshooting](#troubleshooting).

**Six bugs are fixed**, four of them silent: a correct API key reported
as rejected while the device was still validating it; the room
pictograms never rendering at all, because the icon name addressed a set
that does not exist; the hover panel escaping the card on browsers
without CSS anchor positioning; an unparseable silent-schedule time
taking both time entities out of the UI entirely; a deprecation warning
naming this integration in the log on every startup, heading for a hard
break in Home Assistant 2027.8; and diagnostics publishing the device's
MAC address and IP in clear.

The French and Dutch translations were also re-checked against the
wording of Renson's own apps, and the air quality bands now carry
Renson's names.

Upstream is not obsolete, and none of this has been sent back to it. If
you want the version that is in the HACS default store and is maintained
by its author, use upstream. Use this one if you want the above.
