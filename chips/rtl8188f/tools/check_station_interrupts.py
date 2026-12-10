#!/usr/bin/env python3
"""Verify station interrupt vectors against stock with the same factory ROM."""

import _shared  # noqa: F401
from check_power_transition import CALL, call
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES


def check_media_power(rom, stock, source, image):
    source_entry = linker_symbol(image.with_suffix('.map'), '_update_media_power_state')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 2, 1),
              ('xram', 0x0100, 2), ('xram', 0x0522, 1), ('xram', 0x0527, 1),
              ('xram', 0x0553, 1), ('xram', 0x06b4, 4), ('xram', 0x85bf, 1),
              ('xram', 0x9201, 1), ('xram', 0x9505, 3), ('xram', 0x951a, 1))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3', 'set memory xram 2 0x85',
               'set memory xram 0x0100 0x33 0x55', 'set memory xram 0x0522 0x43',
               'set memory xram 0x0527 0x95', 'set memory xram 0x0553 0x11')
    original = ((0, rom), (CODE_BASE, stock), (CALL, call(0xc95e)))
    compiled = ((0, rom), (CODE_BASE, source), (CALL, call(source_entry)))
    for current in range(6):
        for requested in range(6):
            for enabled in (0x05, 0x85):
                state = (f'set memory sfr 0xa8 {enabled}', f'set memory xram 0x85bf {current}',
                         f'set memory iram 7 {requested}', f'set memory sfr 0x82 {requested}')
                expected = snapshot(original, CALL, CALL + 3, initial + state, fields, 100000)
                actual = snapshot(compiled, CALL, CALL + 3, initial + state, fields, 100000)
                check_matching(f'media power {current} to {requested}, IE={enabled:#x}', expected, actual)
                assert actual['sfr', 0xa8] == bytes((enabled,))
    print('media power state machine matches 72 transitions and interrupt states')


def check_missed_beacon(rom, stock, source):
    irq = (CALL, call(0x8013))
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('sfr', 0xd0, 1),
              ('iram', 0, 8), ('iram', 0x0c, 1), ('iram', 0x48, 12), ('iram', 0x75, 1),
              ('xram', 0x00fe, 1), ('xram', 0x0130, 16), ('xram', 0x0154, 8),
              ('xram', 0x0522, 1), ('xram', 0x0558, 1), ('xram', 0x0573, 1),
              ('xram', 0x85bc, 0x26), ('xram', 0x916a, 6), ('xram', 0x92ce, 8),
              ('xram', 0x92d6, 45), ('xram', 0x9451, 5), ('xram', 0x951b, 1))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3 0x98 0x45', 'set memory sfr 0xa8 0x85',
               'set memory sfr 0xd0 0xd8', 'set memory iram 0x0c 2', 'set memory iram 0x4a 7',
               'set memory iram 0x55 0x62', 'set memory xram 0x0136 4',
               'set memory xram 0x84a7 0x80 3', 'set memory xram 0x85b9 1',
               'set memory xram 0x85c5 1', 'set memory xram 0x85c7 4 4 0x17',
               'set memory xram 0x85de 5', 'set memory xram 0x85dd 2',
               'set memory xram 0x85d2 5', 'set memory xram 0x866e 0x25',
               'set memory xram 0x9303 3 3 0 100 5 5',
               'set memory xram 0x0560 0 0x18 0 0', 'set memory xram 0x92d2 0 0 0x10 0')
    cases = (
        ('capture one missed beacon', (), 1),
        ('clock older than last received beacon', ('set memory xram 0x0561 0x08',), 0),
        ('offset outside histogram', ('set memory xram 0x0562 3',), 0),
        ('media-controlled offset', ('set memory xram 0x85bc 1',
                                     'set memory xram 0x85c1 1',
                                     'set memory xram 0x85fb 2'), 1),
        ('histogram replaces the listening window',
         ('set memory xram 0x85db 3', 'set memory xram 0x9306 3 1',
          'set memory xram 0x92dc 1 1 1'), 0),
        ('enable the beacon countdown interrupt',
         ('set memory xram 0x85c2 8', 'set memory xram 0x85c3 0x10',
          'set memory xram 0x06a9 0x20 3 3'), 1),
        ('disable the beacon countdown interrupt',
         ('set memory xram 0x85c2 0x4c', 'set memory xram 0x85c3 0x10',
          'set memory xram 0x06a9 0x20 3 1', 'set memory xram 0x0573 2'), 1),
        ('buffered beacon rearms the timeout', ('set memory xram 0x06a9 0x80',), 1),
        ('media power acknowledges buffered frames',
         ('set memory xram 0x85bc 1', 'set memory xram 0x85c1 2',
          'set memory xram 0x85c5 2', 'set memory xram 0x85c3 1',
          'set memory xram 0x06a9 0x40'), 1),
    )
    for label, state, sample_count in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), irq), CALL, CALL + 3,
                            initial + state, fields, 100000)
        actual = snapshot(((0, rom), (CODE_BASE, source), irq), CALL, CALL + 3,
                          initial + state, fields, 100000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x85bc][0x85db - 0x85bc] == sample_count, label
    print(f'missed-beacon recovery matches stock in {len(cases)} interrupt and tracking cases')


