#!/usr/bin/env python3
"""Check the RTL8188EUS reset, controller startup and scheduler handoff."""

import argparse
import re

import _shared  # noqa: F401
from chip_config import chip
from firmware_image import unpack
from ihxbin import linker_symbol, parse_ihx
from image_map import EUS_IMAGE, load_eus_rom
from paths import BUILD, FIXTURES
from ucsim_run import run_until

BOOT = BUILD / 'diagnostics' / 'source-boot'
STATION_TEST_IMAGE = BUILD / 'qualification' / 'rtlwifi' / 'rtl8188eufw.bin'
ROM_READ_POLL = 0x2b5b
CALL_SITE = 0xfef0
BOOT_SETUP = ('fill xram 0 0xffff 0', 'set memory xram 0x0080 0x02')
INIT_BYTES = (0x82a5, 0x82a6, 0x82b0, 0x82b2)
TASK_STATE = (('iram', 0x0c, 1), ('iram', 0x80, 9), ('sfr', 0x81, 1),
              ('sfr', 0xa8, 1))
READY_STATE = (*TASK_STATE, ('xram', 0x80, 1), ('xram', 0x88, 2),
               ('iram', 0x35, 4), ('iram', 0x3d, 4), ('iram', 0x45, 4),
               ('xram', 0x50, 8), ('xram', 0x130, 16), ('xram', 0x164, 1),
               ('xram', 0x194, 12), ('xram', 0x1c4, 9), ('xram', 0x522, 1),
               ('xram', 0x558, 1), ('xram', 0x604, 7), ('xram', 0x803c, 7),
               ('xram', 0x809b, 2), ('xram', 0x8133, 5), ('xram', 0x8138, 8),
               ('xram', 0x8140, 16), ('xram', 0x8150, 16), ('xram', 0x8160, 16),
               ('xram', 0x81a2, 14), ('xram', 0x81b7, 5), ('xram', 0x81c8, 8),
               ('xram', 0x82aa, 6), ('xram', 0x8760, 16))


def symbol(name):
    return linker_symbol(BOOT.with_suffix('.map'), name)


def check_link():
    memory = parse_ihx(BOOT.with_suffix('.ihx').read_text())
    raw = BOOT.with_suffix('.bin').read_bytes()
    base = chip.CODE_BASE
    expected_jump = b'\x02' + symbol('_rtl8188e_reset_entry').to_bytes(2, 'big')
    if min(memory) != base or max(memory) >= chip.STATION_RAM_END:
        raise ValueError('linked boot code leaves the RTL8188EUS download window')
    if raw != bytes(memory.get(address, 0) for address in range(base, max(memory) + 1)):
        raise ValueError('raw diagnostic differs from the linker output')
    if not raw.startswith(expected_jump):
        raise ValueError('the fixed reset slot does not jump to the linked reset entry')
    for vector, handler in ((0x4013, '_entry_firmware_interrupt'),
                            (0x4043, '_entry_system_interrupt'),
                            (0x404b, '_entry_extended_interrupt')):
        offset = vector - base
        expected_irq = b'\x02' + symbol(handler).to_bytes(2, 'big')
        if raw[offset:offset + 3] != expected_irq:
            raise ValueError(f'IRQ slot {vector:#06x} does not jump to {handler}')
    if (symbol('l_DSEG') > chip.STATIC_IRAM_LIMIT or any(
            symbol(f'l_{area}') for area in ('BSEG', 'BIT_BANK', 'OSEG', 'ISEG', 'XSEG', 'XISEG', 'PSEG'))):
        raise ValueError('compiler-allocated storage overlaps the ROM or scheduler RAM contract')
    header, payload = unpack(STATION_TEST_IMAGE.read_bytes())
    if (header[:4] != chip.SIGNATURE.to_bytes(2, 'little') + bytes((chip.CATEGORY, 0))
            or header[4:8] != chip.VERSION.to_bytes(2, 'little') + b'\x01\x00'):
        raise ValueError('unexpected RTL8188EUS qualification image header')
    if payload[:-2] != raw + (b'\x00' if len(raw) % 2 else b''):
        raise ValueError('qualification image differs from the checked diagnostic')
    print(f'RTL8188EUS boot diagnostic link and RAM layout pass ({len(raw)} bytes)')
    return raw


def snapshot(rom, payload, stop, fields, checkpoints=(), limit=40000, *, call=None,
             setup=BOOT_SETUP, extra_code=()):
    segments = ((0, rom), (chip.CODE_BASE, payload), *extra_code)
    entry = 0
    if call is not None:
        entry = CALL_SITE
        segments += ((CALL_SITE, b'\x12' + call.to_bytes(2, 'big') + b'\x80\xfe'),)
    observe = tuple(f'dump /x {space} {address:#x} {address + length - 1:#x} {length}'
                    for space, address, length in fields)
    output = run_until(segments, entry, stop, setup=setup, observe=observe,
                       checkpoints=checkpoints, steps=limit)
    # Discard earlier setup writes and consume dumps in order. IRAM, SFR and
    # XRAM may have the same numeric address in the same snapshot.
    output = output.rsplit(f'F 0x{stop:06x}', 1)[-1]
    state = {}
    for space, address, length in fields:
        match = re.search(rf'0x0*{address:x} ((?:[0-9a-f]{{2}} ){{{length}}})', output)
        if match is None:
            raise ValueError(f'no uCsim dump for {space} {address:#06x} at {stop:#06x}')
        state[space, address] = bytes.fromhex(match[1])
        output = output[match.end():]
    return state


def compare(stock, source, rom, stock_stop, source_stop, fields, label,
            checkpoints=(), *, source_checkpoints=None, limit=40000):
    if source_checkpoints is None:
        source_checkpoints = checkpoints
    expected = snapshot(rom, stock, stock_stop, fields, checkpoints, limit)
    actual = snapshot(rom, source, source_stop, fields, source_checkpoints, limit)
    check_matching(label, expected, actual)
    return actual


def check_matching(label, expected, actual):
    for (space, addr), value in expected.items():
        other = actual[space, addr]
        if value != other:
            raise ValueError(f'{label}: {space} {addr:#06x} stock={value.hex()} source={other.hex()}')


def fuse_response(value):
    return (ROM_READ_POLL, (f'set memory xram 0x0030 {value:#x}', 'set memory xram 0x0033 0x80'))


def mac_reset_replies():
    # Supply the indirect read result in little-endian gateway order, then
    # complete the four ROM-mediated register writes.
    read = ('set memory xram 0x1eb 0', 'set memory xram 0x1ec 0x43 0x65 0x87 0xa9')
    acknowledge = ('set memory xram 0x1eb 0',)
    return ((0x2cb0, read), *((0x2cb0, acknowledge),) * 4)


def mac_quiesce_replies():
    acknowledge = (0x2cb0, ('set memory xram 0x1eb 0',))
    busy = (0x2cb0, ('set memory xram 0x1eb 0', 'set memory xram 0x1ec 2 0 0 0'))
    idle = (0x2cb0, ('set memory xram 0x1eb 0', 'set memory xram 0x1ec 0 0 0 0'))
    read = mac_reset_replies()[0]
    return (*(acknowledge,) * 3, busy, idle, read, acknowledge)


def check_reset_and_ready(stock, source, rom):
    init = ((0x4000, tuple(f'set memory xram {address:#x} 0xa5' for address in INIT_BYTES)),)
    state = compare(stock, source, rom, 0x50f6, symbol('_rtl8188e_firmware_entry'),
                    (*TASK_STATE, ('sfr', 0x89, 2), ('sfr', 0x8c, 1),
                     *(('xram', address, 1) for address in INIT_BYTES)), 'reset', init)
    assert all(state['xram', address] == b'\x00' for address in INIT_BYTES), 'init table did not clear XDATA'

    cases = (
        (0, (0xff,), 2),
        (0x40, (3, 0x32), 1),
        (0xc0, (3, 0, 0xc8), 3),
    )
    for selector, fuse, chip_id in cases:
        inputs = (
            *(f'set memory xram {address:#x} 0xa5' for address in INIT_BYTES),
            f'set memory xram 0x00f7 {selector:#x}',
            'set memory xram 0x00f5 0x40',
            'set memory xram 0x008f 0x10',
            'set memory xram 0x002c 5',
            'set memory xram 0x0604 0xff',
            'set memory xram 0x060a 0xff',
            'set memory xram 0x8138 0xff 0x20 0 0 0 0 1 0',
            'fill xram 0x8140 0x81ba 0x55',
        )
        checkpoints = ((0x4000, inputs), *(fuse_response(value) for value in fuse))
        state = compare(stock, source, rom, 0x5143, symbol('_rtl8188e_firmware_ready'),
                        READY_STATE, f'ready, chip selector {selector:#04x}', checkpoints)
        assert state['xram', 0x80] == b'\xc2', 'firmware ready flag was not published'
        assert state['xram', 0x1c4][-1] == 0x0f, 'mailbox reset differs'
        assert state['xram', 0x803c][-1] == chip_id, 'chip selection differs'
        assert state['xram', 0x8140][0] == 49, 'highest active port differs'
    print('Stock and source agree at reset and firmware-ready on three boot configurations')


def check_worker_handoff(stock, source, rom):
    fields = (*TASK_STATE, ('iram', 0x20, 1), ('sfr', 0xe8, 1),
              ('xram', 0x1c1, 1), ('xram', 0x1c6, 2), ('xram', 0x1e4, 2),
              ('xram', 0x81c8, 2))
    cases = (
        ('analog ready', ('set memory xram 0x0198 0x11',), 0, 0),
        ('debug interrupt', ('set memory xram 0x01c6 8',), 51, 0),
        ('analog timeout', (), 5000, 0x10),
    )
    for label, inputs, count, timeout in cases:
        fuse = fuse_response(0xff)
        state = compare(stock, source, rom, 0x611e, symbol('_run_maintenance_worker'), fields, label,
                        (fuse, (0x7485, inputs)),
                        source_checkpoints=(fuse, (symbol('_finish_firmware_startup'), inputs)),
                        limit=2_000_000)
        assert state['iram', 0x0c] == b'\x01', 'scheduler did not select task one'
        assert state['xram', 0x81c8] == count.to_bytes(2, 'big'), f'{label}: wrong poll count'
        assert state['xram', 0x1c1] == bytes((timeout,)), f'{label}: wrong timeout flags'
        assert state['xram', 0x1c6][1] == 0xfe, f'{label}: wrong debug status'
    print('Stock and source agree through task-one handoff on analog ready, debug and timeout')


