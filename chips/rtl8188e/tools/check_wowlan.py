#!/usr/bin/env python3
"""Compare source wake routines against the T-series v28 wake image in uCsim."""

import _shared  # noqa: F401
from check_boot import CALL_SITE, check_matching, snapshot
from firmware_image import unpack
from ihxbin import linker_symbol
from image_map import EUS_WOW_IMAGE, load_eus_rom, load_payload
from paths import BUILD, FIXTURES


ROUTINES = BUILD / 'diagnostics' / 'wake-usb'
DEFAULTS = ('fill xram 0 0xffff 0x5a', 'set memory sfr 0x81 0x5f')
PARAMETERS = 0x8700
PARAM_REGS_STOCK = ('set memory iram 1 0x00 0x87 0x01',)
PARAM_REGS_SOURCE = ('set memory sfr 0x82 0x00 0x87', 'set memory sfr 0xf0 0')


def check_no_bit_variables():
    """The boot ROM routes interrupts with internal RAM byte 0x20."""
    for area in ('BSEG', 'BIT_BANK'):
        if linker_symbol(ROUTINES.with_suffix('.map'), f'l_{area}'):
            raise ValueError(f'compiler bit variables in {area} overwrite internal RAM byte 0x20')


def compare_commands(stock, source, rom):
    commands = (
        (0x00, 0x7019, 'set_station_pages', 0x8009, 7),
        (0x03, 0x7c15, 'configure_keepalive', 0x83c4, 2),
        (0x82, 0x7e66, 'set_ciphers', 0x83b1, 2),
        (0x83, 0x5783, 'set_aoac_pages', 0x83b3, 7),
        (0x84, 0x7e74, 'set_aoac_extra_pages', 0x83ba, 7),
        (0x88, 0x7ec8, 'set_report_pages', 0x83c1, 2),
    )
    cases = (
        (0x00, b'\x00\x00\x00\x00\x00\x00\x00'),
        (0xf9, b'\x01\x12\x23\x34\x45\x56\x67'),
        (0xf0, b'\x07\xff\x04\x00\x09\x0f\x10'),
    )
    for cmd, address, name, first, size in commands:
        entry = linker_symbol(ROUTINES.with_suffix('.map'), '_wowlan_' + name)
        fields = (('xram', first - 1, size + 2), ('sfr', 0x81, 1))
        for boundary, data in cases:
            setup = (*DEFAULTS, f'set memory xram 0x0209 {boundary:#x}',
                     f'set memory xram {PARAMETERS:#x} ' + ' '.join(f'0x{x:02x}' for x in data))
            expected = snapshot(rom, stock, CALL_SITE + 3, fields, call=address,
                                setup=(*setup, *PARAM_REGS_STOCK))
            actual = snapshot(rom, source, CALL_SITE + 3, fields, call=entry,
                              setup=(*setup, *PARAM_REGS_SOURCE))
            check_matching(f'H2C {cmd:#04x} boundary {boundary:#04x}', expected, actual)
    print('Six WoWLAN host commands match v28 across three parameter sets')


def compare_rx_matches(stock, source, rom):
    entry = linker_symbol(ROUTINES.with_suffix('.map'), '_wowlan_record_rx_matches')
    fields = (('xram', 0x8179, 1), ('xram', 0x01c7, 1))
    for flags in range(0, 0x100, 0x20):
        expected = snapshot(rom, stock, 0x59d7, fields, call=0x59b3,
                            setup=(*DEFAULTS, f'set memory iram 5 {flags:#x}'))
        actual = snapshot(rom, source, CALL_SITE + 3, fields, call=entry,
                          setup=(*DEFAULTS, f'set memory sfr 0x82 {flags:#x}'))
        check_matching(f'RX wake descriptor flags {flags:#04x}', expected, actual)
    print('RX descriptor wake reasons and pending bit match v28 for every flag combination')


def compare_usb_command_fields(stock, source, rom):
    cases = (
        (0x80, 0x53c6, 'set_trigger_fields', 0x54df, (0x47, 0x80, 0, 0, 0, 0)),
        (0x80, 0x53c6, 'set_trigger_fields', 0x54df, (0xff, 0x0b, 0x8c, 0xf3, 0x1a, 0xfe)),
        (0x80, 0x53c6, 'set_trigger_fields', 0x53e1, (0, 0, 0, 0, 0, 0)),
        (0x81, 0x5681, 'set_offload_fields', 0x5713, (3, 4, 0x10)),
        (0x81, 0x5681, 'set_offload_fields', 0x5713, (0xff, 0xff, 0xff)),
        (0x81, 0x5681, 'set_offload_fields', 0x5713, (0, 0, 0)),
    )
    for cmd, address, name, stop, data in cases:
        entry = linker_symbol(ROUTINES.with_suffix('.map'), '_wowlan_' + name)
        fields = (('xram', 0x8171, 6), ('xram', 0x0690, 1)) if cmd == 0x80 else (
            ('xram', 0x816e, 3), ('xram', 0x80fa, 2))
        setup = (*DEFAULTS, 'set memory xram 0x8007 1', 'set memory xram 0x0116 0x7f 0x26',
                 f'set memory xram {PARAMETERS:#x} ' + ' '.join(hex(x) for x in data))
        expected = snapshot(rom, stock, stop, fields, call=address, setup=(*setup, *PARAM_REGS_STOCK))
        actual = snapshot(rom, source, CALL_SITE + 3, fields, call=entry, setup=(*setup, *PARAM_REGS_SOURCE))
        check_matching(f'USB H2C {cmd:#04x} fields {data}', expected, actual)
    print('USB wake and remote-wake command fields match the stock transitions')


