# RTL8188EUS / RTL8188E 8051 firmware

The USB ID Linux binds as RTL8188EUS is `0bda:8179`. The stock file is
`rtlwifi/rtl8188eufw.bin`, saved here as
[rtl8188eufw.bin](../../../../blobs/rtl8188/rtl8188eufw.bin). The MCU is an
8051. This is the CUS load address (`0x4000`, 16 KB image) and the FTV
download path (4 KB pages at `0x1000`). It is not the FTV map: that image
is at `0x8000`. The CUS emulator stubs are not used.

`chips/rtl8188e/tools/image_map.py` repeats the descent below. It does not
turn on the CUS switch walkers at `0x4394` and `0x43BA`.

Uploads stay in RAM. Do not write eFuse. A VCC cycle restores the stock
firmware.

## Container

32-byte header, same layout as the FTV image. Payload is the next
`RamCodeSize` bytes. The host accepts the header when
`signature & 0xFFF0` is `0x88E0` (`IS_FW_HEADER_EXIST_88E`).

| field | `rtl8188eufw.bin` | `rtl8188efw.bin` |
|---|---|---|
| signature | `0x88e1` | `0x88e1` |
| category, function | `0x10`, `0x00` | `0x10`, `0x00` |
| version | 28.0 | 8.0 |
| ramcodesize | 15230 | 11184 |
| file size | 15262 | 11216 |

`FW_8188E_SIZE` is `0x4000` (T-cut). `FW_8188E_SIZE_2` is `0x8000` (I-cut).
Both files here fit in the 16 KB budget. The I-cut image is not in this map.

The host window is `0x1000`–`0x1FFF` with a 4 KB page index in
`REG_MCUFWDL + 2`. `writeN` on this chip is 128 bytes. That window is not
the CPU address. USB reset of the 8051 in Linux `rtl8188eu_reset_8051` is
only `SYS_FUNC` CPU enable. The vendor `_8051Reset88E` path also toggles
`REG_RSV_CTRL` bit 1 and `REG_RSV_CTRL + 1` bit 3. The FTV loader's
`REG_RSV_CTRL + 1` bit 0 sequence is not this chip.

## CPU address of the payload

The EUS payload starts with `LJMP 0x459B` and zeros through the rest of the
first 16 bytes. Recursive descent with the CUS walkers removed:

| base | instructions | conflicts |
|---|---|---|
| `0x0000` | 1 (the `LJMP` leaves the file) | 0 |
| `0x8000` | 1 | 0 |
| `0x4000` | reset plus the startup the table reaches: 1300 instructions, 2179 bytes | 0 |

`0x4000` is the base that keeps the reset target inside the file. The image
runs through `0x7B7D` (`0x4000 + 15230`).

Version 8 starts with `LJMP 0x4535`. The same descent at `0x4000` stays
inside the file (849 instructions, 1368 bytes, 0 conflicts). At `0x0000`
and `0x8000` it does not.

## Reset and the init table

EUS, file offset 0 at CPU `0x4000`:

```
4000  LJMP 459B
459B  LJMP 45D9
45D9  MOV DPTR,#461E
45DC  CLR A
45DD  MOV R6,#01
45DF  MOVC A,@A+DPTR
45E0  JZ 459E
```

`JZ` on a `0x00` opcode leaves the walk. This is the same Keil record
walker the FTV image uses at `0x87BB`. The records at `0x461E` are four
one-byte XDATA stores, then the terminator:

```
41 82 A5 00
41 82 A6 00
41 82 B0 00
41 82 B2 00
00
```

`0x41` is the FTV one-byte XDATA form (bit 6 set, count 1): address high,
address low, value. The four stores write `0x00` to `0x82A5`, `0x82A6`,
`0x82B0` and `0x82B2`. No role is assigned to those addresses from the
record bytes.

The next two bytes, at `0x462F`, are `50 F6`. Startup pushes them and
`RET`s to `0x50F6`. That is the first firmware instruction after the table.

`0x459E` is `LJMP 0x41DD`, which the walk reaches when the table ends.
`0x41DD` clears a run of internal RAM, stores `0x30` at internal RAM
`0x81`, pushes the `0x50F6` return address, programs timer SFRs `0x89`,
`0x8A` and `0x8C`, sets bit `0x8C` and bit `0xAF`, then `RET`s.