def check_boot_efuse_failure(stock, source, rom):
    fields = (('xram', 0x1c4, 2), ('xram', 0x1c8, 3), ('xram', 0x81c8, 8))
    cases = (
        ('eFuse timeout', ((ROM_READ_POLL, ()),), 1),
        ('boot strap mismatch', (fuse_response(3), fuse_response(0xc8)), 2),
    )
    for label, inputs, code in cases:
        # After the eFuse response or timeout, the next page-zero write is
        # the first power-down write in the permanent diagnostic loop.
        state = compare(stock, source, rom, 0x321e, 0x321e, fields, label, inputs)
        assert state['xram', 0x1c4] == b'\xf8\x4f'
        assert state['xram', 0x1c8][0] == code, f'{label}: wrong boot failure report'
    print('Boot eFuse timeout and strap mismatch report the same failures as stock')


def compare_calls(stock, source, rom, stock_call, source_call, fields, setup, label, checkpoints=()):
    setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xc1', *setup)
    stop = CALL_SITE + 3
    expected = snapshot(rom, stock, stop, fields, checkpoints, call=stock_call, setup=setup)
    actual = snapshot(rom, source, stop, fields, checkpoints, call=source_call, setup=setup)
    check_matching(label, expected, actual)
    return actual


def check_interrupt_status(stock, source, rom):
    cases = (
        ('primary snapshot', 0x7511, symbol('_snapshot_firmware_interrupts'), 0x134, 0x3d),
        ('extended snapshot', 0x753e, symbol('_snapshot_extended_interrupts'), 0x13c, 0x45),
        ('ROM-routed system IRQ', 0x43, 0x43, 0x54, 0x35),
    )
    for label, stock_call, source_call, status, mask in cases:
        setup = (f'set memory xram {status:#x} 0xf5 0x17 0x27 0x38',
                 f'set memory iram {mask:#x} 0x77 0x56 0x53 0x91',
                 'set memory sfr 0x91 0xff')
        fields = (('sfr', 0x81, 1), ('sfr', 0x91, 1), ('iram', mask, 8), ('xram', status, 4))
        if stock_call == 0x43:
            setup += ('set memory iram 0x20 4', 'set memory sfr 0x82 0x78 0x56',
                      'set memory sfr 0xd0 0xd8', 'set memory sfr 0xe0 0x3c',
                      'set memory sfr 0xf0 0xea', 'set memory sfr 0xa8 0x84',
                      'set memory iram 0 0x10 0x21 0x32 0x43 0x54 0x65 0x76 0x87',
                      'set memory iram 0x18 0xff 0x24 0x32 0x98 0x43 0x52 0x90 0x65')
            fields += (('sfr', 0x82, 2), ('sfr', 0xd0, 1), ('sfr', 0xe0, 1),
                       ('sfr', 0xf0, 1), ('sfr', 0xa8, 1), ('iram', 0, 8),
                       ('iram', 0x18, 8), ('xram', 0x1c4, 2))
        state = compare_calls(stock, source, rom, stock_call, source_call, fields, setup, label)
        assert state['xram', status] == bytes.fromhex('75 16 03 10'), f'{label}: wrong IRQ ack'
    assert state['xram', 0x1c4] == b'\x36\x46', 'system IRQ exit trace differs'
    print('All IRQ status snapshots match stock, and the system ISR preserves interrupted context')


def check_host_mailboxes(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0f, 1), ('iram', 0x85, 1),
              ('xram', 0x008a, 1), ('xram', 0x1c0, 4), ('xram', 0x1cc, 1),
              ('xram', 0x803c, 1), ('xram', 0x804b, 16), ('xram', 0x808b, 16),
              ('xram', 0x809b, 2), ('xram', 0x82a5, 4))
    inputs = ('set memory sfr 0xa8 0x84', 'set memory iram 0x85 0x21',
              'set memory xram 0x1d0 0x20 0x31 0x32 0x33',
              'set memory xram 0x1d4 0x40 0x51 0x52 0x53',
              'set memory xram 0x1dc 0x22 0x23 0x24 0x25',
              'set memory xram 0x1f0 0x11 0x22 0x33 0x44',
              'set memory xram 0x1f4 0x12 0x24 0x36 0x48',
              'set memory xram 0x1fc 0x61 0x72 0x83 0x94')
    cases = (
        ('no mail', 0, 0, 0, 0, 0),
        ('two mailboxes', 3, 0, 0, 0, 2),
        ('hardware and software wrap', 9, 3, 1, 8, 0),
        ('ring full', 1, 0, 0, 9, 9),
        ('unexpected mailbox slot', 2, 0, 0, 0, 0),
    )
    for label, pending, slot, read, write, expected_write in cases:
        setup = (*inputs, f'set memory xram 0x1cc {pending}', f'set memory xram 0x82a5 {slot}',
                 f'set memory xram 0x809b {read} {write}')
        state = compare_calls(stock, source, rom, 0x475a, symbol('_handle_host_mailbox_interrupt'),
                              fields, setup, label)
        assert state['xram', 0x809b][1] == expected_write, f'{label}: wrong ring position'
        assert state['iram', 0x85] == b'\x35', f'{label}: host task was not signalled'
        assert state['xram', 0x803c] == b'\x02', f'{label}: host work flag was not queued'
    print('Mailbox collection matches stock for empty, live, wrapped, full and out-of-order input')


def check_extended_runtime(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0x91, 1), ('sfr', 0xa8, 1),
              ('sfr', 0xd0, 1), ('sfr', 0xf0, 1), ('iram', 0, 8), ('iram', 0x18, 8),
              ('iram', 0x49, 4), ('iram', 0x85, 1), ('xram', 0x88, 1),
              ('xram', 0x12f, 1), ('xram', 0x13c, 4), ('xram', 0x1c4, 2),
              ('xram', 0x4ec, 1), ('xram', 0x553, 1), ('xram', 0x558, 1),
              ('xram', 0x5fd, 1), ('xram', 0x803c, 1), ('xram', 0x8146, 9),
              ('xram', 0x8153, 16), ('xram', 0x8163, 6), ('xram', 0x81bc, 1),
              ('xram', 0x81c4, 4), ('xram', 0x829d, 1))
    inputs = ('set memory iram 0x20 2', 'set memory sfr 0x82 0x78 0x56',
              'set memory sfr 0xd0 0xd8', 'set memory sfr 0xe0 0x3c',
              'set memory sfr 0xf0 0xea', 'set memory sfr 0xa8 0x84',
              'set memory sfr 0x91 0xff', 'set memory iram 0x85 0x21',
              'set memory iram 0x45 0x07 0x11 0x13 0x62',
              'set memory iram 0 0x10 0x21 0x32 0x43 0x54 0x65 0x76 0x87',
              'set memory iram 0x18 0xff 0x24 0x32 0x98 0x43 0x52 0x90 0x65',
              'set memory xram 0x008f 0x10', 'set memory xram 0x012f 0x80',
              'set memory xram 0x814e 0x8c', 'set memory xram 0x04ec 0xff',
              'set memory xram 0x0553 0x20', 'set memory xram 0x0558 0x78',
              'set memory xram 0x05fd 0xff')
    cases = (
        ('spurious', 0, 0, 0, 0, 0, 0, 1, 0),
        ('power request, narrow window', 1, 0, 0x41, 0, 0xff, 5, 1, 0),
        ('power request, wide window', 1, 0, 0x40, 0, 2, 0xff, 1, 0),
        ('power request, leave timing pending', 1, 0, 1, 0x80, 2, 2, 1, 0),
        ('TSF reset and C2H wake', 0x10, 2, 0, 0, 0, 0, 1, 1),
        ('TSF reset, no pending request', 0x10, 0, 0, 0, 0, 0, 1, 0),
    )
    for label, pending, event, request, timing, base, span, lead, tsf in cases:
        setup = (*inputs, f'set memory xram 0x13c 0 {pending} 0x10 {event}',
                 f'set memory xram 0x0083 {request}', f'set memory xram 0x8147 {timing}',
                 f'set memory xram 0x815d {base} {span}',
                 f'set memory xram 0x8164 {lead}', f'set memory xram 0x81bc {tsf}')
        state = compare_calls(stock, source, rom, 0x4b, 0x4b, fields, setup, label)
        assert state['xram', 0x1c4] == b'\xf7\x47', f'{label}: wrong IRQ exit trace'
        if event:
            assert state['xram', 0x803c] == b'\x04' and state['iram', 0x85] == b'\x35'
        if tsf:
            assert state['xram', 0x553] == b'\x21' and state['xram', 0x5fd] == b'\x00'
    print('Extended IRQ matches stock for host power, TSF reset and C2H scheduling')


def check_transition_completion_irq(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x49, 4), ('xram', 0x13c, 4),
              ('xram', 0x1b8, 4), ('xram', 0x1c4, 2), ('xram', 0x522, 6),
              ('xram', 0x8145, 10), ('xram', 0x82ae, 1))
    inputs = ('set memory iram 0x20 2', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x48 0x60', 'set memory xram 0x01b8 0x61 0x62 0x63 0x64',
              'set memory xram 0x814d 2 4')
    cases = (
        ('spurious transition completion', 0x60, 0, 3, 0, 4),
        ('state six completes', 0x20, 0x40, 1, 0, 2),
        ('state six fails', 0x20, 0x40, 0, 0, 2),
        ('state fourteen completes outside power mode', 0x40, 0x80, 2, 0, 4),
        ('state fourteen fails during power mode', 0x40, 0x80, 0, 1, 2),
        ('both completions during power mode', 0x60, 0xc0, 3, 1, 2),
    )
    for label, status, flags, report, mode, current in cases:
        setup = (*inputs, f'set memory xram 0x013c 0 0 0 {status}',
                 f'set memory xram 0x8146 {flags}', f'set memory xram 0x04e0 {report}',
                 f'set memory xram 0x814b {mode}')
        actual = compare_calls(stock, source, rom, 0x4b, 0x4b, fields, setup, label)
        assert actual['xram', 0x8145][9] == current, f'{label}: unexpected station state'
        assert actual['xram', 0x1c4] == b'\xf7\x47'
    print('Extended IRQ sequences both station power completions like stock')


