#!/usr/bin/env python3
"""Exercise the reconstructed 8051 scheduler using stock task entries."""

import _shared  # noqa: F401
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES

CALL = 0xFEF0
CALLER_STATE = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 1),
                ('iram', 0x80, 9), ('iram', 0xbe, 12), ('iram', 0xf8, 8))


def build_fixture():
    image = BUILD / 'task_context.ihx'
    link_map = image.with_suffix('.map')
    mem = parse_ihx(image.read_text())
    start = min(mem)
    routine = (start, bytes(mem.get(addr, 0) for addr in range(start, max(mem) + 1)))
    hooks = []
    for stock, name in ((0x816D, '_reset_beacon_tracking_entry'),
                        (0x844D, '_schedule_next_task'), (0x8515, '_register_scheduler_task'),
                        (0x859E, '_remove_scheduler_task'), (0x864E, '_wait_scheduler_event'),
                        (0x903F, '_fixture_power_mode_parameters'),
                        (0xBB52, '_fixture_publish_firmware_ready'), (0xBB8E, '_load_station_efuse_options'),
                        (0xBC1D, '_initialize_station_defaults'), (0xBC68, '_initialize_controller'),
                        (0xBCCD, '_await_analog_startup'), (0xBEFC, '_service_idle_transition'),
                        (0xC0C7, '_service_periodic_diagnostics')):
        target = linker_symbol(link_map, name)
        hooks.append((stock, b'\x02' + target.to_bytes(2, 'big')))
    return (routine, *hooks)


def check_host_worker(original, candidate, boot, analog):
    link_map = BUILD / 'task_context.map'
    target = linker_symbol(link_map, '_dispatch_host_work')
    worker = (*candidate, (0xC801, b'\x02' + target.to_bytes(2, 'big')))
    fields = (('iram', 0x0c, 1), ('iram', 0x84, 2), ('sfr', 0xA8, 1),
              ('xram', 0x84C1, 2), ('xram', 0x943F, 1))

    for flags, handler in ((1, 0x2DBD), (2, 0x605D), (4, 0x6A6D)):
        checkpoints = (*analog, (0xC801, ('set memory iram 0x85 0x34',
                                         f'set memory xram 0x84c1 {flags}')))
        before = snapshot(original, 0, handler, boot, fields, 100000, checkpoints=checkpoints)
        after = snapshot(worker, 0, handler, boot, fields, 100000, checkpoints=checkpoints)
        check_matching(f'worker dispatch flags {flags:#04x}', before, after)
        assert after['xram', 0x943F] == b'\x04'
        assert after['xram', 0x84C1] == b'\x00\x00'
        assert after['sfr', 0xA8][0] & 0x80 == 0

    before = snapshot(original, 0, 0xC066, boot, fields, 100000, checkpoints=analog)
    after = snapshot(worker, 0, 0xC066, boot, fields, 100000, checkpoints=analog)
    check_matching('worker blocks and yields when idle', before, after)
    print('compiled host worker matches all three stock dispatch paths and idle scheduling')


def check_maintenance_worker(original, candidate, boot, analog):
    link_map = BUILD / 'task_context.map'
    target = linker_symbol(link_map, '_run_maintenance_worker')
    worker = (*candidate, (0xC066, b'\x02' + target.to_bytes(2, 'big')))
    fields = (('iram', 0x0c, 1), ('iram', 0x84, 2), ('sfr', 0xA8, 1),
              ('xram', 0x01B8, 2), ('xram', 0x01C4, 2), ('xram', 0x9429, 3))
    cases = (
        ('idle-transition entry', 0xBEFC, ('set memory iram 0x85 0x21',)),
        ('runnable task blocks idle', 0xC0C7, ('set memory iram 0x85 0x31',)),
        ('deferred power change', 0xC17B, ('set memory xram 0x85c5 1 0 2 3',)),
        ('ROM boot-mode path', 0x5B25, ('set memory xram 0x00f0 0x80',)),
    )
    for name, pc, actions in cases:
        checkpoints = (*analog, (0xC066, actions))
        expected = snapshot(original, 0, pc, boot, fields, 100000, checkpoints=checkpoints)
        mapped = {0xBEFC: '_service_idle_transition', 0xC0C7: '_service_periodic_diagnostics'}
        candidate_pc = linker_symbol(link_map, mapped[pc]) if pc in mapped else pc
        actual = snapshot(worker, 0, candidate_pc, boot, fields, 100000, checkpoints=checkpoints)
        check_matching(name, expected, actual)
        assert actual['xram', 0x9429] == b'\x01\x00\x00'
    print('compiled maintenance worker matches idle, runnable-task, power-change and ROM-mode paths')


