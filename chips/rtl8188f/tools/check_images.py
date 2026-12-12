#!/usr/bin/env python3
"""Check that the station images and boot diagnostic match their linker output."""

import _shared  # noqa: F401
from chip_config import chip
from firmware_image import CHECKSUM_SIZE, CODE_BASE, unpack
from ihxbin import parse_ihx
from paths import BUILD


def linked_code(path):
    memory = parse_ihx(path.read_text())
    assert min(memory) == CODE_BASE, path
    return bytes(memory.get(address, 0) for address in range(CODE_BASE, max(memory) + 1))


def check_station(directory, subversion, name='rtl8188fufw.bin', category=chip.CATEGORY):
    link = directory / 'station_firmware.ihx'
    image = directory / 'rtlwifi' / name
    header, payload = unpack(image.read_bytes())
    expected = (chip.SIGNATURE.to_bytes(2, 'little') + bytes((category, 0))
                + chip.VERSION.to_bytes(2, 'little') + bytes((subversion, 0)))
    assert header[:8] == expected, image
    assert len(payload) <= chip.STATION_RAM_END - CODE_BASE, image
    code = linked_code(link)
    assert payload[:-CHECKSUM_SIZE] == code + bytes(len(code) % 2), image
    print(f'Station {chip.VERSION}.{subversion} header, checksum, and linked payload match')


if __name__ == '__main__':
    check_station(BUILD, 1)
    check_station(BUILD / 'usb-power', 2)
    check_station(BUILD / 'wowlan', 3, 'rtl8188fufw_wowlan.bin', chip.WOWLAN_CATEGORY)
    assert (BUILD / 'rtl8188f-source-boot.bin').read_bytes() == linked_code(BUILD / 'source_boot.ihx')
    print('Boot diagnostic matches its linked payload')
