# RTL8188FTV / RTL8188FU 8051 firmware

The USB ID Linux binds as RTL8188FU is `0bda:f179`. The stock file is
`rtlwifi/rtl8188fufw.bin` (see [comparison inputs](power-qualification.md#comparison-inputs)).
The MCU is an 8051. This is not the RTL8188CUS map: that image is 16 KB at
`0x4000` and its emulator stubs live in
[upstream RTL8192CU emulator](https://github.com/FlorianTyroller/rtl8192cu-fw). Those stubs are not
used here.

Uploads stay in RAM. Do not write eFuse. A VCC cycle, or letting `rtl8xxxu`
probe again, restores the stock firmware.

## Container

32-byte `rtl8xxxu_firmware_header`. Payload is the next `ramcodesize` bytes.

| field | value |
|---|---|
| signature | `0x88f1` (`signature & 0xFFF0` is `0x88F0`, the 8188F check in `rtl8188f_hal.h`) |
| category, function | `0x10`, `0x00` |
| version | 4.0 |
| build time bytes | `08 22 17 36` |
| ramcodesize | 20988 |
| svn index | 14524 |
| file size | 21020 (32 + 20988) |

`FW_8188F_SIZE` in that header is `0x8000` (maximum download). The host window
is `0x1000`–`0x1FFF` with a 4 KB page index in `REG_MCU_FW_DL + 2`, the same
sequence as `rtl8xxxu_download_firmware`. `writeN` on this chip is 128 bytes
and the address advances inside the page. That window is not the CPU address.

`rtl8188eufw.bin` and `rtl8188efw.bin` are a different header: signature
`0x88e1`, versions 28.0 and 8.0, payloads 15230 and 11184 bytes. Each payload
starts with one `LJMP` (`0x459B` and `0x4535`) and zeros through the rest of
the first 16 bytes. They are not this map.

## CPU address of the payload

Recursive descent with the CUS disassembler, CUS switch-walkers removed, base
`0x8000`:

- 5383 instructions, 0 byte conflicts
- 733 absolute targets, 680 inside the image, 680/680 of those on an
  instruction boundary
- 135 `LCALL`/`ACALL` sites, 47 targets below `0x8000`, none above the image

The same descent at base `0x4000` follows only the reset `LJMP` and then
stops (11 instructions). That landing is `MOV DPTR,#0x85D7`, not a startup
prologue, and the other vector targets fall outside the file. Base `0x7800`
reaches 444 instructions and 6 byte conflicts. `0x8000` is the base that
keeps every reached in-image target on an instruction boundary.

`0x8000`–`0xD1FB` sits inside the 32 KB download budget
(`0x8000`–`0xFFFF`).

## Interrupt vectors

File offset 0 is an 8051 vector page. Bytes, not a guessed layout:

| CPU address | bytes | target | first instruction at the target |
|---|---|---|---|
| `0x8000` | `02 87 7D` | `0x877D` | `LJMP 0x87BB` |
| `0x8003` | `02 C8 55` | `0xC855` | `RETI` |
| `0x800B` | `00 00 00` | | |
| `0x8013` | `02 B5 27` | `0xB527` | `PUSH 0xE0` |
| `0x801B` | `00 00 00` | | |
| `0x8023` | `02 C8 A7` | `0xC8A7` | `PUSH 0xE0` |
| `0x802B` | `00 00 00` | | |
| `0x8033` | `00 00 00` | | |
| `0x8043` | `02 C8 56` | `0xC856` | `PUSH 0xE0` |
| `0x804B` | `02 C2 21` | `0xC221` | reached; not named |
| `0x8053` | `02 C8 A6` | `0xC8A6` | `RETI` |

`0xC855` and `0xC8A6` are one-byte `RETI` slots. `0xB527`, `0xC856`, and
`0xC8A7` start with `PUSH ACC` (`0xC0 0xE0`). No register role is assigned
from that shape.

Reset continues:

```
877D  LJMP 87BB
87BB  MOV DPTR,#8800
87BE  CLR A
87BF  MOV R6,#01
87C1  MOVC A,@A+DPTR
87C2  JZ 8780
```

`MOVC` there reads the image (DPTR `0x8800`), not the region below `0x8000`.

## Calls below 0x8000

Reached code calls these addresses. They are outside the downloaded image.
The host vendor read path sees XDATA, not CODE, so the bytes are not in the
file. Lowest target `0x04A7`, highest `0x7C9F`. That is wider than the CUS
`0x0000`–`0x3FFF` ROM. How much of `0x0000`–`0x7FFF` is actually present is a
dump result (see [bootrom.md](bootrom.md)).

Count is call sites from the descent, not a claim about what the callee does.

```
04A7 x1   04B4 x2   04C5 x13  04D8 x16  04EB x12  04F7 x6
0528 x2   273D x1   40B9 x1   517D x2   5782 x1   5E10 x5
6141 x1   628E x1   6437 x6   6933 x1   6A21 x1   6B98 x1
6CBC x1   6D4C x1   6D94 x1   709E x3   70DB x2   7190 x1
738E x4   7493 x4   7528 x1   75B6 x1   7739 x5   7761 x2
77FE x1   78DD x1   7941 x4   7961 x1   7980 x3   79F3 x1
7A29 x3   7A8A x2   7AB9 x2   7B2A x1   7B3E x4   7B51 x4
7BBF x3   7BE0 x1   7BFD x3   7C41 x1   7C9F x1
```

Six of the 47 targets sit in `0x04xx` and account for 50 of the 135 sites.
No reached call lands in `0x0000`–`0x03FF` or in `0x0600`–`0x26FF`.

H2C IDs in `rtl8188f_cmd.h` (`SET_PWR_MODE` `0x20`, `MACID_CFG` `0x40`) are
not the CUS mailbox numbers. This page does not describe that protocol.

## Tools

```sh
make
make check
python3 tools/test_sim8051.py
python3 chips/rtl8188f/tools/compare.py
python3 chips/rtl8188f/tools/rtl8188f_load.py heartbeat
python3 chips/rtl8188f/tools/rtl8188f_load.py dump -o fixtures/local/bootrom.bin
```

`heartbeat` and `dump` power-cycle the dongle before the download. Opening
`/dev/ttyUSB0` releases the relay and drops VCC; closing it turns the card
back on. `rtl8xxxu` is removed while VCC is down. Unless `--no-restore` is
set, the module is loaded again after the command. A non-root process
re-executes through `sudo -A` with `SUDO_ASKPASS` (default
`/usr/bin/ssh-askpass`). The mailbox is `REG_HMEBOX_EXT0_8188F` (`0x01F0`)
and `REG_HMEBOX_EXT1_8188F` (`0x01F4`) from `rtl8188f_spec.h`, in the MACTOP
block `0x0100`–`0x01FF`, not the system block `0x0000`–`0x00FF`.

`ucsim_51` (SDCC uCsim 0.8.15) runs the FTV comparison. It loads an optional
ROM image at 0, then the firmware image at `0x8000`, clears XRAM, and steps.
[`chips/rtl8188f/tools/compare.py`](../../chips/rtl8188f/tools/compare.py) runs the stock payload
and `heartbeat.bin`. The dump, the measured runs, and the Ghidra program are
in [bootrom.md](bootrom.md), [compare.md](compare.md), and
[ghidra.md](ghidra.md).

[`tools/sim8051.py`](../../tools/sim8051.py) subclasses the CUS
interpreter. `--chip 8192cu` keeps the CUS ROM stubs so the CUS replay
scripts still run. `--chip 8188f` does not use those stubs: a fetch below
`0x8000` is logged and returned from until `--rom` supplies bytes.

The [reconstruction notes](reconstruction.md) cover the compiled C slices,
Ghidra names, and uCsim and card results for the stock-backed images.