def check_idle_transition(original, candidate):
    code = bytes.fromhex('12 be fc 80 fe')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x62, 1), ('xram', 0x0008, 1),
              ('xram', 0x0027, 1), ('xram', 0x0090, 4), ('xram', 0x012f, 1),
              ('xram', 0x01b8, 2), ('xram', 0x01c0, 1), ('xram', 0x01c4, 3),
              ('xram', 0x01e5, 1), ('xram', 0x85bc, 0x15), ('xram', 0x950b, 3))
    cases = (
        ('power saving disabled', 0, 0, 0, 0, 0, 0, None, False),
        ('media state blocks idle', 1, 3, 1, 0, 0, 0, None, False),
        ('active power mode blocks idle', 1, 0, 0, 2, 0, 0, None, False),
        ('controller blocks idle', 1, 0, 0, 0, 1, 0, 1, False),
        ('queued transmit blocks idle', 1, 0, 0, 0, 0, 0, 0x10, False),
        ('unready transmit status blocks idle', 1, 0, 0, 0, 0, 0, 4, False),
        ('idle request completes', 1, 3, 2, 8, 0, 0x80, 0, True),
        ('idle first acknowledgement times out', 1, 0, 0, 0, 0, 0, 0, True),
    )
    compiled_wait = linker_symbol(BUILD / 'task_context.map', '_await_idle_power_request')
    for name, enabled, media, detail, mode, busy, link, reason, enters in cases:
        setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0', 'set memory sfr 0xa8 0x80',
                 'set memory xram 0x0008 6', 'set memory xram 0x0090 0x80',
                 f'set memory xram 0x0109 {link}', 'set memory xram 0x0100 0x3f',
                 'set memory xram 0x012f 0x80', 'set memory xram 0x01b8 0x55 0x66',
                 'set memory xram 0x01e5 0x7f', f'set memory xram 0x0287 {busy}',
                 f'set memory xram 0x0286 {0 if reason == 4 else 2}',
                 f'set memory xram 0x0296 {int(reason == 0x10)}',
                 f'set memory xram 0x85bc {media} 0 0 {detail} 0 {enabled}',
                 f'set memory xram 0x85c6 1 0 {mode}', 'set memory xram 0x85d0 0x40')
        # Model the controller clearing the request bit and releasing the
        # clock-state acknowledgement before the wake side polls the link.
        completed = ('set memory xram 0x0090 0x80', 'set memory xram 0x0109 0')
        expected = snapshot((*original, (CALL, code)), CALL, CALL + 3, setup, fields,
                            2000000, checkpoints=((0xcd72, completed),) if enters else ())
        actual = snapshot((*candidate, (CALL, code)), CALL, CALL + 3, setup, fields,
                          2000000, checkpoints=((compiled_wait, completed),) if enters else ())
        check_matching(name, expected, actual)
        assert actual['xram', 0x01b8][0] == (0x55 if reason is None else reason)
        assert actual['xram', 0x01e5][0] == (0x80 if enters else 0x7f)
        assert actual['xram', 0x01c0][0] == (0x10 if enters and not link else 0)
    print('idle power transition matches stock for gating, acknowledgement and timeout')


