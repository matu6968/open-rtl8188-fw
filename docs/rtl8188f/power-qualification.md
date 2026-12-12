# RTL8188FTV USB power qualification

## Source image

`make station-power-image` builds
`build/rtl8188f/usb-power/rtlwifi/rtl8188fufw.bin` under the firmware directory. Use
revision 5.2 for USB power qualification and revision 5.1 for the existing
`rtl8xxxu` baseline. The 5.2 image has a 24,574-byte download payload,
including checksum.

Use the station qualifier's `--power-image` flag to run the ordinary
`rtl8xxxu` station regression against 5.2 before the vendor-driver run.

H2C `0x00` maps the host's seven reserved-page offsets relative to the
TX boundary at `0x0209`. H2C `0x27` updates the inactive-power flags and
countdown, sets the beacon interrupt masks and enters or leaves the ROM's
power state. These handlers use unused CODE space at `0x811c–0x8133` and
`0x8170–0x81ff`. The rate tables start at `0x8200`. `make check` verifies
the packed layout and compares both commands against Linux stock 4.0 and
vendor NIC 15.2 with factory ROM in uCsim. The IPS fixture includes the
vendor driver's enter and leave payloads and checks the resulting MAC and
transmit-queue state.

## Host module

The patch applies to vendor USB driver `752b5fa05040b3f8a5271082a270224df19fb42d`
and builds against Ubuntu `7.0.0-44-generic`. Build in a separate vendor
checkout with the headers for the isolated test host. The module uses
`fw_nic` and `fw_wowlan` to request named files from the system firmware
directory. It checks the signature, category, payload length, RAM window,
and checksum before loading the requested image. Its selection log records
the actual file used for each download.

```sh
RTL8188F_ROOT=$PWD
git -C "$RTL8188FU_DRIVER" apply "$RTL8188F_ROOT/host/usb/rtl8188fu-power-qualification.patch"
make -C "$RTL8188FU_DRIVER" CONFIG_WOWLAN=y CONFIG_WAKEUP_TYPE=0x1 \
    CONFIG_IPS_MODE=2 CONFIG_LPS_MODE=1 \
    USER_EXTRA_CFLAGS='-DCONFIG_RTL8188F_TEST_FIRMWARE -DCONFIG_FWLPS_IN_IPS'
```

On the isolated host, use distinct firmware filenames for the stock USB
15.2 and source 5.2 NIC images. Use the vendor 15.2 WoWLAN image to establish
the physical host's wake baseline. Keep the primary network connection on a
separate interface while switching test drivers and firmware.

Record the module vermagic, image SHA-256, kernel selection and download
messages, and the interface's `ps_info`, `ps_dbg_info`, and
`wowlan_last_wake_reason` entries under `/proc/net/rtl8188fu/`. Compare idle
and active transitions with the corresponding stock run. Require a
controller-side transition and recovery for each of five associated LPS
and unassociated IPS cycles. Check normal traffic after LPS exit and scan
and association after IPS exit. Check the kernel log for firmware reload on
IPS exit and run ten minutes of interface-bound traffic with LPS enabled.

For WoWLAN, use a physical host with USB remote wake and an RTC fallback.
From a second host on the test LAN, send to that LAN's broadcast address
and use the RTL8188FTV interface MAC as the magic-packet target.

```sh
ssh -o BatchMode=yes "$RTL8188F_WAKE_SENDER" \
    wakeonlan -i "$RTL8188F_WAKE_BROADCAST" "$RTL8188F_DUT_MAC"
```

Check three WPA2 magic-packet wakes and the firmware wake reason `0x21`.
Check that ordinary traffic and a wrong-MAC packet leave the host asleep
until the RTC wake. Check reload of the selected NIC image and post-resume
traffic. Restore the original firmware, driver, and host wake setting.

