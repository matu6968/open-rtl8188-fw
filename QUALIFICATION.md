# Qualification status

This covers the images of release 1.0.0: station images 5.1 and 5.2, and the Wake
on WLAN image 5.3. No test of them failed.

| | USB, RTL8188FU | SDIO, RTL8189FS |
| --- | --- | --- |
| Station 5.1 | [Passed](#station-suspend-and-ap-mode) | Not run |
| Station 5.2 | [Passed](#station-suspend-and-ap-mode) | [Passed](#sdio-series-2026-12-11) |
| Power saving with 5.2 | [Passed](#power-saving-vendor-driver) | [Passed](#sdio-series-2026-12-11) |
| Wake on WLAN with 5.3 | [Passed](#wake-on-wlan-with-source-53-usb) | [Passed](#wake-on-wlan-with-source-53-sdio) |

Over USB, station, suspend and AP behaviour ran on Linux `rtl8xxxu`, with stock
4.0 as the control. Power saving and Wake on WLAN ran on patched Realtek vendor
drivers, with vendor 15.2 as the control.

Bring-up found [a fault that stopped the firmware answering the
host](#found-and-fixed-interrupts-lost-to-internal-ram-byte-0x20), fixed in these
images. Results in [docs/rtl8188f](docs/rtl8188f/) are older, from images that this
repository no longer builds. See also what is [not covered](#not-covered).

## Hardware series, 2026-12-10 to 2026-12-11

Run with [`tools/qualify.py`](chips/rtl8188f/tools/qualify.py) on one
`0bda:f179` adapter (RTL8188FU rev B, SMIC, ROM version 0) and Linux
`7.0.0-44-generic` with the in-tree `rtl8xxxu` driver (srcversion
`C47709CAAE6ADA60535C756`). The access point and station-mode peer was a TP-Link
TL-WR802N v2 running OpenWrt 19.07-SNAPSHOT (`r11436-1da2e82c11`), wired to the
host. Traffic tests ran the adapter in its own network namespace, so that they
crossed the air. Router reboot, suspend, power saving and wake tests used
NetworkManager. Cold starts were manual replugs.

The series ran in several sessions with the same images. The first session was
stopped while it waited for a replug, and its remaining tests ran later.

The source images were built with SDCC 4.5.0 (#15242), which reproduces them byte
for byte; `make check-hashes` verifies this. 5.1 and 5.2 have not changed since
commit `6420ce0`.

| Image | Bytes | SHA-256 |
| --- | --- | --- |
| Source 5.1 (`make station-image`) | 23,270 | `04914669b254b68c4965549bb3e1f448da886ea5bd1d819569334e5289afeb98` |
| Source 5.2 (`make station-power-image`) | 23,280 | `6670aa3d582c803a4b46beb9215f367cb2462b45cb595b44b4e7d38f98f4e7f8` |
| Source 5.3, Wake on WLAN (`make station-wowlan-image`) | 15,606 | `e2c715b502d648e25c7d96061a24e6af1673c2532c4fb71bc2835e647ac730ee` |
| Stock 4.0 control | 21,020 | `e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f` |
| Vendor 15.2 control | 20,874 | `ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae` |
| Vendor 15.2 WoWLAN | 23,426 | `8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c` |

A flow passes at 3.75 Mbps or more (no rate limit applies to TKIP and WEP), a
ping check at 19 of 20 replies, and a soak when it also has no disconnect and
receives at least 80% of broadcasts. A cold start the driver rejects counts as a
failure. Rates are in Mbps, from the adapter's point of view.

### Station, suspend and AP mode

| Test | 5.1 | 5.2 | Stock 4.0 |
| --- | --- | --- | --- |
| 3 cold starts, rejected starts | 0 | 0 | 0 |
| 3 cold starts, TCP upload | 40.7 to 44.0 | 36.8 to 41.5 | 28.6 to 39.6 |
| 3 cold starts, TCP download | 37.6 to 41.0 | 30.7 to 35.3 | 21.6 to 34.2 |
| 3 cold starts, UDP at 5 Mbps, both ways | 5.0 | 5.0 | 5.0 |
| Supplicant reconnect, interface cycle, USB reset | Pass | Pass | Pass |
| 3 AP reboots, seconds from loss to ping | 53.8 to 54.8 | 51.9 to 54.8 | 53.9 to 54.9 |
| 15 min soak, upload / download | 42.3 / 42.1 | 25.8 / 35.3 | 25.2 / 33.4 |
| Group key renewals during soak | 15 | 15 | 15 |
| Broadcasts received during soak | 853 of 916 | 795 of 916 | 807 of 916 |
| 10 min idle, pings | 60 of 60 | 60 of 60 | 60 of 60 |
| WPA-TKIP, WPA2-TKIP, WEP40, WEP104, upload | 15.0 to 15.4 | 14.0 to 15.4 | 14.1 to 15.1 |
| Same four ciphers, download | 3.2 to 3.3 | 3.2 to 3.4 | 3.2 |
| 3 suspends (suspend-to-idle), 20 pings after each | Pass | Pass | Pass |
| Device suspend test (`pm_test=platform`) | Pass | Pass | Pass |
| AP mode 15 min soak, adapter send / receive | 37.2 / 26.7 | 23.1 / 20.5 | 39.4 / 24.5 |
| AP mode, 5 client reconnects, seconds | 4.9 to 7.8 | 4.9 to 7.8 | 4.6 to 9.5 |
| AP mode, 2 hostapd restarts, seconds | 1.0 | 1.0 to 1.1 | 1.1 |

The last AP reboot of each image also moved the AP from channel 6 to 11. No one
touched the adapter. AP mode used the unpatched in-tree driver, with the OpenWrt
router as the client. During the 5.2 AP run the driver logged
`Failed to read beacon valid bit` once.

**The rates do not compare the images.** The images were tested one after
another over several hours, and the link changed in that time. In a dedicated
test of five 30 s TCP flows each way, median upload / download was 44.2 / 36.7
for 5.1, 36.8 / 15.8 for 5.2 and 29.6 / 12.1 for stock, with single flows from
8.5 to 44.5. The suite's check that a source image reaches 85% of stock passed,
which under these conditions shows little.

### Power saving, vendor driver

| Test | Source 5.2 | Vendor 15.2 |
| --- | --- | --- |
| 5 linked power saving cycles, replies to a 100 ping burst | 100 each | 100 each |
| 601 pings at 1 s with linked power saving | 601 | 601 |
| Power saving entries / exits | 282 / 282 | 279 / 279 |
| Host commands the firmware failed to collect | 0 | 0 |
| Missing transmit reports | 0 | 0 |
| TCP upload / download with linked power saving | 49.3 / 45.8 | 49.2 / 49.4 |
| 5 idle power saving cycles, woken by a scan, then rejoined | Pass | Pass |
| Card disables or firmware reloads during idle cycles | 0 | 0 |

The vendor module was built by
[`build-vendor-module.sh`](chips/rtl8188f/tools/build-vendor-module.sh)
(SHA-256 `3bdcd96089f7a705e42ce61cd8439a9e625afc75e62bb1f1c3bd97b906548307`).

### Wake on WLAN with source 5.3 (USB)

Source 5.2 ran normally and the driver loaded source 5.3 to suspend, then 5.2 again
on resume. The router pinged the adapter and sent a wake packet for another
address during every sleep. An RTC alarm stood behind the magic packets. Each run
used suspend-to-idle.

| Test | Result |
| --- | --- |
| Magic packet 30 s after the start | Woke 10 of 10, after 26.2 to 28.2 s |
| Only a wake packet for another address | Slept until the alarm, 3 of 3 |
| Router forgets the adapter's address, then sends a magic packet to it alone | Answered ARP and woke, 3 of 3 |
| Group key renewed every 30 s, magic packet after 90 s | Woke 3 of 3 |
| 2 hours, group key renewed every 10 min, then a magic packet | Woke after 7,197 s, with no wake before |
| Access point reboots during the sleep | Slept until the alarm, then reconnected |

Each wake by a magic packet reported reason `0x21`. After each resume, 20 of 20
pings were answered, and a broadcast ARP request from the router reached the
adapter, which takes the current group key. Except after the reboot, the
connection from before the sleep was still in use. This shows that the packet
counters and key that the image hands back are right.

In the 2 hour sleep the access point's key counter reached 14: two for joining and
one for each of the 12 renewals due. The driver logged no uncollected command.

`qualify.py` ran these tests without NetworkManager, which reconnects after every
resume and so would hide a connection that the image had broken.

### Wake on WLAN with the vendor WoWLAN image

Before source 5.3 existed, these tests checked that source 5.2 can run beside the
vendor WoWLAN image.

| Running image | Wakes by magic packet | Asleep | 20 pings after resume | With 30 s group rekey |
| --- | --- | --- | --- | --- |
| Vendor 15.2 | 3 of 3 | 27.4 s | All | Woke after 87.3 s |
| Source 5.2 | 3 of 3 | 27.4 to 27.6 s | All | Woke after 86.9 s |

Each wake reported reason `0x21` and came before the alarm. The driver's log
confirms the renewals. NetworkManager reconnected after each resume, so the pings
do not show that the connection survived the sleep.

## SDIO series, 2026-12-11

Source 5.2 and the vendor 15.2 control, the same two files as above, ran on the
RTL8189FS (`024c:f179`) of one Dreame R9542. The robot booted a RAM-only Linux
4.9.118 with the patched `8189fs` driver, built as the
[R9542 guide](host/sdio/r9542/README.md) describes for GPIO wake (module SHA-256
`ce9006f49672e74837ac895e64aefb25e1c6a2e06a50e5d68a219c9b1080d1e7`). The access
point was the same TL-WR802N, in WPA2-CCMP on channel 6. The checks ran over the
serial console with [`sdio-test.py`](host/sdio/r9542/sdio-test.py); `qualify.py`
does not cover SDIO.

The robot's microcontroller cuts power to a RAM-booted system after about 15
minutes, so the series took four boots. The first two used an earlier form of the
script. The third repeated the source 5.2 wake, power saving and upload checks
with the committed one, with the same outcome, and the fourth ran the vendor 15.2
power saving and wake checks and the station test of both images with it. That
fourth boot marked the vendor wake run as failed because the script's check for
an overflowed kernel log was too strict. The log was intact from the first start
of the firmware, and the check has since been corrected.

| Test | Source 5.2 | Vendor 15.2 |
| --- | --- | --- |
| 5 scans, finding the AP | 5 | 5 |
| 200 pings, then 100 of 1400 bytes | All | All |
| 3 transfers of 16 MiB each way, checksummed | All intact | All intact |
| 5 reassociations, 10 pings after each | All | All |
| TCP download | 19.1 to 21.7 | 19.2 to 21.7 |
| TCP upload, 15 transfers each in the last three boots | 12.7 to 14.3 | 12.6 to 14.5 |
| 5 linked power saving cycles, replies to a 100 ping burst | 100 each | 100 each |
| 60 pings each way at 1 s with linked power saving | All | All |
| 16 MiB each way with linked power saving | Intact | Intact |
| 5 idle power saving cycles, woken by a scan, then 20 pings | Pass | Pass |

Linked power saving counted 62 and 63 entries (64 and 65 exits) with source 5.2
in the two boots that ran it, and 63 entries and exits with vendor 15.2. The
driver's failure counters stayed at zero. These runs did not log uncollected
commands, which the driver reports only with more detailed logging. The linked
power saving test of source 5.2 was repeated with that logging, for 57 entries and
exits, and logged none. Over SDIO this driver powers the radio down when idle
and downloads the image again on waking, so the idle cycles test repeated
downloads; all of them started.

Upload in the first boot, where each image ran once, was 10.2 to 12.5 for source
5.2 and 13.3 to 15.0 for vendor 15.2. The later boots did not repeat that
difference.

### Wake on WLAN with the SDK's wake image

As over USB, this checks that the running image hands over to a vendor wake
image and back. The host sent one magic packet 15 seconds into each
suspend-to-idle, with an RTC alarm at 45 seconds behind it.

| Packet | Source 5.2 | Vendor 15.2 |
| --- | --- | --- |
| Magic packet, woke by the radio's GPIO | 5 of 5, after 15.5 to 15.6 s | 1 of 1, after 15.6 s |
| Magic packet for another address, slept until the alarm | 2 of 2 | 1 of 1 |

Each wake by the radio reported reason `0x21`. The association survived every
trial, with 10 of 10 pings after each. An earlier source 5.2 image
[did not wake this robot](docs/rtl8188f/power-qualification.md#r9542-gpio-wake).
The image and the access point have both changed since, so which change matters
is not established.

### Wake on WLAN with source 5.3 (SDIO)

Source 5.2 ran normally and the driver loaded source 5.3 to suspend. The driver
module had SHA-256
`081578d52733f38067aac2b7076c93b782552c92f0b0009ec4f4e9e4a186d8f4`. It was built
with `CONFIG_GTK_OL`, which the SDK leaves out: without it the driver asks the
firmware to wake the host at each group key renewal, and source 5.3 does.

| Trial | Result |
| --- | --- |
| Magic packet, woke by the radio's GPIO | 5 of 5, after 15.6 to 15.7 s |
| Magic packet for another address, slept until the alarm | 2 of 2 |
| Group key renewed every 30 s, magic packet after 75 s | 1 of 1, after 75.6 s |

Each wake by the radio reported reason `0x21`. The association survived every
trial, with 10 of 10 pings after each. The driver logged no uncollected command.
An earlier run gave the same results, before the kernel log was made large enough
to check that.

## Found and fixed: interrupts lost to internal RAM byte 0x20

The boot ROM's interrupt vectors test bits in internal RAM byte `0x20` and pass
an interrupt to the firmware only if its bit is set. Otherwise a ROM stub
returns without acknowledging it. SDCC placed temporary true/false values in the
same byte, so ordinary rate and power saving code switched interrupts away from
the firmware. The event then stayed pending and enabled, and the firmware never
collected another host command.

It showed in linked power saving with the vendor driver: the driver logged
`fw read cmd failed` from some point on, and could not reconnect afterwards.
Runs of affected images missed 8 to 1,013 commands; vendor 15.2 missed none. The
code at fault was in both 5.1 and 5.2. `rtl8xxxu` does not report it in the same
way, and an affected 5.1 image passed station tests, so such tests alone do not
rule this fault out.

The fix writes those expressions as `if` statements, so the compiler creates no
bit variables, and `make size` and `make check-source` now fail if one
reappears. See the [chip notes](chips/rtl8188f/README.md).

## Not covered

- Wake on WLAN on networks other than WPA2 with CCMP, with wake triggers other than
  a magic packet, or for longer than 2 hours. Its emulator tests include other
  ciphers and triggers.
- Retail deep suspend of the R9542, and suspend states other than suspend-to-idle.
- Over SDIO: AP mode, ciphers other than CCMP, soaks, any host but the diagnostic
  Linux, and a second robot. Source 5.1 did not run.
- A second adapter, other board designs and other access points. One unit of one
  design was used.
- USB autosuspend of the adapter's port: `rtl8xxxu` does not allow it, so these
  three tests were not run.
- Open networks, WPA3, pairwise key renewal and TKIP MIC failure handling.
  Hardware use of the keys was not checked.
- AP mode with more than one client. An earlier AP run on a desktop host ended
  in a kernel panic while stock 4.0 was loaded. It did not recur here, and its
  cause is still unknown.