def check_analog_startup(original, candidate):
    code = bytes.fromhex('12 bc cd 80 fe')
    fields = (('sfr', 0x81, 1), ('xram', 0x0198, 4), ('xram', 0x01c1, 1),
              ('xram', 0x01c6, 2), ('xram', 0x93fb, 2))
    cases = (
        ('analog ready 0x10', 0, 0x10, 0, False),
        ('analog ready 0x20', 0, 0x20, 0, False),
        ('debug-interrupt exit', 8, None, 51, False),
        ('analog timeout', 0, None, 5000, True),
    )
    for name, debug, ready, retries, timed_out in cases:
        setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xbf',
                 f'set memory xram 0x01c6 {debug}', 'set memory xram 0x01c1 0x82')
        checkpoints = () if ready is None else ((0x7C9F, (f'set memory xram 0x0199 {ready}',)),)
        expected = snapshot((*original, (CALL, code)), CALL, CALL + 3, setup, fields, 2000000,
                            checkpoints=checkpoints)
        actual = snapshot((*candidate, (CALL, code)), CALL, CALL + 3, setup, fields, 2000000,
                          checkpoints=checkpoints)
        check_matching(name, expected, actual)
        assert actual['xram', 0x93fb] == retries.to_bytes(2, 'big')
        assert actual['xram', 0x01c1][0] == (0x92 if timed_out else 0x82)
        assert actual['xram', 0x01c6][1] == 0xfe
    print('analog startup matches both ready values, the debug interrupt and the full timeout')


def check_controller_startup(original, candidate, boot):
    # Bytes above the active SP contain dead return frames whose addresses
    # differ when a compiled routine has been linked at a new CODE address.
    fields = CALLER_STATE[:4] + (('iram', 0xbe, 4), ('iram', 0xf8, 8),
                             ('iram', 0x40, 4), ('iram', 0x48, 4), ('iram', 0x50, 6),
                             ('xram', 0x0017, 1), ('xram', 0x0038, 1), ('xram', 0x004f, 9),
                             ('xram', 0x007f, 3), ('xram', 0x0120, 8), ('xram', 0x0130, 16),
                             ('xram', 0x0164, 1), ('xram', 0x01cc, 1), ('xram', 0x0423, 1),
                             ('xram', 0x84c5, 1), ('xram', 0x90dd, 12))
    for selector in (0, 4):
        checkpoints = ((0xBB4E, (f'set memory xram 0x00f3 {selector}',)),)
        for pc in (0xBB50, 0xBB64):
            expected = snapshot(original, 0, pc, boot, fields, 100000, checkpoints=checkpoints)
            actual = snapshot(candidate, 0, pc, boot, fields, 100000, checkpoints=checkpoints)
            check_matching(f'controller setup through {pc:#06x}', expected, actual)
        assert actual['xram', 0x007f][1] == 0xc6
        assert actual['xram', 0x01cc] == b'\x0f'
    print('controller initialization and firmware-ready publication match stock for both chip selectors')


def check_station_defaults(original, candidate, boot):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1),
              ('xram', 0x0522, 1), ('xram', 0x0558, 1), ('xram', 0x0604, 7),
              ('xram', 0x8100, 0x10), ('xram', 0x851d, 2), ('xram', 0x85b5, 0xbe),
              ('xram', 0x891b, 0x21), ('xram', 0x8b95, 2), ('xram', 0x8f77, 4),
              ('xram', 0x9141, 1), ('xram', 0x91c0, 2), ('xram', 0x9204, 0xba),
              ('xram', 0x92d6, 0x33), ('xram', 0x93fb, 1), ('xram', 0x9497, 1),
              ('xram', 0x94a8, 1), ('xram', 0x94b9, 5))
    for selector, strapping, callback, expected_mode in ((1, 5, True, 0xdd), (2, 3, True, 0x40),
                                                         (3, 5, False, 0xd4)):
        state = (f'set memory xram 0x84c5 {selector}', f'set memory xram 0x002c {strapping}',
                 f'set memory xram 0x84a8 {3 if callback else 1}',
                 'fill xram 0x85b5 0x8672 0x55', 'fill xram 0x891b 0x893b 0xaa',
                 'fill xram 0x9204 0x92be 0xaa', 'fill xram 0x92d6 0x9308 0xcc',
                 'fill xram 0x94b9 0x94be 0xcc',
                 'set memory xram 0x0604 0xbc', 'set memory xram 0x060a 0xef')
        checkpoints = ((0xBB50, state),)
        expected = snapshot(original, 0, 0xBB52, boot, fields, 350000, checkpoints=checkpoints)
        actual = snapshot(candidate, 0, 0xBB52, boot, fields, 350000, checkpoints=checkpoints)
        check_matching(f'station defaults for selector {selector}, callback {callback}', expected, actual)
        assert actual['xram', 0x85b5][0x85d0 - 0x85b5] == expected_mode
        assert actual['xram', 0x891b][9:12] == b'\xaa\xaa\xaa'
    print('station defaults match pre-handshake register, power-state and rate-table setup')


