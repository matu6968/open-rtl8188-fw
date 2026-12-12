#!/usr/bin/env python3
"""Hardware qualification of RTL8188EUS firmware against a wired OpenWrt test router.

Run as root. The adapter under test, the router (over Ethernet) and this host are
changed temporarily; `--restore` undoes everything, also after a crashed run.

Images are `open` (source NIC 28.1), `wow` (source Wake on WLAN 28.2), `stock`
(28.0, the control for the in-tree driver) and, for the vendor driver, `vendor`
(the same file as stock) and `vendor-wow` (its Wake on WLAN image). The series
are station behaviour on Linux rtl8xxxu, which has no AP mode for this chip,
suspend tests, power saving and Wake on WLAN on the patched vendor driver (see
build-vendor-module.sh), and an overnight soak. Cold starts are real replugs.

Build first, as your own user:
    make CHIP=rtl8188e station-qualification-image wake-usb-image
    chips/rtl8188e/tools/build-vendor-module.sh ../../../rtl8188eus
Then:                           sudo python3 qualify_series.py --suspend-tests
and afterwards:                 sudo python3 qualify_series.py --only overnight

qualify.py, beside this file, is the earlier short comparison without a router.
"""
import sys

import _shared  # noqa: F401
from usb_qualify import main

if __name__ == '__main__':
    sys.exit(main(__doc__))
