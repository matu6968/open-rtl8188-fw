#!/usr/bin/env python3
"""Report station code size by module and guard internal RAM use.

The boot ROM and scheduler lay out internal RAM by hand, so the compiler must
not claim more static internal RAM than chip.py allows.
"""
import argparse
import re
import sys
from pathlib import Path

from chip_config import chip
from firmware_image import CODE_BASE, unpack
from paths import BUILD, CHIP

RAM_AREAS = ('DSEG', 'OSEG', 'BSEG', 'ISEG', 'IABS')


def module_sizes(build):
    """Code and constant bytes per linked module, in link order."""
    text = (build / 'station_firmware.map').read_text()
    names = re.findall(r'^\S*[/\\](\w+)\.rel\s', text, re.M)
    names = list(dict.fromkeys(names))
    sizes = {}
    for name in names:
        rel = build / 'obj' / f'{name}.rel'
        if not rel.exists():
            continue
        areas = re.findall(r'^A (CSEG|CONST|HOME|GSINIT) size ([0-9A-F]+) ',
                           rel.read_text(), re.M)
        sizes[name] = sum(int(size, 16) for _, size in areas)
    return sizes


def bit_variables(build):
    """Linked modules in which the compiler placed bit variables.

    They land in internal RAM byte 0x20, where the RTL8188F boot ROM keeps the
    flags that route each interrupt to the downloaded firmware.
    """
    found = {}
    for name in module_sizes(build):
        rel = (build / 'obj' / f'{name}.rel').read_text()
        for area, size in re.findall(r'^A (BSEG|BIT_BANK) size ([0-9A-F]+) ', rel, re.M):
            if int(size, 16):
                found[name] = area
    return found


def internal_ram(link_map):
    used = {}
    for name, size in re.findall(r'^(\w+)\s+[0-9A-F]{8}\s+([0-9A-F]{8}) =',
                                 link_map.read_text(), re.M):
        if name in RAM_AREAS and int(size, 16):
            used[name] = int(size, 16)
    return used


def payload_bytes(directory):
    image, = (directory / 'rtlwifi').glob('*.bin')
    return len(unpack(image.read_bytes())[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path,
                        help=f'another build/{CHIP} directory to compare against')
    parser.add_argument('--modules', type=int, default=15, help='modules to list')
    args = parser.parse_args()

    limit = chip.STATION_RAM_END - CODE_BASE
    failed = False
    for label, directory in (('station', BUILD), ('power-save', BUILD / 'usb-power')):
        size = payload_bytes(directory)
        line = f'{label:11} payload {size:6}  spare {limit - size:5}'
        if args.reference:
            old = payload_bytes(args.reference / directory.relative_to(BUILD))
            line += f'  change {size - old:+6}'
        print(line)
        used = internal_ram(directory / 'station_firmware.map')
        if sum(used.values()) > chip.STATIC_IRAM_LIMIT:
            print(f'{label}: static internal RAM {used} exceeds {chip.STATIC_IRAM_LIMIT} bytes',
                  file=sys.stderr)
            failed = True

    bits = bit_variables(BUILD)
    if bits:
        print(f'compiler bit variables in {bits}: they overwrite internal RAM byte 0x20, '
              'which routes interrupts', file=sys.stderr)
        failed = True

    sizes = module_sizes(BUILD)
    old = module_sizes(args.reference) if args.reference else {}
    shown = sorted(sizes, key=lambda name: -sizes[name])
    if args.reference:
        shown = sorted((n for n in sizes if sizes[n] != old.get(n)),
                       key=lambda name: sizes[name] - old.get(name, 0))
    for name in shown[:args.modules]:
        change = f'  {sizes[name] - old.get(name, 0):+6}' if args.reference else ''
        print(f'  {name:26}{sizes[name]:6}{change}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
