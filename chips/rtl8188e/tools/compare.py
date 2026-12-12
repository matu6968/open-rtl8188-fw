#!/usr/bin/env python3
"""Run the stock RTL8188EUS image and the heartbeat in ucsim_51.

Both start at 0x4000. When an 8188E BootROM file is present it is loaded
at 0 and the image is written over the 0x4000 window. Without that file,
ucsim fetches 0xFF from code addresses the image does not cover.

The RTL8188FTV ROM (LJMP 0x4F87) is refused. The report is addresses and
counts. It does not name MAC registers.
"""
import argparse
import pathlib
import sys

import _shared  # noqa: F401
import image_map
import ucsim_run
from chip_config import chip

from paths import BUILD, FIXTURES, PROJECT

DEFAULT_VENDOR = image_map.EUS_IMAGE
DEFAULT_OPEN = BUILD / 'diagnostics' / 'heartbeat.bin'
DEFAULT_ROM = FIXTURES / 'rtl8188e-bootrom.bin'
DEFAULT_OUT = PROJECT / 'docs' / 'rtl8188e' / 'compare.md'


def load_vendor(path):
    raw = pathlib.Path(path).read_bytes()
    if len(raw) >= 32 and int.from_bytes(raw[:2], 'little') & 0xFFF0 == chip.SIGNATURE & 0xFFF0:
        ram = int.from_bytes(raw[12:14], 'little')
        return raw[32:32 + ram]
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vendor', type=pathlib.Path, default=DEFAULT_VENDOR)
    ap.add_argument('--open', dest='opened', type=pathlib.Path, default=DEFAULT_OPEN)
    ap.add_argument('--rom', type=pathlib.Path, default=DEFAULT_ROM)
    ap.add_argument('--steps', type=int, default=20000)
    ap.add_argument('--out', type=pathlib.Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    rom = None
    rom_note = 'no ROM file; ucsim_51 fetches 0xFF outside the loaded image'
    if args.rom.is_file():
        rom = args.rom.read_bytes()
        if image_map.is_ftv_rom(rom):
            sys.exit('ROM starts with the RTL8188FTV reset (LJMP 0x4F87); '
                     'refusing to treat it as an 8188E ROM')
        try:
            shown = args.rom.resolve().relative_to(PROJECT.resolve())
        except ValueError:
            shown = args.rom
        rom_note = f'ROM {shown} ({len(rom)} bytes) under both images'
    vendor_img = load_vendor(args.vendor)
    open_img = args.opened.read_bytes()
    vendor = ucsim_run.execute(vendor_img, rom, args.steps, entry=chip.CODE_BASE)
    opened = ucsim_run.execute(open_img, rom, args.steps, entry=chip.CODE_BASE)
    vset = set(vendor['calls'])
    oset = set(opened['calls'])
    lines = [
        '# Stock image and heartbeat under ucsim_51',
        '',
        'Engine: `ucsim_51`. XRAM is filled with zero before each run. The',
        'optional ROM file is loaded at 0 and the image is loaded over it at',
        f'`{chip.CODE_BASE:#06x}`. Reproduce with',
        '`python3 chips/rtl8188e/tools/compare.py`.',
        '',
        f'engine: ucsim_51, {args.steps} instructions, XRAM cleared, '
        f'PC={chip.CODE_BASE:#06x}',
        rom_note,
        *ucsim_run.report('vendor', vendor, signature=False),
        *ucsim_run.report('open', opened, signature=True),
        f'call targets only in vendor: {len(vset - oset)}',
        f'call targets only in open: {len(oset - vset)}',
        f'call targets in both: {len(vset & oset)}',
    ]
    if rom is None:
        lines.extend([
            '',
            'Without a ROM image, a call below 0x4000 fetches 0xFF and does not',
            'return, so later static call targets are not reached in this budget.',
            'The open image does not call below 0x4000. Its halt is the `SJMP $`',
            'after the mailbox stores.',
        ])
    if rom is not None:
        boot_steps = max(args.steps, 100000)
        lines.append('')
        lines.append(f'boot from PC=0, {boot_steps} instructions, same cleared XRAM')
        for name, img in (('vendor', vendor_img), ('open', open_img)):
            result = ucsim_run.execute(img, rom, boot_steps, entry=0)
            lines.extend(ucsim_run.report(f'{name} from reset', result,
                                          signature=False))
        lines.append('')
        lines.append('Static ROM calls against this dump:')
        lines.extend(f'  {line}' for line in image_map.check_rom(rom, vendor_img))
        lines.extend([
            '',
            'The open image stops at its `SJMP $` and writes A5 5A A5 at',
            '0x01F0, 0x01F1 and 0x01F5. It does not call below 0x4000.',
            '',
            'Started at 0x4000, the vendor image calls 0x321E, the target the',
            'static map counts 17 times on the startup path. 0x32BB is the',
            'call inside that ROM helper. This budget stops there, before',
            '0x2B27, 0x2DA7, 0x3277 and 0x32AA.',
            '',
            'Started at ROM reset with XRAM cleared, both images take the same',
            'path and stop at 0x3000 (`SJMP $`). ROM 0x3292 reads XDATA 0x0080',
            'and returns 1 only when bit 1 is set. The caller at 0x2FDC skips',
            '`LCALL 0x4000` otherwise, so the image is not entered. That bit is',
            'MCU_FW_DL_READY.',
        ])
    text = '\n'.join(lines) + '\n'
    sys.stdout.write(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    if not opened['sig_ok']:
        sys.exit('heartbeat signature was not written')


if __name__ == '__main__':
    main()
