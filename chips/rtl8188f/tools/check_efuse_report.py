#!/usr/bin/env python3
"""Verify the special startup eFuse report and its two delivery paths."""

import _shared  # noqa: F401
from check_power_transition import CALL, call
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    image = BUILD / 'station_boot.ihx'
    memory = parse_ihx(image.read_text())
    source = bytes(memory.get(address, 0) for address in range(CODE_BASE, max(memory) + 1))
    target = linker_symbol(image.with_suffix('.map'), '_report_station_efuse')
    original = ((0, rom), (CODE_BASE, stock), (CALL, call(0x8833)))
    compiled = ((0, rom), (CODE_BASE, source), (CALL, call(target)))
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x85, 1), ('xram', 0x0030, 4),
              ('xram', 0x01a0, 15), ('xram', 0x84c1, 1), ('xram', 0x851f, 30),
              ('xram', 0x85b5, 2), ('xram', 0x918e, 6), ('xram', 0x93fb, 0x2e), ('xram', 0x9517, 1))
    leading = (0x4a, 0x56, 0x72, 0x2b, 0x13, 0x30)
    radio = (0xa5, 0x35, 0x29, 0xc3, 0xb8)
    cases = (
        ('primary options', (*leading, 0x61, 0xcc, *radio), 0x61, 0xcc),
        ('fallback options', (*leading, 0x18, 0x43, 0x32, *radio), 0x5b, 0xc8),
        ('missing fallback', (*leading, 0x18, None, 0x32, *radio), 0x18, 0xc8),
        ('missing primary', (*leading, None, 0x32, *radio), 0x22, 0xc8),
    )
    setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0', 'set memory sfr 0xa8 0x85',
             'set memory iram 0x85 0x21', 'set memory xram 0x9422 0x22')
    for label, responses, option, alternate in cases:
        checkpoints = []
        for value in responses:
            checkpoints.append((0x6437, ()))
            if value is not None:
                checkpoints.append((0x646b, (f'set memory xram 0x0030 {value}',
                                             'set memory xram 0x0033 0x80')))
        for queued in (0, 1):
            state = (f'set memory iram 7 {queued}', f'set memory sfr 0x82 {queued}')
            expected = snapshot(original, CALL, CALL + 3, setup + state, fields, 100000,
                                checkpoints=checkpoints)
            actual = snapshot(compiled, CALL, CALL + 3, setup + state, fields, 100000,
                              checkpoints=checkpoints)
            check_matching(f'eFuse report {label}, queued={queued}', expected, actual)
            option_record = bytes((0x19, 0, *leading, option, alternate))
            if queued:
                assert actual['xram', 0x851f][:10] == option_record
                assert actual['xram', 0x84c1] == bytes((4,))
            else:
                assert actual['xram', 0x01a0] == option_record + bytes(radio)
    print('eFuse report matches stock for primary data, fallback data and both delivery paths')


if __name__ == '__main__':
    main()