def check_station_efuse_options(original, candidate):
    code = bytes.fromhex('12 bb 8e 80 fe')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x0030, 4),
              ('xram', 0x8f4b, 1), ('xram', 0x92bd, 12), ('xram', 0x93fb, 2))
    cases = (
        ('primary options', (0x0d, 0xa3, 0x04), b'\x01\x08\x04\x05\x03\x01'),
        ('fallback options', (0x08, 0x60, 0x05, 0x08), b'\x00\x08\x00\x03\x05\x02'),
        ('fallback timeout', (0x08, 0x60, None, 0x0c), b'\x00\x08\x00\x03\x00\x03'),
        ('all reads time out', (None, None, None), bytes(6)),
    )
    setup = ('fill xram 0x0000 0xffff 0', 'set memory sfr 0x81 0xa0',
             'fill xram 0x92bd 0x92c8 0x55')
    for name, responses, result in cases:
        checkpoints = []
        for value in responses:
            # The poll can revisit 0x646b up to 100 times on a timeout.
            checkpoints.append((0x6437, ()))
            if value is not None:
                checkpoints.append((0x646b, (f'set memory xram 0x0030 {value}',
                                             'set memory xram 0x0033 0x80')))
        expected = snapshot((*original, (CALL, code)), CALL, CALL + 3, setup, fields,
                            100000, checkpoints=checkpoints)
        actual = snapshot((*candidate, (CALL, code)), CALL, CALL + 3, setup, fields,
                          100000, checkpoints=checkpoints)
        check_matching(name, expected, actual)
        assert actual['xram', 0x92bd] == result + bytes(5) + b'\x55'
    print('station eFuse options match stock for primary data, fallback data and timeouts')


def check_periodic_diagnostics(original, candidate):
    code = bytes.fromhex('12 c0 c7 80 fe')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 1), ('iram', 0x84, 2),
              ('xram', 0x001f, 1), ('xram', 0x01c4, 4), ('xram', 0x07cc, 1),
              ('xram', 0x9166, 4), ('xram', 0x942c, 5), ('xram', 0x9432, 1),
              ('xram', 0x943e, 1), ('xram', 0x9517, 1))
    none = ()
    register_complete = (0x673E, ('set memory xram 0x01eb 0',))
    cases = (
        ('clear status', 'set memory xram 0x92c3 0 0 0 0', none),
        ('diagnostic flags', 'set memory xram 0x92c3 0 1 0 1', none),
        ('send periodic event', 'set memory xram 0x07cc 1', none),
        ('indirect register update', 'set memory xram 0x92c3 1 0 0 0',
         (register_complete, register_complete)),
    )
    for ie in (0, 0x80):
        for name, stimulus, checkpoints in cases:
            setup = ('fill xram 0 0xffff 0', f'set memory sfr 0x81 0xbf',
                     f'set memory sfr 0xa8 {ie}', 'set memory iram 0x0c 1',
                     'set memory iram 0x85 0x30', 'set memory xram 0x001f 0xab',
                     'set memory xram 0x01ec 0x12 0x34 0x56 0x78', stimulus)
            expected = snapshot((*original, (CALL, code)), CALL, CALL + 3, setup, fields, 100000,
                                checkpoints=checkpoints)
            actual = snapshot((*candidate, (CALL, code)), CALL, CALL + 3, setup, fields, 100000,
                              checkpoints=checkpoints)
            check_matching(name, expected, actual)
            assert actual['sfr', 0xa8] == bytes((ie,))
    print('periodic diagnostics match status, firmware event and indirect register effects')


