# RTL8188FTV C reconstruction

The RTL8188FTV station image builds from C and 8051 assembly and calls the
adapter's factory ROM at runtime. Revision 5.1 completed the live station
run described below.
The source-only boot diagnostic separately exercises early initialization
and a scheduler block, signal and resume cycle. The older emulator slice
and stock-backed test images remain available for comparison.

## Build and verify

`make` builds the station image and the three diagnostics
from local C and assembly. The source-only boot diagnostic (`build/rtl8188f/rtl8188f-source-boot.bin`)
is a raw RAM payload for `qualify-source-boot`. Its mailbox checkpoint is
reached after the scheduler exercise and before the driver's firmware-ready
handshake.

`make driver-image` explicitly builds the
stock-backed driver image (`build/rtl8188f/stock-backed/rtlwifi/rtl8188fufw.bin`)
using the factory payload as an input.

`make station-image` builds just the
station image (`build/rtl8188f/rtlwifi/rtl8188fufw.bin`) with the
RTL8188FTV header, version 5.1, and a fresh checksum. The link needs only
source-built objects. The local stock payload is used for
differential tests and for the explicit stock-backed build targets.
The station packager caps the download at 24 KiB including the checksum.
The relocatable code starts at `0x8390`, after the ROM's fixed rate tables.

The opt-in [USB power qualification](power-qualification.md) uses revision
5.2 and adds the reserved-page and inactive-power mailbox handlers. The
WoWLAN differential fixtures and vendor-driver build are documented there.

```sh
make check
```

`make check` builds the C slice, all three stock-backed images and the
on-card IRQ diagnostic. uCsim tests the linked station image through
`build/rtl8188f/station_boot.ihx`, a copy of the exact linker output used for packaging.
The overlays retain the stock vector and callback
layout. Each entry hook is checked against the expected stock bytes. The
packager verifies the 32-byte header and little-endian word XOR trailer,
round-trips the stock file and emits a fresh length and checksum.

| Target | Output relative to the project root | Reconstructed code |
| --- | --- | --- |
| `source-boot` | `build/rtl8188f/rtl8188f-source-boot.bin` | Reset, early adapter setup and source-only task registration, switch and wake. |
| `slice` | `build/rtl8188f/diagnostics/emulator_slice.bin` | Emulator slice with reset, IRQ entries, and some handler bodies. |
| `hybrid` | `build/rtl8188f/diagnostics/irq_pair_hybrid.bin` | Interrupt leaf `0xC8D8`. |
| `reset-hybrid` | `build/rtl8188f/diagnostics/reset_hybrid.bin` | Adds reset, the init table parser, and startup register writes at `0xC7E8` and `0xCC75`. |
| `mailbox-hybrid` | `build/rtl8188f/diagnostics/mailbox_hybrid.bin` | Adds mailbox collection and queue service, 24 command routes, and handlers for `0x14`, `0x25`, and `0x49`. |
| `media-qualification` | `build/rtl8188f/stock-backed/media-qualification.bin` | Adds the compiled media status handler, TX drain, and fixed TX pause callback to the stock-backed mailbox image. |

## Emulator results

- The IRQ leaf matches stock across 12 cases that check ACC, DPTR, PSW,
  register banks, stack balance, and both memory outcomes. The diagnostic
  reports `A5 5A 31 72 00 00`.
- The reset overlay matches stock from ROM reset through the host-ready
  indication. Stock and overlay reach the scheduler worker at `0xC801`
  after a synthetic analog-ready response. Separate tables exercise all
  four address-space forms and a 515-byte extended XDATA transfer.
- The source-only boot diagnostic starts at factory ROM reset and matches
  stock register and memory state before the scheduler at stock `0xBB39`.
  It publishes mailbox bytes `A5 18 02 9A 26 03` after task two blocks,
  task one posts its event, and task two resumes through the saved frame.
- The scheduler matches stock during startup task registration, worker
  transitions, invalid and duplicate registration, and inactive removal.
  Source worker dispatch, controller setup, firmware-ready publication,
  periodic diagnostics and analog startup are exercised by differential
  tests. These fixtures deliberately supply the remaining stock callees
  and simulate peripheral responses. The analog test covers both accepted
  ready values, the debug interrupt exit, and the 5000-retry timeout.