def compare_rx_drain(stock, source, rom):
    entry = linker_symbol(ROUTINES.with_suffix('.map'), '_wowlan_discard_queued_rx')
    fields = (('xram', 0x0284, 4), ('xram', 0xfd11, 1), ('sfr', 0x81, 1))
    # Exercise the flag gate, empty queue, alignment, ring wrap, and successive
    # reads. The simulator holds the descriptor window contents for each page.
    cases = (
        (0, 0x100, 1, (20, 0, 0, 0)),
        (1, 0x100, 0, (20, 0, 0, 0)),
        (1, 0x100, 1, (20, 0, 0, 0)),
        (1, 0x100, 1, (96, 0, 1, 3)),
        (1, 0x2600, 1, (104, 0, 0, 0)),
        (1, 0x2580, 2, (0x77, 0x80, 1, 3)),
    )
    for enabled, pointer, count, desc in cases:
        setup = (*DEFAULTS, f'set memory xram 0x816e {enabled:#x}',
                 'set memory xram 0x80fa 0x26 0x7f',
                 f'set memory xram 0x011e {pointer & 0xff:#x} {pointer >> 8:#x}',
                 f'set memory xram 0x0287 {count:#x}',
                 'set memory xram 0xfb00 ' + ' '.join(hex(x) for x in desc),
                 'set memory xram 0xfb80 ' + ' '.join(hex(x) for x in desc))
        expected = snapshot(rom, stock, CALL_SITE + 3, fields, call=0x7c9f, setup=setup)
        actual = snapshot(rom, source, CALL_SITE + 3, fields, call=entry, setup=setup)
        check_matching(f'RX drain {enabled} {pointer:#06x} {count} {desc}', expected, actual)
    print('RX queue drain matches v28, including descriptor alignment and FIFO wrap')


def check_usb_boot(source, rom):
    poll = linker_symbol(ROUTINES.with_suffix('.map'), '_wowlan_usb_poll_rx')
    fields = (('xram', 0x0080, 1), ('xram', 0x0690, 1), ('xram', 0x01c7, 1),
              ('xram', 0x8179, 1))
    keys = [field[:2] for field in fields]
    setup = ('fill xram 0 0xffff 0', 'set memory xram 0x0080 0x02')
    state = snapshot(rom, source, poll, fields, setup=setup, limit=100000)
    check_matching('source USB wake boot', dict(zip(keys, (b'\xc2', b'\x20', b'\xfe', b'\0'))), state)

    # Model the driver writing slots 1 and 2, followed by a receive descriptor.
    commands = (
        (poll, ('set memory xram 0x01cc 2', 'set memory xram 0x01d4 0x80 0x47 0x80 0')),
        (poll, ('set memory xram 0x01cc 4', 'set memory xram 0x01d8 0x81 3 4 0x10',
                'set memory xram 0x0116 0x7f 0x26', 'set memory xram 0x0286 6 0')),
        (poll, ('set memory xram 0x01cc 0', 'set memory xram 0x0287 1',
                'set memory xram 0xfb0f 0x80')),
    )
    state = snapshot(rom, source, poll, fields, setup=setup, checkpoints=commands, limit=100000)
    check_matching('source USB magic packet', dict(zip(keys, (b'\xc2', b'\x27', b'\x21', b'\x01'))), state)
    print('Source USB image boots through the factory ROM, arms and signals a simulated magic match')


def main():
    check_no_bit_variables()
    stock = load_payload(EUS_WOW_IMAGE)
    rom = load_eus_rom(FIXTURES / 'rtl8188e-bootrom.bin')
    header, packed = unpack((BUILD / 'wowlan' / 'wake-usb.bin').read_bytes())
    if header[:8] != bytes.fromhex('e18830001c000200'):
        raise ValueError('unexpected source USB wake download header')
    source = packed[:-2]
    compare_commands(stock, source, rom)
    compare_usb_command_fields(stock, source, rom)
    compare_rx_matches(stock, source, rom)
    compare_rx_drain(stock, source, rom)
    check_usb_boot(source, rom)


if __name__ == '__main__':
    main()