Version 8 uses the same walker shape at `0x4573`, with `DPTR` `0x45B8`.
The byte at `0x45B8` is `0x00`, so that walk stores nothing. Its startup
pushes the address at `0x45C5` and returns to `0x5134`.

## What the two images do at that entry

Both entries begin with the same six instructions. Only the later XDATA
address differs (`0x81BB` on version 28, `0x8100` on version 8).

```
50F6  MOV DPTR,#0080
50F9  MOVX A,@DPTR
50FA  ORL A,#80
50FC  MOV R5,A
50FD  MOV R7,#80
50FF  LCALL 321E
```

`0x0080` is `REG_MCUFWDL`. Bit 7 is `MCU_FW_RAM_SEL`. A later copy of this
sequence ORs `0x40`, which is `MCU_WINT_INIT_READY`, the bit the host polls
after the 8051 reset. The `LCALL 0x321E` is below the image. Both prologues
also execute `MOV 0x20,#0xFF` before the descent leaves this stretch.
Internal RAM `0x20` is the byte the FTV ROM uses as its interrupt gate.
This page does not claim the 8188E ROM uses it the same way.

Version 28 then writes `0xFD00` (AND `0xBF`, so bit 6 cleared). That
address is not given a name here.

## Calls below 0x4000

Reached from reset and from the startup return address. Counts are call
sites in that descent, not a claim about the callee. No reached target
sits above the payload.

Version 28 (`rtl8188eufw.bin`):

```
2B27 x2   2DA7 x1   321E x17   3277 x1   32AA x1
```

Version 8 (`rtl8188efw.bin`):

```
20DA x1   2DA7 x1   321E x14   3277 x1   32AA x1
```

Shared: `0x2DA7`, `0x321E`, `0x3277`, `0x32AA`. The highest target is
`0x32AA`, inside `0x0000`–`0x3FFF` and below the image. The image's own
3-byte switch walker is at `0x4549` (POP DPH, POP DPL, then a 3-byte
case table). It is not on this path, so the descent does not parse those
tables. The CUS walker addresses are a different image.

## Host mailboxes

`REG_HMEBOX_EXT_0` is `0x01F0` and `REG_HMEBOX_EXT_1` is `0x01F4` in
`rtl8188e_spec.h`, the same bytes the FTV mailbox uses. H2C IDs below are
the names in `rtl8188e_cmd.h` and `rtl8188f_cmd.h`. The CUS mailbox
numbers are a different protocol; see the FTV
[firmware map](../rtl8188f/firmware-map.md).

Same number in both headers: `0x00` reserved page, `0x01` media status,
`0x02` scan, `0x03` keep alive, `0x04` disconnect, `0x08` AP offload,
`0x09` beacon reserved page, `0x0A` probe response, `0x20` set power mode,
`0x21` and `0x22` power-save tuning, `0x23` LPS parameter, `0x24` P2P
offload, `0x40` MACID config, `0x41` TXBF, `0x42` RSSI, `0x80` WoWLAN,
`0x81` remote wake, `0x82` AOAC global info, `0x83` AOAC reserved page.

Only in the 8188E header: `0x05` WoWLAN when `CONFIG_WOWLAN` is off,
`0x06` init offload, `0x07` remote wake control. The 8188E BT IDs
`0x60`–`0x63` are coex mask, GPIO mode, DAC swing and PSD reset.

Only in the 8188F header: `0x05` PSD offload, `0x10` FCS reserved page,
`0x11` FCS info, `0x13` AP WoWLAN GPIO, `0x25`–`0x28` further power-save
commands, `0x43`, `0x44` and `0x46` rate commands, a longer BT block from
`0x60`, WoWLAN `0x84`–`0x87` and `0x8A`–`0x8B`, and `0xC0` reset TSF.
The 8188E header leaves `0xC0` commented out.

## Tools

```sh
make CHIP=rtl8188e
python3 chips/rtl8188e/tools/image_map.py
python3 chips/rtl8188e/tools/compare.py
python3 chips/rtl8188e/tools/rtl8188e_load.py heartbeat
python3 chips/rtl8188e/tools/rtl8188e_load.py dump -o fixtures/local/rtl8188e-bootrom.bin
```

`heartbeat` and `dump` power-cycle the dongle before the download. The
dump is not written over `fw/blobs/rtl8188/bootrom.bin`; that file is the
FTV ROM (`LJMP 0x4F87`). See [bootrom.md](bootrom.md) and
[compare.md](compare.md). The Ghidra program and the pseudo-C queue are
in [ghidra.md](ghidra.md).

