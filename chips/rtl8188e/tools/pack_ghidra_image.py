#!/usr/bin/env python3
"""Build the combined CODE image Ghidra loads for the RTL8188EUS.

The file is the 64 KB code-space dump with the vendor NIC payload written
over 0x4000, which is where the ROM calls the downloaded image. The reader
left in the dump at that address is not the firmware.
"""
import argparse
import pathlib
import sys

import _shared  # noqa: F401
import image_map

from paths import FIXTURES, PROJECT

ROM = FIXTURES / 'rtl8188e-bootrom.bin'
DEFAULT_OUT = PROJECT.parent.parent / 'rtl8188e' / 'rtl8188eus-code.bin'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rom', type=pathlib.Path, default=ROM)
    ap.add_argument('--payload', type=pathlib.Path, default=image_map.EUS_IMAGE)
    ap.add_argument('-o', '--output', type=pathlib.Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    rom = args.rom.read_bytes()
    if image_map.is_ftv_rom(rom):
        sys.exit('ROM starts with the RTL8188FTV reset')
    if len(rom) < 0x4000:
        sys.exit(f'ROM is {len(rom)} bytes, need at least 0x4000')
    payload = image_map.load_payload(args.payload)
    if not payload.startswith(bytes.fromhex('02459b')):
        sys.exit('payload does not start with LJMP 0x459B')
    image = bytearray(rom[:0x10000])
    if len(image) < 0x10000:
        image.extend(b'\xFF' * (0x10000 - len(image)))
    end = 0x4000 + len(payload)
    if end > len(image):
        sys.exit('payload does not fit in the 64 KB image')
    image[0x4000:end] = payload
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(image)
    print(f'wrote {args.output} ({len(image)} bytes), payload {len(payload)} '
          f'bytes at 0x4000-0x{end:04x}')


if __name__ == '__main__':
    main()
