# src/

- `sentinel_ui.py`: the pygame touch UI (KMS/DRM, no X11). It autostarts on tty1 from `~/.bash_profile`.

Kismet credentials are read from `~/.kismet-readout.conf` on the device, which is never committed.

The device's helper scripts (field mode, capture vault, scanner prep, Wi-Fi fallback) are in [scripts/](../scripts/).
