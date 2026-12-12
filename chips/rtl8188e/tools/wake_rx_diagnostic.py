#!/usr/bin/env python3
"""Insert the SDCC RX match routine into a local v28 wake fixture for bench testing."""

import hashlib

import _shared  # noqa: F401
from check_boot import check_matching, snapshot
from firmware_image import pack, unpack
from ihxbin import linker_symbol, parse_ihx
from image_map import BASE, EUS_WOW_IMAGE, load_eus_rom
from paths import BUILD, FIXTURES


FIXTURE_SHA256 = 'ba4fc048be39d0e7027024e0bc2c0d03e8a0d8a1c5fbc25dc1a153c21aacabf6'
OVERLAY = BUILD / 'diagnostics' / 'wake-rx-overlay'
BLOCK, CONTINUATION = 0x59b3, 0x59d7


def build_payload(stock):
    code = parse_ihx(OVERLAY.with_suffix('.ihx').read_text())
    if not code or min(code) != 0x4050 or max(code) >= 0x40ce:
        raise ValueError('RX overlay exceeds unused vector space')
    if any(stock[address - BASE] for address in code):
        raise ValueError('RX overlay would overwrite stock vector data')
    entry = linker_symbol(OVERLAY.with_suffix('.map'), '_wowlan_record_rx_matches')
    # Keil R5 holds the flags. SDCC takes the byte in DPL and clobbers R7.
    # The stock continuation immediately overwrites DPTR and A.
    bridge = (b'\xc0\x07\x8d\x82\x12' + entry.to_bytes(2, 'big') + b'\xd0\x07\x02'
              + CONTINUATION.to_bytes(2, 'big'))
    payload = bytearray(stock)
    for address, value in code.items():
        payload[address - BASE] = value
    payload[BLOCK - BASE:CONTINUATION - BASE] = bridge.ljust(CONTINUATION - BLOCK, b'\0')
    return payload


def verify(stock, overlay):
    rom = load_eus_rom(FIXTURES / 'rtl8188e-bootrom.bin')
    fields = (('xram', 0x8179, 1), ('xram', 0x01c7, 1), ('iram', 0, 8), ('sfr', 0x81, 1))
    for flags in range(0, 0x100, 0x20):
        setup = ('fill xram 0 0xffff 0x5a', 'set memory sfr 0x81 0x5f',
                 f'set memory iram 0 1 2 3 4 5 {flags:#x} 7 8')
        expected = snapshot(rom, stock, CONTINUATION, fields, call=BLOCK, setup=setup)
        actual = snapshot(rom, overlay, CONTINUATION, fields, call=BLOCK, setup=setup)
        check_matching(f'RX overlay flags {flags:#04x}', expected, actual)


def main():
    fixture = EUS_WOW_IMAGE.read_bytes()
    if hashlib.sha256(fixture).hexdigest() != FIXTURE_SHA256:
        raise ValueError('this diagnostic requires the exact v28 T-series wake fixture')
    header, stock = unpack(fixture)
    overlay = build_payload(stock[:-2])
    verify(stock[:-2], overlay)
    header = bytearray(header)
    header[6:8] = b'\x01\x00'
    path = BUILD / 'wowlan' / 'wake-rx-diagnostic.bin'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pack(header, overlay))
    print(f'{path}: compiled RX wake classification with the local stock wake runtime')


if __name__ == '__main__':
    main()
