#!/usr/bin/env python3
"""Differential checks for the RTL8188F reset and interrupt C slices."""

import _shared  # noqa: F401
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol
from ucsim_run import dump_bytes, run_until
from paths import BUILD, FIXTURES

BOOT_CONTINUATION = 0xBB20
HOST_READY = 0xBB64
SCHEDULER_WORKER = 0xC801
STOCK_INIT_RECORDS = 0x8800
CALL_SITE = 0xFEF0


def snapshot(segments, entry, stop, setup, fields, steps, *, checkpoints=()):
    observe = tuple(f'dump /x {space} {addr} {addr + size - 1} {size}'
                    for space, addr, size in fields)
    output = run_until(segments, entry, stop, setup=setup, observe=observe,
                       checkpoints=checkpoints, steps=steps)
    return {(space, addr): dump_bytes(output, addr, size) for space, addr, size in fields}


def check_matching(label, expected, actual):
    for (space, addr), value in expected.items():
        other = actual[space, addr]
        assert value == other, f'{label}: {space} {addr:#06x} stock={value.hex()} C={other.hex()}'


def check_reset(rom, stock, hybrid):
    setup = ('fill xram 0 0xffff 0', 'set memory xram 0x0080 0x06')
    start_state = (('iram', 0x80, 9), ('sfr', 0x81, 1), ('sfr', 0x88, 2), ('sfr', 0x8C, 1),
                   ('sfr', 0xA8, 1), ('xram', 0x9511, 9))
    ready_state = (('sfr', 0x81, 1), ('xram', 0x80, 2), ('xram', 0x194, 8),
                   ('xram', 0x1CC, 1), ('xram', 0x84A1, 8), ('xram', 0x9208, 1))
    for stop, fields in ((BOOT_CONTINUATION, start_state), (HOST_READY, ready_state)):
        expected = snapshot(((0, rom), (CODE_BASE, stock)), 0, stop, setup, fields, 100000)
        actual = snapshot(((0, rom), (CODE_BASE, hybrid)), 0, stop, setup, fields, 100000)
        check_matching(f'ROM reset to {stop:#06x}', expected, actual)
    assert actual['xram', 0x80][0] & 0x40, 'host ready bit has not been published'
    print('compiled reset matches stock from ROM reset through host-ready publication')

    # The analog status register has no Realtek model. Supply one of the
    # successful values accepted by the stock routine just before its read.
    analog_ready = ((0xCCB7, ('set memory xram 0x0199 0x10',)),)
    fields = ready_state + (('iram', 0x80, 9), ('xram', 0x9209, 8))
    expected = snapshot(((0, rom), (CODE_BASE, stock)), 0, SCHEDULER_WORKER,
                        setup, fields, 100000, checkpoints=analog_ready)
    actual = snapshot(((0, rom), (CODE_BASE, hybrid)), 0, SCHEDULER_WORKER,
                      setup, fields, 100000, checkpoints=analog_ready)
    check_matching('first scheduler worker', expected, actual)
    print('stock and reset overlay reach the same scheduler worker with a simulated analog-ready reply')


def check_record_forms(rom, stock, hybrid):
    link_map = BUILD / 'diagnostics' / 'reset_overlay.map'
    compiled_table = linker_symbol(link_map, '_fw_init_records')
    compiled_parse_end = linker_symbol(link_map, '_rtl8188f_init_records_done')
    # Exercise each address space and a 3-byte fragment plus two 256-byte chunks.
    chunk_bytes = bytes(i % 251 for i in range(515))
    records = bytes.fromhex('03 2c 11 22 33  82 e0 67 89  c3 9d 1c b0  62 03 a3 fe')
    records += chunk_bytes + b'\x00'
    setup = ('fill xram 0 0xffff 0', 'set memory sfr 0xa0 0xa1',
             'set memory sfr 0x81 0xbf', 'set memory iram 0x23 0x10 0 0 0')
    fields = [('iram', 0x23, 4), ('iram', 0x2C, 3), ('xram', 0xA1E0, 2)]
    fields.extend(('xram', 0xA3FE + off, min(32, len(chunk_bytes) - off))
                  for off in range(0, len(chunk_bytes), 32))
    expected = snapshot(((0, rom), (CODE_BASE, stock), (STOCK_INIT_RECORDS, records)),
                        CODE_BASE, 0x84DD, setup, fields, 40000)
    actual = snapshot(((0, rom), (CODE_BASE, hybrid), (compiled_table, records)),
                      CODE_BASE, compiled_parse_end, setup, fields, 40000)
    check_matching('init record forms', expected, actual)
    assert actual['iram', 0x23] == b'\x20\x00\x00\x01'
    assert actual['iram', 0x2C] == b'\x11\x22\x33'
    assert actual['xram', 0xA1E0] == b'\x67\x89'
    assert b''.join(actual[space, addr] for space, addr, _ in fields[3:]) == chunk_bytes
    print('init-table fixtures match in IDATA, PDATA, bit and extended XDATA forms')


