#!/usr/bin/env python3
"""Compare the source station power transition with stock and factory ROM."""

import _shared  # noqa: F401
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES

CALL = 0xFEF0
FIELDS = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 1),
          ('iram', 0x0f, 2), ('iram', 0x48, 4), ('xram', 2, 1), ('xram', 0x88, 2),
          ('xram', 0x0100, 2), ('xram', 0x0130, 8), ('xram', 0x01b8, 4),
          ('xram', 0x01c0, 1), ('xram', 0x0522, 1), ('xram', 0x0527, 1),
          ('xram', 0x0553, 1), ('xram', 0x0604, 1), ('xram', 0x06b4, 4),
          ('xram', 0x84c3, 1), ('xram', 0x85bc, 0x10), ('xram', 0x91c0, 2),
          ('xram', 0x9201, 1), ('xram', 0x9505, 3), ('xram', 0x951b, 1))


def call(target):
    return bytes((0x12, target >> 8, target & 0xFF, 0x80, 0xFE))


def check_h2c_power_command(stock_segments, source_segments, target, setup):
    fields = FIELDS + (('iram', 0x52, 4), ('xram', 0x0138, 8), ('xram', 0x01be, 1),
                       ('xram', 0x060a, 1), ('xram', 0x85cb, 5), ('xram', 0x85d8, 1),
                       ('xram', 0x8b8a, 5), ('xram', 0x92c9, 1), ('xram', 0x93c3, 3))
    cases = (
        ('active mode without station', (0, 0x23, 0x0c, 4, 2, 0, 0), False, 0x66, 0x55),
        ('active mode with station', (0, 0x3c, 0x0c, 5, 2, 0, 0x79), True, 7, 3),
        ('power save with default interval', (0x81, 0x31, 0, 0, 4, 0, 0x13), True, 4, 1),
        ('power save with requested interval', (2, 0x42, 0x35, 1, 0, 0, 0x67), False, 6, 3),
    )
    for label, payload, associated, timing, index in cases:
        for tag, high, low, space in ((1, 0x9a, 0xbc, 'xram'), (0, 0, 0x74, 'iram'), (0xff, 0xfe, 0x10, 'rom')):
            data = ' '.join(map(str, payload))
            state = (f'set memory iram 1 {low} {high} {tag}',
                     f'set memory {space} {(high << 8) | low} {data}',
                     f'set memory xram 0x85b9 {int(associated)}', 'set memory sfr 0xa8 0x85',
                     'set memory xram 0x85c7 2 12', 'set memory xram 0x85cd 0x66',
                     'set memory xram 0x85d8 0x55', 'set memory xram 0x8670 7')
            expected = snapshot((*stock_segments, (CALL, call(0x903f))), CALL, CALL + 3,
                                setup + state, fields, 200000)
            actual = snapshot((*source_segments, (CALL, call(target))), CALL, CALL + 3,
                              setup + state, fields, 200000)
            check_matching(f'{label}, payload in {space}', expected, actual)
            assert actual['xram', 0x85cb][2] == timing
            assert actual['xram', 0x85d8] == bytes((index,))
    print('full H2C power-mode command matches stock across XDATA, IDATA and CODE')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    image = BUILD / 'station_boot.ihx'
    link_map = image.with_suffix('.map')
    code = parse_ihx(image.read_text())
    source = bytes(code.get(address, 0) for address in range(CODE_BASE, max(code) + 1))
    stock_segments = ((0, rom), (CODE_BASE, stock))
    source_segments = ((0, rom), (CODE_BASE, source))
    transition = linker_symbol(link_map, '_request_radio_power_transition')
    deferred = linker_symbol(link_map, '_service_deferred_power_change')

    setup = ('fill xram 0 0xffff 0', 'fill iram 0 0xff 0',
             'set memory sfr 0x81 0xa0', 'set memory iram 0x0c 2',
             'set memory xram 0x0002 0xa5', 'set memory xram 0x0100 0xab 0xbb',
             'set memory xram 0x041a 0xff 7', 'set memory xram 0x0522 0x34',
             'set memory xram 0x0527 0x50', 'set memory xram 0x0604 0x21',
             'set memory xram 0x84a7 0x80 3',
             'set memory xram 0x01b8 0xa1 0xa2 0xa3 0xa4')
    for current in (0, 2, 4, 6, 8, 12, 14):
        for requested in (0, 2, 4, 8, 12, 15):
            for enabled in (0, 0x80):
                option = int(enabled != 0)
                state = (f'set memory sfr 0xa8 {enabled | 5}',
                         f'set memory xram 0x85c2 4 0 0 0 0 {requested} {current}',
                         f'set memory iram 5 {option} 0 {requested}',
                         f'set memory sfr 0x82 {option} {requested}')
                expected = snapshot((*stock_segments, (CALL, call(0xa30c))), CALL, CALL + 3,
                                    setup + state, FIELDS, 200000)
                actual = snapshot((*source_segments, (CALL, call(transition))), CALL, CALL + 3,
                                  setup + state, FIELDS, 200000)
                check_matching(f'radio transition {current} to {requested}, EA={enabled}', expected, actual)
                assert actual['sfr', 0xa8] == bytes((enabled | 5,))
                assert actual['xram', 0x951b] == bytes((option,))
    print('source radio power dispatch matches 84 state and interrupt cases')

    for media, beacon_window, blocked in ((0, 0, False), (1, 0, True), (1, 0x80, False),
                                          (0x41, 0x80, True)):
        state = (f'set memory xram 0x85bc {media}', f'set memory xram 0x0543 {beacon_window}',
                 'set memory sfr 0xa8 0x85', 'set memory xram 0x85c7 2 4')
        expected = snapshot((*stock_segments, (CALL, call(0xc17b))), CALL, CALL + 3,
                            setup + state, FIELDS, 200000)
        actual = snapshot((*source_segments, (CALL, call(deferred))), CALL, CALL + 3,
                          setup + state, FIELDS, 200000)
        check_matching(f'deferred transition media {media:#04x} window {beacon_window:#04x}', expected, actual)
        assert actual['xram', 0x951b] == bytes((int(not blocked),))
    print('source maintenance power work matches the station beacon-window gates')
    check_h2c_power_command(stock_segments, source_segments,
                            linker_symbol(link_map, '_handle_native_power_mode'), setup)


if __name__ == '__main__':
    main()