def check_template_completion(rom, stock, source, image):
    source_entry = linker_symbol(image.with_suffix('.map'), '_complete_beacon_template_rx')
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x52, 8),
              ('xram', 0x0096, 3), ('xram', 0x01c0, 1), ('xram', 0x04d4, 2),
              ('xram', 0x0522, 1), ('xram', 0x9201, 1), ('xram', 0x920c, 1),
              ('xram', 0x922b, 9), ('xram', 0x9274, 1), ('xram', 0x92ba, 1),
              ('xram', 0x946f, 1), ('xram', 0x9481, 3), ('xram', 0x94f9, 4))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3 0x98 0x45', 'set memory sfr 0xa8 0x85',
               'set memory iram 0x55 0x62', 'set memory xram 0x013f 0x40',
               'set memory xram 0x9209 1 5', 'set memory xram 0x04e0 2',
               'set memory xram 0x0096 0x81 0x43 0x58',
               'set memory xram 0x922b 0 0x96 2 0 0x97 7 1 0x98 8',
               'set memory xram 0x9274 1', 'set memory xram 0x0522 0x39',
               'set memory xram 0x04d4 0x16 0xfe', 'set memory xram 0x92ba 0x75')
    cases = (
        ('both templates complete', 0x804b, 0x804b, (), 0xff, 5),
        ('TX template is disabled', 0x804b, 0x804b, ('set memory xram 0x9209 0',), 0xff, 5),
        ('RX template is disabled', 0x804b, 0x804b, ('set memory xram 0x920a 4',), 0x16, 5),
        ('RX template TX drain times out', 0x804b, 0x804b, ('set memory xram 0x05f8 1',), 0x16, 5),
        ('RX completion status cleared', 0x9770, source_entry, ('set memory xram 0x04e0 0',), 0x16, 0),
        ('RX status bit clears when the controller rejects completion', 0x9770, source_entry,
         ('set memory xram 0x04e0 0', 'set memory xram 0x9274 7'), 0x16, 0),
    )
    for label, stock_entry, target, state, rx_filter, template_state in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL, call(stock_entry))),
                            CALL, CALL + 3, initial + state, fields, 2000000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL, call(target))),
                          CALL, CALL + 3, initial + state, fields, 2000000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x04d4][0] == rx_filter, label
        assert actual['xram', 0x920c][0] == template_state, label
    print('beacon template completion matches stock for TX register updates and RX filter handoff')


