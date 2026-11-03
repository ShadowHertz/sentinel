#!/bin/sh
# Field hotspot on the dedicated "hotspot" radio, using NetworkManager.
# Pick your own network name and a UNIQUE password - never reuse the Pi's login
# password (WPA handshakes can be cracked offline from a passive capture).

SSID="CHANGE-ME"          # a bland, ordinary-looking name blends in better than hiding it
PASSWORD="CHANGE-ME-TOO"

sudo nmcli connection add type wifi ifname hotspot con-name Hotspot autoconnect no ssid "$SSID"
sudo nmcli connection modify Hotspot 802-11-wireless.mode ap 802-11-wireless.band bg ipv4.method shared
sudo nmcli connection modify Hotspot wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASSWORD"

# Off by default. Turn it on or off when you need it:
#   sudo nmcli connection up Hotspot
#   sudo nmcli connection down Hotspot
# The Pi is then reachable at 10.42.0.1 on that network.
