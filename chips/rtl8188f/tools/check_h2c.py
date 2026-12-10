#!/usr/bin/env python3
"""Exercise the firmware mailbox collector through its BootROM callback."""

import _shared  # noqa: F401
from check_slice import snapshot, check_matching
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES

CALL_SITE = 0xFEF0
RETURN = CALL_SITE + 3
ROM_CALL = bytes.fromhex('12 40 b9 80 fe')
ROM_SERVICE_CALL = bytes.fromhex('12 60 5d 80 fe')
DISPATCH_CALL = bytes.fromhex('12 8a d9 80 fe')
QUEUE_BASE = 0x84CD
MAIN = bytes(range(0x20, 0x30))
EXTENDED = bytes(range(0x40, 0x50))


def h2c_state(name, ram, code, pending, slot, read_index, write_index):
    setup = (
        'fill xram 0x0000 0xffff 0',
        'set memory sfr 0x81 0xa0',
        'set memory iram 0x08 0x73',
        'set memory xram 0x84a0 0x10',  # select ROM's RAM callback at 0x80c8
        f'set memory xram 0x01cc {pending}',
        f'set memory xram 0x9511 {slot}',
        f'set memory xram 0x851d {read_index} {write_index}',
        'set memory xram 0x93bd 0xcd 0xab',
        'set memory xram 0x01c0 0x40 0x20 0x10 0x08',
        'set memory xram 0x05cc 0x7b',
        'set memory xram 0x01d0 ' + ' '.join(str(byte) for byte in MAIN),
        'set memory xram 0x01f0 ' + ' '.join(str(byte) for byte in EXTENDED),
    )
    fields = [('sfr', 0x81, 1), ('iram', 0x08, 1), ('xram', 0x8A, 1),
              ('xram', 0x01C0, 4), ('xram', 0x01CC, 1), ('xram', 0x851D, 2),
              ('xram', 0x93BD, 2), ('xram', 0x9511, 1)]
    fields.extend(('xram', QUEUE_BASE + 8 * i, 8) for i in range(10))
    state = snapshot(((0, ram), (CODE_BASE, code), (CALL_SITE, ROM_CALL)),
                     CALL_SITE, RETURN, setup, fields, 20000)
    assert state['sfr', 0x81] == b'\xa0', f'{name}: changed the stack pointer'
    assert state['iram', 0x08] == b'\x73', f'{name}: changed the SDCC frame pointer byte'
    return state


def check_collector(rom, stock, hybrid):
    cases = (
        ('no pending slots', 0xA0, 0, 0, 0),
        ('one slot', 0x04, 2, 7, 2),
        ('slot and queue wrap', 0x09, 3, 6, 9),
        ('all four slots', 0xAF, 0, 8, 1),
        ('full at wrap boundary', 0x01, 0, 0, 9),
        ('full before the read index', 0x01, 0, 7, 6),
        ('missing expected slot', 0x04, 1, 7, 2),
        ('out-of-ring slot', 0x01, 0xFF, 7, 2),
    )
    results = {}
    for name, *args in cases:
        expected = h2c_state(name, rom, stock, *args)
        actual = h2c_state(name, rom, hybrid, *args)
        check_matching(name, expected, actual)
        results[name] = actual

    state = results['slot and queue wrap']
    assert state['xram', QUEUE_BASE + 9 * 8] == MAIN[12:] + EXTENDED[12:]
    assert state['xram', QUEUE_BASE] == MAIN[:4] + EXTENDED[:4]
    assert state['xram', 0x851D] == b'\x06\x01'
    assert state['xram', 0x9511] == b'\x01'
    assert results['full at wrap boundary']['xram', 0x01C0][1] == 0x21
    state = results['missing expected slot']
    assert state['xram', 0x8A] == b'\x81' and state['xram', 0x01C0] == bytes.fromhex('42 20 10 24')
    print(f'host mailbox collector matches stock in {len(cases)} ROM callback cases')


