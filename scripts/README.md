# scripts/

Helper scripts that run on the device. Install them to `/usr/local/bin` with `chmod 755`.

| Script | What it does |
|---|---|
| `field-mode/field-on` | Turns on the read-only overlay root filesystem, then reboots. Run with sudo. |
| `field-mode/field-off` | Makes the root filesystem writable again, then reboots. Run with sudo before any code or config change. |
| `field-mode/field-status` | Shows whether field mode is on right now. |
| `vault/unlock-captures` | Mounts the gocryptfs capture vault (asks for the passphrase). |
| `vault/lock-captures` | Stops Kismet, then unmounts the vault so captures are encrypted at rest. |
| `vault/captures-status` | Shows LOCKED/UNLOCKED, the file count and the encrypted size. |
| `vault/sentinel-kismet` | Starts Kismet by hand, logging into the vault; refuses if the vault is locked. |
| `scanner-prep.sh` | Unblocks Bluetooth and puts the capture adapter (`sniffer`) into monitor mode; run before Kismet by `scanner-prep.service`. |
| `wifi-fallback` | At boot, if home Wi-Fi hasn't connected within 45 s, brings up the `Field-AP` NetworkManager profile on `wlan0` so a phone can connect in the field. |

## Notes

- The vault scripts read the capture user's home from `SENTINEL_HOME` (default `/home/pi`). Edit the default to match your user. The path is absolute on purpose, since these scripts also get run under `sudo`, where `$HOME` points somewhere else.
- The vault itself is created once with `gocryptfs -init ~/.captures-vault`, plus an empty `~/captures` mount point.
- Kismet is held back until the vault is unlocked by a systemd drop-in:

  ```ini
  # /etc/systemd/system/kismet.service.d/10-require-vault.conf
  [Unit]
  ConditionPathIsMountPoint=/home/pi/captures
  ```

  The condition is only checked when Kismet starts, so after unlocking, run `sudo systemctl start kismet`.
- The clock-sync script lives with its systemd units in [config/rtc-sync/](../config/rtc-sync/).