- The full H2C power-mode handler matches stock for XDATA, IDATA and CODE
  payloads, including extended options and the factory ROM handoff.
  The deferred worker matches the station beacon-window gates. Its
  radio state dispatcher matches 84 state and interrupt cases using
  source RAM and factory ROM.
- The maintenance worker's idle transition matches stock for disabled
  and rejected requests, a simulated idle and wake acknowledgement,
  and the link-state timeout.
- The source media status handler matches stock connect, disconnect,
  MAC ID ranges and role handling. The TX drain restores the previous
  pause both on completion and after its timeout. MAC ID rate setup
  matches the stock width, short guard interval and rate bitmap updates.
- The source-built mailbox completes eleven exchanges from the factory ROM
  collector through the RAM dispatcher without stock RAM loaded. The
  exchange cases include media status, MAC ID rate setup, power mode, RSSI and the
  unknown-command diagnostic.
- The C station initialization at `0xBC1D` matches stock for work queue,
  media, power, beacon and rate pointer setup before firmware-ready.
  Post-analog eFuse option parsing matches stock with primary values,
  fallback values and timeout responses.
- The special startup eFuse report matches stock for the debug register
  and queued-event paths, including missing primary and fallback bytes.
- The maintenance radio handler reproduces the MAC ID register and rate
  reports, request acknowledgement and interrupt restoration. Primary
  work reproduces rate reports, host overrides, and active adaptation
  for nonempty TX samples. The adaptation cases cover short samples,
  weighted increases and decreases, unchanged rates, and short guard
  interval changes. The rate tables at `0x8200–0x8386` are declared in C
  at the addresses used by factory ROM.
- The TX report interrupt matches stock through vector `0x8013` for the
  empty, pending, wrapped, and full queue cases. The source rate-feedback
  handler matches stock as a standalone leaf for invalid reports,
  acceptance, retries, and restoration of the saved rate.
- The station fixture runs the source interrupt vectors and matches stock
  for 32 beacon and power requests, including timer capture, watchdog
  retries, host power requests, and state 6 and 14 completions. The media
  power state machine matches 72 combinations of state and interrupt
  enable. Factory ROM uses the compiled beacon callbacks at `0x8167`
  and `0x816A`.
- Missed-beacon recovery through `0xC356` matches nine interrupt and
  tracking cases. The tests exercise timer capture, histogram thresholds,
  countdown interrupt masks, buffered frames and the scheduled task IDATA.
- The beacon-template completion tests cover TX register updates, RX filter
  handoff, TX drain timeout, and the controller rejection path.
- TX/RX template watchdogs match stock in 12 arming, retry and timeout cases.
  Eight cases verify template rotation, filter and radio register updates,
  with immediate indirect register completion modeled in uCsim. Thirteen
  more cases verify the template-window timer and extended TSF handling,
  including low-word rollover and reference TSF updates.
- The source station boot fixture uses the factory ROM and reaches
  firmware-ready, enters the host worker after a synthetic analog reply,
  collects H2C commands through the firmware interrupt vector, and dispatches
  media status, MAC ID rate setup and power mode before yielding to maintenance.
  The source host worker also advances a station rate from a synthetic
  TX sample before yielding to maintenance. The exercised rate command
  uses the source-declared table at `0x8200` and completes the ROM rate
  calculation.
- Four interrupt entries restore the interrupted context and reproduce
  selected trace, acknowledgement, scheduler and mailbox effects. Other
  events in the two large interrupt dispatchers still have placeholder
  handlers in the C slice.
- The mailbox collector matches eight BootROM callback scenarios. Command
  routing matches all stock table entries and three default opcodes in two
  register banks. Queue tests cover empty, consumed and wrapped states, and
  the three compiled handlers match stock for two byte values each.

## Card results

