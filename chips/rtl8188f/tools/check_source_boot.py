#!/usr/bin/env python3
"""Compare a source-only boot image with the stock pre-scheduler state."""

import _shared  # noqa: F401
from check_slice import check_matching, snapshot
from firmware_image import CHECKSUM_SIZE, CODE_BASE, unpack
from ihxbin import linker_symbol, parse_ihx
from pack_station_image import station_image
from paths import BUILD, FIXTURES

SCHEDULER_START = 0xBB39
SOURCE_BOOT_MARKER = bytes.fromhex('a5 18 02 9a 26 03')


def check_station_startup(rom, stock, setup, image, packed_path, subversion):
    link_map = image.with_suffix('.map')
    ready = linker_symbol(link_map, '_station_after_ready')
    overlay_start = linker_symbol(link_map, 's_OSEG')
    overlay_size = linker_symbol(link_map, 'l_OSEG')
    # IDATA 0x0c and 0x0d are the active task and the queued work mask.
    assert not set(range(overlay_start, overlay_start + overlay_size)) & {0x0c, 0x0d}
    code = parse_ihx(image.read_text())
    source = bytes(code.get(address, 0) for address in range(CODE_BASE, max(code) + 1))
    packed = packed_path.read_bytes()
    assert packed == station_image(code, subversion)
    header, payload = unpack(packed)
    assert header[:8] == bytes.fromhex('f1 88 10 00 05 00') + bytes((subversion, 0))
    assert payload[:-CHECKSUM_SIZE] == source + bytes(len(source) % 2)
    stock_segments = ((0, rom), (CODE_BASE, stock))
    source_segments = ((0, rom), (CODE_BASE, source))
    fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1),
              ('iram', 0x40, 4), ('iram', 0x48, 4), ('iram', 0x50, 6), ('iram', 0x80, 9),
              ('xram', 0x007f, 3), ('xram', 0x0130, 16), ('xram', 0x0198, 4),
              ('xram', 0x01cc, 1), ('xram', 0x84a1, 8), ('xram', 0x84c1, 5),
              ('xram', 0x851d, 2), ('xram', 0x85bc, 0x30), ('xram', 0x891b, 0x21),
              ('xram', 0x9204, 9), ('xram', 0x9303, 6), ('xram', 0x9497, 1))
    expected = snapshot(stock_segments, 0, 0xbb64, setup, fields, 100000)
    actual = snapshot(source_segments, 0, ready, setup, fields, 100000)
    check_matching('source-only station readiness', expected, actual)
    assert actual['xram', 0x007f][1] == 0xc6
    assert actual['xram', 0x01cc] == b'\x0f'
    assert actual['xram', 0x9204][4] == 3
    print(f'factory ROM and source station 5.{subversion} reach the stock readiness state')

    worker = linker_symbol(link_map, '_dispatch_host_work')
    maintenance = linker_symbol(link_map, '_maintenance_resumed')
    compiled_analog = linker_symbol(link_map, '_await_analog_startup')
    analog_ready = (0x7c9f, ('set memory xram 0x0199 0x10',))
    stock_startup = ((0xbccd, ()), analog_ready)
    source_startup = ((compiled_analog, ()), analog_ready)
    fields += (('xram', 0x01e4, 2), ('xram', 0x92bd, 11), ('xram', 0x943f, 1),
               ('xram', 0x8105, 1), ('xram', 0x8200, 4))

    expected = snapshot(stock_segments, 0, 0xc801, setup, fields, 100000,
                        checkpoints=stock_startup)
    actual = snapshot(source_segments, 0, worker, setup, fields, 100000,
                      checkpoints=source_startup)
    check_matching('source-only transition into host worker', expected, actual)
    assert actual['xram', 0x007f][2] & 4
    print('source-only startup reaches the host worker after simulated analog readiness')

    runtime_fields = tuple((space, address, 8 if (space, address) == ('iram', 0x80) else length)
                           for space, address, length in fields) + (
        ('iram', 0x88, 1), ('xram', 0x84cd, 8), ('xram', 0x8120, 8),
        ('xram', 0x8210, 4), ('xram', 0x8960, 18), ('xram', 0x8fde, 1))
    call = 0xfef0
    stock_irq = bytes.fromhex('12 80 13 02 c8 01')
    source_irq = bytes.fromhex('12 80 13 02') + worker.to_bytes(2, 'big')
    ack = (call + 3, ('set memory xram 0x01cc 0', 'set memory xram 0x0134 0'))
    mailboxes = (
        ('station media status', 0, (0x01, 0x11, 0, 0, 0, 0, 0, 0)),
        ('station rate mask', 0x30, (0x40, 0, 0x83, 0, 0xff, 0x0f, 0, 0)),
        ('station power mode', 0x30, (0x20, 0, 0x23, 12, 0, 2, 0, 0)),
        ('AP broadcast MAC ID', 0, (0x01, 0x01, 0, 0, 0, 0, 0, 0)),
        ('AP client media status', 0, (0x01, 0x11, 2, 0, 0, 0, 0, 0)),
        ('AP client rate mask', 0x30, (0x40, 2, 0x83, 0, 0xff, 0xff, 0x0f, 0)),
        ('AP client RSSI', 0, (0x42, 2, 0, 60, 0, 0, 0, 0)),
    )
    for label, callback_flags, record in mailboxes:
        # Enter the MCU interrupt vector with the controller mailbox bit set.
        # The handler collects the record and wakes the worker before RETI.
        event = (f'set memory xram 0x84a0 {callback_flags}', 'set memory xram 0x01cc 1',
                 'set memory xram 0x0134 0x10 0 0 0',
                 'set memory xram 0x01d0 ' + ' '.join(map(str, record[:4])),
                 'set memory xram 0x01f0 ' + ' '.join(map(str, record[4:])), f'pc {call:#06x}')
        expected = snapshot((*stock_segments, (call, stock_irq)), 0, 0xc0c5,
                            setup, runtime_fields, 100000, checkpoints=(*stock_startup, (0xc801, event), ack))
        actual = snapshot((*source_segments, (call, source_irq)), 0, maintenance,
                          setup, runtime_fields, 100000, checkpoints=(*source_startup, (worker, event), ack))
        # The C worker's wait bridge adds one two-byte return address to
        # the parked task. Both variants resume the maintenance task.
        assert actual.pop(('iram', 0x88))[0] + 2 == expected.pop(('iram', 0x88))[0]
        check_matching(f'source-only runtime mailbox {label}', expected, actual)
        assert actual['xram', 0x84cd] == bytes(record)
        assert actual['xram', 0x851d] == b'\x01\x01'
        assert actual['xram', 0x84c1][0] == 0
    print('source-only worker handles station and AP MAC ID commands before yielding')

    primary = ('set memory iram 0x85 0x34', 'set memory xram 0x84c1 1')
    sample = ('set memory xram 0x85b9 1 0 1',
              'set memory xram 0x8100 15 0 0 0x40',
              'set memory xram 0x893c 19 2 0x20 0x10 0 6 0',
              'set memory xram 0x8944 0 5', 'set memory xram 0x8200 0xff 0xff 0x0f')
    source_rate = linker_symbol(link_map, '_service_primary_work_followup')
    rate_fields = (('sfr', 0x81, 1), ('sfr', 0xa8, 1), ('iram', 0x0c, 1),
                   ('xram', 0x84c1, 1), ('xram', 0x8100, 4), ('xram', 0x893c, 20),
                   ('xram', 0x9108, 4), ('xram', 0x94a8, 1))
    expected = snapshot(stock_segments, 0, 0xc0c5, setup, rate_fields, 100000,
                        checkpoints=(*stock_startup, (0xc801, primary), (0x9b57, sample)))
    actual = snapshot(source_segments, 0, maintenance, setup, rate_fields, 100000,
                      checkpoints=(*source_startup, (worker, primary), (source_rate, sample)))
    check_matching('source-only runtime TX sample', expected, actual)
    assert actual['xram', 0x8100][0] == 16
    print('source-only host worker advances the rate from a synthetic TX sample and yields')


