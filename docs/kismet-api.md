# Kismet REST API notes

Endpoints confirmed working on **Kismet 2025.09.0**. Field paths move between Kismet versions, so these were verified against the live instance and against the JavaScript in Kismet's own web UI (`/usr/share/kismet/httpd/js/*.js`), not taken from generic docs.

Authentication is HTTP Basic, with credentials read from a local config file that is **not** in this repo.

## System and GPS

| Request | Useful fields |
|---|---|
| `GET /system/status.json` | `kismet.system.devices.count`, `kismet.system.timestamp.sec`, `kismet.system.timestamp.start_sec`, `kismet.system.memory.rss`, `kismet.system.version` |
| `GET /phy/all_phys.json` | Per radio type: `kismet.phy.phy_name` (e.g. `IEEE802.11`, `Bluetooth`), `kismet.phy.device_count` |
| `GET /gps/location.json` | `kismet.common.location.fix` (0 = none, 2 = 2D, 3 = 3D), `kismet.common.location.geopoint` as `[lon, lat]`, `kismet.common.location.alt` |

## Devices

**List with only the fields you need:**
```
POST /devices/views/all/devices.json
json={"fields": ["kismet.device.base.name", ["kismet.device.base.macaddr", "mac"]]}
```
Each field is either a dotted path or a `[path, alias]` pair, where the alias becomes the key in the response. `length` limits the number of results.

**One device, full detail:**
```
GET /devices/by-key/{key}/device.json
```
Returns the full nested object, e.g.
- Signal: `d["kismet.device.base.signal"]["kismet.common.signal.last_signal"]`
- Last seen: `d["kismet.device.base.last_time"]`
- Location: `d["kismet.device.base.location"]["kismet.common.location.last"]["kismet.common.location.geopoint"]`

⚠️ Asking for the parent `kismet.device.base.location` through the field-selection API returns a placeholder `0`. Use the full nested path above.

## Data source control

Plain `GET` requests, not `POST`:
```
GET /datasource/by-uuid/{uuid}/open_source.cmd
GET /datasource/by-uuid/{uuid}/close_source.cmd
```
SENTINEL uses these for START/STOP SCAN, and closes every source when the UI starts, so scanning never begins on its own.