Tested on `0bda:f179`, RTL8188FU rev B (SMIC), ROM version 0. The source-only
boot image returned `A5 18 02 9A 26 03` after a RAM upload and stock 4.0
started again after a power cycle. A clean default build with neither the
stock firmware blob nor the emulator stubs reproduced the 1527-byte image.
Its SHA-256 is `b937bec1a249fc57c8365f2151e628f0e191441c97771d1f19aaea04ed59a82b`.

The 24,584-byte source station image (32-byte header and 24,552-byte RAM
payload) completed two relay cold boots through the unmodified
`rtl8xxxu` driver. The driver reported 5.0 and created the network
interface both times. Stock 4.0 was restored at the end. An earlier
25,280-byte image reached the reset entry but stalled while reading
initialization records above `0xDFFF`. A separate on-card CODE readback
showed incorrect data above that boundary.

On the Galaxy S21 FE 2.4 GHz WPA2 hotspot, both 4.0 and 5.0 completed a
directed scan, WPA2 authentication and DHCP. The 5.0 link stayed
associated for ten minutes and received 540 of 601 gateway ping replies.
It associated and obtained a lease again after disconnecting, with no
replies to the four immediate gateway pings. Stock also showed packet
loss and an authentication timeout on a reconnect attempt. The test
restored stock 4.0. In a separate comparison, 5.0 held the highest HT
rate with short guard interval while losing packets. The rate adaptation
regression test reproduced an incorrect retry limit from bytes that had
replaced the stock zero padding. Revision 5.1 uses the stock limit
explicitly and passes the emulator regression.

The 24,596-byte revision 5.1 image completed two cold boots, WPA2
association and DHCP with the same hotspot. The link stayed associated
for ten minutes and received 575 of 601 gateway ping replies (4.3% loss).
It received 19 of 21 replies after reconnecting and 20 of 21 after the
second cold boot. The test removed the firmware override and verified
that stock 4.0 started again. The SHA-256 of the tested image is
`16e671b80140dbe9dd85b10ba5af03a25f4c1e919b8da3cba3afdd80376783a8`.

The size-reduced revision 5.1 image (32-byte header and 23,278-byte RAM
payload) passed the same qualifier against a 2.4 GHz WPA2 access point
through the unmodified `rtl8xxxu` driver. It started twice and completed
association, DHCP, gateway pings and reconnect each time. Over ten minutes
it stayed associated and received 599 of 601 gateway ping replies (0.3%
loss). Stock 4.0 started again afterwards. This run restarted the adapter
by toggling USB authorization instead of cutting power with the relay, so
it did not cover a cold boot. Stock did not get a ten-minute comparison, and
the traffic was too light to say much about rate adaptation. The SHA-256 of
the tested image is
`5f4f6fb713c7253ec6886cce5958ba5a180315cee6a1a55b8c5c7b8bf0128775`.
The size-reduced 5.2 image has not run on a card.

Throughput was compared on a second machine with `speedtest-cli` against one
internet server. In five runs each, stock 4.0 and size-reduced 5.1 gave median
downloads of 39.1 and 37.4 Mbit/s and median uploads of 36.6 and 28.3 Mbit/s.
The upload gap did not repeat in a later session: stock uploaded 30.6 and
35.8 Mbit/s in two runs, size-reduced 5.1 uploaded 30.9 and the 5.1 build from
before the size work 34.1 in one run each. The driver reported MCS 7 at
40 MHz for stock and source builds alike, with the short guard interval in
some runs and without it in others. These are small samples over one link.

The on-card IRQ diagnostic returned `A5 5A 31 72 00 00`. The driver reported 4.1, 4.2 and
4.3 for the three test images during separate cold probes. The 4.2 and
latest 4.3 images each passed scan, two 2.4 GHz associations with DHCP,
and eight of eight interface-bound gateway pings. Driver loading and
station traffic were observed for 4.3. The 4.4 media qualification attempt
stopped at the stock network baseline because no 2.4 GHz network was
visible. The candidate was never uploaded and stock 4.0 was restored.
Individual H2C case execution was
verified in uCsim. The test header revisions are applied during the live
run to identify the image in the driver log.

```sh
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-source-boot
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-irq-pair
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-reset
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-host-mailbox
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-media-status
python3 chips/rtl8188f/tools/rtl8188f_load.py qualify-source-station --station-profile <UUID> --gateway <IPv4-address>
```