def check_host_commands(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x803c, 1),
              ('xram', 0x8044, 7), ('xram', 0x809d, 15), ('xram', 0x8133, 5),
              ('xram', 0x81ae, 1), ('xram', 0x81bc, 3), ('xram', 0x823b, 16),
              ('xram', 0x824b, 10), ('xram', 0x82a9, 1), ('iram', 0x85, 1))
    # Give both ABIs the same XDATA parameter pointer.
    inputs = ('set memory iram 1 0x00 0x90 0x01', 'set memory sfr 0x82 0x00 0x90',
              'set memory sfr 0xa8 0x84', 'set memory iram 0x85 0x21',
              'set memory xram 0x0209 0xf0', 'set memory xram 0x81be 0xa2')
    cases = (
        (0x7355, 'set_reserved_pages', '0x11 0x22 0x33 0x44 0x55 0x66 0x77'),
        (0x7423, 'set_station_control_flag', '0x9b'),
        (0x7432, 'set_station_option', '0xea'),
        (0x67a2, 'set_tsf_reset_request', '0x03 0x24'),
        (0x6f8a, 'request_efuse_report', '0'),
        (0x6f8a, 'request_efuse_report', '1'),
    )
    for stock_call, name, parameters in cases:
        checkpoints = ()
        if name == 'request_efuse_report' and parameters == '1':
            checkpoints = tuple(fuse_response(value) for value in (0x15, 0x46, 0x37, 0x28, 0x19))
        setup = (*inputs, f'set memory xram 0x9000 {parameters}')
        state = compare_calls(stock, source, rom, stock_call, symbol(f'_{name}'), fields, setup,
                              f'H2C {name}', checkpoints)
    assert state['xram', 0x809d][:7] == bytes.fromhex('12 00 15 46 37 28 19')
    assert state['xram', 0x803c] == b'\x04'
    assert state['iram', 0x85] == b'\x35'
    print('Five translated H2C handlers match stock, including the eFuse event queue')


def check_media_status(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x54, 6),
              ('xram', 0x88, 2), ('xram', 0x100, 2), ('xram', 0x1e8, 8),
              ('xram', 0x522, 1), ('xram', 0x604, 1), ('xram', 0x6b4, 4),
              ('xram', 0x8040, 1), ('xram', 0x8138, 9), ('xram', 0x8146, 9),
              ('xram', 0x8273, 16), ('xram', 0x8296, 4), ('xram', 0x85b9, 8))
    inputs = ('set memory iram 1 0x00 0x90 0x01', 'set memory sfr 0x82 0x00 0x90',
              'set memory sfr 0xa8 0x84', 'set memory xram 0x008f 0x10',
              'set memory xram 0x8146 0xff', 'set memory xram 0x8760 0x08 0x40',
              'set memory xram 0x0100 0x34 0x48', 'set memory xram 0x0522 0x81',
              'set memory xram 0x0604 0xff', 'set memory xram 0x8040 0x56')
    cases = (
        ('associate station zero', '0x11 0 0', 0, 1),
        ('associate broadcast MACID', '1 1 0', 1, 2),
        ('associate inclusive range', '3 6 10', 0, 11),
        ('ignore inverted range', '3 6 4', 0, 0),
        ('associate highest MACID', '1 63 0', 0, 64),
        ('remove nonzero MACID', '0 1 0', 3, 1),
        ('disassociate station zero', '0 0 0', 3, 2),
    )
    for label, parameters, mask, active in cases:
        setup = (*inputs, f'set memory xram 0x9000 {parameters}', f'set memory xram 0x8138 {mask}')
        checkpoints = mac_reset_replies() if label == 'disassociate station zero' else ()
        state = compare_calls(stock, source, rom, 0x73ad, symbol('_apply_media_status'),
                              fields, setup, label, checkpoints)
        assert state['xram', 0x8138][-1] == active, f'{label}: wrong published MACID'
    assert state['xram', 0x100] == b'\xff\x4a'
    assert state['xram', 0x8296] == bytes.fromhex('29 87 65 43')
    assert state['xram', 0x1e8][4:] == bytes.fromhex('60 3e 03 00')
    assert state['xram', 0x8146][0] == 0x37
    print('H2C media status matches stock for single/range association and MAC reset on disassociation')


def check_station_transitions(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0d, 2), ('iram', 0x1f, 1),
              ('iram', 0x58, 1), ('xram', 0x88, 2), ('xram', 0x1b8, 4), ('xram', 0x527, 1),
              ('xram', 0x522, 1), ('xram', 0x604, 1), ('xram', 0x8040, 1),
              ('xram', 0x8145, 11), ('xram', 0x82ad, 2), ('xram', 0x8296, 4))
    inputs = ('set memory sfr 0xa8 0x84', 'set memory xram 0x008f 0x10',
              'set memory xram 0x01b8 0xaa 0xbb 0xcc 0xdd',
              'set memory xram 0x0522 0x17', 'set memory xram 0x0527 0xff',
              'set memory xram 0x0604 0x9c', 'set memory xram 0x8040 0x82',
              'set memory xram 0x8760 0x08 0x40')
    # target, option, current, flag bytes, pending mode, queues, template mode
    cases = (
        ('transition inhibited', 4, 1, 6, 0x80, 0, 2, 0, 0),
        ('state already current', 4, 3, 4, 0, 0, 4, 0, 0),
        ('resume state zero', 4, 1, 0, 0, 0, 4, 0, 0),
        ('resume state six', 4, 0, 6, 0, 0, 4, 0, 0),
        ('resume state six with beacon state', 4, 0, 6, 0, 1, 4, 0, 0),
        ('resume state fourteen with beacon state', 4, 0, 14, 0, 2, 4, 0xff, 0),
        ('deep transition busy', 4, 0, 14, 0, 0, 4, 0, 0),
        ('deep transition pending state', 4, 0, 14, 0, 0, 6, 0xff, 0),
        ('deep transition template busy', 4, 0, 14, 0, 0, 4, 0xff, 0x11),
        ('deep transition MACID absent', 4, 0, 12, 0, 0, 4, 0xff, 0),
        ('pause to state two', 2, 0, 4, 0, 0, 2, 0, 0),
        ('state twelve without template', 12, 0, 4, 0, 0, 12, 0, 0),
        ('MAC stop blocked by pending request', 0, 0, 4, 0, 4, 4, 0xff, 0),
        ('MAC stops on idle request', 0, 0, 4, 0, 4, 0, 0xff, 0),
        ('quiesce on entry to state eight', 8, 0, 12, 0, 4, 8, 0, 0),
        ('unsupported state publishes current', 3, 0, 4, 0, 0, 12, 0, 0),
    )
    for label, target, option, current, flags, state_flags, pending, queues, template in cases:
        setup = (*inputs, f'set memory sfr 0x82 {option} {target}',
                 f'set memory iram 5 {option} 0 {target}',
                 f'set memory xram 0x8146 {flags} {state_flags}',
                 f'set memory xram 0x814d {pending} {current} 0',
                 f'set memory xram 0x041a {queues} 7',
                 f'set memory xram 0x81af {template}')
        if current == 0:
            checkpoints = mac_reset_replies()
        elif label in ('MAC stops on idle request', 'quiesce on entry to state eight'):
            checkpoints = mac_quiesce_replies()
        else:
            checkpoints = ()
        compare_calls(stock, source, rom, 0x4b21, symbol('_request_station_transition'),
                      fields, setup, label, checkpoints)

    for label, media, tbtt in (('deferred without media mode', 0, 0),
                               ('deferred at TBTT', 1, 0x80),
                               ('deferred before TBTT', 1, 0),
                               ('deferred blocked by media', 0x41, 0x80)):
        setup = (*inputs, f'set memory xram 0x8141 {media}',
                 'set memory xram 0x814d 2 4', f'set memory xram 0x0543 {tbtt}')
        compare_calls(stock, source, rom, 0x6168, symbol('_service_deferred_transition'),
                      fields, setup, label)
    print('Station transition sequencing, status and deferred TBTT gates match stock')


def check_station_power_templates(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x88, 2),
              ('xram', 0x1b8, 4), ('xram', 0x41c, 4), ('xram', 0x425, 1),
              ('xram', 0x450, 4), ('xram', 0x522, 6), ('xram', 0x604, 1),
              ('xram', 0x803e, 3), ('xram', 0x8145, 11), ('xram', 0x8289, 5),
              ('xram', 0x8292, 4), ('xram', 0x82a2, 3), ('xram', 0x82ae, 4),
              ('xram', 0xfd10, 1))
    cases = (
        ('state six sends active null frame on even page', 4, 12, 12, 0x64, 0),
        ('state fourteen sends power-save null frame on odd page', 12, 4, 4, 0x65, 0),
        ('state six restores pause after a management queue drain', 4, 12, 12, 0x65, 1),
        ('state fourteen restores pause after a management queue drain', 12, 4, 4, 0x64, 1),
    )
    for label, current, target, pending, page, busy in cases:
        descriptor = 0xfc00 + ((page & 1) << 7)
        setup = (
            'set memory sfr 0xa8 0x84', f'set memory sfr 0x82 1 {target}',
            f'set memory iram 5 1 0 {target}', 'set memory xram 0x008f 0x10',
            f'set memory xram 0x041a 0xff 7 {page} {busy}', 'set memory xram 0x0480 0x6a',
            'set memory xram 0x0604 0xff', f'set memory xram 0x8046 {page}',
            'set memory xram 0x8138 1', f'set memory xram 0x8145 {current} 0 3',
            f'set memory xram 0x814d {pending} {current}',
            f'fill xram {descriptor:#x} {descriptor + 0x27:#x} 0xc5',
        )
        observed = (*fields, *(('xram', descriptor + offset, length)
                               for offset, length in ((0, 16), (16, 16), (32, 8))))
        state = compare_calls(stock, source, rom, 0x4b21, symbol('_request_station_transition'),
                              observed, setup, label)
        next_state = 6 if current == 4 else 14
        assert state['xram', 0x8145][0] == next_state
        assert state['xram', 0x41c][3] == 0x20, f'{label}: management queue was not triggered'
        assert state['xram', descriptor + 0x10][4] == 0xca, f'{label}: rate was not applied'
    print('Active station transitions match stock TX descriptors, management queue and power state')


