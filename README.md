# Gira One for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Home Assistant 2026.11+](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-18BCF2.svg)](https://www.home-assistant.io/)
[![Tests](https://github.com/makurix/ha-gira-one/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/makurix/ha-gira-one/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/makurix/ha-gira-one/blob/main/LICENSE)

**Control your Gira One home from Home Assistant: lights, Philips Hue, shutters, blinds, heating and scenes. Local, without a cloud account, and with live updates from the wall switch.**

![Home Assistant dashboard with Gira One lights, a Hue lamp, a venetian blind, heating, scenes and humidity](docs/images/dashboard.png)

*Example dashboard with this integration and invented demo devices on a simulated Gira server.*

[![Open HACS in your Home Assistant and add this repository.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=makurix&repository=ha-gira-one&category=integration)

[Installation](#installation) · [Supported devices](#supported-devices) · [Comparison](#comparison) · [Troubleshooting](#troubleshooting)

## Why this integration

- **Live updates.** The Gira One Server reports changes to Home Assistant itself. Press a wall switch, and your dashboard and automations follow.
- **Philips Hue included.** Hue lamps from your Gira project work with brightness, color and color temperature.
- **Rooms are ready.** New devices are placed in the rooms of your Gira project. Rooms you choose in Home Assistant stay as they are.
- **Heating that fits your project.** Temperature limits and steps come from your Gira project, and Home Assistant offers only modes that can actually be set.
- **Honest during outages.** If the server stops responding, its devices show as unavailable and return on their own.
- **Set up in the user interface.** No YAML. The dialogs are available in English and German.

## Requirements

- A **Gira One Server** on your home network. The Gira X1 and HomeServer have not been tested.
- A **user account** on that server with access to the devices you want to control.
- **Home Assistant 2026.11** or newer.
- **Home Assistant reachable over HTTPS** from the Gira One Server.

> [!IMPORTANT]
> Check HTTPS first, because setup fails without it. Gira sends its updates only to `https://` addresses. An address inside your home network is enough, so Home Assistant does not have to be reachable from the internet. A certificate from a public authority such as Let's Encrypt is the safe choice. Self-signed certificates have not been verified.

## Installation

### 1. Install with HACS

You need [HACS](https://hacs.xyz/) in your Home Assistant.

1. Select the button below. Or open HACS, choose **Custom repositories** in the three-dot menu, and add `https://github.com/makurix/ha-gira-one` with the type **Integration**.
2. Download **Gira One**.
3. Restart Home Assistant.

[![Open HACS in your Home Assistant and add this repository.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=makurix&repository=ha-gira-one&category=integration)

<details>
<summary>Install without HACS</summary>

Copy the folder `custom_components/gira_one` into the `custom_components` folder of your Home Assistant configuration, then restart Home Assistant.

</details>

### 2. Connect your Gira One Server

[![Add Gira One to your Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gira_one)

1. Select the button above. Or open **Settings → Devices & services → Add integration** and search for **Gira One**.
2. Enter the server's IP address and the username and password of your Gira account.
3. Check the detected HTTPS address. If Gira needs a different one, enter it under **Manual callback base URL**, for example `https://ha.example.org:8123`.
4. Submit. Gira tests the connection back to Home Assistant, and your devices appear.

### Switching from another version

Coming from `tbsv/ha-gira-one` or `TheLuBu/ha-gira-one`? Your devices, entities and automations can stay:

1. Create a backup of Home Assistant.
2. Remove the old repository in HACS, but **keep the Gira One entry** under **Devices & services**.
3. Install this version as described in step 1 above. You do not need to connect the server again.

## Supported devices

| In your Gira project | In Home Assistant | What you can do |
|---|---|---|
| Switches | Switch | Turn on and off |
| Lights and dimmers | Light | Turn on and off, brightness, tunable white, RGB and RGBW color |
| Philips Hue lamps | Light | Turn on and off, brightness, color, color temperature |
| Roller shutters and venetian blinds | Cover | Open, close, stop, position, slat angle |
| Heating and cooling, fan coil units, sauna | Climate | Target temperature and presets (comfort, night, standby, protection), on and off where supported |
| Room temperatures | Sensor | Current and target temperature, with long-term statistics |
| Scenes | Scene | Activate |
| Trigger functions | Button | Run the configured action |
| Numeric status values, such as humidity | Sensor | Read values, with long-term statistics for humidity |
| Binary status values | Binary sensor | Read the state |
| Gira audio and Sonos | Media player | Play, pause, volume, mute, change track |

What a device offers depends on its configuration in the Gira project. Cameras, the weather station, press-and-hold functions and threshold settings are not supported yet.

The [technical background](docs/HOW_IT_WORKS.md) lists all function types and explains heating modes, icons and scenes.

## Project status

> [!NOTE]
> There is no numbered release yet. HACS installs the current state of the `main` branch.

- **Tested in a real home** on 29 December 2026 with a Gira One Server: dimmers, Hue lamps, shutters and blinds, heating, scenes, humidity, a Home Assistant restart and a server outage.
- **Reorganized since then.** The code was restructured after that test. The current version passes the automated tests but has not been rechecked on real devices.
- **Not part of that test:** plain switches, tunable white and RGB lights, fan coil units, sauna, trigger buttons, binary status values and audio.
- **Tested on every change.** Automated tests run against a simulated Gira server with API v2 and v3, including a complete setup in Home Assistant.

## Comparison

This project is a fork and builds on the work of [tbsv](https://github.com/tbsv/ha-gira-one) and [TheLuBu](https://github.com/TheLuBu/ha-gira-one). Thank you both!

| | tbsv 1.0.5 | TheLuBu 1.2.0-beta.2 | This version |
|---|:---:|:---:|:---:|
| Switches, lights, covers, heating | ✅ | ✅ | ✅ |
| Gira API v3, with v2 as fallback | – | ✅ | ✅ |
| Scenes, trigger buttons, status values, audio | – | ✅ | ✅ |
| Philips Hue lamps | – | – | ✅ |
| Heating limits and steps from the Gira project | – | – | ✅ |
| Humidity with long-term statistics | – | – | ✅ |
| Devices shown as unavailable during a server outage | – | – | ✅ |
| Change the server address under **Reconfigure** | – | – | ✅ |
| Notice when Gira stops reporting changes | – | – | ✅ |

*Based on the source code of all three projects on 29 December 2026.*

## Troubleshooting

<details>
<summary><b>Setup says that no HTTPS address was found</b></summary>

Home Assistant must already be reachable over HTTPS, directly or through a reverse proxy. Enter that address under **Manual callback base URL**. For an existing entry, open its menu under **Settings → Devices & services** and select **Reconfigure**.

</details>

<details>
<summary><b>Changes made at the wall switch do not appear in Home Assistant</b></summary>

The Gira One Server cannot reach Home Assistant. Check that:

- the HTTPS address works inside your home network and its certificate is valid,
- a reverse proxy, if you use one, forwards requests to Home Assistant,
- no firewall blocks connections from the Gira One Server to Home Assistant.

With API v3, states are still refreshed every five minutes. If Gira stops reporting changes, a notice appears under **Settings → System → Repairs**.

</details>

<details>
<summary><b>All Gira devices are unavailable</b></summary>

The Gira One Server does not respond. Check its power, network and address. The devices return on their own once the server answers.

</details>

<details>
<summary><b>The Gira One Server has a new address</b></summary>

Open the menu of the Gira One entry, select **Reconfigure** and enter the new address. Devices, entities and automations are kept. Home Assistant first checks that most known devices exist at the new address and otherwise changes nothing. Add a different server as a new entry instead.

</details>

<details>
<summary><b>The username or password is rejected</b></summary>

Check both for typing errors. Some Gira user roles cannot register new API clients.

If the user was renamed or deleted later, Home Assistant asks for new credentials. After a password change alone, the connection keeps working.

</details>

<details>
<summary><b>The Gira One Server is locked</b></summary>

The server is being configured in the Gira Project Assistant or is locked for another reason. Wait until that is finished and try again.

</details>

<details>
<summary><b>Restart the Gira One Server from Home Assistant</b></summary>

Open **Settings → Devices & services → Gira One → Configure** and enter the device key (**Anlagenschlüssel**) of the device website. After the login check you can request a restart, or leave the box unchecked to finish.

The key is not stored, and the login is discarded after two minutes at most. The integration accepts the server's self-signed certificate without verifying its identity. This function uses the device website of firmware 4.0.465.0 and can stop working after a firmware update.

To log verified logins and accepted restarts, set `custom_components.gira_one.config_flow` to `info` under `logger.logs`.

</details>

## Help and contributing

Found a bug or missing a device? [Open an issue](https://github.com/makurix/ha-gira-one/issues) and attach the diagnostics file from the menu of the Gira One entry. From your Gira system it contains only the server model, firmware, API version, function counts and the time of the last successful request. Home Assistant adds general details about your installation.

Pull requests are welcome.

- [Contribution guidelines](CONTRIBUTING.md)
- [Local development and simulator](docs/DEVELOPMENT.md)
- [Technical background](docs/HOW_IT_WORKS.md)
- [Changelog](CHANGELOG.md)

If this integration helps you, a ⭐ makes it easier for other Gira One owners to find.

## License and trademarks

Released under the [MIT license](LICENSE). This is a community project and is not affiliated with, endorsed or supported by Gira. Gira® and the Gira logo are trademarks of Gira Giersiepen GmbH & Co. KG. See the [notice on brand assets](NOTICE.md).