def check_dispatcher(rom, stock, hybrid):
    offset = 0x8AE7 - CODE_BASE
    routes = {}
    while (target := int.from_bytes(stock[offset:offset + 2], 'big')) != 0:
        routes[stock[offset + 2]] = target
        offset += 3
    default = int.from_bytes(stock[offset + 2:offset + 4], 'big')
    assert len(routes) == 24 and default == 0x8B9A
    routes.update({command: default for command in (0x05, 0x89, 0xFF)})

    fields = (('iram', 0, 16), ('sfr', 0x81, 3), ('sfr', 0xE0, 1), ('sfr', 0xF0, 1),
              ('sfr', 0xD0, 1), ('xram', 0x93BF, 4))
    for command, target in routes.items():
        for psw in (0xC0, 0xD0):
            bank = psw & 0x18
            fields_for_bank = fields if bank == 0 else fields + (('iram', bank, 8),)
            setup = ('set memory sfr 0x81 0xa0', f'set memory sfr 0xd0 {psw}',
                     'set memory sfr 0xf0 0x19', 'set memory iram 0 1 2 3 4 5 6 7 8',
                     f'set memory iram {bank} 0x12 0xbc 0x9a 1 0x44 0x55 0x66 {command}')
            expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, DISPATCH_CALL)),
                                CALL_SITE, target, setup, fields_for_bank, 2500)
            actual = snapshot(((0, rom), (CODE_BASE, hybrid), (CALL_SITE, DISPATCH_CALL)),
                              CALL_SITE, target, setup, fields_for_bank, 2500)
            check_matching(f'command {command:#04x} PSW={psw:#04x}', expected, actual)
            assert actual['xram', 0x93BF] == bytes((command, 1, 0x9A, 0xBC))
    print('host command dispatch matches all 24 stock entries and 3 defaults in two register banks')


def check_consumer(rom, stock, hybrid):
    fields = (('sfr', 0x81, 1), ('sfr', 0xA8, 1), ('xram', 0xFE, 1), ('xram', 0x1C0, 3),
              ('xram', 0x84C1, 1), ('xram', 0x851D, 2), ('xram', 0x93BF, 4))
    cases = ((3, 3, 0x15), (2, 3, 0x15), (9, 0, 0x47), (2, 3, 0xFF))
    for read_index, write_index, command in cases:
        for ie in (0, 0x80):
            setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0',
                     f'set memory sfr 0xa8 {ie}', 'set memory xram 0x84a0 0x30',
                     f'set memory xram 0x851d {read_index} {write_index}',
                     f'set memory xram {QUEUE_BASE + 8 * read_index} {command} 1 2 3 4 5 6 7')
            expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, ROM_SERVICE_CALL)),
                                CALL_SITE, RETURN, setup, fields, 2500)
            actual = snapshot(((0, rom), (CODE_BASE, hybrid), (CALL_SITE, ROM_SERVICE_CALL)),
                              CALL_SITE, RETURN, setup, fields, 2500)
            check_matching(f'queue service r={read_index} w={write_index}', expected, actual)
            assert actual['sfr', 0xA8] == bytes((ie,))
    print('host queue service matches empty, consumed, wrapped and unknown-command cases')


def check_command_handlers(rom, stock, hybrid):
    fields = (('sfr', 0x81, 1), ('xram', 0x8671, 1), ('xram', 0x92C8, 1), ('xram', 0x9497, 1))
    for command in (0x14, 0x25, 0x49):
        for value in (0x72, 0xF5):
            setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0',
                     f'set memory iram 1 0xbc 0x9a 1 0 0 0 {command}',
                     f'set memory xram 0x9abc {value}', 'set memory xram 0x92c8 0xaa')
            expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, DISPATCH_CALL)),
                                CALL_SITE, RETURN, setup, fields, 2500)
            actual = snapshot(((0, rom), (CODE_BASE, hybrid), (CALL_SITE, DISPATCH_CALL)),
                              CALL_SITE, RETURN, setup, fields, 2500)
            check_matching(f'command {command:#04x} value {value:#04x}', expected, actual)
    print('three compiled command handlers match stock with two parameter values each')


