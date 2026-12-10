#!/usr/bin/env python3
"""Compare the USB power image's mailbox commands with both stock NIC images."""

from hashlib import sha256

import _shared  # noqa: F401
from check_h2c import QUEUE_BASE
from check_power_transition import call
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES

CALL = 0xFEF0
RETURN = CALL + 3


def run_command(rom, payload, dispatcher, opcode, parameters, initial, fields):
    record = (opcode, *parameters)
    setup = (
        'fill xram 0 0xffff 0',
        'fill iram 0 0xff 0',
        'set memory sfr 0x81 0xa0',
        'set memory xram 0x84a7 0x80 3',
        f'set memory iram 1 {QUEUE_BASE + 1 & 0xff} {QUEUE_BASE >> 8} 1',
        f'set memory iram 7 {opcode}',
        f'set memory xram {QUEUE_BASE} ' + ' '.join(map(str, record)),
        *initial,
    )
    return snapshot(((0, rom), (CODE_BASE, payload), (CALL, call(dispatcher))),
                    CALL, RETURN, setup, fields, 100000)


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    vendor = (FIXTURES / 'hal8188f_fw-files' / 'mp_8188f_fw_nic.bin').read_bytes()
    vendor_hash = 'ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae'
    assert sha256(vendor).hexdigest() == vendor_hash, 'power mailbox checks require USB reference 15.2'
    _, vendor = unpack(vendor)
    link = BUILD / 'usb-power' / 'station_firmware.ihx'
    image = BUILD / 'usb-power' / 'rtlwifi' / 'rtl8188fufw.bin'
    header, compiled = unpack(image.read_bytes())
    memory = parse_ihx(link.read_text())
    assert header[:7] == bytes.fromhex('f1 88 10 00 05 00 02')
    assert len(compiled) <= 0x6000
    assert not any(address in memory for address in range(0x8130, 0x8134))
    assert not any(address in memory for address in range(0x81fe, 0x8200))
    assert bytes(memory[address] for address in range(0x8200, 0x8387)) == stock[0x200:0x387]
    dispatcher = linker_symbol(link.with_suffix('.map'), '_dispatch_host_command_entry')

    def compare(name, opcode, params, setup, fields):
        observed = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), *fields)
        actual = run_command(rom, compiled, dispatcher, opcode, params, setup, observed)
        for version, payload, entry in (('4.0', stock, 0x8AD9), ('15.2', vendor, 0x8A6C)):
            original = run_command(rom, payload, entry, opcode, params, setup, observed)
            check_matching(f'{name} against {version}', original, actual)
        return actual

    for boundary in (0x00, 0x35, 0xFD):
        pages = (0, 4, 17, 0x80, 5, 6, 0xFF)
        actual = compare(f'reserved pages at {boundary:#04x}', 0x00, pages,
                         (f'set memory xram 0x0209 {boundary}',
                          'fill xram 0x84c5 0x84cd 0xcc'),
                         (('xram', 0x84c5, 9),))
        expected = bytes((page + boundary) & 0xff for page in pages)
        assert actual['xram', 0x84c5] == b'\xcc' + expected + b'\xcc'

    for enabled in (0, 1):
        for interval in (0, 9):
            for ie in (0, 0x80):
                setup = ('set memory xram 0x9204 0xff', 'set memory iram 0x48 1 4 3 2',
                         'set memory iram 0x52 6 1 3 2', 'set memory xram 0x0573 0x33',
                         f'set memory sfr 0xa8 {ie}')
                fields = (('iram', 0x48, 4), ('iram', 0x52, 4), ('xram', 0x0138, 8),
                          ('xram', 0x0522, 1), ('xram', 0x0573, 1),
                          ('xram', 0x85bc, 0x10), ('xram', 0x9204, 4))
                actual = compare(f'inactive power {enabled}, interval {interval}, IE {ie}',
                                 0x27, (enabled | 0x82, 4, interval, 0, 0, 0, 0), setup, fields)
                assert actual['xram', 0x9204] == bytes((enabled | 0xfe, 4, interval, 3))

    # The USB driver sends 01 00 00 for IPS entry and 00 00 00 on exit.
    # Check the observable MAC state for each starting state.
    for enabled, initial_cr, initial_pause, expected_cr, expected_pause in (
        (1, 0xff, 0x00, 0x3f, 0xff),
        (0, 0x3f, 0xff, 0xff, 0x00),
    ):
        setup = (f'set memory xram 0x0100 {initial_cr}',
                 f'set memory xram 0x0522 {initial_pause}',
                 f'set memory xram 0x9204 {1 - enabled}',
                 'set memory sfr 0xa8 0x80')
        fields = (('xram', 0x0100, 2), ('xram', 0x0522, 1),
                  ('xram', 0x0553, 1), ('xram', 0x9204, 4))
        actual = compare(f'vendor USB IPS {enabled}', 0x27,
                         (enabled, 0, 0, 0, 0, 0, 0), setup, fields)
        assert actual['xram', 0x0100][0] == expected_cr
        assert actual['xram', 0x0522][0] == expected_pause
        assert actual['xram', 0x9204] == bytes((enabled, 0, 0, 0xff))
    print('USB power image matches stock 4.0 and 15.2 for reserved pages and inactive power')


if __name__ == '__main__':
    main()
