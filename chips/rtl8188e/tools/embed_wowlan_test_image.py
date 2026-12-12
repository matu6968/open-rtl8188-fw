#!/usr/bin/env python3
"""Update T-series firmware arrays in a temporary RTL8188EUS driver checkout."""

import argparse
import re
from pathlib import Path

import _shared  # noqa: F401
from chip_config import chip
from firmware_image import unpack


def embed(text, path, category, suffix):
    image = path.read_bytes()
    header, _ = unpack(image)
    if header[:3] != chip.SIGNATURE.to_bytes(2, 'little') + bytes((category,)):
        raise ValueError(f'{path}: wrong signature or firmware category for {suffix}')
    rows = ['\t' + ', '.join(f'0x{octet:02x}' for octet in image[i:i + 8]) + ','
            for i in range(0, len(image), 8)]
    tag = f'mp_8188e_t_fw_{suffix}'
    text, arrays = re.subn(rf'(u8 array_{tag}\[\] = \{{\n).*?(\n\}};)',
                          lambda match: match[1] + '\n'.join(rows) + match[2], text, flags=re.S)
    text, lengths = re.subn(rf'(u32 array_length_{tag} = )\d+',
                           lambda match: match[1] + str(len(image)), text)
    if arrays != 1 or lengths != 1:
        raise ValueError(f'expected one T-series {suffix} array and size')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('driver_copy', type=Path)
    parser.add_argument('--station-image', type=Path, help='also replace the USB NIC image')
    args = parser.parse_args()
    source = args.driver_copy / 'hal/rtl8188e/hal8188e_t_fw.c'
    try:
        text = embed(source.read_text(), args.image, chip.WOWLAN_CATEGORY, 'wowlan')
        if args.station_image:
            text = embed(text, args.station_image, chip.CATEGORY, 'nic')
    except ValueError as error:
        parser.error(str(error))
    source.write_text(text)


if __name__ == '__main__':
    main()
