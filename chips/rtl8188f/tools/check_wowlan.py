#!/usr/bin/env python3
"""Verify reconstructed WoWLAN stages against the USB 15.2 image."""

from hashlib import sha256

import _shared  # noqa: F401
from check_power_transition import call
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES

STOCK_HASH = '8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c'
CALL = 0xFEF0


def compare_payload(name, original, source, link, stock_entry, stock_end,
                    source_name, payload, setup, fields):
    entry = linker_symbol(link.with_suffix('.map'), source_name)
    inputs = (*setup, 'set memory xram 0x9abc ' + ' '.join(map(str, payload)))
    expected = snapshot(original, stock_entry, stock_end,
                        (*inputs, 'set memory iram 1 0xbc 0x9a 1',
                         'set memory xram 0x9205 1 0x9a 0xbc'), fields, 1000)
    actual = snapshot((*source, (CALL, call(entry))), CALL, CALL + 3,
                      (*inputs, 'set memory xram 0x93c3 1 0x9a 0xbc'), fields, 1000)
    check_matching(name, expected, actual)
    return actual


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    stock = (FIXTURES / 'hal8188f_fw-files' / 'mp_8188f_fw_wowlan.bin').read_bytes()
    assert sha256(stock).hexdigest() == STOCK_HASH, 'WoWLAN fixtures require USB reference 15.2'
    header, stock_payload = unpack(stock)
    assert header[2] == 0x30
    original = ((0, rom), (CODE_BASE, stock_payload))

    link = BUILD / 'wowlan-fixture.ihx'
    memory = parse_ihx(link.read_text())
    base = min(memory)
    code = bytes(memory.get(address, 0) for address in range(base, max(memory) + 1))
    source = ((0, rom), (base, code))
    common = ('fill xram 0 0xffff 0', 'fill iram 0 0xff 0', 'set memory sfr 0x81 0xa0')

    fields = (('xram', 0x8675, 2), ('xram', 0x0690, 1))
    for flags in (1, 5, 9, 0x8d, 0xff):
        for gpio in (0x03, 0x83):
            inputs = (*common, 'set memory xram 0x8675 0xa5 0x6a', 'set memory xram 0x0690 0x20')
            actual = compare_payload(f'WoWLAN RX filter flags {flags:#04x} GPIO {gpio:#04x}',
                                     original, source, link, 0x9DA5, 0x9DFD,
                                     '_configure_wowlan_rx_filter', (flags, gpio), inputs, fields)
            assert actual['xram', 0x0690] == bytes((0x20 | (flags & 0x0C),))

    fields = (('xram', 0x8672, 3), ('xram', 0x94e8, 2))
    for payload in ((0, 0, 0, 0), (0x95, 0x45, 0x81, 3), (0xff, 0xff, 0xff, 0xff)):
        compare_payload(f'remote wake payload {payload}', original, source, link, 0x9CC4, 0x9D2E,
                        '_decode_wowlan_remote_wake', payload,
                        (*common, 'set memory xram 0x8672 0x56 0xaa 0x76'), fields)

    fields = (('xram', 0x88dc, 1), ('xram', 0x95ca, 2))
    for boundary in (0, 0x48, 0xfe):
        compare_payload(f'WoWLAN offload pages at {boundary:#04x}', original, source, link,
                        0x87AA, 0x87D5, '_configure_wowlan_offload_pages', (0, 4, 17),
                        (*common, f'set memory xram 0x0209 {boundary}'), fields)

    entry = linker_symbol(link.with_suffix('.map'), '_report_wowlan_rx_match')
    fields = (('xram', 0x867A, 1), ('xram', 0x01C7, 1))
    for status in range(0, 256, 32):
        inputs = (*common, 'set memory xram 0x867a 0x36', 'set memory xram 0x01c7 0x19')
        expected = snapshot(original, 0xA503, 0xA529 if status & 0x20 else 0xA535,
                            (*inputs, f'set memory iram 7 {status}'), fields, 1000)
        actual = snapshot((*source, (CALL, call(entry))), CALL, CALL + 3,
                          (*inputs, f'set memory sfr 0x82 {status}'), fields, 1000)
        check_matching(f'WoWLAN wake reason status {status:#04x}', expected, actual)
        if status == 0x80:
            assert actual['xram', 0x01C7] == b'\x21'

    entry = linker_symbol(link.with_suffix('.map'), '_signal_wowlan_rx_wake')
    fields = (('xram', 0x01C7, 1), ('xram', 0x0100, 1), ('xram', 0x013f, 1),
              ('xram', 0x0690, 1), ('xram', 0x88e1, 1), ('xram', 0x9294, 1))
    for pending in (False, True):
        for wake_latch in (0, 0x10, 0x20):
            inputs = (*common, 'set memory xram 0x84a1 2', 'set memory xram 0x84c5 1',
                      f'set memory xram 0x8674 {wake_latch}',
                      f'set memory xram 0x867a {int(pending)}',
                      'set memory xram 0x01c7 0x21', 'set memory xram 0x0690 4',
                      'set memory xram 0x88e1 0x15')
            expected = snapshot(original, 0xA66B, 0xA6A4, inputs, fields, 100000)
            actual = snapshot((*source, (CALL, call(entry))), CALL, CALL + 3,
                              inputs, fields, 100000)
            check_matching(f'USB wake pending {pending}, latch {wake_latch:#04x}', expected, actual)
            assert actual['xram', 0x0690] == bytes((0x25 if pending else 4,))
    print('WoWLAN setup and USB wake callback stages match stock 15.2')


if __name__ == '__main__':
    main()