def check_mac_power(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x100, 2),
              ('xram', 0x1c0, 4), ('xram', 0x1e8, 8), ('xram', 0x522, 1),
              ('xram', 0x553, 1), ('xram', 0x8040, 1), ('xram', 0x8273, 10),
              ('xram', 0x8283, 6), ('xram', 0x82a2, 3), ('xram', 0x85b9, 8))
    setup = ('set memory sfr 0xa8 0x84', 'set memory xram 0x0100 0xfa 0xff',
             'set memory xram 0x0522 0x17', 'set memory xram 0x0553 1',
             'set memory xram 0x8760 0x08 0x40')
    state = compare_calls(stock, source, rom, 0x57e3, symbol('_quiesce_station_mac'),
                          fields, setup, 'quiesce MAC before idle', mac_quiesce_replies())
    assert state['xram', 0x100] == b'\x3f\xfd'
    assert state['xram', 0x553] == b'\x21'
    assert state['xram', 0x8283] == bytes.fromhex('00 01 a9 87 65 43')

    drain_inputs = (*setup, 'set memory xram 0x05f8 1 0 0 0')
    starts_busy = ((0x32aa, ('set memory xram 0x05f8 0',)),)
    state = compare_calls(stock, source, rom, 0x5df1, symbol('_drain_station_tx_queues'),
                          fields, drain_inputs, 'TX clears after the first poll', starts_busy)
    assert state['xram', 0x82a2] == b'\x00\x01\x17' and state['xram', 0x522] == b'\x17'

    timeout_setup = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xc1', *drain_inputs)
    timeout_cases = ((stock, 0x5df1), (source, symbol('_drain_station_tx_queues')))
    expected, actual = (
        snapshot(rom, payload, CALL_SITE + 3, fields, limit=1_000_000, call=call, setup=timeout_setup)
        for payload, call in timeout_cases
    )
    check_matching('TX drain timeout', expected, actual)
    assert actual['xram', 0x82a2] == b'\x03\xe9\x17'
    assert actual['xram', 0x1c0][0] == 0x20 and actual['xram', 0x8040] == b'\x5b'
    print('TX drain and MAC quiesce match stock with delayed acknowledgments and TX timeout')


def check_h2c_power_mode(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x3d, 12),
              ('xram', 0x89, 1), ('xram', 0x100, 2), ('xram', 0x130, 16),
              ('xram', 0x154, 4), ('xram', 0x1b8, 8), ('xram', 0x522, 1),
              ('xram', 0x558, 1), ('xram', 0x604, 7), ('xram', 0x8040, 1),
              ('xram', 0x8145, 16), ('xram', 0x8155, 16), ('xram', 0x8168, 1),
              ('xram', 0x823b, 6), ('xram', 0x8296, 8))
    inputs = ('set memory iram 1 0x00 0x90 0x01', 'set memory sfr 0x82 0x00 0x90',
              'set memory sfr 0xa8 0x84', 'set memory iram 0x3f 0xe7 0x52',
              'set memory iram 0x47 0xff 0x73', 'set memory xram 0x008f 0x10',
              'set memory xram 0x0157 0x22', 'set memory xram 0x060a 0xaa',
              'set memory xram 0x8146 0x0d 0xbf 1 0x37',
              'set memory xram 0x815d 3 2', 'set memory xram 0x8164 9',
              'set memory xram 0x81ab 0x37', 'set memory xram 0x8760 0x08 0x40')
    cases = (
        ('power mode disabled, no active MACID', '0 0x32 8 5 0x43', 0, 0x0c),
        ('power mode disabled, connected station', '0 0x32 8 5 0x43', 1, 0x0c),
        ('enable retry mode one with CPWM', '0x81 0x51 0x22 5 0x34', 0, 0),
        ('enable retry mode two with a period', '2 0x62 8 4 0x25', 1, 4),
        ('enable retry mode two with default period', '2 0x62 0 1 0x26', 1, 0x0c),
        ('enabled mode, ordinary timing selector', '1 0x30 0 0 0x19', 1, 4),
    )
    for label, parameters, active, state in cases:
        setup = (*inputs, f'set memory xram 0x9000 {parameters}',
                 f'set memory xram 0x8138 {active}', f'set memory xram 0x814e {state}')
        result = compare_calls(stock, source, rom, 0x6452, symbol('_apply_power_mode'),
                               fields, setup, label,
                               mac_reset_replies() if parameters.startswith('0 ') and not active else ())
        assert result['xram', 0x1b8][:2] == b'\x01\x01'
    print('H2C 0x20 matches stock for power mode changes, mode bits and beacon retry settings')


def check_primary_beacon_irq(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x19, 2), ('iram', 0x1d, 2),
              ('iram', 0x3d, 8), ('iram', 0x4e, 1), ('iram', 0x85, 1),
              ('xram', 0x130, 12), ('xram', 0x154, 4), ('xram', 0x198, 1),
              ('xram', 0x1c4, 2), ('xram', 0x553, 1), ('xram', 0x5fc, 1),
              ('xram', 0x803c, 1), ('xram', 0x809d, 15),
              ('xram', 0x8133, 2), ('xram', 0x8141, 16), ('xram', 0x8162, 4),
              ('xram', 0x8196, 12), ('xram', 0x81af, 3), ('xram', 0x81bd, 1),
              ('xram', 0x8264, 15), ('xram', 0x829d, 1), ('xram', 0x82ab, 1),
              ('xram', 0x82b0, 1))
    inputs = ('set memory iram 0x20 1', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x3f 7', 'set memory iram 0x85 0x21',
              'set memory xram 0x0560 0x56 0x12 0xf0 0xa9',
              'set memory xram 0x0154 1 2 3 4', 'set memory xram 0x0553 0x10',
              'set memory xram 0x05fc 0xff', 'set memory xram 0x8153 0x2a 3',
              'set memory xram 0x8164 0x17', 'set memory xram 0x814e 0x0c',
              'set memory xram 0x013b 0x10', 'set memory xram 0x8162 0xff',
              'set memory xram 0x82ab 0x7f', 'set memory xram 0x81b1 0x31',
              'set memory xram 0x8042 1', 'set memory xram 0x82b0 200')
    cases = (
        ('timer while disabled', 2, 0, 0, 0, 0, 0, 0),
        ('timer with station window', 2, 1, 1, 0x88, 1, 0, 0),
        ('timer with USB template watchdog', 2, 0, 0, 0, 0, 0x23, 0),
        ('receive and complete port one TSF reset', 1, 0, 0, 0, 0, 0, 1),
        ('receive, reopen window and queue notification', 1, 1, 0, 0, 2, 0, 0),
        ('receive with TBTT media gate', 1, 1, 1, 0, 2, 0, 0),
        ('receive, reset reserved template', 1, 0, 0, 0, 0, 3, 0),
    )
    for label, pending, mode, media, flags, notify, template, tsf in cases:
        setup = (*inputs, f'set memory xram 0x0134 0 0 {pending} 0',
                 f'set memory xram 0x8141 {media}', f'set memory xram 0x8147 {flags} {notify}',
                 f'set memory xram 0x81af {template}', f'set memory xram 0x814b {mode}',
                 f'set memory xram 0x81bd {tsf}', f'set memory xram 0x8138 {int(bool(mode))}')
        state = compare_calls(stock, source, rom, 0x13, 0x13, fields, setup, label,
                              mac_reset_replies() if pending == 1 and template else ())
        assert state['xram', 0x1c4] == b'\xbf\x46'
        if tsf:
            assert state['xram', 0x553] == b'\x12' and state['xram', 0x5fc] == b'\x00'
        if pending == 1 and notify:
            assert state['xram', 0x809d][0] == 0x1e, 'no beacon notification in the C2H ring'
    print('Primary ROM IRQ matches stock for beacon receive, timer reload, TSF reset and notifications')