The reset, mailbox and media qualifiers accept `--station-profile <NetworkManager-UUID>` and
`--gateway <IPv4-address>` for the association, traffic and reconnect test.
The qualifier removes the firmware override and checks that stock 4.0
starts again. The SHA-256 of the untagged mailbox image tested on the card
was `9260be4684ecf897f2af1e2a527b5a5b4d892220487414c4373f006885be2a6a`.

The source station qualifier checks the stock baseline, cold-probes the
source image twice, checks scan, WPA2, DHCP and reconnect, and runs ten
minutes of interface-bound gateway traffic while monitoring for a
disconnect. It removes the temporary override before checking stock
firmware again. A profile with a fixed 2.4 GHz channel uses a directed
scan on that channel before each association.

## Access point

The Linux driver configures the AP and uploads beacon frames. The source
firmware handles the broadcast MAC ID and the per-client media and rate
commands. The boot fixture exercises these mailbox commands through the
interrupt vector and deferred worker using the factory ROM.

```sh
make check
python3 chips/rtl8188f/tools/rtl8188f_ap_qualification.py
# Or use a separate idle Wi-Fi adapter as the client.
python3 chips/rtl8188f/tools/rtl8188f_ap_qualification.py --peer <interface>
```

The AP test defaults to channel 6 and uses WPA2-PSK with CCMP and an isolated network
namespace for the USB radio and DHCP service. It prints a temporary
SSID and password for a second Wi-Fi device. The client should stay
connected when it reports that the test network has no internet access.
The test compares stock 4.0 and the source image, then removes the AP
and verifies that stock boots again.
With `--peer`, the test places the client radio in its own network
namespace and runs WPA2, DHCP, gateway pings and a client reconnect
for each firmware revision.

In the first on-card comparison, the Galaxy client completed WPA2 and
DHCP on both revisions. Stock replied to 8 of 11 ICMP requests and
source 5.1 replied to 38 of 61. The driver logged beacon-valid timeouts
on both revisions. The source AP reconnect wait timed out. A separate
4 MiB browser download also stalled on stock while using that phone.
With an Atheros AR9271 client, stock passed WPA2, DHCP and 31 of 31
gateway pings on the system driver. A subsequent bulk transfer wedged the
host driver before the source image was loaded.

The first version of the Linux 7.0 driver patch added receive bounds
checks. On channel 1, a diagnostic build with receive-length logging
completed the comparison on the card. The AR9271 received a DHCP lease
over WPA2-CCMP with each firmware revision. Both passed 31 of 31 gateway
pings before reconnect and 21 of 21 afterward. Each TCP transfer delivered
2 MiB at 2.10 Mbit/s in both directions before and after reconnect. The
qualifier restored the system driver and stock firmware after that run.

A second channel 1 comparison using the saved patched module ended in a
kernel panic during the stock 4.0 phase, after the 31 initial pings passed.
The host archived the panic in EFI pstore. Its trace shows a general
protection fault in the timer softirq while another CPU was running the
wireless receive path. The root cause and repeatability of AP traffic
remain open. Bulk validation on the desktop host is suspended.

The [updated driver patch](../../host/usb/rtl8xxxu-rx-bounds.patch)
checks the MAC header, PHY metadata length and receive channel before
forwarding 802.11 frames. RSSI accounting skips interfaces without a BSSID.
The AP qualifier requires the stock baseline to pass before uploading the
source image. The patch applies and builds against Ubuntu's
`linux-source-7.0.0=7.0.0-44.44` and the matching generic headers. The
candidate module has been checked offline. The panic's root cause remains open.

The [address map](../../chips/rtl8188f/symbols.tsv) is the source for the Ghidra
names and records which entries are C, native 8051 bridges, identified
firmware entries or factory ROM. The stock-backed builds still rely on
the original worker bodies, remaining interrupt and H2C handlers, and radio
control paths.

The source station mailbox routes cover the station commands exercised by
the current Linux driver fixtures. The remainder of the vendor command set
is tracked in the map.
