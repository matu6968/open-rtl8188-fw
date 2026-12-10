#!/usr/bin/env python3
"""Verify primary rate reports, host overrides and sample eligibility."""

import _shared  # noqa: F401
from check_power_transition import CALL, call
from check_slice import check_matching, snapshot
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from paths import BUILD, FIXTURES


def check_adaptation(original, compiled, setup):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x63, 18),
              ('xram', 0x8100, 8), ('xram', 0x893c, 20), ('xram', 0x8f7b, 2),
              ('xram', 0x8fa9, 4), ('xram', 0x904c, 1), ('xram', 0x90cc, 1),
              ('xram', 0x9108, 18), ('xram', 0x9440, 17), ('xram', 0x94a9, 1), ('xram', 0x94b9, 1))
    initial = ('set memory xram 0x85b9 1 0 1',
               'set memory xram 0x8921 0xff 0x82 0x3f',
               'set memory xram 0x892a 0xff 0x82 0xf5 0xff 0x83 0x1d',
               'set memory xram 0x8200 0xff 0xff 0x0f',
               'set memory xram 0x893c 19 2 0x20 0x10',
               'set memory xram 0x8100 0x0f 0 0 0x40 0 0x03',
               'set memory xram 0x8fa9 0x55 0 0 1',
               'set memory xram 0x8f7b 0 0x90')
    cases = (
        ('drop stale samples', ('set memory xram 0x907c 5', 'set memory xram 0x8940 1 4 2')),
        ('short sample with only one success', ('set memory xram 0x8940 0 4 0',
                                               'set memory xram 0x8944 0 1')),
        ('short sample with a first-attempt burst', ('set memory xram 0x8940 0 6 0',
                                                    'set memory xram 0x8944 0 5')),
        ('short sample with late retries', ('set memory xram 0x8940 0 6 0',
                                            'set memory xram 0x8948 0 4')),
        ('short sample with an earlier penalty', ('set memory xram 0x8940 0 9 0',
                                                  'set memory xram 0x8944 0 5',
                                                  'set memory xram 0x94b9 3')),
        ('too many failed frames', ('set memory xram 0x8940 0 20 9',)),
        ('remove short guard interval first', ('set memory xram 0x8100 0x8f',
                                                'set memory xram 0x8940 0 20 9')),
        ('a miss at short guard interval removes SGI', ('set memory xram 0x8100 0x93',
                                                        'set memory xram 0x8940 0 8 1',
                                                        'set memory xram 0x8944 0 2')),
        ('weighted promotion', ('set memory xram 0x8940 0 120 0',
                                 'set memory xram 0x8f7b 6 0')),
        ('weighted hold', ('set memory xram 0x8940 0 120 0',
                            'set memory xram 0x8944 0 110 0 6 0 4')),
        ('weighted demotion', ('set memory xram 0x8940 0 24 4',
                                'set memory xram 0x8f7b 0 0x20')),
        ('lowest rate guard', ('set memory xram 0x8100 2',
                               'set memory xram 0x8940 0 20 7')),
        ('upper rate with short guard interval available', ('set memory xram 0x8100 19',
                          'set memory xram 0x8940 0 120 0', 'set memory xram 0x8f7b 6 0')),
        ('upper rate with short guard interval already applied', ('set memory xram 0x8100 0x93',
                          'set memory xram 0x8940 0 120 0', 'set memory xram 0x8f7b 8 0')),
    )
    for label, state in cases:
        expected = snapshot(original, CALL, CALL + 3, setup + initial + state, fields, 100000)
        actual = snapshot(compiled, CALL, CALL + 3, setup + initial + state, fields, 100000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x8100][3] & 0x80
        requested = {'a miss at short guard interval removes SGI': (0x13, 0),
                     'weighted promotion': (0x8f, 1), 'weighted hold': (0, 0),
                     'weighted demotion': (14, 0),
                     'upper rate with short guard interval available': (0x93, 1),
                     'upper rate with short guard interval already applied': (0, 0)}
        if label in requested:
            assert tuple(actual['xram', 0x9108][1:3]) == requested[label], label
    print(f'station rate adaptation matches stock across {len(cases)} sampled TX paths')