def check_beacon_window_irqs(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x19, 2), ('iram', 0x1d, 2),
              ('xram', 0x134, 12), ('xram', 0x154, 8), ('xram', 0x1b8, 4), ('xram', 0x1c4, 2),
              ('xram', 0x522, 6), ('xram', 0x692, 1), ('xram', 0x8145, 11), ('xram', 0x82ae, 1))
    inputs = ('set memory iram 0x20 3', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x3f 0x58', 'set memory iram 0x45 4',
              'set memory xram 0x81a9 0x61 0x27', 'set memory xram 0x814d 2 4',
              'set memory xram 0x0154 1 2 3 4 5 6 7 8')
    cases = (
        ('timeout reloads timer one', 0x13, 8, 1, 1, 0, 0, 0, 4),
        ('timeout blocked by pending window', 0x13, 8, 1, 1, 0x10, 0, 0, 4),
        ('timeout with no active station', 0x13, 8, 1, 0, 0, 0, 0, 4),
        ('timeout-clear retries transition', 0x13, 0x10, 1, 1, 2, 4, 0, 2),
        ('timeout-clear honors inhibitor', 0x13, 0x10, 1, 1, 3, 4, 0, 4),
        ('power release retries transition', 0x13, 0x40, 1, 1, 1, 0, 0, 2),
        ('power release honors another inhibitor', 0x13, 0x40, 1, 1, 3, 0, 0, 4),
        ('beacon window arms second timer', 0x4b, 4, 1, 1, 0, 8, 2, 4),
        ('beacon window reapplies pending state', 0x4b, 4, 1, 1, 0, 8, 0, 2),
        ('beacon window while power mode is off', 0x4b, 4, 0, 0, 0, 8, 2, 4),
    )
    for label, vector, status, mode, active, inhibit, flags, notice, state in cases:
        irq = (f'set memory xram 0x0134 0 0 {status} 0' if vector == 0x13
               else f'set memory xram 0x013c {status} 0 0 0')
        setup = (*inputs, irq, f'set memory xram 0x8146 {flags}', f'set memory xram 0x814f {inhibit}',
                 f'set memory xram 0x0692 {notice}', f'set memory xram 0x814b {mode}',
                 f'set memory xram 0x8138 {active}')
        actual = compare_calls(stock, source, rom, vector, vector, fields, setup, label)
        assert actual['xram', 0x8145][9] == state, f'{label}: wrong station state'
        if label == 'timeout reloads timer one':
            assert actual['xram', 0x154][:4] == b'\x20\x0c\x00\x05'
        elif label == 'beacon window arms second timer':
            assert actual['xram', 0x154][4:] == b'\x60\x02\x00\x05'
    print('Beacon timeout, power release and second timer routes match stock')


def check_beacon_power_irqs(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1),
              ('iram', 0x19, 2), ('iram', 0x1d, 2), ('iram', 0x3d, 4),
              ('xram', 0x130, 16), ('xram', 0x154, 8), ('xram', 0x1b8, 4),
              ('xram', 0x1c2, 4), ('xram', 0x41c, 4), ('xram', 0x425, 1),
              ('xram', 0x522, 6), ('xram', 0x558, 1), ('xram', 0x8145, 16),
              ('xram', 0x8155, 16), ('xram', 0x81af, 4), ('xram', 0x8289, 5),
              ('xram', 0x8292, 4), ('xram', 0x829d, 1), ('xram', 0xfc8e, 16),
              ('xram', 0xfd10, 1))
    inputs = ('set memory iram 0x20 3', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x3f 0x22', 'set memory iram 0x45 2',
              'set memory xram 0x81a7 3 2 0x19 0x56', 'set memory xram 0x81b1 0x18 0x21',
              'set memory xram 0x814d 0x0c 0x0c', 'set memory xram 0x815d 1 4',
              'set memory xram 0x8045 0x65 0x65', 'fill xram 0xfc80 0xfca7 0xc5')
    cases = (
        ('PS-Poll requested', 0x13, 1, 1, 1, 0, 0, 0, 0, ()),
        ('PS-Poll management queue busy', 0x13, 1, 1, 1, 0, 0, 0, 1, ()),
        ('receive beacon window rearmed', 0x13, 1, 1, 2, 0, 0, 0, 0, ()),
        ('watchdog clears beacon inhibitor', 0x4b, 1, 1, 0, 4, 0, 0, 0, ()),
        ('watchdog retries below the threshold', 0x4b, 1, 1, 0, 0, 0, 1, 0, ()),
        ('watchdog expands the station window', 0x4b, 1, 1, 0, 0, 0x4c, 2, 0, ()),
        ('watchdog retries with receive window', 0x4b, 1, 1, 2, 0, 4, 2, 0, ()),
        ('watchdog retries with station inactive', 0x4b, 0, 1, 2, 0, 4, 2, 0, ()),
        ('template watchdog restores MAC', 0x4b, 0, 0, 0, 0, 0, 0, 3, mac_reset_replies()),
        ('template watchdog quiesces MAC', 0x4b, 0, 0, 0, 0, 0, 0, 0x11, mac_quiesce_replies()),
        ('template watchdog changes receive timing', 0x4b, 0, 0, 0, 0, 0, 0, 0x13, ()),
    )
    for label, vector, active, mode, option, flags, state, retries, extra, replies in cases:
        primary = vector == 0x13
        setup = (
            *inputs, f'set memory xram 0x8138 {active}', f'set memory xram 0x814b {mode}',
            f'set memory xram 0x8146 {flags} {state} 0 {option}',
            f'set memory xram 0x8154 {retries}', 'set memory xram 0x814f 0x12',
            f'set memory xram 0x041d {extra if primary else 0}',
            f'set memory xram 0x81af {0 if primary else extra}',
            'set memory xram 0x0136 0x20' if primary else 'set memory xram 0x013c 2',
        )
        actual = compare_calls(stock, source, rom, vector, vector, fields, setup, label, replies)
        assert actual['xram', 0x1c2][2:] == (b'\xbf\x46' if primary else b'\xf7\x47')
        if label == 'PS-Poll requested':
            assert actual['xram', 0x41c][3] == 0x20
        if label == 'watchdog expands the station window':
            assert actual['xram', 0x8155][8] == 2
    print('Primary PS-Poll and extended beacon watchdog match stock timer, MAC and retry behavior')


def check_beacon_tracking(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x3d, 12), ('iram', 0x4e, 1),
              ('xram', 0x130, 16), ('xram', 0x154, 8), ('xram', 0x1c4, 2), ('xram', 0x41c, 4),
              ('xram', 0x425, 1), ('xram', 0x558, 1), ('xram', 0x573, 1),
              ('xram', 0x8141, 16), ('xram', 0x8151, 16), ('xram', 0x8161, 16),
              ('xram', 0x8171, 16), ('xram', 0x8181, 16), ('xram', 0x8191, 5),
              ('xram', 0x819a, 8), ('xram', 0x81bf, 5), ('xram', 0x8292, 4),
              ('xram', 0x829d, 4), ('xram', 0x82af, 1), ('xram', 0xfc8e, 16))
    inputs = ('set memory iram 0x20 1', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x3f 7', 'set memory xram 0x0136 4',
              'set memory xram 0x0560 0x00 0x20 0x42 0xa9',
              'set memory xram 0x0573 7', 'set memory xram 0x8151 3 3',
              'set memory xram 0x8154 3 1', 'set memory xram 0x8158 5',
              'set memory xram 0x8163 2', 'set memory xram 0x819e 0xa9 0x42 0x18 0',
              'set memory xram 0x8045 0x65 0x65 0x65', 'set memory xram 0x814d 0x0c 0x0c 0x13',
              'set memory xram 0x81a2 2 3', 'set memory xram 0x81a9 0x2a',
              'fill xram 0xfc80 0xfca7 0xc5')
    cases = (
        ('timing outside power mode', 0, 0, 0, 0, 0, 0, 2, 2, ()),
        ('timing without active station', 0, 0, 1, 0, 0, 0, 2, 2, ()),
        ('timing updates sample histogram', 0, 1, 1, 0, 0, 0, 2, 2, ()),
        ('timing applies sample histogram', 0, 1, 1, 0, 0, 0, 3, 2,
         ('set memory xram 0x8161 3', 'set memory xram 0x8174 2',
          'set memory xram 0x8179 1')),
        ('timing rearms on multicast', 0, 1, 1, 0, 0, 0x80, 2, 2, ()),
        ('timing rearms on buffered unicast', 0, 1, 1, 0, 2, 0x40, 2, 2, ()),
        ('timing changes DTIM interrupt masks', 0, 1, 1, 8, 0x10, 0, 2, 2, ()),
        ('timing clears DTIM interrupt masks', 0, 1, 1, 0x4c, 0x10, 0, 2, 5, ()),
        ('P2P sends PS-Poll on buffered unicast', 1, 1, 1, 0, 1, 0x40, 2, 2, ()),
        ('P2P sends QoS null on buffered unicast', 1, 1, 2, 0, 1, 0xc0, 2, 2,
         ('set memory xram 0x8146 2',)),
        ('P2P discovery gates beacon timing', 0x41, 1, 1, 0, 1, 0, 2, 2,
         ('set memory xram 0x8145 2',)),
        ('timing discards backwards TSF', 0, 1, 1, 0, 0, 0, 2, 2,
         ('set memory xram 0x819e 0xa9 0x42 0x29 0',)),
    )
    for label, p2p, active, mode, state, option, traffic, limit, period, options in cases:
        setup = (
            *inputs, f'set memory xram 0x8141 {p2p}', f'set memory xram 0x8138 {active}',
            f'set memory xram 0x814b {mode}', f'set memory xram 0x8147 {state} 0 {option}',
            f'set memory xram 0x06a9 {traffic} 2 {period}',
            f'set memory xram 0x81a4 0 {limit} 1', *options,
        )
        actual = compare_calls(stock, source, rom, 0x13, 0x13, fields, setup, label)
        assert actual['xram', 0x1c4] == b'\xbf\x46'
        if label == 'timing updates sample histogram':
            assert actual['xram', 0x8161][0] == 1
        if label == 'timing applies sample histogram':
            assert actual['xram', 0x829d][0] == 3 and not actual['xram', 0x8161][0]
            assert actual['xram', 0x81bf][3:] == bytes((11, 11))
    print('Primary beacon timing matches stock TSF histogram, DTIM, TIM and QoS null behavior')


