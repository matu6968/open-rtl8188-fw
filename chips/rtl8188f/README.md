# RTL8188F family firmware

Covers the RTL8188FU / RTL8188FTV (USB) and the RTL8189FS (SDIO). Both load the
same image, `rtl8188fufw.bin`, so there is no separate RTL8189F source.

## Layout

| Path | Contents |
| --- | --- |
| `chip.mk` | Module lists, link addresses and targets. |
| `chip.py` | Image header fields and memory limits used by the tools. |
| `include/` | `regs.h` (hardware registers), `xram.h` (shared RAM state), `rom.h` and `rom.inc` (boot ROM), and one header per subsystem. |
| `src/boot` | Reset, vectors and adapter bring-up. |
| `src/kernel` | Task scheduler, workers and periodic diagnostics. |
| `src/rom` | Bridges into the boot ROM. |
| `src/irq` | Interrupt dispatch. |
| `src/h2c` | Host mailbox commands. |
| `src/power` | Power transitions and beacon power interrupts. |
| `src/beacon` | Missed beacons and beacon templates. |
| `src/rate` | Rate adaptation and the ROM rate tables. |
| `src/station` | Station defaults, media status and eFuse report. |
| `src/wowlan` | Wake on WLAN. |
| `diag/` | Diagnostics, probes and emulator-only code. Not part of the station images. |
| `tools/` | Differential tests, the USB loader and the Ghidra script. |
| `symbols.tsv` | Names for stock firmware and ROM addresses. |

## Images

| Target | Version | Payload | Spare |
| --- | --- | --- | --- |
| `make station-image` | 5.1 | 23238 bytes | 1338 bytes |
| `make station-power-image` | 5.2 | 23248 bytes | 1328 bytes |
| `make station-wowlan-image` | 5.3 | 15574 bytes | 9002 bytes |

The ROM reads firmware RAM only up to CODE `0xdfff`, which limits the payload to
24576 bytes. For comparison, the stock 4.0 payload is 20988 bytes. The 5.2
profile compiles the mailbox routes with `FW_PROFILE_POWER_SAVE`.

5.3 is the Wake on WLAN image. The vendor driver loads it to suspend and puts the
running image back on resume. Its header has category `0x30`, which the driver
patches require. It leaves out rate adaptation and beacon templates, and compiles
the modules it changes with `FW_PROFILE_WOWLAN`. See
[Wake on WLAN](../../docs/rtl8188f/power-qualification.md#wake-on-wlan).

## Code size

- SDCC's `--opt-code-size` and `--max-allocs-per-node` do nothing for this
  target. Per-file switches that help are in `chip.mk`.
- `__reentrant` stack frames are expensive, but removing the keyword, or using
  `__critical`, can make the compiler claim static internal RAM that the ROM
  layout may not leave free. `make size` fails when that happens.
- Cheaper: `DATA_AT()` for fixed internal RAM below `0x80`, keeping variables
  in the cells stock used, and passing two bytes as one argument.

## Fixed CODE addresses

| Address | Contents |
| --- | --- |
| `0x8000` | Reset and interrupt vectors. |
| `0x8080` to `0x81ff` | Callbacks that the ROM calls at fixed addresses. |
| `0x8200` to `0x8386` | Rate tables that the ROM reads. |
| `0x8390` onwards | Compiled code and constants. |

## Internal RAM byte 0x20 belongs to the ROM

The boot ROM's interrupt vectors test bits in IDATA `0x20` and pass an interrupt
to the firmware only if its bit is set; otherwise a ROM stub returns without
acknowledging it. Startup sets all eight bits, and nothing may change them
afterwards.

SDCC puts bit variables there, including ones it creates itself to hold the
result of `a && b`, `x <= y` or `c ? a : b`. Such temporaries once left the
firmware deaf to host commands during power saving. Write these as `if`
statements. `make size` and `make check-source` fail if any module contains a bit
variable.

## Changing the source

- Link order in `chip.mk` determines code layout. Add modules with care.
- Run `make check-hashes` after a change meant to leave the firmware alone.
  After an intended change, update `golden.sha256`.
- `make size REF=<commit>` shows what a change did to code size. It also fails if
  the compiler claims more static internal RAM than the ROM layout leaves free.
- After a change that should only affect code generation, run
  `make check-equivalence REF=<commit>`. It compares the XDATA access order of
  both builds in an emulator, and lists the entry points it covered.
- Run `make check` with the reference inputs, or `make check-wowlan` for Wake on
  WLAN alone. These are emulator tests; qualify behaviour changes on hardware too.
- Names in `regs.h`, `xram.h` and `rom.inc` come from the recovered code or the
  vendor headers. Leave an address numeric until its purpose is known.

## Hardware qualification

`tools/qualify.py` runs the long qualification against a wired OpenWrt router
(default `192.168.2.1`, reached over SSH as root, with `iperf3` installed and a
`wwan` network for the AP tests). It covers cold starts, throughput against
stock, recovery, a soak with group rekeys, idle, TKIP and WEP, router reboots,
suspend, AP mode, and, on the patched vendor driver, power saving of the 5.2
image and Wake on WLAN.
It asks for each replug, saves results as it goes and resumes where it stopped.

```sh
make station-image station-power-image station-wowlan-image
chips/rtl8188f/tools/build-vendor-module.sh /path/to/rtl8188fu-20230217
sudo python3 chips/rtl8188f/tools/qualify.py --dry-run --suspend-tests
sudo python3 chips/rtl8188f/tools/qualify.py --smoke
sudo python3 chips/rtl8188f/tools/qualify.py --suspend-tests
```

Plug in only the adapter under test, and give a second adapter its own results
with `--label NAME`. Two runs cannot share a computer or router: the suite swaps
drivers, suspends the machine and reconfigures the access point.

Results are written under `build/qual/rtl8188f/`, which `make clean` keeps. If a
run is interrupted, `--restore` undoes its changes to the computer and router.
AP mode runs last because an earlier AP test of this chip ended in a host kernel
panic.

The Wake on WLAN tests (with `--suspend-tests`) suspend the computer, for two hours
in the last of them. The router sends magic packets, renews the group key, or
reboots meanwhile. `--wow-tests` selects tests, and
`--wow-nic vendor --wow-images vendor-wow` runs the vendor images as a control.

## Notes

- [Reconstruction](../../docs/rtl8188f/reconstruction.md)
- [Firmware map](../../docs/rtl8188f/firmware-map.md)
- [Power qualification](../../docs/rtl8188f/power-qualification.md)
- [Boot ROM](../../docs/rtl8188f/bootrom.md)
- [Emulator comparison](../../docs/rtl8188f/compare.md)
- [Ghidra setup](../../docs/rtl8188f/ghidra.md)