def check_template_watchdogs(rom, stock, source, image):
    symbols = image.with_suffix('.map')
    tx_entry = linker_symbol(symbols, '_start_beacon_template_watchdog')
    rx_entry = linker_symbol(symbols, '_service_beacon_templates')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x0154, 8),
              ('xram', 0x01c0, 1), ('xram', 0x041d, 3), ('xram', 0x0425, 1),
              ('xram', 0x0522, 1), ('xram', 0x916a, 6), ('xram', 0x91ad, 3),
              ('xram', 0x9201, 1), ('xram', 0x920c, 1), ('xram', 0x9231, 1),
              ('xram', 0x9274, 1), ('xram', 0x92ba, 2), ('xram', 0x947c, 5),
              ('xram', 0x94f2, 7), ('xram', 0x94fd, 11),
              ('xram', 0xfc10, 0x1a), ('xram', 0xfc90, 0x1a), ('xram', 0xfd10, 1))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3', 'set memory sfr 0xa8 0x85',
               'set memory xram 0x9209 1 5', 'set memory xram 0x9235 0x11',
               'set memory xram 0x9276 0x12', 'set memory xram 0x0522 0x43',
               'set memory xram 0x92bb 2', 'set memory xram 0xfc92 0x31',
               'set memory xram 0xfca1 0x5a', 'set memory xram 0xfc12 0xb2',
               'set memory xram 0x947f 0xcc')
    cases = (
        ('TX watchdog disabled', 0x95dc, tx_entry, ('set memory xram 0x9209 0',), 0, 0x43, 0),
        ('TX watchdog arms odd descriptor', 0x95dc, tx_entry, (), 1, 0x6f, 0x11),
        ('TX watchdog rearms after draining', 0x95dc, tx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9231 1',
          'set memory xram 0x041d 1'), 1, 0x43, 0x11),
        ('TX drain timeout leaves queues paused', 0x95dc, tx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9231 1',
          'set memory xram 0x041d 1', 'set memory xram 0x05f8 1'), 1, 0xff, 0),
        ('RX watchdog disabled', 0x9417, rx_entry, ('set memory xram 0x920a 4',), 0, 0x43, 0),
        ('RX watchdog arms even descriptor', 0x9417, rx_entry, (), 1, 0x6f, 0x12),
        ('RX watchdog restores pause on initial drain timeout', 0x9417, rx_entry,
         ('set memory xram 0x041d 1', 'set memory xram 0x05f8 1'), 0, 0x43, 0),
        ('RX watchdog retries a pending template', 0x9417, rx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9274 1'), 1, 0x43, 0x12),
        ('RX watchdog uses retry control on the second attempt', 0x9417, rx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9274 1',
          'set memory xram 0x92ba 1'), 1, 0x43, 0x12),
        ('RX watchdog retries an unacknowledged template', 0x9417, rx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9274 0',
          'set memory xram 0x9272 2'), 1, 0x6f, 0x12),
        ('RX watchdog leaves an acknowledged template pending', 0x9417, rx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x9274 2'), 1, 0x43, 0),
        ('RX watchdog ignores unsupported mode', 0x9417, rx_entry,
         ('set memory xram 0x9270 4', 'set memory xram 0x920c 5'), 5, 0x43, 0),
    )
    for label, stock_entry, target, state, template_state, pause, descriptor in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL, call(stock_entry))),
                            CALL, CALL + 3, initial + state, fields, 2000000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL, call(target))),
                          CALL, CALL + 3, initial + state, fields, 2000000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x920c][0] == template_state, label
        assert actual['xram', 0x0522][0] == pause, label
        assert actual['xram', 0x0425][0] == descriptor, label
    print(f'beacon template watchdogs match stock in {len(cases)} arming, retry and timeout cases')


