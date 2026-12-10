# Ghidra: RTL8188FTV 8051 image

Program `rtl8188fufw-code.bin` in the open Ghidra project, folder `/rtl8188f`.
Language `8051:BE:16:default`. The loaded bytes are the low 32 KB of
`bootrom.bin` with the stock payload
(`rtl8188fufw.bin` after its 32-byte header) written over `0x8000`.
Auto-analysis plus the vector disassembly produced 455 functions. No ASCII
strings of length 5 or more were found.

## Reset path

`0x0000` is `LJMP 0x4F87` (`rom_startup`). That function clears internal RAM
from `0x7F` downward, writes a run of zeros through `MOVX` with `DPTR`
starting at `0x8000`, sets `SP` to `0xBF`, then walks an init table at
`0x7C27`. The walk ends on a `0x00` byte. It then calls `0x74C6`.

`0x74C6` calls the firmware vector at `0x8000` when ROM routine `0x7C5A`
returns 1. The routine returns XDATA `0x0080` bit 1 (`MCU_FW_DL_READY`).
With XRAM cleared, uCsim skips this call and reaches the `SJMP $` at `0x74F6`.
The differential checks seed `0x0080` and reach the firmware from ROM reset.
See [compare.md](compare.md).

## Firmware entry

`0x8000` is `LJMP 0x877D`. `0x877D` is a jump to `apply_init_table` at
`0x87BB`. The interpreter is the same shape as `rom_startup`'s, with the
table at `0x8800` instead of `0x7C27`.

The bytes at `0x8800` are:

```
41 95 11 00
41 95 12 00
41 95 19 00
00
```

The `0x00` ends the walk. Each `0x41` record is the one-byte store form
the decompiler emits for bits 7 clear and 6 set: opcode, two address
bytes, one value. The tail at `0x84DD` saves the hardware SP at IDATA
`0x86` and writes `0x30` to upper IDATA `0x81` via `@R0`. It pushes the
continuation from fixed CODE address `0x880D`, sets up timer 0, enables
interrupts and returns to `0xBB20`. The ROM caller still has its return
address on the stack.

## One interrupt entry

Vector `0x8013` jumps to `0xB527`. The first instructions are `PUSH A`,
`PUSH B`, `PUSH DPH`, `PUSH DPL`, `PUSH PSW`, then `MOV PSW,#0` and
pushes of `R0` through `R7`.

## Address map

[`symbols.tsv`](../../chips/rtl8188f/symbols.tsv) records the currently named
addresses and their contracts. `ApplyRtl8188fSymbols.java` applies the map
to the combined stock image after verifying its CODE SHA-256. At `0x8AE4`
it marks the call to `0x8757` as a tail transfer so Ghidra can distinguish
the inline command table at `0x8AE7` from instructions.
