#!/usr/bin/env python3
"""Intel HEX to a binary whose byte 0 is `base` (default 0x8000)."""
import argparse
import pathlib
import re
import sys


def parse_ihx(text):
    mem = {}
    upper = 0
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(':'):
            continue
        raw = bytes.fromhex(line[1:])
        count = raw[0]
        addr = (raw[1] << 8) | raw[2]
        typ = raw[3]
        data = raw[4:4 + count]
        if typ == 0x00:
            for i, b in enumerate(data):
                mem[upper + addr + i] = b
        elif typ == 0x01:
            break
        elif typ == 0x02 and len(data) >= 2:
            upper = ((data[0] << 8) | data[1]) << 4
        elif typ == 0x04 and len(data) >= 2:
            upper = ((data[0] << 8) | data[1]) << 16
        else:
            sys.exit(f'unsupported ihex type {typ:#04x}')
    return mem


def linker_symbol(path, name):
    for line in pathlib.Path(path).read_text().splitlines():
        match = re.match(r'^\s*(?:C:\s+)?([0-9A-Fa-f]{8})\s+(\S+)', line)
        if match and match[2] == name:
            return int(match[1], 16)
    raise ValueError(f'linker symbol {name} is missing from {path}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ihx')
    ap.add_argument('bin')
    ap.add_argument('base', type=lambda x: int(x, 0))
    args = ap.parse_args()
    mem = parse_ihx(pathlib.Path(args.ihx).read_text())
    if not mem:
        sys.exit('empty ihx')
    lo, hi = min(mem), max(mem)
    if lo < args.base:
        sys.exit(f'address {lo:#06x} is below base {args.base:#06x}')
    out = bytearray(hi - args.base + 1)
    for a, b in mem.items():
        out[a - args.base] = b
    pathlib.Path(args.bin).write_bytes(out)
    print(f'wrote {len(out)} bytes from CPU {args.base:#06x}')


if __name__ == '__main__':
    main()
