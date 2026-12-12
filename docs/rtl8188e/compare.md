# Stock image and heartbeat under ucsim_51

Engine: `ucsim_51`. XRAM is filled with zero before each run. The
optional ROM file is loaded at 0 and the image is loaded over it at
`0x4000`. Reproduce with
`python3 chips/rtl8188e/tools/compare.py`.

engine: ucsim_51, 20000 instructions, XRAM cleared, PC=0x4000
ROM fixtures/local/rtl8188e-bootrom.bin (65536 bytes) under both images
vendor: ucsim inst-counter=20000 stop-PC=32BD
  simulator: Warning: maybe not instruction at 0x004000; Stop at 0x0032bd: (109) stepped 440400 ticks
  calls below 0x4000: 2 addresses, 541 events: 32BBx271 321Ex270
  instructions below 0x4000: 14 addresses, 7848 events: 32BDx4329 321Ex271 321Fx271 3223x271 3225x271 3227x271 322Ax271 322Bx271 322Cx271 32BBx271 322Fx270 3231x270 (+2 more)
  XRAM < 0x1000: 5 non-zero bytes: 0031=FF 0080=80 01C4=F8 01C5=4F 01C8=01
open: ucsim inst-counter=20000 stop-PC=4052
  simulator: Warning: maybe not instruction at 0x004000; Stop at 0x004052: (109) stepped 479952 ticks
  calls below 0x4000: none
  instructions below 0x4000: none
  XRAM < 0x1000: 3 non-zero bytes: 01F0=A5 01F1=5A 01F5=A5
  signature 01F0/01F1/01F5=A5/5A/A5 expected A5/5A/A5 ok
call targets only in vendor: 2
call targets only in open: 0
call targets in both: 0

boot from PC=0, 100000 instructions, same cleared XRAM
vendor from reset: ucsim inst-counter=100000 stop-PC=3000
  simulator: Warning: maybe not instruction at 0x000000; Stop at 0x003000: (109) stepped 2395116 ticks
  calls below 0x4000: 10 addresses, 11 events: 26E4x2 2748x1 2FCDx1 321Ex1 3277x1 3285x1 3292x1 329Ex1 32B4x1 32BBx1
  instructions below 0x4000: 79 addresses, 100002 events: 3000x92743 26F2x2048 26F3x2048 26F4x2048 2700x256 2701x256 2702x256 26E7x127 26E8x127 32BDx16 26F6x8 0000x2 (+67 more)
  XRAM < 0x1000: 1 non-zero bytes: 00FF=02
open from reset: ucsim inst-counter=100000 stop-PC=3000
  simulator: Warning: maybe not instruction at 0x000000; Stop at 0x003000: (109) stepped 2395116 ticks
  calls below 0x4000: 10 addresses, 11 events: 26E4x2 2748x1 2FCDx1 321Ex1 3277x1 3285x1 3292x1 329Ex1 32B4x1 32BBx1
  instructions below 0x4000: 79 addresses, 100002 events: 3000x92743 26F2x2048 26F3x2048 26F4x2048 2700x256 2701x256 2702x256 26E7x127 26E8x127 32BDx16 26F6x8 0000x2 (+67 more)
  XRAM < 0x1000: 1 non-zero bytes: 00FF=02

Static ROM calls against this dump:
  2B27 x2: byte 8E
  2DA7 x1: byte 90
  321E x17: byte D3
  3277 x1: byte E4
  32AA x1: byte EF
  5 targets below 0x4000, 0 are 0xFF or missing

The open image stops at its `SJMP $` and writes A5 5A A5 at
0x01F0, 0x01F1 and 0x01F5. It does not call below 0x4000.

Started at 0x4000, the vendor image calls 0x321E, the target the
static map counts 17 times on the startup path. 0x32BB is the
call inside that ROM helper. This budget stops there, before
0x2B27, 0x2DA7, 0x3277 and 0x32AA.

Started at ROM reset with XRAM cleared, both images take the same
path and stop at 0x3000 (`SJMP $`). ROM 0x3292 reads XDATA 0x0080
and returns 1 only when bit 1 is set. The caller at 0x2FDC skips
`LCALL 0x4000` otherwise, so the image is not entered. That bit is
MCU_FW_DL_READY.
