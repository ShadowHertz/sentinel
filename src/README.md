# src/

- `sentinel_ui.py`: the pygame touch UI (KMS/DRM, no X11). It autostarts on tty1 from `~/.bash_profile`.

Kismet credentials are read from `~/.kismet-readout.conf` on the device, which is never committed.

Not here yet: the device's helper scripts (`field-on`/`field-off`/`field-status`, the vault's `unlock-captures`/`lock-captures`, `wifi-fallback`). They'll be added once they're copied off the Pi and checked for secrets.
