#!/usr/bin/env python3
"""Package a stock-backed RTL8188F test image.

Selected stock 4.0 functions are redirected to rebuilt code appended after the
stock payload. Each hook checks the original bytes before patching them.
"""

import argparse
from pathlib import Path

import _shared  # noqa: F401
from firmware_image import CHECKSUM_SIZE, CODE_BASE, MAX_PAYLOAD, pack, unpack
from ihxbin import linker_symbol, parse_ihx

IRQ_PAIR_ENTRY = 0xC8D8
IRQ_PAIR_REPLACEMENT = 0xD200
IRQ_PAIR_ORIGINAL = bytes.fromhex('90 85 bc e0 30 e0 05 e4 a3 f0 a3 f0 22')
RESET_ENTRY = 0x877D
RESET_ORIGINAL = bytes.fromhex('02 87 bb')
RESET_CODE_START = 0xD220
RESET_HOOKS = (
    (RESET_ENTRY, RESET_ORIGINAL, '_rtl8188f_reset_entry'),
    (0xC7E8, bytes.fromhex('90 84 a1 74 02 f0 a3 74 9a f0 a3 74 26 f0 90 84 a7 74 80 f0 a3 74 03 f0 22'),
     '_seed_startup_config_records'),
    (0xCC75, bytes.fromhex('90 01 94 e0 44 01 f0 90 01 c7 e4 f0 22'),
     '_enable_32k_clear_debug_status'),
)
H2C_CODE_START = 0xD500
H2C_HOOKS = (
    (0xB162, bytes.fromhex('90 01 cc e0 54 0f 90 93 bd f0'), '_collect_host_mailboxes'),
    (0x8AD9, bytes.fromhex('90 93 c0 12 87 4e 90 93 bf ef f0 12 87 57'), '_dispatch_host_command_entry'),
    (0xB37C, bytes.fromhex('d3 10 af 01 c3 c0 d0'), '_service_h2c_queue_entry'),
    (0xB10C, bytes.fromhex('12 02 f6 54 01 ff 90 92 c8 e0 54 fe 4f f0 22'), '_h2c_update_option_entry'),
    (0xB11B, bytes.fromhex('12 02 f6 90 86 71 f0 22'), '_h2c_store_parameter_25_entry'),
    (0xCAE1, bytes.fromhex('12 02 f6 90 94 97 f0 22'), '_h2c_store_parameter_49_entry'),
)
MEDIA_CODE_START = 0xE800
MEDIA_HOOKS = (
    (0x9809, bytes.fromhex('8b 5b 8a 5c 89 5d'), '_handle_native_media_status'),
    (0x813D, bytes.fromhex('02 98 e3'), '_set_native_tx_pause_state'),
)


def build_hybrid(stock, replacement, overlays=()):
    header, payload = unpack(stock)
    if min(replacement, default=0) != IRQ_PAIR_REPLACEMENT:
        raise ValueError('replacement must start at 0xd200')
    hooks = [(IRQ_PAIR_ENTRY, IRQ_PAIR_ORIGINAL, IRQ_PAIR_REPLACEMENT)]
    code = dict(replacement)
    for start, linked, replacements in overlays:
        if (min(linked, default=0) != start or max(code) >= start
                or any(target not in linked for _, _, target in replacements)):
            raise ValueError(f'invalid overlay placement at {start:#06x}')
        hooks.extend(replacements)
        code.update(linked)
    end = max(code) + 1
    if CODE_BASE + len(payload) > min(code) or end + CHECKSUM_SIZE > CODE_BASE + MAX_PAYLOAD:
        raise ValueError('overlay does not fit after stock code in the download window')
    combined = bytearray(payload)
    combined.extend(bytes(end - CODE_BASE - len(combined)))
    for entry, original, target in hooks:
        offset = entry - CODE_BASE
        if payload[offset:offset + len(original)] != original:
            raise ValueError(f'stock bytes differ at {entry:#06x}')
        combined[offset:offset + 3] = b'\x02' + target.to_bytes(2, 'big')
    for addr, value in code.items():
        combined[addr - CODE_BASE] = value
    return pack(header, combined)


def linked_overlay(path, start, hooks):
    link_map = path.with_suffix('.map')
    return (start, parse_ihx(path.read_text()),
            [(entry, orig, linker_symbol(link_map, name)) for entry, orig, name in hooks])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('replacement', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--reset', type=Path, help='reset overlay Intel HEX with adjacent map file')
    parser.add_argument('--h2c', type=Path, help='mailbox overlay Intel HEX with adjacent map file')
    parser.add_argument('--media', type=Path, help='media status qualification overlay with adjacent map file')
    args = parser.parse_args()
    try:
        overlays = []
        if args.reset is not None:
            overlays.append(linked_overlay(args.reset, RESET_CODE_START, RESET_HOOKS))
        if args.h2c is not None:
            overlays.append(linked_overlay(args.h2c, H2C_CODE_START, H2C_HOOKS))
        if args.media is not None:
            overlays.append(linked_overlay(args.media, MEDIA_CODE_START, MEDIA_HOOKS))
        image = build_hybrid(args.stock.read_bytes(), parse_ihx(args.replacement.read_text()), overlays)
    except ValueError as error:
        parser.error(str(error))
    args.output.write_bytes(image)


if __name__ == '__main__':
    main()