On the desktop, the vendor module cold-booted stock NIC 15.2. The USB
adapter returned `EPERM` on a directed scan. The same adapter cold-booted
stock 4.0 with `rtl8xxxu` and completed the scan with zero results. The
onboard radio saw the test AP on channel 1. The test stopped before
suspend because the USB adapter could not associate. A second cold probe
verified restoration of `rtl8xxxu`, firmware 4.0, and the original USB
wake setting.

On 7 December 2026, two passive channel 1 scans under stock 4.0 detected
the test AP. The station sent three 802.11 authentication requests and
timed out before the WPA2 exchange. One cold probe reported RF and LLT
initialization errors. A subsequent probe initialized successfully after
five seconds off. With stock 15.2, a diagnostic build confirmed that the
vendor driver queued a passive scan with hardware initialization complete
and its command thread running. The scan returned no BSS results. The
WoWLAN test remains pending on a working station association.

A follow-up on the same LAN used a successful AX210 association on
channel 1 as the control. The AX210 monitor captured five beacons from
the target AP. USB monitoring on the RTL8188FTV captured 198 bulk-OUT
submissions containing probe requests on endpoint `0x02`. Every
completion returned `-EPROTO` (`-71`). The transmit path therefore
failed at USB during this run. The next comparison needs the same dongle
connected directly to another USB port.

A logical USB reset on port `1-2` left stock 4.0 failing RF and LLT
initialization. Toggling the root-hub port restored the stock network
interface after several re-enumerations. The kernel also recorded
`-EPROTO` on standard USB `GET_DESCRIPTOR` requests on that port. This
error occurs independently of Wi-Fi authentication and firmware TX.

After the dongle was plugged in directly on 7 December 2026, both
`rtl8xxxu` with stock 4.0 and the vendor driver with stock 15.2 joined
the WPA2 network on channel 1, obtained DHCP, and received all five
interface-bound pings from the SSH sender. The vendor driver then loaded
stock WoWLAN 15.2 for `s2idle`. A transient user systemd timer on the
sender logged one broadcast magic packet at 23:19:11 CET. The receiver
reported wake reason `0x21` at 23:19:12, resumed before the 50-second RTC
fallback, reloaded the normal NIC image, and passed five more pings.

## Live USB station power

The desktop test uses a directly connected `0bda:f179` adapter, the vendor
module built above, and a separate Wi-Fi interface for the primary route.
The RTL8188FTV joins a WPA2 access point on channel 1. Its traffic probes
bind to the USB interface and address a peer on the same LAN. Load the
module with `rtw_ips_mode=0 rtw_power_mgnt=0 rtw_lps_level=0` for the
initial association.