def check_media_status(rom, stock):
    link = BUILD / 'media_status.ihx'
    mem = parse_ihx(link.read_text())
    origin = min(mem)
    rebuilt = (origin, bytes(mem.get(addr, 0) for addr in range(origin, max(mem) + 1)))
    link_map = link.with_suffix('.map')
    stock_code = ((0, rom), (CODE_BASE, stock))
    hooks = tuple((address, b'\x02' + linker_symbol(link_map, name).to_bytes(2, 'big'))
                  for address, name in ((0x9809, '_handle_native_media_status'),
                                        (0x813D, '_set_native_tx_pause_state'),
                                        (0x96EE, '_drain_tx_queues')))
    candidate = (*stock_code, rebuilt, *hooks)
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x5b, 6),
              ('xram', 0x007f, 4), ('xram', 0x0100, 2), ('xram', 0x01c0, 3),
              ('xram', 0x0522, 1), ('xram', 0x0604, 1), ('xram', 0x06b4, 4),
              ('xram', 0x8105, 1), ('xram', 0x8115, 1), ('xram', 0x8125, 1),
              ('xram', 0x85b9, 3), ('xram', 0x85c1, 1), ('xram', 0x9201, 1),
              ('xram', 0x92c3, 2), ('xram', 0x93bf, 6), ('xram', 0x9505, 3))
    for label, payload, bitmap in (('station connect', (0x11, 0, 0), 0),
                                   ('station disconnect', (0x10, 0, 0), 1),
                                   ('MACID range connect', (0x13, 1, 2), 0),
                                   ('role and feature flags', (0x55, 1, 0), 0),
                                   ('empty MACID range', (0x13, 2, 1), 0)):
        for ea in (0, 0x80):
            data = ' '.join(map(str, payload))
            setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0',
                     f'set memory sfr 0xa8 {ea}', 'set memory iram 1 0xbc 0x9a 1 0 0 0 1',
                     f'set memory xram 0x9abc {data}', f'set memory xram 0x85b9 {bitmap}',
                     'set memory xram 0x84a7 0x80', 'set memory xram 0x85c1 0xff',
                     'set memory xram 0x8105 0xa4', 'set memory xram 0x8115 0xb4',
                     'set memory xram 0x8125 0xc4', 'set memory xram 0x0100 0x38 0x90',
                     'set memory xram 0x0522 0x53', 'set memory xram 0x0604 0xff')
            before = snapshot((*stock_code, (CALL_SITE, DISPATCH_CALL)), CALL_SITE, RETURN,
                              setup, fields, 100000)
            after = snapshot((*candidate, (CALL_SITE, DISPATCH_CALL)), CALL_SITE, RETURN,
                             setup, fields, 100000)
            check_matching(label, before, after)
            assert after['sfr', 0xa8] == bytes((ea,))
    print('H2C media status matches connect, disconnect, station ranges and role handling')

    drain_call = bytes.fromhex('12 96 ee 80 fe')
    drain_fields = (('sfr', 0x81, 1), ('xram', 0x01c0, 1), ('xram', 0x0522, 1),
                    ('xram', 0x9201, 1), ('xram', 0x9505, 3))
    for busy in (0, 1):
        setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0',
                 f'set memory xram 0x05f9 {busy}', 'set memory xram 0x0522 0x53')
        before = snapshot((*stock_code, (CALL_SITE, drain_call)), CALL_SITE, RETURN,
                          setup, drain_fields, 1000000)
        after = snapshot((*candidate, (CALL_SITE, drain_call)), CALL_SITE, RETURN,
                         setup, drain_fields, 1000000)
        check_matching(f'TX drain busy={busy}', before, after)
        assert after['xram', 0x9505] == (1001 if busy else 0).to_bytes(2, 'big') + b'\x53'
    print('TX queue drain restores the prior pause on both immediate completion and timeout')


def check_rate_config(rom, stock):
    link = BUILD / 'rate_config.ihx'
    mem = parse_ihx(link.read_text())
    origin = min(mem)
    rebuilt = (origin, bytes(mem.get(addr, 0) for addr in range(origin, max(mem) + 1)))
    entry = linker_symbol(link.with_suffix('.map'), '_configure_native_macid_rate')
    baseline = ((0, rom), (CODE_BASE, stock), (CALL_SITE, DISPATCH_CALL))
    candidate = (*baseline, rebuilt, (0xA03D, b'\x02' + entry.to_bytes(2, 'big')))
    cases = (
        ('20 MHz station', 0, 0x83, 0x00, 0, 1),
        ('40 MHz station', 5, 0x09, 0x75, 0, 1),
        ('flags-only path', 2, 0x81, 0xf8, 0, 1),
        ('rate capability override', 2, 0x85, 0x01, 1, 1),
        ('ROM-resident payload', 2, 0x85, 0x01, 1, 0xff),
        ('IDATA payload', 3, 0x84, 0x04, 0, 0),
    )
    for label, macid, rate, control, override, tag in cases:
        payload = (macid, rate, control, 0x77, 0x04, 0x05, 0xa5)
        payload_space, payload_address = {1: ('xram', 0x9abc), 0: ('iram', 0x74), 0xff: ('rom', 0xfe10)}[tag]
        descriptor = 0x893e + 18 * macid
        mask = 0x8200 + 8 * macid
        flags = 0x8fcc + macid
        setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xa0',
                 f'set memory iram 1 {payload_address & 0xff} {payload_address >> 8} {tag} 0 0 0 0x40',
                 f'set memory {payload_space} {payload_address} ' + ' '.join(map(str, payload)),
                 f'set memory xram {descriptor} 0xdb 0xfa', f'set memory xram {flags} 0xff',
                 f'set memory xram 0x92c1 5 0 {override}',
                 f'set memory xram {mask} 0x22 0x33 0x44 0x55')
        fields = (('xram', 0x93bf, 14), ('xram', 0x92c6, 1),
                  ('xram', descriptor, 2), ('xram', mask, 4), ('xram', flags, 1),
                  (payload_space, payload_address, 7))
        if control & 8:
            stop = RETURN
            fields += (('sfr', 0x81, 1),)
        else:
            # Compiled code tail-calls this ROM routine. The original LCALL
            # has an extra return frame, so compare the argument and data.
            stop = 0x178E
            fields += (('iram', 7, 1),)
        expected = snapshot(baseline, CALL_SITE, stop, setup, fields, 100000)
        actual = snapshot(candidate, CALL_SITE, stop, setup, fields, 100000)
        check_matching(label, expected, actual)
        if not control & 8:
            data = bytes((0x17, 0, 0, 0)) if override and tag != 0xff else bytes(payload[3:])
            assert actual['xram', mask] == data
    print('H2C MACID rate setup matches stock for widths, SGI, rate flags and all exercised payload spaces')