## v28 source coverage

The [source build](../../chips/rtl8188e/README.md) covers reset, controller
and station setup, readiness publication, and the normal loops of both
scheduler tasks. It shares the init decoder, task context, task signal
routine and interrupt frame with RTL8188F. The stock task context routines
match after relocating absolute code targets and the task table address.

The ROM dispatches to `0x4013`, `0x4043`, and `0x404B`. The rebuilt system
handler and the IRQ status collection and acknowledgment for all three
match stock. The primary dispatcher handles mailbox capture, P2P counter
reset, beacon reception and tracking, timer reload, timeout handling,
PS-Poll, and power release. The extended dispatcher handles host power,
TSF reset, the beacon watchdog, P2P windows, template countdown, C2H
scheduling, and both station power completions. The maintenance loop
services deferred transitions, idle entry, and wake.

The host worker drains H2C and C2H and returns to the scheduler. Stock
and source agree through the ROM IRQ and both tasks for H2C media status,
eFuse replies, power mode, P2P offload, template scheduling, and unknown
commands. All ten command IDs in the v28 switch have direct comparison
tests. Media status uses the 64-entry MACID bitmap. The MAC reset and TX
drain stages use the ROM indirect-register gateway where required and
match stock across the tested completion and timeout cases. The tests
also compare the reserved null-frame TX descriptors for active MACID 0
transitions into states 6 and 14.

The maintenance worker dispatches initialization offload at stock
`0x72CA`. It uses the BootROM for LLT initialization and physical eFuse
reads, and implements the register records and eFuse PHY patches in the
downloaded firmware. The eFuse patch commands apply settings to volatile
registers. The source-built Linux qualification image uses the v28
download header and checksum format with revision 28.1.

`image_map.py` follows the ROM vectors, the three startup task entries,
the inline switches at `0x66F5` and `0x70F0`, and the compiler's
generic-copy dispatch at `0x449E`. The ROM helper at `0x20DA` consumes
four inline literal bytes per call. The inventory classifies
14,711 bytes as instructions, 136 as data and checksum, and 247 as
reserved vector bytes. A separate descent decodes 135 bytes from
`0x4105` and `0x60E3`, with no known caller from the reset, interrupt or
scheduler roots. The remaining byte at `0x4214` is unclassified. The
inventory has zero overlapping decodes. These are stock image counts.
The detached block at `0x4105` reloads the scheduler timer and decrements
the task wait counters. The block at `0x60E3` handles bits 0 and 5 of
`0x01CF`, with a shutdown loop on bit 5.

For emulator boot, the executor sets the host download-ready bit and
models eFuse data and readiness when ROM polls `0x0033` from `0x2B5B`.
The analog test cases cover readiness, a debug interrupt exit, and the
5,000-iteration timeout. For media status and power tests the emulator
models the indirect MAC register gateway, mailbox write-one-to-clear
acknowledgments, and the controller clearing the idle request.

## USB station qualification

The attached `0bda:8179` RTL8188EUS rev D used Linux
`7.0.0-44-generic` and the in-tree `rtl8xxxu` driver. The
[qualification script](../../chips/rtl8188e/tools/qualify.py) compared
stock v28.0 and source v28.1 with the same 2.4 GHz access point and
traffic peer. The driver reported the image revision on each bind.
Each image completed scanning, WPA association, DHCP, TCP traffic in
both directions, and a disconnect and reassociation.

| Trial | Image | TCP from USB station | TCP to USB station | Ping loss after reconnect |
| --- | --- | ---: | ---: | ---: |
| Initial | Stock v28.0 | 17.04 Mbps | 32.85 Mbps | 0 of 60 |
| Initial | Source v28.1 | 21.18 Mbps | 34.60 Mbps | 0 of 60 |
| Extended | Stock v28.0 | 22.68 Mbps | 32.35 Mbps | 0 of 120 |
| Extended | Source v28.1 | 21.62 Mbps | 29.25 Mbps | 0 of 120 |

The extended trial negotiated WPA2-PSK with CCMP, transferred TCP for
20 seconds in each direction, and completed three reassociations per
image. The tested source image has SHA-256
`9bf0e741d07b1c6f69c809a1f046c242aac55f99972839fa7f470cd5e88aaf20`.

Firmware downloads went to adapter RAM. The qualifier staged the
overrides in `/run`, isolated the test station in a network namespace,
and restored the system firmware path and stock binding.
