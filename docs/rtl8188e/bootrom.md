# RTL8188EUS code-space dump

The host vendor read path sees XDATA, not CODE. `romdump.bin` is an 8051
image linked at `0x4000`. It walks the 64 KB code space with `MOVC A,@A+DPTR`
and publishes each byte in `REG_HMEBOX_EXT_0` (`0x01F0`): sequence, byte,
address low, address high. Sequence 0 means the word is not ready. The host
writes the same sequence to `REG_HMEBOX_EXT_1` (`0x01F4`) to ack.
`0x01F5` is `0x11` while the walk runs and `0x22` after address wrap.

The loader power-cycles the dongle first: open `/dev/ttyUSB0` (relay
released, VCC off), remove `rtl8xxxu`, `8188eu` and `r8188eu`, install a
one-shot `/run/modprobe.d` hold so udev cannot bind them on the way back,
then close the port. It follows `rtl8188e_disabled_to_emu`,
`rtl8188e_emu_to_active` and `rtl8188eu_power_on`, then the same 4 KB page
download as `rtl8xxxu_download_firmware`. The 8051 reset is
`rtl8188eu_reset_8051` (toggle `SYS_FUNC` CPU enable). `--vendor-reset`
selects `_8051Reset88E` instead. On the dongle used here the first reset
was enough: the heartbeat image wrote `a5 5a 00 00 00 a5` at `0x01F0`
before the dump was taken.

## File

`fixtures/local/rtl8188e-bootrom.bin`, 65536 bytes, every address filled.
That directory is not part of the source tree. Do not replace this file
with `fw/blobs/rtl8188/bootrom.bin`. That blob starts `LJMP 0x4F87` and is
the RTL8188FTV ROM.

- No 16 KB mirror of `0x0000`–`0x3FFF` at `0x4000`, `0x8000` or `0xC000`.
- No 256-byte page is all `0xFF`.
- Below `0x4000`, 16086 of 16384 bytes are not `0xFF`.
- `0x4000` for the length of `romdump.bin` (179 bytes) matches the reader.
  That window is IMEM left by this run. The stock firmware image is the
  separate blob, loaded over `0x4000`.
- Bytes outside those 179 bytes are also mostly not `0xFF`, in every 4 KB
  slice through `0xFFFF`. This file does not show an empty upper half.

## Reset bytes

ucsim decodes the start of the dump as:

```
0000  LJMP  0x26E4
0003  NOP
```

`0x26E4` clears internal RAM from `0x7F` downward, then sets `DPTR` to
`0x8000` and writes 2048 zeros through `MOVX` (`R6` is 8, `R7` is 0, so
the inner `DJNZ` runs 256 times and the outer one runs 8). It is the same
shape as the FTV reset at `0x4F87`, at a different address.

`0x3292` reads XDATA `0x0080` and returns `R7 = 1` only when bit 1 of that
byte is set. The caller at `0x2FDC` skips `LCALL 0x4000` when the return
is not 1. Bit 1 is `MCU_FW_DL_READY`. With XRAM cleared, a reset run does
not enter the image. See [compare.md](compare.md).

## Call targets from the NIC image

The startup descent in [firmware-map.md](firmware-map.md) reaches five
addresses below `0x4000`. None of them is `0xFF` in this dump:

```
2B27  MOV 24,R6
2DA7  MOV DPTR,#8760
321E  SETB C
3277  CLR A
32AA  MOV A,R7
```

`0x321E` is the helper the version 28 and version 8 prologues call with
`R7 = 0x80`. The bytes store `R5` through `MOVX @DPTR` after setting
`DPL` from `R7` and `DPH` to 0, with bit `0xAF` held off across the store,
then `LCALL 0x32BB` and `RET`.

## Reproduce

```sh
make CHIP=rtl8188e
python3 chips/rtl8188e/tools/rtl8188e_load.py dump -o fixtures/local/rtl8188e-bootrom.bin
python3 chips/rtl8188e/tools/rtl8188e_load.py check-rom fixtures/local/rtl8188e-bootrom.bin
```