def check_power_parameters(original, candidate):
    code = bytes.fromhex('12 90 3f 80 fe')
    fields = (('sfr', 0x81, 1), ('xram', 0x85c1, 6), ('xram', 0x92c9, 1), ('xram', 0x93c3, 3))
    for mode, timing, delay, flags in ((0, 0x03, 0x44, 0), (0x82, 0xa5, 0x33, 5), (1, 0x90, 0x07, 4)):
        for tag, high, low, space in ((1, 0x9a, 0xbc, 'xram'), (0, 0, 0x74, 'iram'), (0xff, 0xfe, 0x10, 'rom')):
            data = ' '.join(str(x) for x in (mode, timing, delay, flags))
            setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xbf',
                     f'set memory iram 1 {low} {high} {tag}',
                     f'set memory {space} {(high << 8) | low} {data}',
                     'set memory xram 0x85c1 0xab 0x83 0x3c 0x11 0x22 0x33',
                     'set memory xram 0x92c9 0x9f')
            expected = snapshot((*original, (CALL, code)), CALL, 0x9091, setup, fields, 1000)
            actual = snapshot((*candidate, (CALL, code)), CALL, 0x9091, setup, fields, 1000)
            check_matching(f'power parameters tag {tag:#04x}', expected, actual)
            assert actual['xram', 0x85c1][2:6] == bytes((((timing << 4) | (timing >> 4)) & 0xff,
                                                         delay, mode & 0x7f, mode >> 7))
    print('H2C power-mode parameter handling matches stock across XDATA, IDATA and CODE')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    original = ((0, rom), (CODE_BASE, stock))
    candidate = (*original, *build_fixture())
    boot = ('fill xram 0 0xffff 0', 'set memory xram 0x0080 0x06')
    analog = ((0xBCCD, ()), (0x7C9F, ('set memory xram 0x0199 0x10',)))

    for name, pc, checkpoints in (('task one registered', 0xBB3E, ()),
                                   ('both tasks registered', 0xBB48, ()),
                                   ('bootstrap exits into worker two', 0xC801, analog),
                                   ('worker two yields into worker one', 0xC066, analog)):
        fields = CALLER_STATE
        if pc == 0xC066:
            # SP is 0xc1 here. The first call of task one can overwrite the
            # inactive stack bytes, which differ due to relocated C calls.
            fields = CALLER_STATE[:4] + (('iram', 0xbe, 4), CALLER_STATE[-1])
        expected = snapshot(original, 0, pc, boot, fields, 100000, checkpoints=checkpoints)
        actual = snapshot(candidate, 0, pc, boot, fields, 100000, checkpoints=checkpoints)
        check_matching(name, expected, actual)
        print(f'scheduler matches stock at {pc:#06x} ({name})')

    cold = ((0xBB48, (f'pc {CALL:#06x}',)),)
    for name, task, address in (('duplicate register', 1, 0x8515),
                                ('out-of-range register', 3, 0x8515),
                                ('remove inactive worker one', 1, 0x859E),
                                ('remove inactive worker two', 2, 0x859E),
                                ('out-of-range remove', 3, 0x859E)):
        code = bytes((0x7F, task, 0x12, address >> 8, address & 0xFF, 0x80, 0xFE))
        fields = CALLER_STATE + (('iram', 7, 1),)
        expected = snapshot((*original, (CALL, code)), 0, CALL + 5, boot, fields, 100000,
                            checkpoints=cold)
        actual = snapshot((*candidate, (CALL, code)), 0, CALL + 5, boot, fields, 100000,
                          checkpoints=cold)
        check_matching(name, expected, actual)
        assert actual['iram', 7][0] == (0 if name.startswith('remove inactive') else 0xff)
    print('scheduler matches stock on invalid registration and inactive task removal')
    check_controller_startup(original, candidate, boot)
    check_station_defaults(original, candidate, boot)
    check_station_efuse_options(original, candidate)
    check_host_worker(original, candidate, boot, analog)
    check_maintenance_worker(original, candidate, boot, analog)
    check_idle_transition(original, candidate)
    check_analog_startup(original, candidate)
    check_periodic_diagnostics(original, candidate)
    check_power_parameters(original, candidate)


if __name__ == '__main__':
    main()
