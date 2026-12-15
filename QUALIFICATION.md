# Qualification status

This covers the images of release 1.0.0. For the RTL8188F family they are station
images 5.1 and 5.2, and the Wake on WLAN image 5.3; no test of them failed. The
RTL8188EUS images, which are also in 1.0.0, have
[their own series](#rtl8188eus-series-2026-12-12-to-2026-12-15).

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

## RTL8188EUS series, 2026-12-12 to 2026-12-15

This covers source station image 28.1 and source Wake on WLAN image 28.2. The
throughput comparison with stock [did not give a clear answer](#rtl8188eus-throughput),
and one recovery test [failed once without a known cause](#rtl8188eus-runs-that-failed).

| | USB, RTL8188EUS |
| --- | --- |
| Station and suspend, Linux `rtl8xxxu` | [Passed, after repeats](#rtl8188eus-station-and-suspend); [throughput unclear](#rtl8188eus-throughput) |
| Power saving, patched Realtek driver | [Passed](#rtl8188eus-power-saving) |
| Wake on WLAN, patched Realtek driver | [Passed](#rtl8188eus-wake-on-wlan); ARP is not answered while asleep |
| 8 hour soak, Linux `rtl8xxxu` | [Passed](#rtl8188eus-overnight-soak), with [one gap](#rtl8188eus-overnight-soak) |

Run with [`qualify_series.py`](chips/rtl8188e/tools/qualify_series.py) on one
`0bda:8179` adapter (RTL8188EU rev D, TSMC, ROM version 0), Linux
`7.0.0-48-generic` (`rtl8xxxu` srcversion `C47709CAAE6ADA60535C756`) and the same
TL-WR802N as above. The vendor driver was built by
[`build-vendor-module.sh`](chips/rtl8188e/tools/build-vendor-module.sh) from
commit `491f34d` of the `8188eu` driver with its three patches.

The source images were built with SDCC 4.5.0, and `make CHIP=rtl8188e
check-hashes` verifies them. The controls are stock 28.0, which is also the NIC
image built into the vendor driver, and the vendor's T-series wake image.

| Image | Bytes | SHA-256 |
| --- | --- | --- |
| Source 28.1 (`make CHIP=rtl8188e station-qualification-image`) | 16,410 | `9bf0e741d07b1c6f69c809a1f046c242aac55f99972839fa7f470cd5e88aaf20` |
| Source 28.2, Wake on WLAN (`make CHIP=rtl8188e wake-usb-image`) | 3,576 | `c4e7744c96ab4ea7c0060fcf71752aef9cd3df60b00f1469afecf3243ccfbb05` |
| Stock 28.0 control | 15,262 | `2ff74315287529dec2e50eb57d6e0c97d2116f28ae166773ccdf93b6360000c4` |
| Vendor WoWLAN control | 16,388 | `ba4fc048be39d0e7027024e0bc2c0d03e8a0d8a1c5fbc25dc1a153c21aacabf6` |

Pass limits are those of the RTL8188F series above.

### RTL8188EUS station and suspend

| Test | Source 28.1 | Stock 28.0 |
| --- | --- | --- |
| 3 cold starts, rejected starts | 0 | 0 |
| 3 cold starts, TCP upload | 27.9 to 38.4 | 8.9 to 36.7 |
| 3 cold starts, TCP download | 17.6 to 44.1 | 7.9 to 40.0 |
| 3 cold starts, UDP at 5 Mbps, both ways | 5.0 | 4.9 to 5.0 |
| Supplicant reconnect, interface cycle, USB reset | Pass | Pass |
| 3 AP reboots, seconds from loss to ping | 54.7 to 55.7 | 54.7 |
| 15 min soak, upload / download | 28.0 / 27.6 | 36.4 / 41.9 |
| Group key renewals during soak | 15 | 15 |
| Broadcasts received during soak | 828 of 917 | 859 of 916 |
| 10 min idle, pings | 60 of 60 | 60 of 60 |
| WPA-TKIP, WPA2-TKIP, WEP40, WEP104, upload | 9.5 to 12.5 | 7.0 to 16.6 |
| Same four ciphers, download | 3.2 to 3.4 | 2.7 to 3.6 |
| 3 suspends (suspend-to-idle), 20 pings after each | Pass | Pass |
| Device suspend test (`pm_test=platform`) | Pass | Pass |
| USB autosuspend | Not run: `rtl8xxxu` does not allow it | Not run |

The last AP reboot of each image also moved the AP from channel 6 to 11. `rtl8xxxu`
offers no AP mode on this chip.

### RTL8188EUS throughput

Median of five 30 s TCP flows each way, in Mbps. The harness asks a source image
for 85% of stock.

| Run | Order | Source up / down | Stock up / down | Source as a share of stock |
| --- | --- | --- | --- | --- |
| 1 | Source first | 23.6 / 22.7 | 30.1 / 27.4 | 78% / 83% |
| 2 | Source first | 27.9 / 30.6 | 34.0 / 28.8 | 82% / 106% |
| 3 | Stock first | 37.0 / 28.9 | 6.5 / 9.3 | 571% / 311% |

**These runs do not show whether the images differ.** Upload was lower with the
source image in the first two, and in the 15 minute soak above, but the link was
poor during stock's turn in the third. The same two images under the vendor
driver moved 48.0 / 46.9 (source) and 43.7 / 44.0 (stock) with power saving on.

The link also failed soaks of both images. In earlier 150 s soaks, the source
image received 74, 68, 76, 91 and 92% of broadcasts and stock 62, 93, 95 and 54%,
against a limit of 80%. The MAC and baseband registers read after two soaks of
each image differed repeatably in one byte, the firmware's progress marker. The
RF registers were not read, and 156 other bytes varied between runs of one image.

### RTL8188EUS power saving

| Test | Source 28.1 | Stock 28.0 |
| --- | --- | --- |
| 5 linked power saving cycles, replies to a 100 ping burst | 100 each | 100 each |
| 601 pings at 1 s with linked power saving | 601 | 601 |
| Power saving entries / exits | 298 / 298 | 298 / 298 |
| Host commands the firmware failed to collect | 0 | 0 |
| Missing transmit reports | 0 | 0 |
| TCP upload / download with linked power saving | 48.0 / 46.9 | 43.7 / 44.0 |
| 5 idle power saving cycles, woken by a scan, then rejoined | Pass | Pass |
| Card disables or firmware reloads during idle cycles | 0 | 0 |

In both kinds of power saving the MAC registers reached the same sleeping states
with either image.

### RTL8188EUS Wake on WLAN

Source 28.1 ran normally and the driver loaded source 28.2 to suspend. The router
pinged the adapter and sent a wake packet for another address during every sleep,
and an RTC alarm stood behind the magic packets. Each run used suspend-to-idle.

| Test | Source 28.2 | Vendor |
| --- | --- | --- |
| Magic packet 30 s after the start | Woke 10 of 10, after 26.8 to 28.9 s | Woke 10 of 10, after 27.7 to 28.8 s |
| Only a wake packet for another address | Slept until the alarm, 3 of 3 | Slept until the alarm, 3 of 3 |
| Group key renewed every 30 s | Woke for the renewal 3 of 3, after 20.8 to 24.0 s | Woke for the renewal 3 of 3, after 20.5 to 23.5 s |
| Access point reboots during the sleep | Slept until the alarm, then reconnected | Slept until the alarm, then reconnected |
| 2 hours, then a magic packet | Woke after 7,203 s | Not run |
| Router forgets the adapter's address, then sends a magic packet to it alone | Woke 3 of 3; ARP not answered | Woke 3 of 3; ARP answered |

A wake by magic packet reported reason `0x21`, and a wake for a renewal `0x02`.
After each resume, 20 of 20 pings were answered. Except after the AP reboot, the
connection from before the sleep was still in use.

Neither image renews the group key itself: the computer wakes at each renewal.
On a network with a short renewal interval it therefore does not stay asleep.

### RTL8188EUS overnight soak

The soak runs one source image for 8 hours with traffic in alternating directions
and a group key renewal every 10 minutes. It is judged on staying connected: no
disconnect, no missed renewal, traffic passing both ways at the end and no kernel
error from the adapter. Speeds and broadcasts are recorded without a limit,
because the link has bad spells over several hours. No stock control ran.

| Source 28.1, 2026-12-15 | |
| --- | --- |
| Traffic segments of 60 s | 464, the slowest at 28.1 Mbps |
| Median TCP rate in each hour | 33.5 to 38.5 Mbps |
| Group key renewals | 48 of 48, never more than 600 s apart |
| Disconnects | 0 |
| Kernel errors from the adapter | 0 |
| At the end: pings, TCP upload / download | 20 of 20, 31.5 / 33.5 Mbps |
| Beacons received | 269,425, about 9.4 a second |

**One gap.** The harness's broadcast receiver stopped after 62 minutes, so only the
first hour's broadcasts were counted (94% received). It could not show that
broadcasts still arrived after the last renewal. Soaks of 15 minutes, with 15
renewals, did.

An earlier run on 2026-12-14 was not valid: the wired link between the computer
and the router was down for two hours, and a stuck traffic server then failed most
later segments. Before the drop the adapter received 66 to 70% of broadcasts and
about 5.6 beacons a second, against 9.4 in the valid run: a bad spell of the link
of the kind both images met in shorter soaks.

### RTL8188EUS faults found

- **Interrupt routing byte (wake image).** The boot ROM routes interrupts with
  internal RAM byte `0x20`, and the compiler had placed temporary values there.
  Found before the series; `make CHIP=rtl8188e check-wowlan` now rejects it.
- **Sleeping through a key renewal (wake image).** The first series found that the
  host slept on, lost the connection and no longer woke for a magic packet, in 3
  of 3 tries. The image now wakes the host for EAPOL key messages, as the vendor
  image does.
- **Host crash on a passive scan (`8188eu` driver).** The driver read an SSID list
  that a passive scan does not have, and the kernel oopsed. This affects stock
  firmware equally; [`vendor-passive-scan.patch`](chips/rtl8188e/tools/vendor-passive-scan.patch)
  fixes it.

### RTL8188EUS runs that failed

Results above are from the passing runs. These failed first:

| Run | What happened | Repeat |
| --- | --- | --- |
| Source cold start 1 | Upload 3.65 Mbps, below 3.75 | 34.1 Mbps |
| Source interface cycle | Reassociated but got no DHCP lease. **Cause unknown.** It passed in an earlier short run too | Passed 2 of 2 |
| Stock WEP40 and WEP104 | Harness: the adapter's interface came back too late, so the tests never ran | Passed |
| Source 2 hour wake | Harness: timed the sleep with the wrong clock. The driver reported a magic packet wake | Passed on the third run |
| Source 2 hour wake | The router restarted during the sleep, so no magic packet was sent | Passed |

### RTL8188EUS not covered

- Broadcast reception after the first hour of the 8 hour soak, and a stock control for it.
- A second adapter, other board designs, I-cut parts, other access points and
  other computers.
- AP mode, open networks, WPA3, protected management frames and TKIP MIC failure
  handling.
- A pairwise key renewal during sleep on hardware; the emulator tests cover it.
- Wake triggers other than a magic packet, GPIO wake, suspend states other than
  suspend-to-idle, and sleeps longer than 2 hours.
