# Adding a chip

Each chip lives in `chips/<name>/` and is built with `make CHIP=<name>`. Start
from the shared build rules and tools, not from a copy of the RTL8188F source:
ROM addresses, RAM layout and callbacks differ between chips.

## Inputs to collect first

- The vendor firmware image for the chip, to compare behaviour against.
- A dump of the chip's boot ROM. See the RTL8188F
  [ROM reader](rtl8188f/bootrom.md) for the approach.
- The vendor driver headers, for register names and the download sequence.

## What to recover

| Item | Where it goes |
| --- | --- |
| CODE load address and RAM limit | `chip.py`, `chip.mk` |
| Image signature, category and version | `chip.py` |
| Boot ROM entry points | `include/rom.inc`, `include/rom.h` |
| Hardware registers and RAM state | `include/regs.h`, `include/xram.h` |
| Vectors and callbacks the ROM calls at fixed addresses | assembly with `.org` |
| Tables the ROM reads | C with `__at` |
| Names for stock and ROM addresses | `symbols.tsv` |

## Files to create

`chips/<name>/chip.py` defines `CODE_BASE`, `STATION_RAM_END`, `MAX_PAYLOAD`,
`SIGNATURE`, `CATEGORY`, `VERSION`, `HEARTBEAT_ADDRESSES` and
`STATIC_IRAM_LIMIT`.

`chips/<name>/chip.mk` sets these variables and defines at least an `all` target:

| Variable | Meaning |
| --- | --- |
| `CODE_BASE` | Same value as in `chip.py`. |
| `SRC_DIRS` | Directories holding `.c` and `.asm` files. File names must be unique across them. |
| `HEADERS` | Headers that trigger a rebuild. |
| `SRC_CFLAGS` | SDCC compile flags, including `-I` paths. |
| `ASFLAGS`, `ASM_INCLUDES` | Assembler include path and `.inc` files. |

Compile and assembly rules come from `mk/compile.mk`. `$(call objs,...)` turns
module names into objects and `$(call link,output,flags)` links them. Package a
linked image with `tools/pack_station_image.py`.

Scripts in `chips/<name>/tools/` should start with `import _shared`; copy
[_shared.py](../chips/rtl8188f/tools/_shared.py), which selects the chip from its
own location. The reference inputs directory is read from `<NAME>_FIXTURES`.

## Hardware qualification

`tools/usb_qualify.py` runs the test series for USB adapters. A chip adds
`chips/<name>/tools/qual_profile.py`, which describes its adapter, images and
vendor driver, and a wrapper script like the RTL8188F's
[qualify.py](../chips/rtl8188f/tools/qualify.py).

## Sharing code between chips

Move a source file to `common/` only after two chips are shown to need the same
behaviour. Then run `make check-hashes` for each chip that has recorded hashes.

## RTL8188E (including RTL8188EUS)

`chips/rtl8188e/` builds the heartbeat, code-space reader and
[source boot diagnostic](../chips/rtl8188e/README.md) at
`0x4000`. The vendor USB image, signature `0x88e1`, is mapped in
[rtl8188e/firmware-map.md](rtl8188e/firmware-map.md). A boot ROM dump is not
part of the tree: `rtl8188e_load.py dump` writes
`fixtures/local/rtl8188e-bootrom.bin`, and the FTV file
`fw/blobs/rtl8188/bootrom.bin` is a different chip.