def check_template_commands(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x3f, 2), ('iram', 0x48, 1),
              ('xram', 0x100, 2), ('xram', 0x130, 16), ('xram', 0x157, 1), ('xram', 0x522, 1),
              ('xram', 0x558, 1), ('xram', 0x573, 1), ('xram', 0x8040, 1),
              ('xram', 0x8145, 11), ('xram', 0x8153, 16), ('xram', 0x81af, 12),
              ('xram', 0x823b, 3), ('xram', 0x8283, 6), ('xram', 0x8296, 8))
    inputs = ('set memory iram 1 0x00 0x90 0x01', 'set memory sfr 0x82 0x00 0x90',
              'set memory sfr 0xa8 0x84', 'set memory iram 0x3f 0xe7 0x52',
              'set memory iram 0x48 0x72', 'set memory xram 0x0157 0x22',
              'set memory xram 0x0554 120 0 90', 'set memory xram 0x8145 0x0c 1 2 0',
              'set memory xram 0x815d 3 2', 'set memory xram 0x8164 9',
              'set memory xram 0x81af 0x80', 'set memory xram 0x8760 0x08 0x40')
    cases = (
        ('template with multiple BSSIDs and power mode', 0x65d7, '_configure_beacon_template',
         '0x17 14 0', 3, (0xf7, 76, 14), ()),
        ('template with single BSSID timing', 0x65d7, '_configure_beacon_template',
         '9 11 0', 0, (0x99, 21, 2), ()),
        ('template with wrapped single BSSID offset', 0x65d7, '_configure_beacon_template',
         '1 123 0', 0, (0xb1, 50, 24), ()),
        ('template disabled', 0x65d7, '_configure_beacon_template',
         '0 12 0', 0, (0xa0, 21, 2), mac_reset_replies()),
        ('timed template enabled', 0x6bdb, '_configure_template_schedule',
         '3 6 7', 0, (3, 6, 7, 5), mac_quiesce_replies()),
        ('timed template enabled without a timer', 0x6bdb, '_configure_template_schedule',
         '1 2 0', 0, (1, 2, 0, 1), mac_quiesce_replies()),
        ('timed template disabled', 0x6bdb, '_configure_template_schedule',
         '0 2 0', 0, (0, 2, 0, 1), mac_reset_replies()),
    )
    for label, call, handler, parameters, mbid, expected, checkpoints in cases:
        setup = (*inputs, f'set memory xram 0x9000 {parameters}', f'set memory xram 0x0552 {mbid}')
        actual = compare_calls(stock, source, rom, call, symbol(handler), fields, setup, label, checkpoints)
        if call == 0x65d7:
            config = actual['xram', 0x81af]
            assert (config[0], config[2], config[3]) == expected, f'{label}: wrong template timing'
        else:
            assert actual['xram', 0x81af][8:12] == bytes(expected), f'{label}: wrong template schedule'
    print('H2C 0x26 and 0x27 template configuration match stock')


def check_template_timer_irq(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x3f, 2), ('iram', 0x48, 1),
              ('iram', 0x4c, 1), ('iram', 0x85, 1), ('xram', 0x100, 2),
              ('xram', 0x130, 16), ('xram', 0x154, 4), ('xram', 0x1c4, 2),
              ('xram', 0x573, 1), ('xram', 0x803c, 1), ('xram', 0x809d, 15),
              ('xram', 0x8133, 2), ('xram', 0x8145, 11), ('xram', 0x8151, 4),
              ('xram', 0x8164, 1), ('xram', 0x819e, 4), ('xram', 0x81b7, 4),
              ('xram', 0x81c4, 1), ('xram', 0x8760, 2))
    inputs = ('set memory iram 0x20 2', 'set memory sfr 0xa8 0x84',
              'set memory iram 0x85 0x21', 'set memory iram 0x48 0x70',
              'set memory xram 0x013c 0 0 0 0x10', 'set memory xram 0x0560 0x56 0x12 0xf0 0xa9',
              'set memory xram 0x8148 2', 'set memory xram 0x814e 0x0c',
              'set memory xram 0x8151 0x18 0xff 0x12 2', 'set memory xram 0x8760 0x08 0x40')
    cases = (
        ('template IRQ with schedule disabled', 0, 0, 0, (), 0),
        ('template IRQ counts down', 1, 1, 2, mac_quiesce_replies(), 1),
        ('template IRQ restores MAC after countdown', 1, 1, 0, mac_reset_replies(), 4),
    )
    for label, schedule, mode, count, checkpoints, remainder in cases:
        setup = (*inputs, f'set memory xram 0x81b7 {schedule} 5 7 {count}',
                 f'set memory xram 0x814b {mode}', f'set memory xram 0x8138 {mode}')
        actual = compare_calls(stock, source, rom, 0x4b, 0x4b, fields, setup, label, checkpoints)
        assert actual['xram', 0x1c4] == b'\xf7\x47'
        assert actual['xram', 0x809d][:3] == b'\x1e\x00\x01'
        assert actual['xram', 0x81b7][3] == remainder
    print('Extended template timer matches stock through reporting, countdown and MAC restoration')


def check_controller_events(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x1a0, 16),
              ('xram', 0x1cb, 1), ('xram', 0x803c, 1), ('xram', 0x809d, 15),
              ('xram', 0x8124, 15), ('xram', 0x8133, 2),
              ('xram', 0x8237, 3), ('xram', 0x828e, 4), ('xram', 0x82a6, 1))
    event = '0x12 0 0x11 0x22 0x33 0x44 0x55 0 0 0 0 0 0 0 5'
    cases = (
        ('empty', 0, 0, 0, 0, 0),
        ('host busy', 0, 1, 0xff, 0, 0xff),
        ('send one event', 0, 2, 0, 1, 0xff),
        ('ring wraps', 9, 1, 0, 0, 0xff),
    )
    for label, read, write, busy, expected_read, expected_flag in cases:
        inputs = ('set memory sfr 0xa8 0x84',
                  f'set memory xram 0x809d {event}', f'set memory xram 0x8124 {event}',
                  f'set memory xram 0x8133 {read} {write}', f'set memory xram 0x01af {busy}',
                  'set memory xram 0x82a6 0xfe')
        state = compare_calls(stock, source, rom, 0x69af, symbol('_flush_controller_event'),
                              fields, inputs, label)
        assert state['xram', 0x8133][0] == expected_read, f'{label}: wrong event dequeue index'
        assert state['xram', 0x1a0][15] == expected_flag, f'{label}: wrong host flag'
        if not busy and read != write:
            assert state['xram', 0x1a0][:7] == bytes.fromhex('12 fe 11 22 33 44 55')
            assert state['xram', 0x1cb] == b'\x80'
    print('C2H event publication matches stock for empty, busy, pending and wrapped queues')


def check_event_mailbox_bound(source, rom):
    event = '0x12 0 1 2 3 4 5 6 7 8 9 10 11 12 0xff'
    inputs = ('fill xram 0 0xffff 0', 'set memory sfr 0x81 0xc1',
              'set memory xram 0x8133 0 1', f'set memory xram 0x809d {event}',
              'set memory xram 0x01b0 0x5a')
    state = snapshot(rom, source, CALL_SITE + 3, (('xram', 0x1a0, 16), ('xram', 0x1b0, 1)),
                     call=symbol('_flush_controller_event'), setup=inputs)
    assert state['xram', 0x1a0][14:] == b'\x0c\xff', 'event length did not stay within mailbox'
    assert state['xram', 0x1b0] == b'\x5a', 'event wrote outside the mailbox'


def check_idle_transition(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x51, 1),
              ('xram', 8, 1), ('xram', 0x26, 1), ('xram', 0x90, 4), ('xram', 0x109, 1),
              ('xram', 0x12f, 1), ('xram', 0x1b8, 2), ('xram', 0x1c0, 1),
              ('xram', 0x1c4, 3), ('xram', 0x1e5, 1), ('xram', 0x81d3, 3))
    cases = (
        ('idle disabled', 0, 0, 0, 0, 0, 2, False, 0x55, 0),
        ('station timing blocks idle', 1, 3, 1, 0, 0, 2, False, 0x55, 0),
        ('requested mode blocks idle', 1, 0, 0, 2, 0, 2, False, 0x55, 0),
        ('RX DMA busy', 1, 0, 0, 0, 1, 2, False, 1, 0),
        ('TX queue occupied', 1, 0, 0, 0, 2, 2, False, 0x10, 0),
        ('RX DMA not idle', 1, 0, 0, 0, 0, 8, False, 4, 0),
        ('idle wake completes', 1, 3, 2, 8, 0, 2, True, 0, 0),
        ('debug interrupt ends wake poll', 1, 0, 0, 0, 0, 2, True, 0, 51),
    )
    for label, enable, media, detail, mode, busy, status, enters, reason, polls in cases:
        setup = (
            'fill xram 0 0xffff 0', 'set memory sfr 0x81 0xc1', 'set memory sfr 0xa8 0x84',
            'set memory xram 0x0008 6', 'set memory xram 0x0026 7',
            'set memory xram 0x0090 0x80', 'set memory xram 0x0100 0x3f',
            'set memory xram 0x0109 0x80', 'set memory xram 0x012f 0x80',
            'set memory xram 0x01b8 0x55 0x66', 'set memory xram 0x01e5 0x7f',
            f'set memory xram 0x0286 {status} {int(busy == 1)}',
            f'set memory xram 0x0296 {int(busy == 2)}',
            f'set memory xram 0x8141 {media} 0 0 {detail} 0 {enable}',
            f'set memory xram 0x814c 1 0 {mode}', 'set memory xram 0x8156 0x40',
        )
        hardware = ('set memory xram 0x0090 0x80',
                    f'set memory xram 0x0109 {0x80 if polls else 0}',
                    f'set memory xram 0x01c6 {int(bool(polls))}')
        expected = snapshot(rom, stock, CALL_SITE + 3, fields,
                            ((0x76fd, hardware),) if enters else (),
                            call=0x61ad, setup=setup)
        actual = snapshot(rom, source, CALL_SITE + 3, fields,
                          ((symbol('_await_idle_power_request'), hardware),) if enters else (),
                          call=symbol('_service_idle_transition'), setup=setup)
        check_matching(label, expected, actual)
        assert actual['xram', 0x1b8][0] == reason, f'{label}: wrong idle result'
        assert actual['xram', 0x1e5][0] == (0x80 if enters else 0x7f)
        assert actual['xram', 0x81d3][1:] == polls.to_bytes(2, 'big')
    print('Maintenance idle logic matches stock gating, controller wake and debug exits')


