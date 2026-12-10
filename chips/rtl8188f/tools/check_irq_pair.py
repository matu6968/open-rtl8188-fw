#!/usr/bin/env python3
"""Compare stock 0xc8d8 with the compiled ISR leaf and run its card probe."""

import _shared  # noqa: F401
from firmware_image import CODE_BASE, pack, unpack
from stock_hybrid import (
    IRQ_PAIR_ENTRY, IRQ_PAIR_REPLACEMENT,
)
from ucsim_run import HIST, dump_bytes, run_until
from paths import BUILD, FIXTURES

CALL_SITE = 0xFEF0
RETURN = CALL_SITE + 3
DUMPS = ((0x00, 32), (0x81, 3), (0xD0, 1), (0xE0, 1), (0xF0, 1), (0x85BB, 5))


def check_leaf(rom, payload, flags, psw):
    call = b'\x12' + IRQ_PAIR_ENTRY.to_bytes(2, 'big') + b'\x80\xfe'
    registers = ' '.join(f'{j:#04x}' for j in range(0x40, 0x60))
    setup = (
        f'set memory iram 0 {registers}',
        'set memory sfr 0x81 0x4f 0xaa 0xbb',
        f'set memory sfr 0xd0 {psw:#04x}',
        'set memory sfr 0xe0 0x5c',
        'set memory sfr 0xf0 0x6d',
        f'set memory xram 0x85bb 0xff {flags:#04x} 0x31 0x72 0xee',
    )
    observe = (
        'dump /x iram 0 31 32', 'dump /x sfr 0x81 0x83', 'dump /x sfr 0xd0 0xd0',
        'dump /x sfr 0xe0 0xe0', 'dump /x sfr 0xf0 0xf0', 'dump /x xram 0x85bb 0x85bf',
        'history list 32',
    )
    output = run_until(((0, rom), (CODE_BASE, payload), (CALL_SITE, call)),
                       CALL_SITE, RETURN, setup=setup, observe=observe)
    snapshot = tuple(dump_bytes(output, address, count) for address, count in DUMPS)
    visited = {int(match[1], 16) for line in output.splitlines() if (match := HIST.match(line))}
    return snapshot, visited


def main():
    original = (FIXTURES / 'rtl8188fufw.bin').read_bytes()
    header, stock = unpack(original)
    _, hybrid = unpack((BUILD / 'diagnostics' / 'irq_pair_hybrid.bin').read_bytes())
    rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
    assert pack(header, stock[:-2]) == original, 'stock container did not round-trip'
    diff = [CODE_BASE + i for i, (a, b) in enumerate(zip(stock, hybrid)) if a != b]
    assert diff == list(range(IRQ_PAIR_ENTRY, IRQ_PAIR_ENTRY + 3)), diff

    for flags in (0x00, 0x01, 0x80, 0x81, 0xFE, 0xFF):
        for psw in (0x00, 0xD8):
            expected, _ = check_leaf(rom, stock, flags, psw)
            actual, visited = check_leaf(rom, hybrid, flags, psw)
            assert expected == actual, f'flags={flags:#04x} PSW={psw:#04x}: {expected=} {actual=}'
            assert IRQ_PAIR_REPLACEMENT in visited, f'replacement was not reached: {visited}'
            pair = b'\x00\x00' if flags & 1 else b'\x31\x72'
            assert actual[-1] == bytes((0xFF, flags)) + pair + b'\xee'
    print('IRQ leaf matches stock in 12 cases, including ACC, DPTR, PSW, bank registers and SP')

    probe = (BUILD / 'diagnostics' / 'irq_pair_probe.bin').read_bytes()
    # The end of the diagnostic before the separately linked C routine is SJMP $.
    stop = CODE_BASE + probe.index(b'\x80\xfe', 0x40, IRQ_PAIR_REPLACEMENT - CODE_BASE)
    output = run_until(((0, rom), (CODE_BASE, probe)), CODE_BASE, stop,
                       observe=('dump /x xram 0x01f0 0x01f5',))
    assert dump_bytes(output, 0x01F0, 6) == bytes.fromhex('a5 5a 31 72 00 00')
    print('card diagnostic reports both branch outcomes in uCsim')


if __name__ == '__main__':
    main()
