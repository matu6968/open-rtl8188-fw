#!/usr/bin/env python3
"""Hardware qualification of RTL8188F firmware against a wired OpenWrt test router.

Run as root. The adapter under test, the router (over Ethernet) and this host are
changed temporarily; `--restore` undoes everything, also after a crashed run.

Images are `open` (source station 5.1), `power` (source 5.2), `wow` (source Wake
on WLAN 5.3), `stock` (4.0, the control for the in-tree driver) and, for the
vendor driver, `vendor` (15.2, the control) and `vendor-wow` (its Wake on WLAN
image). The series are station
behaviour and AP mode on Linux rtl8xxxu, suspend tests, and power saving and Wake
on WLAN on the patched vendor driver (see build-vendor-module.sh). Cold starts
are real replugs; no relay is used.

The Wake on WLAN tests run `power` and load `wow` to suspend. Give a control or
another candidate with --wow-nic and --wow-images.

Build first, as your own user:
    make station-image station-power-image station-wowlan-image
Then:                           sudo python3 qualify.py --suspend-tests
"""
import sys

import _shared  # noqa: F401
from usb_qualify import main

if __name__ == '__main__':
    sys.exit(main(__doc__))
