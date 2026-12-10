#!/usr/bin/env python3
"""Check that the stock image runs through its reset vector in the Python core."""

import _shared  # noqa: F401
from paths import FIXTURES
from test_sim8051 import run


def check_vendor_reset_vector():
    blob = (FIXTURES / 'rtl8188fufw.bin').read_bytes()
    assert int.from_bytes(blob[:2], 'little') == 0x88F1
    img = blob[32:]
    watch = {0x8000, 0x877D, 0x87BB}
    sim = run(img, '8188f', steps=30, watch=watch)
    assert 0x877D in sim.hit, f'hit {sorted(sim.hit):04X}'
    assert 0x87BB in sim.hit
    print('stock reset vector reaches its startup code')


if __name__ == '__main__':
    check_vendor_reset_vector()
