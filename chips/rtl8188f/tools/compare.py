#!/usr/bin/env python3
"""Run the stock RTL8188FU image and the heartbeat in ucsim_51.

Both start at 0x8000. When a BootROM file is present it is loaded at 0
and the image is written over the 0x8000 window. Without that file, ucsim
fetches 0xFF from code addresses the image does not cover.

The report is addresses and counts. It does not name MAC registers.
"""
import argparse
import pathlib
import sys

import _shared  # noqa: F401
import ucsim_run
from chip_config import chip

from paths import BUILD, FIXTURES

DEFAULT_VENDOR = FIXTURES / 'rtl8188fufw.bin'
DEFAULT_OPEN = BUILD / 'diagnostics' / 'heartbeat.bin'
DEFAULT_ROM = FIXTURES / 'bootrom.bin'


def load_vendor(path):
    raw = pathlib.Path(path).read_bytes()
    if len(raw) >= 32 and int.from_bytes(raw[:2], 'little') & 0xFFF0 == chip.SIGNATURE & 0xFFF0:
        return raw[32:]
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vendor', type=pathlib.Path, default=DEFAULT_VENDOR)
    ap.add_argument('--open', dest='opened', type=pathlib.Path, default=DEFAULT_OPEN)
    ap.add_argument('--rom', type=pathlib.Path, default=DEFAULT_ROM)
    ap.add_argument('--steps', type=int, default=20000)
    ap.add_argument('--out', type=pathlib.Path)
    args = ap.parse_args()

    rom = None
    rom_note = ('no ROM file; ucsim_51 fetches 0xFF outside the loaded image')
    if args.rom.is_file():
        rom = args.rom.read_bytes()
        rom_note = f'ROM {args.rom} ({len(rom)} bytes) under both images'
    vendor_img = load_vendor(args.vendor)
    open_img = args.opened.read_bytes()
    vendor = ucsim_run.execute(vendor_img, rom, args.steps, entry=chip.CODE_BASE)
    opened = ucsim_run.execute(open_img, rom, args.steps, entry=chip.CODE_BASE)
    vset = set(vendor['calls'])
    oset = set(opened['calls'])
    lines = [
        f'engine: ucsim_51, {args.steps} instructions, XRAM cleared, PC=0x8000',
        rom_note,
        *ucsim_run.report('vendor', vendor, signature=False),
        *ucsim_run.report('open', opened, signature=True),
        f'call targets only in vendor: {len(vset - oset)}',
        f'call targets only in open: {len(oset - vset)}',
        f'call targets in both: {len(vset & oset)}',
    ]
    if rom is not None:
        boot_steps = max(args.steps, 100000)
        lines.append(f'boot from PC=0, {boot_steps} instructions, same cleared XRAM')
        for name, img in (('vendor', vendor_img), ('open', open_img)):
            result = ucsim_run.execute(img, rom, boot_steps, entry=0)
            lines.extend(ucsim_run.report(f'{name} from reset', result,
                                          signature=False))
    text = '\n'.join(lines) + '\n'
    sys.stdout.write(text)
    if args.out:
        args.out.write_text(text)
    if not opened['sig_ok']:
        sys.exit('heartbeat signature was not written')


if __name__ == '__main__':
    main()