def check_source_mailbox(rom, stock):
    made = parse_ihx((BUILD / 'mailbox_source.ihx').read_text())
    source = bytes(made.get(addr, 0) for addr in range(CODE_BASE, max(made) + 1))
    for callback in (0x8083, 0x808f, 0x80c8, 0x80cb, 0x8134, 0x8137, 0x813a, 0x813d):
        assert made[callback] == 0x02
        assert int.from_bytes(bytes(made[callback + i] for i in (1, 2)), 'big') in made

    exchange = ROM_CALL[:3] + ROM_SERVICE_CALL[:3] + b'\x80\xfe'
    # Stock hardware consumes the write-one-to-clear mailbox flag between
    # collection and dispatch. Model that single peripheral action here.
    ack = ((CALL_SITE + 3, ('set memory xram 0x01cc 0',)),)
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x01c0, 3), ('xram', 0x0522, 1),
              ('xram', QUEUE_BASE, 8), ('xram', 0x851d, 2), ('xram', 0x85b9, 3),
              ('xram', 0x85c1, 1), ('xram', 0x8105, 1), ('xram', 0x8200, 4),
              ('xram', 0x893e, 3), ('xram', 0x8671, 1), ('xram', 0x92c8, 2),
              ('xram', 0x9497, 1), ('xram', 0x93bf, 4), ('xram', 0x9511, 1))
    commands = (
        (0x01, (0x11, 0, 0, 0, 0, 0, 0)),
        (0x01, (0x10, 0, 0, 0, 0, 0, 0)),
        (0x20, (0, 0x23, 12, 0, 2, 0, 0)),
        (0x40, (0, 0x83, 0, 0xff, 0x0f, 0, 0)),
        (0x42, (0, 0, 42, 0, 0, 0, 0)),
        *((opcode, (0x35, 0, 0, 0, 0, 0, 0)) for opcode in (0x14, 0x15, 0x25, 0x47, 0x49, 0xff)),
    )
    for opcode, payload in commands:
        record = (opcode, *payload)
        setup = ('fill xram 0x0000 0xffff 0', 'set memory sfr 0x81 0xa0',
                 'set memory xram 0x84a0 0x30', 'set memory xram 0x84a7 0x80',
                 'set memory xram 0x0522 0x53', 'set memory xram 0x01cc 1',
                 'set memory xram 0x01d0 ' + ' '.join(map(str, record[:4])),
                 'set memory xram 0x01f0 ' + ' '.join(map(str, record[4:])))
        original = snapshot(((0, rom), (CODE_BASE, stock), (CALL_SITE, exchange)), CALL_SITE,
                            CALL_SITE + 6, setup, fields, 100000, checkpoints=ack)
        compiled = snapshot(((0, rom), (CODE_BASE, source), (CALL_SITE, exchange)), CALL_SITE,
                            CALL_SITE + 6, setup, fields, 100000, checkpoints=ack)
        check_matching(f'source-only mailbox opcode {opcode:#04x}', original, compiled)
        assert compiled['xram', QUEUE_BASE] == bytes(record)
        assert compiled['xram', 0x851d] == b'\x01\x01'
    print(f'factory ROM and source-only RAM complete {len(commands)} mailbox exchanges without a stock RAM payload')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    _, hybrid = unpack((BUILD / 'diagnostics' / 'mailbox_hybrid.bin').read_bytes())
    check_collector(rom, stock, hybrid)
    check_dispatcher(rom, stock, hybrid)
    check_consumer(rom, stock, hybrid)
    check_command_handlers(rom, stock, hybrid)
    check_media_status(rom, stock)
    check_rate_config(rom, stock)
    check_source_mailbox(rom, stock)


if __name__ == '__main__':
    main()