def check_p2p_offload(stock, source, rom):
    fields = (('sfr', 0xa8, 1), ('iram', 0x10, 7), ('iram', 0x3d, 1),
              ('iram', 0x47, 1), ('iram', 0x54, 7), ('xram', 0x130, 8),
              ('xram', 0x13a, 1), ('xram', 0x522, 6), ('xram', 0x540, 4),
              ('xram', 0x8141, 15), ('xram', 0x8770, 6))
    cases = (
        ('owner with open TBTT', 3, 0, 0x0c, 0x80, (), 1),
        ('owner enters NoA', 0x3f, 0, 0x0c, 0, mac_quiesce_replies(), 2),
        ('owner enters discovery', 0x43, 0, 0x0c, 0, (), 4),
        ('owner leaves discovery', 2, 4, 0x0c, 0, (), 0),
        ('client advertises CTWindow and NoA', 0x1d, 0, 0x0c, 0, (), 0),
        ('client already discovering', 0x5d, 0, 2, 0, (), 0),
        ('client disables offload', 0, 0, 0x0c, 0, (), 0),
    )
    for label, flags, owner_state, client_state, tbtt, replies, target in cases:
        setup = (
            'set memory sfr 0xa8 0x84', 'set memory sfr 0x82 0x00 0x90',
            'set memory iram 1 0x00 0x90 0x01',
            'set memory iram 0x3d 0xbf', 'set memory iram 0x47 0x80',
            'set memory xram 0x0527 0x80',
            f'set memory xram 0x0543 {tbtt}',
            f'set memory xram 0x8141 0 0xa3 0x21 {owner_state} {client_state}',
            'set memory xram 0x814d 0x0c 0x0c', f'set memory xram 0x9000 {flags}',
        )
        actual = compare_calls(stock, source, rom, 0x5235, symbol('_configure_p2p_offload'),
                               fields, setup, label, replies)
        assert actual['xram', 0x8141][3] == target, f'{label}: wrong owner state'
        assert actual['xram', 0x540][0] == (0x22 if flags & 1 else 0)
    print('P2P offload matches stock on owner, client, NoA and discovery commands')


def check_p2p_interrupts(stock, source, rom):
    fields = (('sfr', 0x81, 3), ('sfr', 0xa8, 1), ('iram', 0x49, 4),
              ('xram', 0x13c, 4), ('xram', 0x157, 1), ('xram', 0x1b8, 4),
              ('xram', 0x1c4, 2), ('xram', 0x522, 6), ('xram', 0x8141, 15),
              ('xram', 0x8154, 1), ('xram', 0x82ae, 1))
    cases = (
        ('disabled window', 3, 0, 0, 0x0c, 0x0c, 0, 0, (), 0x0c),
        ('owner opens window', 1, 3, 2, 0x0c, 0x0c, 0x80, 0, mac_reset_replies(), 0x0c),
        ('owner discovery ignores window', 3, 0x43, 4, 0x0c, 0x0c, 0, 0, (), 0x0c),
        ('client discovery at window start', 1, 0x41, 0, 4, 4, 0, 0, (), 2),
        ('client wakes at window start', 1, 1, 0, 8, 8, 0, 0, mac_reset_replies(), 0x0c),
        ('client sleeps at window end', 2, 1, 0, 0x0c, 0x0c, 0, 4, mac_quiesce_replies(), 8),
        ('client counts window end', 2, 1, 0, 4, 4, 0, 0, (), 4),
    )
    for label, irq, flags, owner, client, current, tbtt, timing, replies, target in cases:
        setup = (
            'set memory iram 0x20 2', 'set memory sfr 0xa8 0x84',
            'set memory iram 0x47 3', f'set memory xram 0x013c 0 0 {irq}',
            'set memory xram 0x0157 0x81', f'set memory xram 0x0543 {tbtt}',
            'set memory xram 0x8138 1', 'set memory xram 0x814f 0xff',
            f'set memory xram 0x8141 {flags} 0 0 {owner} {client} {timing} 4',
            f'set memory xram 0x814e {current}',
        )
        actual = compare_calls(stock, source, rom, 0x4b, 0x4b, fields, setup, label, replies)
        assert actual['xram', 0x8141][4] == target, f'{label}: wrong client state'
        if label == 'client counts window end':
            assert actual['xram', 0x8154] == b'\x01'
            assert actual['xram', 0x8141][6] == 0

    fields = (('iram', 0x41, 4), ('xram', 0x134, 4), ('xram', 0x1ba, 2),
              ('xram', 0x1c4, 2), ('xram', 0x522, 6), ('xram', 0x8141, 15))
    for label, flags, tbtt, mode, target in (
        ('TX queue while P2P window is open', 1, 0x80, 1, 0x0c),
        ('TX queue while P2P window is closed', 1, 0, 1, 4),
        ('TX queue outside P2P offload', 0, 0, 1, 0x0c),
        ('TX queue outside station power mode', 0, 0, 0, 4),
    ):
        setup = ('set memory iram 0x20 1', 'set memory sfr 0xa8 0x84',
                 'set memory iram 0x40 2', 'set memory xram 0x0134 0 0 0 2',
                 f'set memory xram 0x0543 {tbtt}', f'set memory xram 0x8141 {flags}',
                 f'set memory xram 0x8145 4 0 0 0 1 0 {mode} 0 0x0c 4')
        actual = compare_calls(stock, source, rom, 0x13, 0x13, fields, setup, label)
        assert actual['xram', 0x1c4] == b'\xbf\x46'
        assert actual['xram', 0x8141][13] == target, f'{label}: wrong power state'
    print('Primary TX queue and extended P2P window interrupts match stock')


def check_host_worker(stock, source, rom):
    fields = (('iram', 0x0c, 1), ('iram', 0x81, 5), ('sfr', 0x81, 1),
              ('sfr', 0xa8, 1), ('iram', 0x41, 4), ('xram', 0x1a0, 16),
              ('xram', 0x1b8, 2), ('xram', 0x1c0, 6), ('xram', 0x803c, 2), ('xram', 0x804b, 8),
              ('xram', 0x809b, 2), ('xram', 0x8133, 5), ('xram', 0x8138, 9),
              ('xram', 0x8141, 15),
              ('xram', 0x81b7, 4), ('xram', 0x81d0, 3), ('xram', 0x8236, 5), ('xram', 0x82a5, 5))

    def run(payload, task_one, analog, stop, mail, replies=()):
        # Enter the primary IRQ through factory ROM. After it returns, model
        # the write-one-to-clear mailbox ack and let task one yield for real.
        bridge = bytes.fromhex('12 00 13 02') + task_one.to_bytes(2, 'big')
        mailbox = ('set memory xram 0x0134 0x10 0 0 0', 'set memory xram 0x01cc 1',
                   f'set memory xram 0x01d0 {mail}', 'set memory xram 0x01f0 0 0 0 0',
                   f'pc {CALL_SITE:#x}')
        checkpoints = (fuse_response(0xff), (analog, ('set memory xram 0x0198 0x11',)),
                       (task_one, mailbox), (CALL_SITE + 3, ('set memory xram 0x01cc 0',)),
                       *replies)
        return snapshot(rom, payload, stop, fields, checkpoints, extra_code=((CALL_SITE, bridge),))

    cases = (
        ('associate via host worker', '0x01 0x11 0 0', ()),
        ('eFuse request and C2H through both queues', '0x12 1 0 0',
         tuple(fuse_response(value) for value in (1, 2, 3, 4, 5))),
        ('station power mode via host worker', '0x20 1 0x31 2', ()),
        ('enable P2P owner discovery via host worker', '0x24 0x43 0 0', ()),
        ('disable P2P client offload via host worker', '0x24 0 0 0', ()),
        ('template schedule via host worker', '0x27 3 6 7', mac_quiesce_replies()),
        ('unknown command telemetry', '0xfe 0 0 0', ()),
    )
    source_task_one = symbol('_run_maintenance_worker')
    source_analog = symbol('_finish_firmware_startup')
    for label, mail, replies in cases:
        expected = run(stock, 0x611e, 0x7485, 0x6166, mail, replies)
        actual = run(source, source_task_one, source_analog, symbol('_maintenance_resumed'), mail, replies)
        check_matching(label, expected, actual)
        assert actual['xram', 0x809b] == b'\x01\x01', f'{label}: mailbox did not drain'
        assert actual['iram', 0x0c] == b'\x01', f'{label}: worker did not yield'
        assert actual['xram', 0x803c] == b'\x00\x00', f'{label}: work flags remained set'
        if mail.startswith('0x01'):
            assert actual['xram', 0x8138][0] == 1
        if mail.startswith('0x12'):
            assert actual['xram', 0x1a0][:7] == bytes.fromhex('12 00 01 02 03 04 05')
        if mail.startswith('0x20'):
            assert actual['xram', 0x8141][10] == 1
        if mail.startswith('0x24 0x43'):
            assert actual['xram', 0x8141][:5] == bytes.fromhex('43 00 00 04 0c')
        elif mail.startswith('0x24'):
            assert actual['xram', 0x8141][:5] == bytes.fromhex('00 00 00 00 0c')
        if mail.startswith('0x27'):
            assert actual['xram', 0x81b7] == b'\x03\x06\x07\x05'
        if mail.startswith('0xfe'):
            assert actual['xram', 0x1c0][2] == 0xfe

    print('ROM IRQ and workers agree with stock for media, eFuse replies, power, P2P and templates')