def check_interrupts(rom, stock, source):
    setup = (
        'fill xram 0 0xffff 0', 'set memory sfr 0x81 0x9f 0xaa 0xbb',
        'set memory sfr 0xd0 0xd8', 'set memory sfr 0xe0 0xa0',
        'set memory sfr 0xf0 0x3b', 'set memory sfr 0x91 0xff',
        'set memory iram 0x40 0x30 0x80 0x07 0x40',
        'set memory iram 0x48 0x50 0 0 0 0 0 0 0 0xff 0 0 0 0 2',
        'set memory iram 0x85 0x21',
        'set memory xram 0x54 0xff 0xaa 0xf5 0x55', 'set memory xram 0x124 0x89',
        'set memory xram 0x134 0x50 0x71 0xcc 0x80',
        'set memory xram 0x13c 0x1c 0x2d 0x3e 0x4f',
        'set memory xram 0x85bc 0x01 0x31 0x72',
    )
    fields = (('iram', 0x00, 32), ('iram', 0x44, 16), ('sfr', 0x81, 3), ('sfr', 0x91, 1),
              ('sfr', 0xD0, 1), ('sfr', 0xE0, 1), ('sfr', 0xF0, 1), ('xram', 0x54, 4),
              ('xram', 0x124, 1), ('xram', 0x134, 4), ('xram', 0x13C, 4),
              ('xram', 0x1C4, 2), ('iram', 0x85, 1), ('xram', 0x84C1, 1), ('xram', 0x85BC, 3))
    for vector, marker in ((0x8013, 0xB528), (0x8023, 0xC8A8), (0x8043, 0xC857), (0x804B, 0xC222)):
        trampoline = b'\x12' + vector.to_bytes(2, 'big') + b'\x80\xfe'
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, trampoline)),
                            CALL_SITE, CALL_SITE + 3, setup, fields, 1000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL_SITE, trampoline)),
                          CALL_SITE, CALL_SITE + 3, setup, fields, 1000)
        check_matching(f'interrupt {vector:#06x}', expected, actual)
        assert actual['xram', 0x1c4] == marker.to_bytes(2, 'little')
    print('four interrupt entries match stock for exercised paths and restore the interrupted context')


def check_tx_report_interrupt(rom, stock, source):
    call = bytes.fromhex('12 80 13 80 fe')
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('sfr', 0xd0, 1), ('iram', 0, 8),
              ('iram', 0x0d, 1), ('iram', 0x85, 1), ('xram', 0x047e, 2),
              ('xram', 0x01c1, 1), ('xram', 0x84c1, 1), ('xram', 0x851f, 15),
              ('xram', 0x85b5, 2), ('xram', 0x9451, 17))
    payload = bytes.fromhex('15 38 38 05 95 ff 78 24')
    setup = ('fill xram 0 0xffff 0',
             'set memory sfr 0x81 0xa0', 'set memory sfr 0xa8 0x85', 'set memory sfr 0xd0 0xd8',
             'set memory iram 0 0x19 0x51 0x23 0x11 0x02 0x12 0xbb 0x38',
             'set memory iram 0x48 2', 'set memory iram 0x85 0x21',
             'set memory xram 0x0134 2')
    cases = (
        ('no new report', 4, 4, 0, 4),
        ('one report', 2, 1, 0, 2),
        ('reserved ring index wraps', 1, 14, 0, 0),
        ('ring index again wraps', 2, 15, 0, 0),
        ('full event queue', 2, 1, 9, 2),
    )
    for label, producer, consumer, queue, acknowledged in cases:
        offset = 0x8000 + (((consumer + 1) & 0x0f) << 3)
        state = (f'set memory xram 0x047e {producer} {consumer}',
                 f'set memory xram 0x85b6 {queue}',
                 f'set memory xram {offset:#06x} ' + ' '.join(map(str, payload)))
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, call)),
                            CALL_SITE, CALL_SITE + 3, setup + state, fields, 100000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL_SITE, call)),
                          CALL_SITE, CALL_SITE + 3, setup + state, fields, 100000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x047e][1] == acknowledged
        if producer != consumer:
            assert actual['xram', 0x9451][3:11] == payload
            assert actual['xram', 0x84c1][0] & 4
        if queue == 9:
            assert actual['xram', 0x01c1][0] & 2
    print('TX report interrupts match stock for empty, live, wrapped and full queues')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    _, hybrid = unpack((BUILD / 'diagnostics' / 'reset_hybrid.bin').read_bytes())
    source = (BUILD / 'diagnostics' / 'emulator_slice.bin').read_bytes()
    check_reset(rom, stock, hybrid)
    check_record_forms(rom, stock, hybrid)
    check_interrupts(rom, stock, source)
    check_tx_report_interrupt(rom, stock, source)


if __name__ == '__main__':
    main()
