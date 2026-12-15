# Open RTL8188F, RTL8189F and RTL8188EUS firmware

Open 8051 RAM firmware for Realtek RTL8188F-family and RTL8188EUS 802.11n radios.
It builds from C and assembly and uses the adapter's factory ROM at runtime.
The current release is [1.0.0](CHANGELOG.md).

| Interface | Tested hardware | Station | Power saving | Wake on WLAN |
| --- | --- | --- | --- | --- |
| USB | RTL8188FTV / RTL8188FU, `0bda:f179` | Linux `rtl8xxxu`, also as an access point | Patched vendor driver | Patched vendor driver |
| SDIO | RTL8189FS in the Dreame R9542, `024c:f179` | Patched `8189fs` driver | Patched `8189fs` driver | Patched `8189fs` driver |
| USB | RTL8188EUS, `0bda:8179` | Linux `rtl8xxxu` | Patched vendor `8188eu` driver | Patched vendor `8188eu` driver |

Wake on WLAN needs a patched Realtek driver, because Linux `rtl8xxxu` does not
support it. One adapter of each USB chip and one robot were tested, against one router. See the
[qualification status](QUALIFICATION.md) for results and what was not covered.
The [power](docs/rtl8188f/power-qualification.md) and
[reconstruction](docs/rtl8188f/reconstruction.md) notes describe earlier work.

To use a release, see [installing the firmware](docs/install.md).

## Layout

| Path | Contents |
| --- | --- |
| [chips/rtl8188f/](chips/rtl8188f/README.md) | Everything specific to the RTL8188F family: source, headers, symbol map, tests and hardware tools. |
| [chips/rtl8188e/](chips/rtl8188e/README.md) | RTL8188EUS v28 source-built NIC and Wake on WLAN firmware, diagnostics, and its [qualification results](QUALIFICATION.md#rtl8188eus-series-2026-12-12-to-2026-12-15). |
| `common/` | 8051 memory access, initialization, scheduler and interrupt code shared between chips. |
| `tools/` | Chip-independent packaging and emulator tools. |
| `mk/` | Build rules shared by all chips. |
| `docs/` | Per-chip notes, and [how to add a chip](docs/adding-a-chip.md). |
| `host/` | Host driver patches and board bring-up tools. |

## Build and check

Install GNU Make 4.3 or later, the SDCC MCS-51 toolchain, and Python 3. The
released images were built with SDCC 4.5.0. `make` defaults to
`CHIP=rtl8188f`. Use `make CHIP=rtl8188e` for RTL8188EUS firmware.

```sh
make
make station-power-image station-wowlan-image
make check-source
```

| Target | Output |
| --- | --- |
| `make` | Station 5.1 at `build/rtl8188f/rtlwifi/rtl8188fufw.bin`, the raw boot diagnostic at `build/rtl8188f/rtl8188f-source-boot.bin`, and the heartbeat and ROM reader under `build/rtl8188f/diagnostics/`. |
| `make station-power-image` | Station 5.2 at `build/rtl8188f/usb-power/rtlwifi/rtl8188fufw.bin`. This image adds the mailbox handlers for power saving with the vendor drivers. |
| `make station-wowlan-image` | Wake on WLAN 5.3 at `build/rtl8188f/wowlan/rtlwifi/rtl8188fufw_wowlan.bin`. The vendor drivers load it to suspend. |
| `make check-hashes` | Fails if a shipped image differs from the hashes recorded for SDCC 4.5.0. |
| `make release` | Checks the images, then collects them in `build/release/`. |
| `make check-source` | Tests the Python emulator profiles, firmware headers, checksums, and linked payloads from a fresh source checkout. |

The full differential tests require `ucsim_51` and the local
[comparison inputs](docs/rtl8188f/power-qualification.md#comparison-inputs). With
those files under `fixtures/local/`, run `make check`. Set
`RTL8188F_FIXTURES` to use another directory.

## Use with a host driver

[Installing the firmware](docs/install.md) covers each of these.

| Image | Header revision | Driver |
| --- | --- | --- |
| Station | 5.1 | Linux `rtl8xxxu`, as `rtlwifi/rtl8188fufw.bin` |
| Station with power saving | 5.2 | Patched vendor `8188fu` or `8189fs`, with `fw_nic` |
| Wake on WLAN | 5.3 | Patched vendor `8188fu` or `8189fs`, with `fw_wowlan` |

The drivers log the header revision. It is separate from the release number.

## License

The firmware source is provided under [GPL version 2](COPYING) with
the permissions in [COPYING.exceptions](COPYING.exceptions). See
[NOTICES.TXT](NOTICES.TXT) for third-party code and patch provenance.
