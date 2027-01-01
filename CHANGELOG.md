# Changelog

## [1.1.0-beta.2](https://github.com/makurix/ha-gira-one/compare/v1.3.0...v1.1.0-beta.2) (2027-01-01)


### Features

* discover and recall numbered Gira scenes ([#4](https://github.com/makurix/ha-gira-one/issues/4)) ([750f394](https://github.com/makurix/ha-gira-one/commit/750f3947f8a0e17390a50c232a143ca404a110db))
* expose audio and status entities and surface rejected writes ([#14](https://github.com/makurix/ha-gira-one/issues/14), [#18](https://github.com/makurix/ha-gira-one/issues/18)-20) ([2732dc6](https://github.com/makurix/ha-gira-one/commit/2732dc62eadc5ab7574c2d877f7bd5008e665ed3))
* expose configured Gira trigger buttons ([#7](https://github.com/makurix/ha-gira-one/issues/7)) ([fb5afe2](https://github.com/makurix/ha-gira-one/commit/fb5afe2ddb1222dc3f4b9bf2360c294cfb67e70b))
* read states in fewer requests and keep callbacks in the home network ([1f2c1b4](https://github.com/makurix/ha-gira-one/commit/1f2c1b4efc125ff0c59b47a26f2b1be45827d911))
* read states in fewer requests and keep callbacks in the home network ([a769444](https://github.com/makurix/ha-gira-one/commit/a769444cb00e437b4d68c583b5d7b9f6023015a3))
* show server outages and allow changing the server address ([d9ef4bd](https://github.com/makurix/ha-gira-one/commit/d9ef4bd62ce385cc8e29f66709ddeab3590adb41))
* show server outages and allow changing the server address ([933c2b4](https://github.com/makurix/ha-gira-one/commit/933c2b4ac0e433cf38577ac0d120db7304d13e83))
* show the detected callback URL and allow a per-entry override ([3c04e47](https://github.com/makurix/ha-gira-one/commit/3c04e47123179ee04e417eb9a0abc8804c414363))
* support Gira REST API v3 with v2 fallback ([f6ca7bb](https://github.com/makurix/ha-gira-one/commit/f6ca7bb34124d96d4cb97be808467fc17c15390d))
* support Philips Hue lights from the Gira project ([5875555](https://github.com/makurix/ha-gira-one/commit/5875555bf797252740f74b257b5de4ad084e4029))
* support Philips Hue lights from the Gira project ([ef353da](https://github.com/makurix/ha-gira-one/commit/ef353dab0aca7b560039b863113408feb41708fd))
* use verified GPA pictograms for switches and scenes ([#5](https://github.com/makurix/ha-gira-one/issues/5)) ([3d904ee](https://github.com/makurix/ha-gira-one/commit/3d904ee7e6a2d6c20eca8a0f7c594131ceabbedb))
* verify callback delivery, reconcile restarts and compare project revisions ([#9](https://github.com/makurix/ha-gira-one/issues/9), [#12](https://github.com/makurix/ha-gira-one/issues/12)-13, [#15](https://github.com/makurix/ha-gira-one/issues/15)-17) ([7251519](https://github.com/makurix/ha-gira-one/commit/725151920e5d0274e19bb6972385e178a27c685d))
* verify device login and confirm Gira server restarts ([295403a](https://github.com/makurix/ha-gira-one/commit/295403a3d5288b61c16097794960e409decd346b))


### Bug Fixes

* accept HTTPS IP callback URLs and retry cleanly ([ee0dc99](https://github.com/makurix/ha-gira-one/commit/ee0dc997660dce15434cba19379f58b143950178))
* allow one Gira server per Home Assistant and remove unused code ([22405df](https://github.com/makurix/ha-gira-one/commit/22405df579a41c8c100ac66a15f03fe1941f5b07))
* allow one Gira server per Home Assistant and remove unused code ([65a83a7](https://github.com/makurix/ha-gira-one/commit/65a83a7dc65117ae59ee71e737efda9c6f94f78f))
* avoid retriggering switch-on brightness while dimming ([c3f162d](https://github.com/makurix/ha-gira-one/commit/c3f162d6bf6bb793613e8822b35243f2c3fb9797))
* dim color lights without a brightness point and share the entity setup ([0eb94dc](https://github.com/makurix/ha-gira-one/commit/0eb94dccdf7fe523a0959f4ec077c657f1312fe3))
* dim color lights without a brightness point and share the entity setup ([e2a32f9](https://github.com/makurix/ha-gira-one/commit/e2a32f98e8a78ec9b4379bb3ff97d4f3aa1dc777))
* keep brightness on color changes and stop covers from hanging in motion ([e983e7f](https://github.com/makurix/ha-gira-one/commit/e983e7fe0e1c6bcdf652e1de219451089e025dac))
* keep brightness on color changes and stop covers from hanging in motion ([4ae5bfe](https://github.com/makurix/ha-gira-one/commit/4ae5bfe380a45d2be24b459f96cdaafad6b23b18))
* keep callback examples in the setup documentation ([9825b29](https://github.com/makurix/ha-gira-one/commit/9825b290423cf84a1bcbaaee1648ed5e883f3bd9))
* keep devices and state recovery intact when Gira replies partially ([893c57e](https://github.com/makurix/ha-gira-one/commit/893c57e0d14d35685c17a7b97b1ee6132dd8f08a))
* keep devices and state recovery intact when Gira replies partially ([db1932a](https://github.com/makurix/ha-gira-one/commit/db1932ac68ce43218f2e6a3918e08df766717f9b))
* keep newer values during reads and repeat failed initial reads ([a1fe8bc](https://github.com/makurix/ha-gira-one/commit/a1fe8bcb15046ca64aad5a43f0ee54df8c9d0e13))
* keep newer values during reads and repeat failed initial reads ([9756049](https://github.com/makurix/ha-gira-one/commit/9756049406c1e7e313fe394446c687229ddbfd36))
* offer only settable climate modes and use the project's temperature limits ([48236d4](https://github.com/makurix/ha-gira-one/commit/48236d4dbe6f82ee912eca77f7c1f6b313aa210e))
* offer only settable climate modes and use the project's temperature limits ([cb78af2](https://github.com/makurix/ha-gira-one/commit/cb78af2c31fecbfcf0c7aa85e4659cd3991a543e))
* pass Gira rooms to every device and classify humidity readings ([d1d5217](https://github.com/makurix/ha-gira-one/commit/d1d5217c3ca051f7439467941bcf5a479dbdc5c0))
* pass Gira rooms to every device and classify humidity readings ([ac9234e](https://github.com/makurix/ha-gira-one/commit/ac9234ec39064d2437021cd15586a54004415003))
* quiet the log during outages and refuse duplicate server entries ([d04ae54](https://github.com/makurix/ha-gira-one/commit/d04ae54be8b40249495c270b523d0e5c82f8b3fd))
* quiet the log during outages and refuse duplicate server entries ([5ec8ba6](https://github.com/makurix/ha-gira-one/commit/5ec8ba6458d2544e0012ea6b0b9fec9341199db3))
* read datapoint states and await shutdown cleanup ([6fd6f89](https://github.com/makurix/ha-gira-one/commit/6fd6f8912101a132413afdda5fb9d8d522b5c29e))
* reconcile entry states after callback delivery failures ([#2](https://github.com/makurix/ha-gira-one/issues/2)) ([a29cc6c](https://github.com/makurix/ha-gira-one/commit/a29cc6c0153b7ee2c6c88a1540b867d717855d6e))
* round Gira brightness feedback to the nearest HA step ([1e737f5](https://github.com/makurix/ha-gira-one/commit/1e737f54293132494257e23d76ed0f5ebf211b32))
* support native RGB and RGBW commands and feedback on firmware 4 ([#6](https://github.com/makurix/ha-gira-one/issues/6)) ([1ace4ca](https://github.com/makurix/ha-gira-one/commit/1ace4ca566173b487d062cc47a6cb972290f6fdb))
* switch on at requested brightness without an extra ON command ([b86ef9c](https://github.com/makurix/ha-gira-one/commit/b86ef9c49424f8088128d8de8f824b474f8105eb))


### Miscellaneous Chores

* enable prerelease tagging in the fork ([ee4c91c](https://github.com/makurix/ha-gira-one/commit/ee4c91c9d15a8f8dc5ed1f810af50b782ddbce60))

## [1.3.0](https://github.com/makurix/ha-gira-one/releases/tag/v1.3.0) (2027-01-01)

First release of this fork. It builds on the work of [tbsv](https://github.com/tbsv/ha-gira-one) and [TheLuBu](https://github.com/TheLuBu/ha-gira-one), up to version 1.2.0-beta.2. Thank you both!

### Features

* support Philips Hue lamps from the Gira project, with brightness, color and color temperature
* show devices as unavailable while the server does not respond, and recover on their own
* change the server address later without losing devices
* use temperature limits and steps from the Gira project, and offer only heating modes that can be set
* place every new device in its Gira room
* record humidity readings with long-term statistics
* read states in fewer requests and prefer the home network for updates from Gira

### Bug Fixes

* keep the brightness when the color of a light changes
* dim color lights that have no brightness point in the Gira project
* offer only controls that the Gira project allows to be written
* stop shutters and blinds from staying in "opening" or "closing"
* apply the heating mode when it is set together with a temperature
* keep devices when the server answers only partially
* remove scenes that were deleted in the Gira project
* log in again with the stored account when the server no longer accepts the access token

### Requirements

* Home Assistant 2026.11 or newer
* one Gira One Server per Home Assistant

## [1.2.0-beta.2](https://github.com/TheLuBu/ha-gira-one/compare/v1.1.0-beta.2...v1.2.0-beta.2) (2026-11-26)


### Features

* verify device login and confirm Gira server restarts ([295403a](https://github.com/TheLuBu/ha-gira-one/commit/295403a3d5288b61c16097794960e409decd346b))

## [1.1.0-beta.2](https://github.com/TheLuBu/ha-gira-one/compare/v1.1.0-beta.1...v1.1.0-beta.2) (2026-11-18)


### Features

* show the detected callback URL and allow a per-entry override ([3c04e47](https://github.com/TheLuBu/ha-gira-one/commit/3c04e47123179ee04e417eb9a0abc8804c414363))


### Bug Fixes

* keep callback examples in the setup documentation ([9825b29](https://github.com/TheLuBu/ha-gira-one/commit/9825b290423cf84a1bcbaaee1648ed5e883f3bd9))

## [1.1.0-beta.1](https://github.com/TheLuBu/ha-gira-one/compare/v1.0.5...v1.1.0-beta.1) (2026-11-18)


### Features

* discover and recall numbered Gira scenes ([#4](https://github.com/TheLuBu/ha-gira-one/issues/4)) ([750f394](https://github.com/TheLuBu/ha-gira-one/commit/750f3947f8a0e17390a50c232a143ca404a110db))
* expose audio and status entities and surface rejected writes ([#14](https://github.com/TheLuBu/ha-gira-one/issues/14), [#18](https://github.com/TheLuBu/ha-gira-one/issues/18)-20) ([2732dc6](https://github.com/TheLuBu/ha-gira-one/commit/2732dc62eadc5ab7574c2d877f7bd5008e665ed3))
* expose configured Gira trigger buttons ([#7](https://github.com/TheLuBu/ha-gira-one/issues/7)) ([fb5afe2](https://github.com/TheLuBu/ha-gira-one/commit/fb5afe2ddb1222dc3f4b9bf2360c294cfb67e70b))
* support Gira REST API v3 with v2 fallback ([f6ca7bb](https://github.com/TheLuBu/ha-gira-one/commit/f6ca7bb34124d96d4cb97be808467fc17c15390d))
* use verified GPA pictograms for switches and scenes ([#5](https://github.com/TheLuBu/ha-gira-one/issues/5)) ([3d904ee](https://github.com/TheLuBu/ha-gira-one/commit/3d904ee7e6a2d6c20eca8a0f7c594131ceabbedb))
* verify callback delivery, reconcile restarts and compare project revisions ([#9](https://github.com/TheLuBu/ha-gira-one/issues/9), [#12](https://github.com/TheLuBu/ha-gira-one/issues/12)-13, [#15](https://github.com/TheLuBu/ha-gira-one/issues/15)-17) ([7251519](https://github.com/TheLuBu/ha-gira-one/commit/725151920e5d0274e19bb6972385e178a27c685d))


### Bug Fixes

* accept HTTPS IP callback URLs and retry cleanly ([ee0dc99](https://github.com/TheLuBu/ha-gira-one/commit/ee0dc997660dce15434cba19379f58b143950178))
* avoid retriggering switch-on brightness while dimming ([c3f162d](https://github.com/TheLuBu/ha-gira-one/commit/c3f162d6bf6bb793613e8822b35243f2c3fb9797))
* read datapoint states and await shutdown cleanup ([6fd6f89](https://github.com/TheLuBu/ha-gira-one/commit/6fd6f8912101a132413afdda5fb9d8d522b5c29e))
* reconcile entry states after callback delivery failures ([#2](https://github.com/TheLuBu/ha-gira-one/issues/2)) ([a29cc6c](https://github.com/TheLuBu/ha-gira-one/commit/a29cc6c0153b7ee2c6c88a1540b867d717855d6e))
* round Gira brightness feedback to the nearest HA step ([1e737f5](https://github.com/TheLuBu/ha-gira-one/commit/1e737f54293132494257e23d76ed0f5ebf211b32))
* support native RGB and RGBW commands and feedback on firmware 4 ([#6](https://github.com/TheLuBu/ha-gira-one/issues/6)) ([1ace4ca](https://github.com/TheLuBu/ha-gira-one/commit/1ace4ca566173b487d062cc47a6cb972290f6fdb))
* switch on at requested brightness without an extra ON command ([b86ef9c](https://github.com/TheLuBu/ha-gira-one/commit/b86ef9c49424f8088128d8de8f824b474f8105eb))


### Miscellaneous Chores

* enable prerelease tagging in the fork ([ee4c91c](https://github.com/TheLuBu/ha-gira-one/commit/ee4c91c9d15a8f8dc5ed1f810af50b782ddbce60))

## [1.0.5](https://github.com/tbsv/ha-gira-one/compare/v1.0.4...v1.0.5) (2026-09-06)


### Bug Fixes

* migrate via_device to via_device_id for HA 2026.8 ([85d61ae](https://github.com/tbsv/ha-gira-one/commit/85d61ae2f54f6f352c01fa8190b5dc8dc1af9ce4))
* migrate via_device to via_device_id for HA 2026.8 ([f1a0dd3](https://github.com/tbsv/ha-gira-one/commit/f1a0dd3e36123a6a883387e00300c038e3e4ee75))
