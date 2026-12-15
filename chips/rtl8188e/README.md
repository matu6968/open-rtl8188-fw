# RTL8188EUS v28 NIC reconstruction

`make CHIP=rtl8188e` builds the NIC image for Linux `rtl8xxxu`, the raw
8051 payload, the heartbeat diagnostic and the ROM reader. The NIC
firmware links at `0x4000` and starts through the RTL8188EUS factory ROM.
It publishes the firmware-ready bit and starts both scheduler tasks.
The maintenance task handles initialization offload, including I/O
records and eFuse-derived PHY patches.

```sh
make CHIP=rtl8188e check-source
make CHIP=rtl8188e check
make CHIP=rtl8188e station-qualification-image
```

`check-source` checks the linked diagnostic and runs without vendor fixtures.
`check` also uses `ucsim_51`, the v28 `rtl8188eufw.bin`, and the 64 KiB
`rtl8188e-bootrom.bin` from the attached part. Place the fixtures in
`fixtures/local/` or set `RTL8188E_FIXTURES`. In the research checkout the
firmware fixture can also be found in `fw/blobs/rtl8188/`. The build itself
links only the project's sources and the SDCC runtime.

The differential suite reaches firmware-ready through factory ROM and
compares the primary IRQ, both tasks, and mailbox commands through the
scheduler. It also checks media status, TX drain and MAC reset, station
power mode changes, beacon timing and DTIM, PS-Poll and null frames, P2P
power saving, and idle entry and wake. The simulator models the hardware
handshakes explicitly.

The qualification target wraps the linked code for Linux `rtl8xxxu` as
`build/rtl8188e/qualification/rtlwifi/rtl8188eufw.bin`. It reports
revision 28.1. The source check verifies the header, checksum and payload
against the linked diagnostic. With SDCC 4.5.0 the firmware occupies
16,376 bytes before the two-byte checksum.

The [USB qualifier](tools/qualify.py) compares stock v28.0 and source
v28.1 through `rtl8xxxu`. It uses a saved WPA-Personal profile for the USB
station and a separate, connected Wi-Fi interface as its traffic peer.
It runs scan, association, DHCP, bidirectional TCP, reconnect, and
sustained ping inside a temporary network namespace. The firmware
override is staged in `/run`. The qualifier restores the original path
and binding after the trials.
[USB station results](../../docs/rtl8188e/firmware-map.md#usb-station-qualification)

The [firmware map](../../docs/rtl8188e/firmware-map.md) records the runtime
coverage and the detached stock blocks. The [symbol map](symbols.tsv)
links stock entry points to their reconstructed names.

## Hardware qualification

[qualify_series.py](tools/qualify_series.py) runs the long series against a wired
OpenWrt test router, with the profile in [qual_profile.py](tools/qual_profile.py):
cold starts, throughput, soaks, router reboots, suspend, power saving and Wake on
WLAN. Stock 28.0 is the control. See the
[results](../../QUALIFICATION.md#rtl8188eus-series-2026-12-12-to-2026-12-15).

```sh
make CHIP=rtl8188e station-qualification-image wake-usb-image
chips/rtl8188e/tools/build-vendor-module.sh ../../../rtl8188eus
sudo python3 chips/rtl8188e/tools/qualify_series.py --dry-run --suspend-tests
sudo python3 chips/rtl8188e/tools/qualify_series.py --smoke
sudo python3 chips/rtl8188e/tools/qualify_series.py --suspend-tests
sudo systemd-inhibit --what=idle:sleep:handle-lid-switch \
    python3 chips/rtl8188e/tools/qualify_series.py --only overnight --images open
```

`make CHIP=rtl8188e check-hashes` checks that the images are the ones named in
[golden.sha256](golden.sha256).

## USB Wake on WLAN

`make CHIP=rtl8188e wake-usb-image` builds the v28.2 USB magic-packet
wake image at `build/rtl8188e/wowlan/wake-usb.bin`. The vendor `8188eu`
driver loads this image when suspending an associated station and loads
the NIC image again on resume. The wake image links from SDCC sources
and uses the chip's existing boot ROM.

`make CHIP=rtl8188e check-wowlan` compares the command fields and receive
routines against the T-series v28 wake fixture and exercises a source
boot, arm and magic-packet signal in uCsim. See the [wake build and
qualification notes](../../docs/rtl8188e/wowlan.md) for the driver setup,
hardware results and features outside the tested USB magic-packet path.
