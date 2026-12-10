# RTL8188FTV code-space dump

The host vendor read path sees XDATA, not CODE. `romdump.bin` is an 8051
image linked at `0x8000`. It walks the 64 KB code space with `MOVC A,@A+DPTR`
and publishes each byte in `REG_HMEBOX_EXT0_8188F` (`0x01F0`): sequence, byte,
address low, address high. Sequence 0 means the word is not ready. The host
writes the same sequence to `REG_HMEBOX_EXT1_8188F` (`0x01F4`) to ack.
`0x01F5` is `0x11` while the walk runs and `0x22` after address wrap.

Those two registers are in the MACTOP block `0x0100`–`0x01FF`. Before the
download, two reads of `0x01F0` for 6 bytes both returned `00 00 00 00 00 00`,
and the control endpoint still answered.

The loader power-cycles the dongle first: open `/dev/ttyUSB0` (relay
released, VCC off), remove `rtl8xxxu`, install a one-shot
`/run/modprobe.d` hold so udev cannot bind it on the way back, then close
the port. It then follows `rtl8188fu_power_on` and
`rtl8xxxu_download_firmware`. After the pages, `REG_MCU_FW_DL` read
`0x00000500` (checksum-report bit clear). The loader sets that bit and
resets the 8051. The heartbeat image then wrote `A5 5A 00 00 00 A5` at
`0x01F0`, so the CPU did run the downloaded image.

## File

`fixtures/local/bootrom.bin`, 65536
bytes, every address filled.

- No 16 KB or 32 KB mirror.
- No 256-byte page is all `0xFF`. Below `0x8000`, 32168 of 32768 bytes are
  not `0xFF` (600 `0xFF` bytes, scattered; the fullest page in that window
  has 12).
- `0x8000` for the length of `romdump.bin` (179 bytes) matches the dumper.
  That window is IMEM left by this run, not a second copy of the BootROM.
  The stock firmware image is the separate blob, loaded over `0x8000`.

## Reset bytes

ucsim decodes the start of the low half as:

```
0000  LJMP  0x4F87
0003  JNB   0x00, 0x006B
0006  LJMP  0x8003
```

`0x4F87` clears internal RAM, then sets `DPTR` to `0x8000` and writes a
run of zeros through `MOVX`. It is not given a name beyond that.

With XRAM cleared and PC set to 0, ucsim executes 100000 instructions and
stops at `0x74F6`, which is `SJMP $`. The two calls immediately above it
are `LCALL 0x7B3E` and `LCALL 0x7B9C`. The same stop falls out for the
stock image and for the heartbeat, because neither image has been entered.
`0x7B3E` is also one of the calls found by descent in the stock payload.

A call target checked in the dump, `0x04D8`, is `MOV A,R0` / `JZ 0x04EA`,
not `0xFF`.
