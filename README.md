# Jablotron One

A single Home Assistant integration for Jablotron cloud-controlled devices: programmable gates,
alarm thermostats, Futura, Volta, Ambienta and compatible heating devices.

The integration is based on the endpoints used by the MyJablotron 8.4 mobile app
(`api.jablonet.net/api/2.2`), including the device/circuit API that uses the
`x-client-namespace` header.

## Capabilities

| Device family | Cloud service type | Entities |
|---|---|---|
| Alarm panel | `JA10`, `JA100`, `JA100F`, `JA100M`, `JA90`, `ATHOS`, `ATHOS2` | programmable gate switches, alarm sections (arm/disarm), thermostat climates (with heating/idle action), thermostat and thermometer temperature sensors |
| Futura | `FUTURA`, `FUTURA2` | `getDevice.json` / `setDevice.json` climate, temperature, fan power, humidity mode, operating mode, program buttons, heating/cooling/bypass/radon protection switches, room/outdoor/CO2 sensors, room schedules, ventilation temperatures/humidity, airflow levels, consumption/recovered energy, filter clogging, servo states |
| Volta | `VOLTA`, `TCU` | device mode, circuit mode, regulation type, target/comfort/eco temperature, hysteresis, max water temperature, equitherm slope/offset (only where exposed), weekly circuit schedules, water/outdoor/pressure/pump/CO2/humidity sensors |
| Ambienta | `AMBIENTA` | circuit mode, regulation type, water temperature, weekly DHW schedule, water temperature sensor |
| AC116 / Aura | `AC116`, `AURA` | device mode select, circuit climates, target temperature, weekly circuit schedules |

Service details (model, firmware, hardware version, serial/registration key) are shown in each device's HA **Device info** page. Futura also exposes cloud connection, technical access, firmware/hardware revision and last synchronization; JLT devices expose connection status/type, event counts, maintenance info, account role and regulation strategy as diagnostic sensors.

Schedules are written with the `jablotron_one.set_schedule` service: pass `device_id`, `target_id` (circuit id or Futura room id) and the schedule payload. For JLT devices the payload is a list of entries or an object with a `set` list (`defaultMode` is not written); for Futura it is a list of data entries. The full weekly schedule is also exposed read-only in the attributes of the `*_weekly_schedule` sensor for each circuit/room.

**Equitherm entities are only created for Volta/TCU.** Ambienta is a water heater and does not
expose equitherm slope/offset; the integration deliberately does not offer those controls for it.

## Limitations

- Alarm sections and programmable gates are polled every 30 seconds; heating devices, Futura and
  panel thermostats every 5 minutes, and immediately after a change from HA. Local Modbus integrations remain faster and safer for
  time-critical interlocks. Keep existing safety automations in place when installing this
  integration alongside them.
- The circuit API is generically typed by the app. Entity availability depends on the fields
  returned for a particular service. Unsupported fields are simply absent.
- The stored PIN is used for programmable gates and for arming sections. Disarming always needs the
  code typed in HA (or the alarm entity's default code option). Ambienta/Volta circuit writes do not
  require it.
- Requires Home Assistant 2026.11 or newer.
- Documentation URL and codeowners in `manifest.json` are placeholders; replace them before
  publishing.

## API usage

One authenticated session is kept per config entry, in its own HTTP session so several accounts never share cookies. It is reused for every poll and entity action and re-created only if the cloud rejects it; if the password itself is rejected, HA asks you to sign in again. The service list, service information and weekly schedules are fetched on the first refresh; panel endpoints which return no devices are skipped on later refreshes. HTTP 429 stretches the poll interval to the `Retry-After` value, or to 5 minutes when the cloud does not send one. Adding new devices/schedules outside HA requires reloading the integration.

## Dashboard

An example dashboard is in `dashboard/jablotron-one.yaml`. Copy it to `config/dashboards/jablotron-one.yaml` and add the snippet from `dashboard/configuration.yaml.example` to `configuration.yaml`. It uses the sections layout (HA 2026.11+) and needs the HACS cards Mushroom, ApexCharts Card and Auto-Entities. The overview shows alarm sections, rooms, hot water, ventilation, a 24 h temperature chart and system health; the device pages (Zabezpečení, Futura, Volta, Delta, Ambienta) are subviews opened from it. Entity IDs and the device-page link in the Delta view are specific to one installation; replace them with your own.

## Installation

In HACS, add `https://github.com/legendik/ha-jablotron-one` as a custom repository of type
**Integration** and install it; HACS installs the latest GitHub release. Without HACS, copy
`custom_components/jablotron_one` into HA's `config/custom_components/`. Restart HA, then add the
integration via Settings → Devices & Services. Enter the same username/password as in the
MyJablotron app and, optionally, the PIN for gate control.

## Development

```bash
uvx --python 3.14 --with aiohttp --with voluptuous pytest -q
uvx ruff@0.17.6 check custom_components tests
uvx ruff@0.17.6 format custom_components tests
```

Tests run without Home Assistant core via stubs in `tests/conftest.py`. GitHub Actions
(`.github/workflows/ci.yml`) runs the same commands plus `hassfest` and the HACS validator on every
push to `master` and every pull request.

## Releasing

Releases are automated with [release-please](https://github.com/googleapis/release-please) from
[Conventional Commits](https://www.conventionalcommits.org/) on `master`:

1. `fix:` commits bump the patch version, `feat:` the minor version, and breaking changes
   (`feat!:` or a `BREAKING CHANGE:` footer) the major version.
2. After each push to `master`, the Release workflow opens or updates a release PR that bumps
   `version` in `manifest.json` and adds the entries to `CHANGELOG.md`.
3. Merging that PR tags `vX.Y.Z` and publishes the GitHub release.

Commits typed `chore:`, `ci:`, `docs:`, `test:` or `refactor:` do not trigger a release on their own.
To force a specific version, add a `Release-As: 2.0.0` footer to a commit.

## License

Unlicense (public domain) — see `LICENSE`.
