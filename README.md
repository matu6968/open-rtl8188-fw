# Open RTL8188F and RTL8189F firmware

This is a source preview of the 8051 RAM firmware for Realtek RTL8188F-family
802.11n radios. It builds from C and assembly and uses the adapter's factory
ROM at runtime.

| Interface | Hardware exercised | Results |
| --- | --- | --- |
| USB | RTL8188FTV / RTL8188FU, `0bda:f179` | Station traffic on 5.1 with Linux `rtl8xxxu`. Revision 5.2 passed five linked power-saving (LPS) and five firmware-managed idle power-saving (IPS) cycles with the patched vendor driver. |
| SDIO | RTL8189FS in the Dreame R9542, `024c:f179` | Revision 5.2 downloaded successfully, completed active scans, and associated with a WPA2 access point using the patched `8189fs` driver. |

Source-built Wake on WLAN (WoWLAN) remains in development. The emulator tests
cover individual routines. Broader AP qualification is open. The
[qualification notes](docs/rtl8188f/power-qualification.md) and
[reconstruction notes](docs/rtl8188f/reconstruction.md) describe the test setups,
results, and limits.

## Layout

| Path | Contents |
| --- | --- |
| [chips/rtl8188f/](chips/rtl8188f/README.md) | Everything specific to the RTL8188F family: source, headers, symbol map, tests and hardware tools. |
| `common/include/` | 8051 memory access macros shared by all chips. |
| `tools/` | Chip-independent packaging and emulator tools. |
| `mk/` | Build rules shared by all chips. |
| `docs/` | Per-chip notes, and [how to add a chip](docs/adding-a-chip.md). |
| `host/` | Host driver patches and board bring-up tools. |

## Build and check

Install GNU Make 4.3 or later, the SDCC MCS-51 toolchain, and Python 3. The
source preview was built with SDCC 4.5.0. `make` builds `CHIP=rtl8188f`,
currently the only chip.

```sh
make
make station-power-image
make check-source
```

| Target | Output |
| --- | --- |
| `make` | Station 5.1 at `build/rtl8188f/rtlwifi/rtl8188fufw.bin`, the raw boot diagnostic at `build/rtl8188f/rtl8188f-source-boot.bin`, and the heartbeat and ROM reader under `build/rtl8188f/diagnostics/`. |
| `make station-power-image` | Station 5.2 at `build/rtl8188f/usb-power/rtlwifi/rtl8188fufw.bin`. This image adds the power-qualification mailbox handlers. |
| `make check-hashes` | Fails if a shipped image differs from the hashes recorded for SDCC 4.5.0. |
| `make check-source` | Tests the Python emulator profiles, firmware headers, checksums, and linked payloads from a fresh source checkout. |

The full differential tests require `ucsim_51` and the local
[comparison inputs](docs/rtl8188f/power-qualification.md#comparison-inputs). With
those files under `fixtures/local/`, run `make check check-wowlan`. Set
`RTL8188F_FIXTURES` to use another directory.

## Use with a host driver

- **USB station.** Linux `rtl8xxxu` requests `rtlwifi/rtl8188fufw.bin`.
  Preserve the system's stock file and use station 5.1 under that name
  in the firmware override directory for the test kernel. Reprobe the
  adapter to load it. The [USB tools and notes](docs/rtl8188f/firmware-map.md#tools)
  cover loading via a relay and restoring the stock driver.
- **USB power saving.** The [USB qualification patch](host/usb/rtl8188fu-power-qualification.patch)
  lets the pinned vendor driver select revision 5.2 by filename. Follow
  the [host module instructions](docs/rtl8188f/power-qualification.md#host-module).
- **SDIO station.** The [R9542 guide](host/sdio/r9542/README.md) explains
  how the patched `8189fs` driver selects the same 5.2 image with the
  `fw_nic` parameter. This configuration was tested on the R9542.

## License

The firmware source is provided under [GPL version 2](COPYING) with
the permissions in [COPYING.exceptions](COPYING.exceptions). See
[NOTICES.TXT](NOTICES.TXT) for third-party code and patch provenance.