Use the vendor driver's `/proc/net/rtl8188fu/$IFACE/ps_info` controls.
Writing `1 2` selects MAX linked power saving at `rtw_lps_level=0`.
Writing `1 0` disables LPS. Writing `2 2` selects firmware-managed idle
power saving, and `2 0` disables IPS. Keep one mode disabled while
testing the other. The driver sends H2C `0x27` with `01 00 00` to enter
firmware IPS and `00 00 00` to leave it.
[Vendor power control source](https://github.com/libc0607/rtl8188fu-20230217/blob/752b5fa05040b3f8a5271082a270224df19fb42d/core/rtw_pwrctrl.c#L800-L866)

For LPS let the associated link idle until the driver reports entry.
Use the procfs `read_reg` entry to select an address and width in hex,
then read the same entry. Check that `CR` (`0x0100`) changes from
`0xff` to `0x3f`, `TXPAUSE` (`0x0522`) changes from `0x00` to `0xff`,
and `RCR` (`0x0608`) sets mask `0x00070000` for TIM parsing and
more-data interrupts. Send a burst of 100 interface-bound pings at
40 ms intervals. Check the leave counter and that the three registers
return to their active values while the station remains associated.
After five cycles, keep LPS enabled and send 601 pings at one-second
intervals. Check association, the driver's leave-failure counter, and
kernel messages across the ten-minute run.

For IPS disconnect the test profile and temporarily take the USB
interface out of NetworkManager management. Bring the network interface
administratively up while it is unassociated. This prevents background
scans from ending IPS before it can be sampled. Enable IPS and wait for
the entry counter to exceed the exit counter. Verify that `CR` drops
to `0x3f`, `TXPAUSE` rises to `0xff`, `MCUFWDL` (`0x0080`) stays
at `0xc6`, and `HMETFR` (`0x01cc`) clears. Trigger a passive scan on
the AP channel and confirm it finds the AP and increments the IPS leave
counter. Restore NetworkManager management and reconnect. Verify active
MAC registers and LAN traffic, no new firmware download, and zero
card-disable events in `ps_dbg_info`.

Both images passed on 7 December 2026 with Linux `7.0.0-44-generic`.

| NIC image | LPS cycles | Firmware IPS cycles | LPS burst replies | Ten-minute LPS replies |
| --- | ---: | ---: | ---: | ---: |
| Vendor 15.2 | 5/5 | 5/5 | 499/500 | 600/601 |
| Source 5.2 | 5/5 | 5/5 | 499/500 | 601/601 |

LPS restored all three active register states in every cycle. Both
ten-minute runs finished associated with zero driver-reported failures
to leave LPS. Source 5.2 recorded 82 LPS entries and 82 exits during its
ten-minute run. In every IPS cycle, the controller quiesced with
firmware still running, woke for a passive scan, then rejoined the AP
and passed three pings. The IPS cycles produced zero firmware reloads
and zero card-disable events.

The first two stock LPS attempts timed out waiting 12 seconds for an
idle window. A 10-second capture on the USB adapter showed 157 TCP
frames sent to its MAC with the onboard interface's IPv4 destination.
All five stock retries completed with a 90-second entry deadline.
The measurements cover controller state and traffic recovery.
The original USB capture and driver logs are retained with the local qualification artifacts.

## Wake on WLAN

`make station-wowlan-image` builds revision 5.3, which the driver loads to
suspend. It follows USB vendor WoWLAN 15.2 and leaves more to the boot ROM.

| Stock entry | Behavior | Source |
| --- | --- | --- |
| `0x9d91`, `0x9cba`, `0x87aa` | H2C `0x80`, `0x81` and `0x88`: wake settings, start and stop, report page | `wowlan_command.c` |
| `0x9b9a`, `0x9ebb` | Pausing the RX DMA, and the report the driver reads on resume | `wowlan_arm.c` |
| `0xa3e3`, `0xbb9a`, `0xbf17` | Inspecting received packets: wake matches, ARP and EAPOL | `wowlan_receive.c` |
| `0xb533`, `0xba28` | Group key renewal | `wowlan_key.c` |
| `0xca20`, `0xc7cd` | Wake signal, and loss of the access point | `wowlan_wake.c` |

ARP replies, the group key reply, keep-alive frames and the AES and SHA-1
operations are the ROM's. Vendor 15.2 replaces some of these with routines in RAM,
selected by bits that startup sets at `0x84a2` and `0x84a3`. This image clears the
bits, since it does not have those routines.

It differs from 15.2 in what it accepts:

- It ignores packets with a CRC or ICV error, and on a protected network acts on
  key and ARP frames only if they were encrypted.
- It installs a renewed group key only if the unwrapped key data has the expected
  header and the frame's replay counter is new. Otherwise it wakes the host.
- It does not reinstall a key that is already in use.
- It wakes the host to renew anything but a single CCMP group key. This includes
  TKIP group keys and networks with protected management frames.
- After losing the access point without permission to wake the host, it tells the
  driver so on resume.

It does not answer ARP requests on TKIP networks, or IPv6 neighbour solicitations.

The driver takes its transmit packet counter from the report. A report with a
counter that is too low would reuse packet numbers, so `make check-wowlan`
compares it to 15.2's after each test. That check sends both images the same
commands and packets, on a model of the controller in `wowlan_sim.py`. The chip
does the cryptography in hardware, which the model replaces.

## Comparison inputs

Install SDCC, its `ucsim_51` simulator, and Python 3 with the `cryptography`
module for the offline checks.
The Python emulator core is bundled with the [third-party notices](../../NOTICES.TXT).
Place the following inputs under `fixtures/local/` or set
`RTL8188F_FIXTURES` to an absolute path. Copy the USB 4.0 file from a
matching [linux-firmware installation](https://gitlab.com/kernel-firmware/linux-firmware/-/blob/main/rtlwifi/rtl8188fufw.bin)
and obtain the CODE dump with the [USB diagnostic](bootrom.md). The vendor USB files
are the corresponding byte arrays in the pinned driver's
`hal/rtl8188f/hal8188f_fw.c`, including their firmware headers.

```sh
python3 chips/rtl8188f/tools/extract_vendor_images.py \
    "$RTL8188FU_DRIVER/hal/rtl8188f/hal8188f_fw.c"
```

| Input | SHA-256 |
| --- | --- |
| Adapter [CODE dump](bootrom.md), `bootrom.bin` | `2bf5eda88f62a5f0508120e06207c34789f90a5c3ecf6e4a4871bf7cef234f66` |
| Linux-firmware USB 4.0, `rtl8188fufw.bin` | `e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f` |
| USB vendor 15.2 `hal8188f_fw-files/mp_8188f_fw_nic.bin` | `ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae` |
| USB vendor 15.2 `hal8188f_fw-files/mp_8188f_fw_wowlan.bin` | `8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c` |

## Dreame R9542 SDIO

The tested R9542 enumerated `sdio:c07v024CdF179` on controller SDC1.
The host negotiated a four-bit SDIO link at 25 MHz. Both recovered R9542
`8189fs.ko` files carry the same 15.2 NIC bytes as the USB vendor
reference.

The RAM diagnostic uses the `sun8iw15p1` support in Lindenis Linux
4.9.118 at commit `62e430a71305988c175539afca74e5c75d030ede`. Build
with `CONFIG_EVB_PLATFORM=y` for the register and clock layout in the
recovered Dreame device tree. Build the matching `8189fs.ko` with
`rtl8189fs-r9542-qualification.patch`. Its `fw_nic` parameter selects a
named image from the initramfs firmware directory and validates the RTL8188F
header, payload length, and checksum before the transfer.
[Lindenis Linux 4.9 source](https://github.com/lindenis-org/lindenis-v536-lichee-linux-4.9/tree/62e430a71305988c175539afca74e5c75d030ede)

For the original FEL station test, the module had `CONFIG_GPIO_WAKEUP=n`
and `CONFIG_WOWLAN=n`. The traced default build downloaded stock 15.2
and registered the wireless interfaces. Its last message was the GPIO
wake IRQ allocation. The next call, `enable_irq_wake()`, reaches the
Lindenis pinctrl wake callback and invokes the ARISC secure monitor
service. This service is unavailable in the FEL Linux handoff. The
station build retained `sdio_claim_irq()` for SDIO traffic.

The FEL boot verifies the DDR loader and the UART loader in SRAM. The
UART loader verifies the CRC-32 of the kernel, device tree, and
initramfs in DDR. The RAM diagnostic uses the stock WLAN enable pin PL5.
The AXP858's DCDC6 rail, named `vcc-wifi` in the stock device tree,
starts disabled under FEL. The diagnostic enables it at the stock 3.3 V
setting before raising PL5 and rescanning the SDIO bus. The image omits
NAND and other storage drivers.

On 9 December 2026 both stock 15.2 and source 5.2 passed the firmware
download checksum, reported the 8051 ready, opened `wlan0`, and received
probe responses from the same access point at 2417 MHz. Source 5.2
received that AP's probe response on three successive active scans.
The test covers firmware loading, station interface bring-up, and
active scanning over SDIO. Association, station power saving, and
WoWLAN remain separate from this run.

The [R9542 tools and configuration](../../host/sdio/r9542/README.md)
describe the RAM diagnostic inputs. The original build products and UART
logs are retained with the local qualification artifacts.

### R9542 GPIO wake

The retail device tree assigns `wlan_hostwake` to PL6 on the always-on
pin controller. Both recovered retail `8189fs.ko` files import
`sdio_claim_irq()` for SDIO traffic. The retail driver leaves management
of the GPIO wake IRQ to the `sunxi-wlan` platform driver.

Apply `r9542-fel-gpio-wake.patch` after the qualification patch. The
FEL diagnostic device tree begins its root compatible list with
`dreame,r9542-fel`. On that machine `sunxi-wlan` requests an active-low
PL6 wake IRQ and registers it with the device power-management core.
This keeps the IRQ enabled while the system enters suspend-to-idle.
The Linux 4.9 dedicated wake IRQ helper starts with the IRQ disabled
and expects the device's runtime PM callbacks to enable it.
`sunxi-wlan` has no such callbacks.

Build the radio driver with `CONFIG_GPIO_WAKEUP=y`,
`CONFIG_WOWLAN=y`, and `CONFIG_WAKEUP_TYPE=0x1` for the FEL wake
test. The driver programs the radio's wake output, and the platform
driver owns the host interrupt. The FEL pinctrl callback maintains the
interrupt's wake mask without issuing a secure monitor call. The
callback retains the original ARISC calls for the retail boot path.
Configure the FEL kernel with `CONFIG_SUSPEND=y`, `CONFIG_PM_DEBUG=y`,
`CONFIG_PM_SLEEP_DEBUG=y`, `CONFIG_DEBUG_FS=y`, and the Sunxi RTC driver.
Set `wakeup-source` on the RTC device-tree node for the fallback alarm.

After WPA2 association, enable WoWLAN with
`iw phy phy0 wowlan enable any` and use the driver's
`rtw_wakeup_event=1` filter for magic packets. This SDK driver exposes
the `any` trigger through nl80211. Use `freeze` to suspend and
`/sys/power/pm_wakeup_irq` to identify the interrupt that woke Linux.
Compare the GPIO and RTC counts in `/proc/interrupts` before and after
the trial.

On 9 December 2026 the R9542 associated at 2417 MHz with both station
images. The sender transmitted one UDP broadcast with the magic
payload about 15 seconds after each suspend began. Each trial set a
45-second RTC fallback.

| Station image | Packet | Result | Wake IRQ | Radio wake reason |
| --- | --- | --- | --- | --- |
| Stock 15.2 | Matching MAC, two trials | Resumed at 15.51 s in both trials | 28 (PL6) | `0x25` |
| Stock 15.2 | Wrong MAC | Resumed at 45.52 s, with no change in PL6 count | 186 (RTC) | `0x00` |
| Source 5.2 | Matching MAC, two trials | Resumed at 46.41 s and 45.64 s, with no change in PL6 count | 186 (RTC) | `0x00` |

Both positive stock trials incremented the WLAN IRQ count by one
and left the RTC count unchanged. The association was present after
resume in every trial. With source 5.2 running and Linux awake, driving
the radio's GPIO0 low pulled host PL6 low and incremented IRQ 28 once.
Restoring GPIO0 high returned PL6 to its idle level without another
interrupt. These trials predate the source wake image; see
[qualification status](../../QUALIFICATION.md#wake-on-wlan-with-source-53-sdio) for current
results.

The RAM build verifies suspend-to-idle. Retail deep suspend runs through
the stock secure monitor and ARISC firmware and has yet to be verified
with this change. Each trial uses the SDK's embedded SDIO wake image.
The `fw_nic` selection controls the station image before suspend and
after resume.

The [GPIO-wake kernel configuration](../../host/sdio/r9542/gpio-wake.config)
is included with the R9542 tools. The original boot images, checksums, and
UART logs are retained with the local qualification artifacts. The
diagnostic ran entirely from RAM.
