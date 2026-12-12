# Ghidra: RTL8188EUS 8051 image

Program `rtl8188eus-code.bin` in the Ghidra project
`fw/rtl8188e/ghidra-project`, folder `/`. Language `8051:BE:16:default`.
The loaded bytes are the 64 KB code-space dump with the vendor NIC payload
(`rtl8188eufw.bin` after its 32-byte header, 15230 bytes) written over
`0x4000`. Auto-analysis after the vector disassembly produced 49 firmware
functions, from `0x4000` through `0x7B4D`. No decompile failed. The pseudo-C
is in [fw/rtl8188e/decompiled](../../../../rtl8188e/decompiled).

Names that the export applied are in
[symbols.tsv](../../chips/rtl8188e/symbols.tsv). `0x4549` is the 3-byte
Keil switch walker. Each `LCALL` to it is marked call-return, and the
inline table that follows the call is cleared so it is not decoded as code.

## Reset path

`0x0000` is `LJMP 0x26E4` (`rom_reset` / `rom_startup`). That function
clears internal RAM from `0x7F` downward and writes 2048 XDATA zeros from
`0x8000`. `rom_firmware_ready` at `0x3292` returns 1 when XDATA `0x0080`
bit 1 (`MCU_FW_DL_READY`) is set. The caller at `0x2FDC` skips
`LCALL 0x4000` otherwise. With XRAM cleared, uCsim stops at the `SJMP $`
at `0x3000` and does not enter the image. See [compare.md](compare.md).

## Firmware entry

`0x4000` is `LJMP 0x459B` (`fw_reset`). `0x45D9` is `apply_init_table`.
It walks `DAT_CODE_461e` until a `0x00` opcode, the same record shapes as
the FTV walker. Startup then pushes the address at `0x462F` and returns to
`fw_entry` at `0x50F6`.

The decompiler renders the two `REG_MCUFWDL` updates as calls to
`rom_store_r5_at_r7` (`0x321E`): first `DAT_EXTMEM_0080 | 0x80`, then
`DAT_EXTMEM_0080 | 0x40`. Those are `MCU_FW_RAM_SEL` and
`MCU_WINT_INIT_READY`. It also stores `0xFF` at `DAT_INTMEM_20`.

## Reproduce

```sh
python3 chips/rtl8188e/tools/pack_ghidra_image.py
$(GHIDRA)/support/analyzeHeadless fw/rtl8188e/ghidra-project rtl8188e \
  -process rtl8188eus-code.bin -noanalysis \
  -scriptPath chips/rtl8188e/tools \
  -postScript ExportRtl8188e.java \
    fw/rtl8188e/decompiled chips/rtl8188e/symbols.tsv 0x4000 0x7b7e
```

`GHIDRA` is the Ghidra 12.2 install. The first import uses `-import` on
`fw/rtl8188e/rtl8188eus-code.bin` with `-processor 8051:BE:16:default` and
`-loader BinaryLoader -loader-baseAddr 0`. Run the headless command from
`fw/rtl8188f/production-fw` so the script paths match, or pass absolute
paths. Re-import with `-overwrite` after rebuilding the image.
