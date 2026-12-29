# Gira One Integration for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/v/release/makurix/ha-gira-one?display_name=tag&sort=semver)](https://github.com/makurix/ha-gira-one/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Validate](https://github.com/makurix/ha-gira-one/actions/workflows/validate.yml/badge.svg)](https://github.com/makurix/ha-gira-one/actions/workflows/validate.yml)

This integration connects Home Assistant to a **Gira One Server** via its local REST API. It is based on the [Gira IoT REST API v3 specification](https://partner.gira.de/data3/Gira_IoT_REST_API_v3_DE.pdf), with automatic fallback to [v2](https://partner.gira.de/data3/Gira_IoT_REST_API_v2_DE.pdf) when the v3 endpoint is unavailable (HTTP 404).
It exposes lights, covers, and room thermostats as native Home Assistant entities and receives real-time status updates via callbacks (Local Push), so state changes made at the physical switch or in the Gira app are immediately reflected in Home Assistant.

> [!IMPORTANT]
> **Home Assistant must be reachable from the Gira One Server via an HTTPS URL.** The Gira One Server pushes state updates back to Home Assistant via HTTP callbacks and explicitly rejects non-HTTPS targets. Either an *internal* or an *external* URL works, as long as it uses `https://` and the Gira Server can reach it on the network. Setup shows the detected address and lets you enter an HTTPS callback base URL for this Gira server.

> [!NOTE]
> **Status:** This fork has no published release yet. Its changes are tested against a simulated Gira server only; the test on real devices is still pending. Until the first release, HACS installs the current state of the `main` branch.

## What this fork improves

This is a fork of [TheLuBu/ha-gira-one](https://github.com/TheLuBu/ha-gira-one), which added API v3 support to the original [tbsv/ha-gira-one](https://github.com/tbsv/ha-gira-one). On top of that, this version adds:

- **Philips Hue lights** from the Gira project, with brightness, color and color temperature.
- **Heating:** only modes that can actually be set, plus the temperature range and step from the Gira project.
- **Lights and covers:** changing a color keeps the brightness, and covers no longer stay stuck in "opening" or "closing".
- **Rooms and humidity:** every device gets its Gira room, and humidity readings get long-term statistics.
- **Outages:** entities become unavailable while the server does not respond and return on their own.
- **Server address:** can be changed without setting up the integration again.
- **Fewer requests:** devices with several values are read in one request where the server supports it.
- **More reliable states:** a value Gira has just reported is no longer overwritten by an older read, and failed reads at startup are repeated after ten seconds.

## API v3 compatibility

- The API version is detected during initial configuration, integration setup/reload and removal. Existing config entries, client IDs and entity unique IDs are preserved.
- v3 callback registration enables `batchEvents`; every event in a callback batch is processed. v2 registration omits that option.
- Registration tests both HTTPS callback routes. HA retries setup if the return path is unavailable. After a Gira startup, HA refreshes readable states. UI and project change events, a Gira startup and a five-minute interval check the configuration UID. The entry reloads only when that UID has changed.
- An unreadable data point is skipped during reconciliation. If Gira reports no supported functions at all, existing devices are kept.
- Download diagnostics from the integration entry to see the server model, firmware, API version, function counts and time of the last successful request.
- Gira scenes appear under their function device when the server supplies a scene number and writable recall datapoint. Each activation sends the published number once.
- v3 can suppress value callbacks after an event storm. A read-only reconciliation every five minutes recovers current states while callbacks are missing. It does not reset the server's protection or recover intermediate events.
- HTTP 429 starts a five-second request cooldown. Commands are not automatically replayed. An invalid-token response reloads the entry once, which registers the client again with the stored credentials. Reauthentication starts only if that fails. Access denied to an individual UID does neither.
- When the server does not respond, a second check about ten seconds later decides whether all entities become unavailable. Home Assistant then checks about every 30 seconds and refreshes readable states when the server is back. On an idle installation the five-minute check notices the outage.
- If the startup event after a server restart is lost, the five-minute interval confirms readiness on v3 and v2. v2 has no other regular state refresh.
- Functions with several readable data points are read in one request. If the server does not answer a channel completely that way, its data points are read one by one.
- An HTTPS address inside the home network takes precedence for callbacks. If Gira cannot reach it, the external address is tried.
- If states keep changing without any callback, a notice appears under **Settings → System → Repairs**.
- Callbacks that arrive while the entry is loading are answered with HTTP 503. Gira would unregister the client after a 404.

See [Local development](docs/DEVELOPMENT.md) for the reproducible HA runtime, HTTPS simulator, tests and the hardware checks still required before release.

See the [firmware 4.0 support matrix](docs/FIRMWARE_4_CHANNELS.md) for the channel contracts, fixture coverage and platform limits.

## Features

| Platform | Capabilities |
|---|---|
| **Button** | Execute the configured Trigger or Trigger2 action |
| **Binary sensor** | Generic read-only BinaryStatus |
| **Media player** | Gira Audio and Sonos.Audio playback, volume, optional mute, track navigation and track/playlist metadata. Playlist selection and cover art are outside the current scope. |
| **Switch** | On/off |
| **Light** | On/off, brightness (dimming), color temperature (tunable white), RGB/W color, Philips Hue lights from the GPA project |
| **Cover** | Open, close, stop, set position, set tilt (slat) position — for roller shutters and venetian blinds |
| **Climate** | Current temperature, target temperature, the heating or cooling mode reported by Gira, off if the controller supports it, preset modes (Comfort, Eco/Night, Away/Standby, Protection), temperature range and step from the GPA project |
| **Scene** | Activate a numbered Gira scene |
| **Sensor** | Current and target temperature per climate function, plus read-only NumericFloatStatus with a unit when supplied by the project. Percentages named "feucht…" or "humid…" are classified as humidity with long-term statistics |

### Supported Gira function types

Behind the scenes, the following Gira function types are mapped automatically:

- `de.gira.schema.functions.Switch` → Switch
- `de.gira.schema.functions.KNX.Light` → Light
- `de.gira.schema.functions.ColoredLight` → Light
- `de.gira.schema.functions.TunableLight` → Light
- `de.gira.schema.functions.Hue.Light` → Light
- `de.gira.schema.functions.Covering` → Cover
- `de.gira.schema.functions.KNX.HeatingCooling` → Climate
- `de.gira.schema.functions.KNX.FanCoil` → Climate
- `de.gira.schema.functions.SaunaHeating` → Climate

### Heating and cooling

Without an on/off data point, Gira alone decides between heating and cooling. Home
Assistant then offers only the mode Gira last reported. Automations and scenes that
set the other mode fail, so set the target temperature or preset instead. Target
temperatures outside the range from the GPA project are rejected.

### Gira icons

Switches with a radiator (11), plug (15) or musical note (72) use corresponding
on/off icons in Home Assistant. Scenes also recognize the crescent moon (3),
star (4) and heart (76). These are entity defaults and HA icon customizations
take precedence. Other IDs, including `-1`, and v2 entries without an icon
use the platform defaults. Covers, lights and climate entities retain HA's
state-aware presentation. Location names suggest HA areas for new devices. Devices
without an area receive theirs once after the update; areas chosen in HA stay
unchanged. Gira trade and
location icons are project metadata, while HA areas are user-managed and may
be shared by multiple integrations.

The numbers come from the [GPA project interface pictogram table, page 15](https://partner.gira.com/data3/GPA-Projektschnittstelle_Dokumentation.pdf#page=15).

### Scene discovery

`FunctionScene` and legacy `SceneSet` recall through `Execute`. Legacy
`SceneControl` recalls through `Scene`. Only a writable recall point is used.
HA never sends a teach command. v3 supplies scene names and numbers in
`scenes`. When that list is missing or empty, a configured GPA `Scene`
parameter can supply the number (also on v2). A function without either
source is skipped. Renaming a scene preserves its identity as long as its
function UID and scene number are stable.

See the [REST API channel definitions, sections 5.2 and 10](https://partner.gira.de/data3/Gira_IoT_REST_API_v3_DE.pdf)
and [GPA project interface, scene parameters](https://partner.gira.com/data3/GPA_Project_Interface_Documentation.pdf).

## Prerequisites

1. A **Gira One Server** accessible on your local network.
2. A **user account** on the Gira One Server with permissions to control the target devices.
3. **Home Assistant reachable via an HTTPS URL** that the Gira One Server can hit (internal or external — see important note above).
4. **Home Assistant 2026.11 or newer.**

## Installation

### Via HACS (recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=makurix&repository=ha-gira-one&category=integration)

1. Make sure [HACS](https://hacs.xyz/) is installed.
2. Click the badge above (or in HACS → *Integrations*, click the three-dot menu → *Custom repositories* and add this repository URL with *Integration* as category).
3. Install **Gira One** and restart Home Assistant.

### Manual

1. Copy the `custom_components/gira_one` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Configuration

After installation, add the integration via the UI:

1. Go to **Settings → Devices & Services**.
2. Click **+ Add Integration** and search for *Gira One*.
3. Enter:
   - **Host**: IP address or hostname of your Gira One Server.
   - **Username** / **Password**: A Gira One user account with sufficient permissions.
4. Check the detected Home Assistant HTTPS address. Leave **Manual callback base URL** empty to follow Home Assistant's URL selection, or enter the HTTPS origin reachable from Gira (for example, `https://ha.example.org:8123`). The integration appends both callback paths.
5. Submit. Gira tests the callback connection during registration.

Compatible devices will be added automatically and grouped by room (using the Gira project's location names as suggested areas).

### Check the device key or restart the server

Open **Settings → Devices & services → Gira One → Configure** and enter the
device website's **Anlagenschlüssel**. The integration checks the login over
HTTPS and keeps the authenticated session in memory for up to two minutes.
It does not store the key. As with the existing Gira connection, the integration
accepts the server's self-signed certificate without verifying its identity.

To finish after checking the login, leave the restart box unchecked. To request
a restart, select **Restart the Gira One Server now** on the second screen and
confirm. Closing the dialog also ends the session. This uses the device website
protocol from firmware 4.0.465.0, which can change with firmware updates.

To see verified logins and accepted restart requests in the Home Assistant log,
set `custom_components.gira_one.config_flow` to `info` under `logger.logs`.
The dialog logs fixed outcome messages without credentials or session data.

## Troubleshooting

**Setup fails with "Cannot determine an HTTPS URL".**
For an existing Gira One entry, open its menu under **Settings → Devices & services** and select **Reconfigure**. Enter a reachable HTTPS base URL, or clear the override to resume automatic selection. Home Assistant must already serve HTTPS directly or through a reachable reverse proxy.

**The Gira One Server has a new address.**
Open the entry's menu under **Settings → Devices & services**, select **Reconfigure** and enter the new address. Devices, entities and automations are kept. Home Assistant first checks that most known devices exist at the new address and otherwise changes nothing. Add a different server as a new entry instead.

**All Gira entities are unavailable.**
The Gira One Server does not respond. Check its power, network and address. The entities return on their own once the server answers. Until then, Home Assistant skips actions for unavailable entities.

**Setup fails with "invalid_auth".**
Double-check the Gira One username and password. Note that some Gira user roles cannot register new API clients.

**Setup fails with "device_locked" (HTTP 423).**
The Gira One Server is currently being configured from the Gira project planner or is otherwise locked. Wait until the lock is released and retry.

**State changes from the Gira side don't show up in Home Assistant.**
The Gira Server cannot reach Home Assistant on the callback URL. Verify:
- The Home Assistant URL that Gira uses (internal or external) uses HTTPS with a certificate trusted by the Gira Server.
- Port forwarding / reverse proxy passes through to Home Assistant.
- No firewall rule is blocking outbound HTTPS from the Gira Server to Home Assistant.

**User or password changed on the Gira side.**
A changed password alone keeps the existing token valid. If the user was renamed or deleted, the token becomes invalid. The integration then registers again with the stored credentials. If Gira rejects them, a notification in Home Assistant prompts for new ones.

## Support & Contribution

This is a community-developed integration and is **not officially supported by Gira**.

If you encounter bugs or have feature requests, please open an issue on GitHub. Pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## Trademarks

Gira® and the Gira logo are trademarks of Gira Giersiepen GmbH & Co. KG.
This project is not affiliated with or endorsed by Gira. See [NOTICE.md](NOTICE.md)
for details on the brand assets included in this repository.