def check_template_rotation(rom, stock, source, image):
    symbols = image.with_suffix('.map')
    tx_entry = linker_symbol(symbols, '_start_beacon_template_watchdog')
    rx_entry = linker_symbol(symbols, '_service_beacon_templates')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 3), ('iram', 0x77, 1),
              ('xram', 0x0096, 3), ('xram', 0x0154, 8), ('xram', 0x01c0, 1),
              ('xram', 0x041d, 3), ('xram', 0x0425, 1), ('xram', 0x0442, 1),
              ('xram', 0x0483, 1), ('xram', 0x04d4, 2), ('xram', 0x0522, 1),
              ('xram', 0x0603, 1), ('xram', 0x087c, 12), ('xram', 0x8d9d, 12),
              ('xram', 0x9166, 10), ('xram', 0x91ad, 3), ('xram', 0x91c3, 1),
              ('xram', 0x9201, 1), ('xram', 0x9209, 0x17), ('xram', 0x9237, 0x0a),
              ('xram', 0x9274, 1), ('xram', 0x9288, 0x0c), ('xram', 0x92ae, 3),
              ('xram', 0x92ba, 2), ('xram', 0x947c, 13), ('xram', 0x94be, 0x50),
              ('xram', 0x9515, 2), ('xram', 0xfc10, 0x1c), ('xram', 0xfc90, 0x1c))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3', 'set memory sfr 0xa8 0x85',
               # Model immediate completion of indirect RF register accesses.
               'break 0x6734 1 if "xram[0x01eb]=0"',
               'set memory iram 0x0c 2 0x19 0x38', 'set memory iram 0x77 1',
               'set memory xram 0x9209 1 5 3 5',
               'set memory xram 0x920d 7 0 0 0x96 2 0 0x97 7 0 5 0 4 0x11',
               'set memory xram 0x0096 0xff 0xfe',
               'set memory xram 0x9237 7 0 0 0 0 0x20 0x80 0 0 0x12',
               'set memory xram 0x926d 7', 'set memory xram 0x9274 7',
               'set memory xram 0x0522 0x43', 'set memory xram 0x92bb 2',
               'set memory xram 0x0603 0x1f', 'set memory xram 0x0442 0xb9',
               'set memory xram 0xfc12 0xb2', 'set memory xram 0x928a 1')
    cases = (
        ('TX rotates and clears the next template register bits', 0x95dc, tx_entry, (), 0, 0),
        ('TX changes sideband and radio channels', 0x95dc, tx_entry,
         ('set memory xram 0x920e 5',), 0, 0),
        ('RX rotates to a template on the same channel', 0x9417, rx_entry, (), 0, 0),
        ('RX rotates to a template on a different channel', 0x9417, rx_entry,
         ('set memory xram 0x9237 11', 'set memory xram 0x9238 9'), 0, 0),
        ('RX rotates to an indexed channel', 0x9417, rx_entry,
         ('set memory xram 0x923b 1', 'set memory xram 0x928b 11'), 0, 0),
        ('RX retry budget exhaustion rotates to the next template', 0x9417, rx_entry,
         ('set memory xram 0x920c 1', 'set memory xram 0x92ba 2',
          'set memory xram 0x9274 1'), 0, 0),
        ('RX mode one programs the window before rotation', 0x9417, rx_entry,
         ('set memory xram 0x9270 1', 'set memory xram 0x9276 0x12',
          'set memory xram 0x947e 1', 'set memory xram 0x9254 34'), 0, 0),
        ('RX mode three enables the filter before rotation', 0x9417, rx_entry,
         ('set memory xram 0x9270 3',), 0, 0),
    )
    for label, stock_entry, target, state, slot, template_state in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL, call(stock_entry))),
                            CALL, CALL + 3, initial + state, fields, 2000000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL, call(target))),
                          CALL, CALL + 3, initial + state, fields, 2000000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x9209][1] >> 1 & 7 == slot, label
        assert actual['xram', 0x9209][3] == template_state, label
    print(f'beacon template rotation matches stock in {len(cases)} register and channel cases')