def main():
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    _, stock = unpack((FIXTURES / 'rtl8188fufw.bin').read_bytes())
    source = (BUILD / 'rtl8188f-source-boot.bin').read_bytes()
    link_map = BUILD / 'source_boot.map'
    initialized = linker_symbol(link_map, '_source_startup_initialized')
    done = linker_symbol(link_map, '_source_startup_done')

    setup = ('fill xram 0 0xffff 0', 'set memory xram 0x0080 0x06')
    seeded = ((0x74DB, ('set memory xram 0x0000 0x5c 0x76',
                        'set memory xram 0x0101 0xa8',
                        'set memory xram 0x0194 0x16',
                        'set memory xram 0x01c7 0xbd',
                        'set memory xram 0x84c1 0x11 0x22 0x33 0x44',
                        'set memory xram 0x9201 0x55')),)
    fields = (('sfr', 0x81, 1), ('sfr', 0x88, 2), ('sfr', 0x8e, 1), ('sfr', 0x98, 1),
              ('sfr', 0xa8, 1), ('sfr', 0xe8, 1), ('iram', 0x20, 1), ('iram', 0x80, 9),
              ('xram', 0x00, 2), ('xram', 0x007f, 3), ('xram', 0x0101, 1),
              ('xram', 0x0194, 8), ('xram', 0x01c7, 1), ('xram', 0x84a1, 8),
              ('xram', 0x84c1, 4), ('xram', 0x9201, 1), ('xram', 0x9511, 9))
    stock_segments = ((0, rom), (CODE_BASE, stock))
    source_segments = ((0, rom), (CODE_BASE, source))
    expected = snapshot(stock_segments, 0, SCHEDULER_START, setup, fields, 100000,
                        checkpoints=seeded)
    actual = snapshot(source_segments, 0, initialized, setup, fields, 100000,
                      checkpoints=seeded)
    check_matching('source-only adapter initialization', expected, actual)
    assert actual['xram', 0x007f][1] == 0x86
    assert actual['xram', 0x84c1] == b'\x00' * 4
    assert actual['xram', 0x9201] == b'\x00'
    print('source-only image starts from factory ROM and matches stock before the scheduler')

    status = snapshot(source_segments, 0, done, setup, (('xram', 0x01f0, 6),), 100000)
    assert status['xram', 0x01f0] == SOURCE_BOOT_MARKER
    print(f'source-only boot diagnostic returns {SOURCE_BOOT_MARKER.hex(" ")}')
    build = BUILD
    check_station_startup(rom, stock, setup, build / 'station_boot.ihx',
                          build / 'rtlwifi' / 'rtl8188fufw.bin', 1)
    power = build / 'usb-power'
    check_station_startup(rom, stock, setup, power / 'station_firmware.ihx',
                          power / 'rtlwifi' / 'rtl8188fufw.bin', 2)


if __name__ == '__main__':
    main()
