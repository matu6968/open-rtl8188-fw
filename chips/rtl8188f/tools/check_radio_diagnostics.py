#!/usr/bin/env python3
"""Verify the maintenance radio diagnostic using only source RAM and factory ROM."""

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
    target = linker_symbol(image.with_suffix('.map'), '_service_periodic_radio')
    original = ((0, rom), (CODE_BASE, stock), (CALL, call(0xa7ec)))
    compiled = ((0, rom), (CODE_BASE, source), (CALL, call(target)))
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x008c, 4), ('xram', 0x02f0, 16),
              ('xram', 0x9508, 3), ('xram', 0x9513, 2))
    register_row = tuple(range(0xa0, 0xb0))
    mask_row = tuple(range(0xf0, 0xf8))
    rate_row = (0x15, 3, 1, 2, 0x4a, 0x59, 1, 4, *mask_row)

    for macid in (0, 3, 15, 31, 0xff):
        registers = 0x8100 + ((macid & 0x0f) << 4)
        mask = 0x8200 + ((macid * 8) & 0xff)
        descriptor = 0x893e + 18 * macid
        setup = ('fill xram 0 0xffff 0',
                 'set memory sfr 0x81 0xa0', 'fill xram 0x02f0 0x02ff 0x75',
                 f'set memory xram {registers:#06x} ' + ' '.join(map(str, register_row)),
                 f'set memory xram {mask:#06x} ' + ' '.join(map(str, mask_row)),
                 f'set memory xram {descriptor - 2:#06x} 0x4a 0x59 0x24 0xac',
                 f'set memory xram {0x8fdc + macid:#06x} 0x15')
        for flags, command, expected_data in ((0x01, 4, None), (0x40, 4, rate_row),
                                               (0x41, 4, rate_row), (0x41, 1, register_row),
                                               (0x40, 1, register_row), (0x41, 2, None)):
            for ie in (0x05, 0x85):
                state = (f'set memory sfr 0xa8 {ie}',
                         f'set memory xram 0x008c {macid} {command} 0x56 {flags}')
                expected = snapshot(original, CALL, CALL + 3, setup + state, fields, 100000)
                actual = snapshot(compiled, CALL, CALL + 3, setup + state, fields, 100000)
                check_matching(f'radio diagnostic MAC ID {macid}, flags {flags:#04x} '
                               f'command {command}, IE={ie:#04x}', expected, actual)
                result = bytes(expected_data) if expected_data is not None else bytes([0x75]) * 16
                assert actual['xram', 0x02f0] == result
                assert actual['xram', 0x008c][1] == (0 if flags == 0x41 else command)
    print('periodic radio diagnostics match register and rate queries, acknowledgement and interrupt state')


if __name__ == '__main__':
    main()