def check_template_timing(rom, stock, source, image):
    symbols = image.with_suffix('.map')
    window = linker_symbol(symbols, '_handle_beacon_template_window')
    extended = linker_symbol(symbols, '_service_extended_beacon')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 2),
              ('xram', 0x0138, 8), ('xram', 0x0150, 12), ('xram', 0x01c0, 6),
              ('xram', 0x0522, 1), ('xram', 0x0550, 1), ('xram', 0x0560, 16),
              ('xram', 0x0584, 8), ('xram', 0x84c1, 1), ('xram', 0x916a, 6),
              ('xram', 0x9201, 1), ('xram', 0x9209, 4), ('xram', 0x9274, 1),
              ('xram', 0x92b1, 6), ('xram', 0x9451, 13), ('xram', 0x946f, 13),
              ('xram', 0x9481, 17))
    initial = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
               'set memory sfr 0x81 0xc3', 'set memory sfr 0xa8 0x85',
               'set memory iram 0x0c 2', 'set memory xram 0x9209 0 5 3 1',
               'set memory xram 0x9239 8', 'set memory xram 0x926f 12 4',
               'set memory xram 0x9232 5 0', 'set memory xram 0x92b2 4 2',
               'set memory xram 0x0560 0x34 0x12 0x78 0x56 0x90 0xab 0xcd 0xef',
               'set memory xram 0x0568 0x21 0x43 0x65 0x87 0x09 0xba 0xdc 0xfe',
               'set memory xram 0x0584 0x53 0x17 0x19 0x33 0x25 0x72 0xe7 0x11',
               'set memory xram 0x0558 2', 'set memory xram 0x0522 0x45')
    cases = (
        ('template window disabled', 0x8f8b, window, ('set memory xram 0x920a 4',)),
        ('template window schedules the next RX TSF', 0x8f8b, window, ()),
        ('extended interrupt dispatches the RX template timer', 0x804b, 0x804b,
         ('set memory iram 0x52 0x20', 'set memory xram 0x013c 0x20')),
        ('template window adjusts the upper TSF word', 0x8f8b, window,
         ('set memory xram 0x0560 0xff 0xff 0xff 0xff',)),
        ('template window stops its TX watchdog', 0x8f8b, window,
         ('set memory xram 0x9209 1 4',)),
        ('template window ends when the retry budget expires', 0x8f8b, window,
         ('set memory xram 0x92b4 3', 'set memory xram 0x92b6 2')),
        ('extended beacon disabled', 0xab77, extended,
         ('set memory xram 0x920a 4', 'set memory xram 0x92b5 3 4')),
        ('extended beacon advances the reference countdown', 0xab77, extended,
         ('set memory xram 0x92b1 5', 'set memory xram 0x92b5 6')),
        ('extended beacon rearms the timer at end of period', 0xab77, extended,
         ('set memory xram 0x92b5 1 3',)),
        ('extended beacon rearms the controller for mode zero', 0xab77, extended,
         ('set memory xram 0x9270 0', 'set memory xram 0x92b5 1 3')),
        ('extended beacon schedules through TSF rollover', 0xab77, extended,
         ('set memory xram 0x92b5 1 3', 'set memory xram 0x0560 0xff 0xff 0xff 0xff')),
        ('extended beacon adjusts TSF from the reference', 0xab77, extended,
         ('set memory xram 0x92b1 5', 'set memory xram 0x92b5 2')),
        ('extended beacon adjusts the high TSF word on wrap', 0xab77, extended,
         ('set memory xram 0x92b1 5', 'set memory xram 0x92b5 2',
          'set memory xram 0x0568 0xff 0xff 0xff 0xff')),
    )
    for label, stock_entry, target, state in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL, call(stock_entry))),
                            CALL, CALL + 3, initial + state, fields, 2000000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL, call(target))),
                          CALL, CALL + 3, initial + state, fields, 2000000)
        check_matching(label, expected, actual)
    print(f'beacon template timing matches stock in {len(cases)} scheduling and TSF cases')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    image = BUILD / 'station_boot.ihx'
    code = parse_ihx(image.read_text())
    source = bytes(code.get(address, 0) for address in range(CODE_BASE, max(code) + 1))
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('sfr', 0xd0, 1),
              ('iram', 0, 8), ('iram', 0x0d, 1), ('iram', 0x48, 12), ('iram', 0x85, 1),
              ('xram', 0x012f, 1), ('xram', 0x0130, 16), ('xram', 0x0154, 8),
              ('xram', 0x0198, 1), ('xram', 0x01b8, 4), ('xram', 0x01c0, 6),
              ('xram', 0x0558, 1), ('xram', 0x84c1, 1), ('xram', 0x85bc, 0x25),
              ('xram', 0x85fc, 2), ('xram', 0x916a, 6), ('xram', 0x91b0, 3),
              ('xram', 0x92c9, 1), ('xram', 0x946f, 4), ('xram', 0x9518, 1),
              ('xram', 0x951b, 1), ('xram', 0x92d2, 4), ('xram', 0x9451, 1), ('xram', 0x947f, 1),
              ('xram', 0x9481, 17), ('xram', 0x851f, 15), ('xram', 0x9204, 4), ('xram', 0x94e3, 3))
    stable = ('fill iram 0 0xff 0', 'fill xram 0 0xffff 0',
              'set memory sfr 0x81 0xc3 0x98 0x45', 'set memory sfr 0xa8 0x85',
              'set memory sfr 0xd0 0xd8', 'set memory iram 0x85 0x21',
              'set memory iram 0 0x19 0x51 0x23 0x11 0x02 0x12 0xbb 0x38',
              'set memory iram 0x48 0x12 0 0x7f 0x32',
              'set memory iram 0x52 0x06 1 3 0x62',
              'set memory xram 0x84a7 0x80 3', 'set memory xram 0x85de 5')
    enabled_sta = ('set memory xram 0x85b9 1', 'set memory xram 0x85c5 1')
    beacon = ('set memory xram 0x0136 2', 'set memory xram 0x85bc 1',
              'set memory xram 0x0560 0x34 0x12 0x78 0x56', 'set memory xram 0x013b 0x10')
    request = ('set memory xram 0x013d 1', 'set memory xram 0x85d7 1 2')
    completion = ('set memory xram 0x013f 0x20', 'set memory xram 0x85c1 0x40 0x81',
                  'set memory xram 0x85c7 12 12')
    cases = (
        ('beacon timer while active', 0x8013, beacon, {'work': 1}),
        ('beacon timer during power save', 0x8013, beacon + enabled_sta, {'work': 1, 'tsf': 0x1234}),
        ('beacon timing update and mask disable', 0x8013, beacon + enabled_sta +
         ('set memory xram 0x92c9 3', 'set memory xram 0x85c2 8', 'set memory xram 0x9518 0x7f'),
         {'work': 1, 'tsf': 0x1234, 'mask2': 0x7c}),
        ('beacon timeout reload', 0x8013, enabled_sta +
         ('set memory xram 0x0136 8', 'set memory xram 0x0157 0x42', 'set memory xram 0x866e 0x25'),
         {'timer': 5}),
        ('beacon timeout completed', 0x8013, enabled_sta +
         ('set memory xram 0x0136 0x10', 'set memory xram 0x85c1 4', 'set memory xram 0x85c7 12 12 2'),
         {'inhibit': 0, 'deferred': 1}),
        ('beacon power release', 0x8013, enabled_sta +
         ('set memory xram 0x0136 0x40', 'set memory xram 0x85c7 12 12 1'),
         {'inhibit': 0, 'deferred': 1}),
        ('beacon power service when queue busy', 0x8013, enabled_sta +
         ('set memory xram 0x0136 0x20', 'set memory xram 0x041d 1'), {}),
        ('received beacon rearms timeout', 0x8013, enabled_sta +
         ('set memory xram 0x0136 1', 'set memory xram 0x85c7 12 4 0',
          'set memory xram 0x0560 0x34 0x12 0x80 0x42', 'set memory xram 0x85cd 5 3'),
         {'inhibit': 0x10, 'beacon_tsf': 0x42801234}),
        ('received beacon queues a report', 0x8013, enabled_sta +
         ('set memory xram 0x0136 1', 'set memory xram 0x92c9 4',
          'set memory xram 0x85bc 1', 'set memory xram 0x85c0 2'), {'work': 4}),
        ('firmware control acknowledgement', 0x8013,
         ('set memory iram 0x48 0x20', 'set memory xram 0x0134 0x20',
          'set memory xram 0x01cf 1'), {'control_request': 1}),
        ('beacon window without media protection', 0x8013, enabled_sta +
         ('set memory xram 0x0137 2', 'set memory xram 0x85c3 1',
          'set memory xram 0x85c8 12'), {'timer': 0}),
        ('beacon power enters quiet', 0x804b,
         ('set memory xram 0x013e 2', 'set memory xram 0x85bc 1 0 0 1 12 0 4',
          'set memory xram 0x85c8 12'), {'radio_state': 8}),
        ('beacon power exits quiet', 0x804b,
         ('set memory xram 0x013e 1', 'set memory xram 0x85bc 1 0 0 1 8',
          'set memory xram 0x85c8 8'), {'radio_state': 12}),
        ('beacon power redirects to media state', 0x804b,
         ('set memory xram 0x013e 2', 'set memory xram 0x85bc 3 0 0 1 4'),
         {'media_state': 2}),
        ('host power request set', 0x804b, request + ('set memory xram 0x0083 0x41',),
         {'request': 0x41, 'host_power': 0x80}),
        ('host power request clear', 0x804b, request +
         ('set memory xram 0x0083 0x40', 'set memory xram 0x012f 0x89'),
         {'request': 0x40, 'host_power': 0}),
        ('pending state six accepted', 0x804b, completion + ('set memory xram 0x04e0 1',),
         {'control': 0x81, 'deferred': 1}),
        ('pending state six rejected', 0x804b, completion, {'control': 0x80, 'deferred': 1, 'reason': 4}),
        ('pending state fourteen accepted', 0x804b, enabled_sta +
         ('set memory xram 0x013f 0x40', 'set memory xram 0x85c1 0x80 0x80',
          'set memory xram 0x85c7 12 12', 'set memory xram 0x04e0 2',
          'set memory xram 0x946f 0x66'), {'control': 0x82, 'deferred': 1, 'request': 0}),
        ('pending state fourteen rejected', 0x804b, enabled_sta +
         ('set memory xram 0x013f 0x40', 'set memory xram 0x85c1 0x80 0x82',
          'set memory xram 0x85c7 12 12'), {'control': 0x80, 'deferred': 1, 'reason': 2}),
        ('watchdog while power save is off', 0x804b,
         ('set memory xram 0x013c 2', 'set memory xram 0x947f 0x66'), {'template': 0}),
        ('watchdog within beacon retry budget', 0x804b, enabled_sta +
         ('set memory xram 0x013c 2', 'set memory xram 0x866d 2',
          'set memory xram 0x85c9 0x10', 'set memory xram 0x85c7 12 12'),
         {'inhibit': 0, 'deferred': 1}),
        ('watchdog beyond beacon retry budget', 0x804b, enabled_sta +
         ('set memory xram 0x013c 2', 'set memory xram 0x866d 2', 'set memory xram 0x9308 5',
          'set memory xram 0x85ce 2', 'set memory xram 0x85c2 4'), {'control': 0, 'timer': 0}),
        ('clear beacon notification', 0x804b, enabled_sta +
         ('set memory xram 0x013c 4', 'set memory xram 0x85c1 8',
          'set memory xram 0x85c7 12 12', 'set memory xram 0x920c 1',
          'set memory xram 0x947f 0xff'), {'deferred': 1, 'template': 0}),
        ('missed beacon while power save is off', 0x8013, ('set memory xram 0x0136 4',), {}),
        ('missed beacon in media state two', 0x8013, enabled_sta +
         ('set memory xram 0x0136 4', 'set memory xram 0x85bc 1',
          'set memory xram 0x85c0 2'), {}),
        ('missed beacon in radio state two', 0x8013, enabled_sta +
         ('set memory xram 0x0136 4', 'set memory xram 0x85c8 2'), {}),
        ('template beacon timer publishes a TSF event', 0x804b,
         ('set memory iram 0x52 7', 'set memory xram 0x013c 1', 'set memory xram 0x920a 5',
          'set memory xram 0x92b4 1', 'set memory xram 0x926d 0xda',
          'set memory xram 0x0560 0x34 0x12 0x80 0x42'), {'work': 4, 'event': 0x17}),
        ('beacon countdown queues its timing event', 0x804b, enabled_sta +
         ('set memory iram 0x55 0x72', 'set memory xram 0x013f 0x10',
          'set memory xram 0x85c7 12 4 0', 'set memory xram 0x92c9 4',
          'set memory xram 0x0560 0x34 0x12 0x80 0x42'),
         {'work': 4, 'countdown_event': 1, 'beacon_tsf': 0x42801234}),
        ('beacon countdown pauses the controller', 0x804b,
         ('set memory iram 0x55 0x72', 'set memory xram 0x013f 0x10',
          'set memory xram 0x9204 1 4 6 2'), {'countdown': 1, 'radio_state': 8}),
        ('expired beacon countdown is reloaded', 0x804b,
         ('set memory iram 0x55 0x72', 'set memory xram 0x013f 0x10',
          'set memory xram 0x9204 1 4 6 0'), {'countdown': 3, 'radio_state': 12}),
        ('beacon countdown clears its interrupt mask', 0x804b,
         ('set memory iram 0x55 0x72', 'set memory xram 0x013f 0x10',
          'set memory xram 0x9204 1 4 0 0'), {'countdown': 3, 'radio_state': 12}),
    )
    for label, vector, state, checks in cases:
        expected = snapshot(((0, rom), (CODE_BASE, stock), (CALL, call(vector))),
                            CALL, CALL + 3, stable + state, fields, 100000)
        actual = snapshot(((0, rom), (CODE_BASE, source), (CALL, call(vector))),
                          CALL, CALL + 3, stable + state, fields, 100000)
        check_matching(label, expected, actual)
        results = {'work': actual['xram', 0x84c1][0], 'tsf': int.from_bytes(actual['xram', 0x85fc], 'big'),
                   'mask2': actual['iram', 0x48][2], 'timer': actual['xram', 0x0154][3],
                   'deferred': actual['xram', 0x951b][0], 'inhibit': actual['xram', 0x85bc][13],
                   'request': actual['xram', 0x946f][0], 'host_power': actual['xram', 0x012f][0],
                   'control': actual['xram', 0x85bc][6], 'reason': actual['xram', 0x01b8][0],
                   'radio_state': actual['xram', 0x85bc][4], 'media_state': actual['xram', 0x85bc][3],
                   'beacon_tsf': int.from_bytes(actual['xram', 0x92d2], 'big'),
                   'control_request': actual['xram', 0x9451][0], 'template': actual['xram', 0x947f][0],
                   'event': actual['xram', 0x851f][0], 'countdown': actual['xram', 0x9204][3],
                   'countdown_event': actual['xram', 0x94e3][2]}
        for field, value in checks.items():
            assert results[field] == value, f'{label}: {field}={results[field]:#x} expected {value:#x}'
    print(f'station interrupt vectors match stock for {len(cases)} beacon and power requests')
    check_media_power(rom, stock, source, image)
    check_missed_beacon(rom, stock, source)
    check_template_completion(rom, stock, source, image)
    check_template_watchdogs(rom, stock, source, image)
    check_template_rotation(rom, stock, source, image)
    check_template_timing(rom, stock, source, image)


if __name__ == '__main__':
    main()
