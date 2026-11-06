#!/bin/bash
# Unblock and bring up Bluetooth
rfkill unblock bluetooth
hciconfig hci0 up

# Put the ALFA into monitor mode
ip link set sniffer down
iw dev sniffer set type monitor
ip link set sniffer up