def check_init_offload(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x51, 3),
              ('xram', 0x88, 1), ('xram', 0x106, 1), ('xram', 0x1c4, 2),
              ('xram', 0x173, 4), ('xram', 0x1d8, 4), ('xram', 0x424, 2), ('xram', 0x81d3, 1),
              ('xram', 0x8235, 1), ('xram', 0x8255, 15), ('xram', 0x8273, 16),
              ('xram', 0x85b9, 8), ('xram', 0x875f, 1), ('xram', 0x8760, 16), ('xram', 0xfd10, 1),
              ('xram', 0xff00, 16), ('xram', 0xff10, 8), ('xram', 0xff24, 6),
              ('xram', 0xff18, 12), ('xram', 0xff2a, 8), ('xram', 0xff32, 9))
    command_done = (0x321e, ('set memory xram 0x00f0 0',))
    read, ack_gateway = mac_reset_replies()[:2]
    pin_read = (0x2cb0, ('set memory xram 0x1eb 0', 'set memory xram 0x1ec 0 1 0 0'))
    llt_done = (0x2e15, ('set memory xram 0x1e3 0',))
    page_head = bytes.fromhex('04 00 00 00') * 23 + bytes.fromhex('08 04 73 01')
    common = ('set memory sfr 0xa8 0x84', 'set memory sfr 0xa0 0xff',
              'set memory xram 0x0173 0x31 0x32 0x33 0x34',
              'set memory xram 0x0106 0x69', 'set memory xram 0x01d8 0x15 0x16 0x17 0x18')
    cases = (
        ('offload mode off', 0, 0, (), (), 0),
        ('LLT initialization', 0x80, 1, ('set memory xram 0x0209 0x35',),
         (llt_done,) * 176 + (command_done,), 0),
        ('LLT request clears its latched error', 0x80, 0x31, (), (command_done,), 0x20),
        ('I/O mailbox drains in priority order', 0x80, 0x33, (), ((0x321e, ()), command_done), 0x20),
        ('eFuse request with latched error', 0x80, 0x22, (), (command_done,), 0x20),
        ('eFuse read times out', 0x80, 2, (), ((0x2b5b, ()), command_done), 0x20),
        ('eFuse read finds the end of the map', 0x80, 2, (), (fuse_response(0xff), command_done), 0),
        ('eFuse patch request with latched error', 0x80, 0x44, (), (command_done,), 0x40),
        ('I/O request with latched error', 0x80, 0x88, (), (command_done,), 0x80),
        ('I/O record has invalid length', 0x80, 8, ('set memory xram 0xfc20 5',),
         (command_done,), 0x80),
        ('I/O record immediately terminates', 0x80, 8,
         ('set memory xram 0xfc20 4 0xff 0xff 0xff',), (command_done,), 0),
        ('I/O delay and masked word write', 0x80, 8,
         ('set memory xram 0x0209 3',
          'set memory xram 0xfca0 4 0x10 2 0 12 5 0x73 1 0xa9 0x5c 0 0 0xf0 0x0f 0 0 4 0xff 0xff 0xff'),
         (command_done,), 0),
        ('I/O page-zero byte write', 0x80, 8,
         ('set memory xram 0xfc20 8 4 0x38 0 0x53 0 0 0 4 0xff 0xff 0xff',),
         ((0x321e, ()), command_done), 0),
        ('I/O record crosses the TX page window', 0x80, 8,
         ('set memory xram 0x0209 3',
          'set memory xram 0xfca0 ' + ' '.join(f'{value:#x}' for value in page_head),
          'set memory xram 0xfc00 0xa6 0 0 0 4 0xff 0xff 0xff'),
         (command_done,), 0),
        ('I/O masked indirect dword write', 0x80, 8,
         ('set memory xram 0xfc20 12 6 0x24 8 0x12 0x34 0x56 0x78 0xf0 0xf0 0x0f 0x0f 4 0xff 0xff 0xff',),
         (*mac_reset_replies()[:2], command_done), 0),
        ('I/O radio register write', 0x80, 8,
         ('set memory xram 0xfc20 8 7 3 0 0x7f 0x18 0x0f 0 4 0xff 0xff 0xff',),
         (mac_reset_replies()[1], command_done), 0),
        ('I/O masked radio register write', 0x80, 8,
         ('set memory xram 0xfc20 12 7 0x7f 0 0x7f 0x18 0x0f 0 0xf0 0x0f 0 0 4 0xff 0xff 0xff',),
         (read, ack_gateway, ack_gateway, ack_gateway, pin_read, read, ack_gateway, command_done), 0),
    )
    for label, mode, request, extra, replies, ack in cases:
        setup = (*common, f'set memory xram 0x00f0 {mode}', f'set memory xram 0x0088 {request}',
                 *extra)
        actual = compare_calls(stock, source, rom, 0x72ca, symbol('_run_init_offload'),
                               fields, setup, label, replies)
        assert actual['xram', 0x88] == bytes((ack,)), f'{label}: wrong acknowledgment'
        if label == 'I/O delay and masked word write':
            assert actual['xram', 0x173] == bytes.fromhex('a1 3c 33 34')
        if label == 'LLT initialization':
            assert actual['xram', 0x424] == bytes.fromhex('35 35')
        if label == 'I/O record crosses the TX page window':
            assert actual['xram', 0x173][0] == 0xa6 and actual['xram', 0xfd10] == b'\x02'
    print('Initialization offload matches stock replies, delays, and direct, indirect and RF register records')


def check_efuse_io_patch(stock, source, rom):
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('xram', 0x88, 1),
              ('xram', 0xe0, 16), ('xram', 0x173, 4), ('xram', 0x81d4, 16),
              ('xram', 0x81e4, 16), ('xram', 0x81f4, 16), ('xram', 0x8235, 1),
              ('xram', 0x8273, 16), ('xram', 0x8594, 16), ('xram', 0x85bb, 4))
    inputs = ('set memory sfr 0xa8 0x84', 'set memory sfr 0xa0 0xff',
              'set memory xram 0x00f0 0x80', 'set memory xram 0x0088 4')
    command_done = (0x321e, ('set memory xram 0x00f0 0',))
    gateway_done = (0x2cb0, ('set memory xram 0x1eb 0',))
    cases = (
        ('empty eFuse patch', '', (), b'\x00' * 4),
        ('eFuse 16-bit PHY patch', '0x00 1 0x46 7', (), b'\x00' * 4),
        ('eFuse 32-bit PHY patch', '0x11 4 0xa1 0x12 0x34 0x56', (), b'\x00' * 4),
        ('eFuse legacy PHY option', '0x20 3 7', (), b'\x00' * 4),
        ('eFuse PHY option', '0x40 3 7', (), b'\x00' * 4),
        ('eFuse RF path A patch', '0x55 3 6 7', (gateway_done,), b'\x00' * 4),
        ('eFuse RF path B patch', '0x67 3 6 7', (gateway_done,), b'\x00' * 4),
        ('eFuse byte patch', '0x91 0x73 0x42', (), bytes.fromhex('42 00 00 00')),
        ('eFuse dword patch', '0xa1 0x73 1 2 3 4', (), bytes.fromhex('01 02 03 04')),
        ('eFuse reserved opcode', '0x30 3 7', (), b'\x00' * 4),
    )
    for label, patch, replies, result in cases:
        setup = inputs
        if patch:
            data = patch.split()
            data += ['0xff'] * (8 - len(data))
            setup += ('set memory xram 0x875f 10',
                      'set memory xram 0x86df 0x0f 0x70 ' + ' '.join(data))
        actual = compare_calls(stock, source, rom, 0x72ca, symbol('_run_init_offload'), fields,
                               setup, label, (*replies, command_done))
        assert actual['xram', 0x88] == b'\x00', f'{label}: offload request remained pending'
        assert actual['xram', 0x173] == result, f'{label}: unexpected register contents'
    print('The eFuse patch decoder and PHY, RF and I/O dispatch match stock initialization behavior')


def check_init_offload_worker(stock, source, rom):
    firmware_offload = symbol('_run_maintenance_worker')
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 1),
              ('xram', 0x88, 1), ('xram', 0xf0, 1), ('xram', 0x1c4, 2),
              ('xram', 0x81d0, 4), ('xram', 0xfd10, 1))
    start = ('set memory xram 0x00f0 0x80', 'set memory xram 0x0088 8',
             'set memory xram 0xfc20 4 0xff 0xff 0xff')
    finish = (0x321e, ('set memory xram 0x00f0 0',))
    before = ('set memory xram 0x0198 0x11',)
    fuse = fuse_response(0xff)
    actual = compare(stock, source, rom, 0x6166, symbol('_maintenance_resumed'), fields,
                     'initialization offload through task one',
                     (fuse, (0x7485, before), (0x611e, start), finish),
                     source_checkpoints=(fuse, (symbol('_finish_firmware_startup'), before),
                                         (firmware_offload, start), finish))
    assert actual['xram', 0x88] == b'\x00' and actual['iram', 0x0c] == b'\x01'
    print('The maintenance worker services initialization offload and resumes the scheduler')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-only', action='store_true')
    args = parser.parse_args()
    try:
        source = check_link()
        if args.source_only:
            return
        header, stock = unpack(EUS_IMAGE.read_bytes())
        if header[4:8] != bytes.fromhex('1c000000'):
            raise ValueError(f'{EUS_IMAGE}: expected the v28.0 stock NIC firmware')
        rom = load_eus_rom(FIXTURES / 'rtl8188e-bootrom.bin')
        check_reset_and_ready(stock, source, rom)
        check_boot_efuse_failure(stock, source, rom)
        check_worker_handoff(stock, source, rom)
        check_interrupt_status(stock, source, rom)
        check_extended_runtime(stock, source, rom)
        check_transition_completion_irq(stock, source, rom)
        check_host_mailboxes(stock, source, rom)
        check_host_commands(stock, source, rom)
        check_media_status(stock, source, rom)
        check_station_transitions(stock, source, rom)
        check_station_power_templates(stock, source, rom)
        check_mac_power(stock, source, rom)
        check_h2c_power_mode(stock, source, rom)
        check_primary_beacon_irq(stock, source, rom)
        check_beacon_window_irqs(stock, source, rom)
        check_beacon_power_irqs(stock, source, rom)
        check_beacon_tracking(stock, source, rom)
        check_template_commands(stock, source, rom)
        check_template_timer_irq(stock, source, rom)
        check_controller_events(stock, source, rom)
        check_event_mailbox_bound(source, rom)
        check_idle_transition(stock, source, rom)
        check_p2p_offload(stock, source, rom)
        check_p2p_interrupts(stock, source, rom)
        check_host_worker(stock, source, rom)
        check_init_offload(stock, source, rom)
        check_efuse_io_patch(stock, source, rom)
        check_init_offload_worker(stock, source, rom)
    except (OSError, ValueError, RuntimeError, AssertionError) as error:
        parser.exit(1, f'{str(error) or "boot assertion failed"}\n')


if __name__ == '__main__':
    main()
