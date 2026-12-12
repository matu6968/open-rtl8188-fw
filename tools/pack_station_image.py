#!/usr/bin/env python3
"""Wrap linked station code in the driver download format."""

import argparse
from pathlib import Path

from chip_config import chip
from firmware_image import CHECKSUM_SIZE, CODE_BASE, HEADER_SIZE, pack
from ihxbin import parse_ihx


def station_image(memory, subversion=1, category=chip.CATEGORY):
    if not memory or min(memory) != CODE_BASE:
        raise ValueError(f'linked station code must start at {CODE_BASE:#06x}')
    last = max(memory)
    if last + 1 > chip.STATION_RAM_END - CHECKSUM_SIZE:
        raise ValueError('linked station code and checksum exceed the station RAM window')
    if memory.get(CODE_BASE) != 0x02 or not all(CODE_BASE + offset in memory for offset in (1, 2)):
        raise ValueError('linked station reset vector must be an 8051 long jump')
    entry = (memory[CODE_BASE + 1] << 8) | memory[CODE_BASE + 2]
    if entry < CODE_BASE or entry not in memory:
        raise ValueError('linked reset vector does not target station RAM code')

    header = bytearray(HEADER_SIZE)
    header[0:2] = chip.SIGNATURE.to_bytes(2, 'little')
    header[2] = category
    header[4:6] = chip.VERSION.to_bytes(2, 'little')
    header[6] = subversion

    code = bytearray(last - CODE_BASE + 1)
    for address, byte in memory.items():
        code[address - CODE_BASE] = byte
    return pack(header, code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--subversion', type=int, choices=range(256), metavar='BYTE', default=1)
    parser.add_argument('--wowlan', action='store_true',
                        help='mark the image as one to load for Wake on WLAN')
    args = parser.parse_args()
    category = chip.WOWLAN_CATEGORY if args.wowlan else chip.CATEGORY
    try:
        image = station_image(parse_ihx(args.input.read_text()), args.subversion, category)
    except ValueError as error:
        parser.error(str(error))
    args.output.write_bytes(image)


if __name__ == '__main__':
    main()
