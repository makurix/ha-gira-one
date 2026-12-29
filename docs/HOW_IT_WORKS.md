# How the integration works

Technical background for the [README](../README.md).

## Supported Gira function types

All types start with `de.gira.schema.functions.`.

| Gira function type | Home Assistant platform |
|---|---|
| `Switch` | Switch |
| `KNX.Light`, `ColoredLight`, `TunableLight`, `Hue.Light` | Light |
| `Covering` | Cover |
| `KNX.HeatingCooling`, `KNX.FanCoil`, `SaunaHeating` | Climate, plus temperature sensors |
| `Scene`, `FunctionScene` | Scene |
| `Trigger` | Button |
| `NumericFloatStatus` | Sensor |
| `BinaryStatus` | Binary sensor |
| `Audio`, `Sonos.Audio` | Media player |

A function only appears if its project configuration provides the data points
the platform needs. The [firmware 4.0 support matrix](FIRMWARE_4_CHANNELS.md)
lists the channel contracts and platform limits.

## Connection and API versions

The integration follows the [Gira IoT REST API v3 specification](https://partner.gira.de/data3/Gira_IoT_REST_API_v3_DE.pdf)
and falls back to [v2](https://partner.gira.de/data3/Gira_IoT_REST_API_v2_DE.pdf) when the v3 endpoint is unavailable (HTTP 404).

- The API version is detected during initial configuration, integration setup/reload and removal. Existing config entries, client IDs and entity unique IDs are preserved.
- v3 callback registration enables `batchEvents`; every event in a callback batch is processed. v2 registration omits that option.
- Registration tests both HTTPS callback routes. HA retries setup if the return path is unavailable. After a Gira startup, HA refreshes readable states. UI and project change events, a Gira startup and a five-minute interval check the configuration UID. The entry reloads only when that UID has changed.
- An unreadable data point is skipped during reconciliation. If Gira reports no supported functions at all, existing devices are kept.
- Download diagnostics from the integration entry to see the server model, firmware, API version, function counts and time of the last successful request.
- Gira scenes appear under their function device when the server supplies a scene number and writable recall datapoint. Each activation sends the published number once.
- A scene deleted in Gira is removed from Home Assistant at the next start or project change, provided Gira delivered the function's complete scene list.
- Lights offer only what the Gira project allows to be written. RGB and RGBW lights without a writable brightness are dimmed through their color values.
- Known limit: Home Assistant always shows a brightness slider for tunable white lights. If the Gira project has no writable brightness for such a light, the slider has no effect.
- v3 can suppress value callbacks after an event storm. A read-only reconciliation every five minutes recovers current states while callbacks are missing. It does not reset the server's protection or recover intermediate events.
- HTTP 429 starts a five-second request cooldown. Commands are not automatically replayed. An invalid-token response reloads the entry once, which registers the client again with the stored credentials. Reauthentication starts only if that fails. Access denied to an individual UID does neither.
- When the server does not respond, a second check about ten seconds later decides whether all entities become unavailable. Home Assistant then checks about every 30 seconds and refreshes readable states when the server is back. On an idle installation the five-minute check notices the outage.
- If the startup event after a server restart is lost, the five-minute interval confirms readiness on v3 and v2. v2 has no other regular state refresh.
- Functions with several readable data points are read in one request. If the server does not answer a channel completely that way, its data points are read one by one.
- An HTTPS address inside the home network takes precedence for callbacks. If Gira cannot reach it, the external address is tried.
- If states keep changing without any callback, a notice appears under **Settings → System → Repairs**.
- Callbacks that arrive while the entry is loading are answered with HTTP 503. Gira would unregister the client after a 404.

## Heating and cooling

Without an on/off data point, Gira alone decides between heating and cooling. Home
Assistant then offers only the mode Gira last reported. Automations and scenes that
set the other mode fail, so set the target temperature or preset instead. Target
temperatures outside the range from the GPA project are rejected.

## Gira icons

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

## Scene discovery

`FunctionScene` and legacy `SceneSet` recall through `Execute`. Legacy
`SceneControl` recalls through `Scene`. Only a writable recall point is used.
HA never sends a teach command. v3 supplies scene names and numbers in
`scenes`. When that list is missing or empty, a configured GPA `Scene`
parameter can supply the number (also on v2). A function without either
source is skipped. Renaming a scene preserves its identity as long as its
function UID and scene number are stable.

See the [REST API channel definitions, sections 5.2 and 10](https://partner.gira.de/data3/Gira_IoT_REST_API_v3_DE.pdf)
and [GPA project interface, scene parameters](https://partner.gira.com/data3/GPA_Project_Interface_Documentation.pdf).
