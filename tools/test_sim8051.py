#!/usr/bin/env python3
"""Profile checks that do not need the dongle.

The 8192CU case checks that a call to 0x29D9 still uses the CUS generic-pointer
stub. The 8188F and 8188E cases check that the same address is not that stub.
The 8188F case also checks that two images execute one shared ROM image, and
the 8188E case checks that a fetch below 0x4000 comes from the supplied ROM.
"""
import sim8051


def run(img, chip, rom=None, steps=20000, xdata=None, watch=(), entry=None):
    sim = sim8051.Sim(img, chip=chip, rom=rom)
    if xdata:
        for a, v in xdata.items():
            sim.xdata[a] = v
    sim.watch = set(watch)
    prof = sim.profile
    if entry is None:
        entry = prof['entry']
    sim8051.prepare(sim, entry, prof['sp'], prof['sentinel'])
    sim.run(steps)
    return sim


def test_cus_stub():
    # MOV R1,#0x10; MOV R2,#0x20; MOV R3,#0x01; LCALL 0x29D9; SJMP $
    img = bytes.fromhex('79107A207B011229D980FE')
    sim = run(img, '8192cu', xdata={0x2010: 0xAB}, steps=20, entry=0x4000)
    acc = sim.sfr[0xE0 - 0x80]
    assert acc == 0xAB, f'CUS stub returned {acc:#04x}'
    assert sim.rom_calls.get(0x29D9, 0) >= 1
    assert sim.halted is None or 'halt slot' not in sim.halted


def test_ftv_does_not_use_cus_stub():
    img = bytearray(16)
    img[0:3] = bytes.fromhex('0229D9')  # LJMP 0x29D9, base 0x8000
    sim = run(bytes(img), '8188f', steps=5)
    acc = sim.sfr[0xE0 - 0x80]
    assert acc == 0, f'8188F trap changed A to {acc:#04x}'
    assert 0x29D9 in sim.rom_calls


def test_eus_does_not_use_cus_stub():
    img = bytearray(16)
    img[0:3] = bytes.fromhex('1229D9')  # LCALL 0x29D9, base 0x4000
    img[3:5] = bytes.fromhex('80FE')
    sim = run(bytes(img), '8188e', steps=5)
    acc = sim.sfr[0xE0 - 0x80]
    assert acc == 0, f'8188E trap changed A to {acc:#04x}'
    assert 0x29D9 in sim.rom_calls


def test_eus_rom():
    rom = bytearray(0x4000)
    rom[0x100] = 0x74
    rom[0x101] = 0xAB
    rom[0x102] = 0x22
    img = bytearray(8)
    img[0:3] = bytes.fromhex('120100')  # LCALL 0x0100 at 0x4000
    img[3:5] = bytes.fromhex('80FE')
    sim = run(bytes(img), '8188e', rom=bytes(rom), steps=20)
    assert sim.sfr[0xE0 - 0x80] == 0xAB
    assert sim.rom_calls.get(0x0100, 0) >= 1


def test_shared_rom():
    rom = bytearray(0x8000)
    # MOV A,#0xAB; RET at 0x0100
    rom[0x100] = 0x74
    rom[0x101] = 0xAB
    rom[0x102] = 0x22
    vendor = bytearray(8)
    vendor[0:3] = bytes.fromhex('120100')  # LCALL 0x0100 at 0x8000
    vendor[3:5] = bytes.fromhex('80FE')
    opened = bytearray(8)
    opened[0:3] = bytes.fromhex('120100')
    opened[3:5] = bytes.fromhex('80FE')
    a = run(bytes(vendor), '8188f', rom=bytes(rom), steps=20)
    b = run(bytes(opened), '8188f', rom=bytes(rom), steps=20)
    assert a.sfr[0xE0 - 0x80] == 0xAB
    assert b.sfr[0xE0 - 0x80] == 0xAB
    assert a.rom_calls.get(0x0100, 0) >= 1
    assert b.rom_calls.get(0x0100, 0) >= 1


def main():
    test_cus_stub()
    test_ftv_does_not_use_cus_stub()
    test_eus_does_not_use_cus_stub()
    test_eus_rom()
    test_shared_rom()
    print('ok')


if __name__ == '__main__':
    main()