def check_rate_feedback(original, compiled, setup):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x75, 2),
              ('xram', 0x01c1, 1), ('xram', 0x8100, 8), ('xram', 0x8190, 8),
              ('xram', 0x84c1, 1), ('xram', 0x851f, 15), ('xram', 0x85b5, 2),
              ('xram', 0x8a6e, 21), ('xram', 0x90bc, 10), ('xram', 0x9108, 18))
    initial = ('set memory xram 0x85b9 1 0 1',
               'set memory xram 0x892a 0xff 0x82 0xf5 0xff 0x83 0x1d',
               'set memory xram 0x893c 19 2 0x20 0x10',
               'set memory xram 0x8100 0x0f 0x80 0x80 0x40 0 0x03',
               'set memory xram 0x8f75 1',
               'set memory xram 0x90cc 12', 'set memory xram 0x94a9 16')
    cases = (
        ('no pending feedback', ('set memory xram 0x8f75 0',), 0),
        ('invalid descriptor', ('set memory xram 0x8101 0x20',), 0),
        ('invalid completion', ('set memory xram 0x8102 0x40',), 0),
        ('rate accepted', ('set memory xram 0x8102 0xc0',), 1),
        ('first rate retry', (), 2),
        ('retry pending rate', ('set memory xram 0x90bc 1',), 2),
        ('retry with missing pending rate', ('set memory xram 0x90bc 1',
                                            'set memory xram 0x94a9 0xff'), 2),
        ('restore saved rate', ('set memory xram 0x90bc 3',), 3),
        ('feedback from MAC ID nine', ('set memory xram 0x85b9 0 2 10',
                                      'set memory xram 0x8f76 2',
                                      'set memory xram 0x89de 19 2 0x20 0x10',
                                      'set memory xram 0x8190 0x0f 0x80 0xc0 0x40 0 0x03'), 1),
    )
    for label, state, report in cases:
        expected = snapshot(original, CALL, CALL + 3, setup + initial + state, fields, 100000)
        actual = snapshot(compiled, CALL, CALL + 3, setup + initial + state, fields, 100000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x8a6e][4] == report
        assert actual['xram', 0x01c1][0] == (0x20 if label.startswith('invalid') else 0)
    print('rate feedback matches stock for accepted, retried and rejected reports')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    image = BUILD / 'station_boot.ihx'
    link_map = image.with_suffix('.map')
    code = parse_ihx(image.read_text())
    source = bytes(code.get(address, 0) for address in range(CODE_BASE, max(code) + 1))
    table = slice(0x8200 - CODE_BASE, 0x8387 - CODE_BASE)
    assert source[table] == stock[table], 'station rate tables differ at their native CODE addresses'
    target = linker_symbol(link_map, '_service_primary_work_followup')
    adapt = linker_symbol(link_map, '_adapt_macid_rate_from_samples')
    original = ((0, rom), (CODE_BASE, stock), (CALL, call(0x9b57)))
    compiled = ((0, rom), (CODE_BASE, source), (CALL, call(target)))
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x63, 2),
              ('iram', 0x6b, 3), ('iram', 0x85, 1), ('xram', 0x8100, 0x16),
              ('xram', 0x84c1, 1), ('xram', 0x851f, 30), ('xram', 0x85b5, 2),
              ('xram', 0x8a6e, 21), ('xram', 0x8fbc, 2), ('xram', 0x9445, 1),
              ('xram', 0x94a8, 1), ('xram', 0x9517, 1))
    setup = ('fill xram 0 0xffff 0', 'fill iram 0 0xff 0',
             'set memory sfr 0x81 0xa0', 'set memory sfr 0xa8 0x85',
             'set memory iram 0x85 0x30', 'set memory xram 0x0485 0x2a',
             'set memory xram 0x94a8 0xff', 'set memory xram 0x8100 0x13',
             'set memory xram 0x8105 0xa8', 'set memory xram 0x8110 0x11')
    cases = (
        ('no stations', ()),
        ('matching rates', ('set memory xram 0x85bb 2', 'set memory xram 0x8fbc 0x13 0x11')),
        ('publish changed rates', ('set memory xram 0x85bb 2',)),
        ('apply host override', ('set memory xram 0x85bb 2', 'set memory xram 0x04a0 1 0 0x2c 3')),
        ('unchanged host override', ('set memory xram 0x85bb 2', 'set memory xram 0x04a0 1 0 0x13 3')),
        ('ignored override index', ('set memory xram 0x85bb 2', 'set memory xram 0x04a0 1 2 0x2c 3')),
        ('no TX samples', ('set memory xram 0x85b9 3 0 2',)),
        ('auto rate disabled', ('set memory xram 0x85b9 1 0 1', 'set memory xram 0x893f 0x80 1')),
        ('station rate paused', ('set memory xram 0x85b9 1 0 1', 'set memory xram 0x8940 1',
                                 'set memory xram 0x8f75 1')),
        ('station disabled', ('set memory xram 0x85bb 1', 'set memory xram 0x8940 1')),
    )
    for label, state in cases:
        expected = snapshot(original, CALL, CALL + 3, setup + state, fields, 100000)
        actual = snapshot(compiled, CALL, CALL + 3, setup + state, fields, 100000)
        check_matching(label, expected, actual)
        assert actual['xram', 0x94a8] == bytes(1)
        if label == 'apply host override':
            assert actual['xram', 0x8100][0] == 0x2c
            assert actual['xram', 0x8100][5] == 0xab

    entry_fields = fields[1:]
    for offset in range(3):
        state = ('set memory xram 0x85b9 1 0 1', f'set memory xram {0x8940 + offset:#06x} 1')
        expected = snapshot(original, CALL, 0x9c3d, setup + state, entry_fields, 100000)
        actual = snapshot(compiled, CALL, adapt, setup + state, entry_fields, 100000)
        check_matching('TX sample enters the rate adaptation path', expected, actual)
    print('primary work matches stock for rate reports, host overrides and TX sample selection')
    check_adaptation(original, compiled, setup)
    feedback = linker_symbol(link_map, '_handle_rate_feedback_interrupt')
    check_rate_feedback((*original[:2], (CALL, call(0xb30f))), (*compiled[:2], (CALL, call(feedback))), setup)


if __name__ == '__main__':
    main()
