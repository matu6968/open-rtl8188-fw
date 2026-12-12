"""Static map of RTL8188E NIC and WoWLAN payloads at CODE 0x4000.

The descent starts at the reset vector and at the address the startup
pushes for RET. Switch walkers from the 8192CU image are not used.
"""
import argparse
import importlib.util
from pathlib import Path

import _shared  # noqa: F401
from paths import FIXTURES

ROOT = Path(__file__).resolve().parents[3]
DIS = ROOT / 'tools' / 'third_party' / 'rtl8192cu' / 'dis8051.py'
BLOB_DIR = ROOT.parent.parent / 'blobs' / 'rtl8188'


def firmware_fixture(name):
    standalone = FIXTURES / name
    return standalone if standalone.is_file() else BLOB_DIR / name


EUS_IMAGE = firmware_fixture('rtl8188eufw.bin')
EF_IMAGE = firmware_fixture('rtl8188efw.bin')
EUS_WOW_IMAGE = FIXTURES / 'mp_8188e_t_fw_wowlan.bin'
if not EUS_WOW_IMAGE.is_file():
    EUS_WOW_IMAGE = BLOB_DIR / 'hal8188e_t_fw-files' / EUS_WOW_IMAGE.name

BASE = 0x4000
# First instructions of the RTL8188FTV boot ROM. Not an 8188E ROM.
FTV_ROM_PREFIX = bytes.fromhex('024f8730006502')
EUS_ROM_PREFIX = bytes.fromhex('0226e4')
EUS_ROM_IRQS = (0x0013, 0x0043, 0x004b)
EUS_SWITCH_WALKER = 0x4549
EUS_COPY_TARGETS = range(0x43f9, 0x4419, 2)
EUS_INIT_BIT_MASKS = 0x45d1
# The ROM helper at 0x20da copies four immediate bytes following its call.
EUS_INLINE_LITERALS = {0x20da: 4}
# These instruction blocks have recognizable entry sequences. They have no
# known incoming route from the reset, interrupt or scheduler roots.
EUS_DETACHED_ENTRIES = {0x4105: b'\x12\x41\x04', 0x60e3: b'\x90\x01\xcf'}
EUS_WOW_COPY_TARGETS = tuple(range(0x4150, 0x4170, 2))
EUS_WOW_MOVE_TARGETS = tuple(range(0x430b, 0x432b, 2))


def _dis():
    spec = importlib.util.spec_from_file_location('dis8051', DIS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_payload(path):
    raw = Path(path).read_bytes()
    if len(raw) >= 32 and int.from_bytes(raw[:2], 'little') & 0xFFF0 == 0x88E0:
        ram = int.from_bytes(raw[12:14], 'little')
        return raw[32:32 + ram]
    return raw


def _walker_and_return(img):
    """(table address, return address) from the Keil startup shape."""
    table = None
    ret = None
    for i in range(len(img) - 6):
        if (img[i] == 0x90 and img[i + 3] == 0xE4 and img[i + 4] == 0x7E
                and img[i + 5] == 0x01 and img[i + 6] == 0x93):
            table = (img[i + 1] << 8) | img[i + 2]
        if (img[i] == 0x90 and img[i + 3] == 0x74 and img[i + 4] == 0x01
                and img[i + 5] == 0x93 and img[i + 6] == 0xC0):
            slot = (img[i + 1] << 8) | img[i + 2]
            off = slot - BASE
            if 0 <= off < len(img) - 1:
                ret = (img[off] << 8) | img[off + 1]
    return table, ret


def decode_init_table(img, table):
    """Records the ROM walker consumes. Same cases as the FTV init table."""
    off = table - BASE
    records = []
    if not 0 <= off < len(img):
        return records
    while off < len(img):
        opcode = img[off]
        off += 1
        if opcode == 0:
            records.append(('end', BASE + off - 1, b''))
            return records
        count = opcode & 0x1F
        chunks = 1
        if opcode & 0x20:
            chunks = count
            count = img[off]
            off += 1
            if count != 0:
                chunks += 1
        kind = opcode & 0xC0
        ncount = 256 if count == 0 else count
        if kind in (0x00, 0x80):
            addr = img[off]
            off += 1
            data = bytes(img[off:off + ncount])
            off += ncount
            records.append(('idata' if kind == 0 else 'pdata', addr, data))
        elif kind == 0x40:
            addr = (img[off] << 8) | img[off + 1]
            off += 2
            nchunks = 256 if chunks == 0 else chunks
            length = ncount + 256 * (nchunks - 1)
            data = bytes(img[off:off + length])
            off += length
            records.append(('xdata', addr, data))
        else:
            data = bytes(img[off:off + ncount])
            off += ncount
            records.append(('bits', None, data))
    return records


def rom_calls(img):
    """Absolute call and jump targets outside the payload, from the descent."""
    dis = _dis()
    table, ret = _walker_and_return(img)
    seeds = [BASE]
    if ret is not None:
        seeds.append(ret)
    insns, _tables, _funcs, conflicts = dis.descend(img, BASE, seeds, {})
    sites = {}
    for ins in insns.values():
        kind = dis.flow_kind(ins)
        if kind in ('call', 'jump') and ins.target is not None:
            if not BASE <= ins.target < BASE + len(img):
                sites[ins.target] = sites.get(ins.target, 0) + 1
    return {
        'table': table,
        'entry': ret,
        'insns': len(insns),
        'bytes': sum(ins.length for ins in insns.values()),
        'conflicts': conflicts,
        'below': {a: n for a, n in sites.items() if a < BASE},
        'above': {a: n for a, n in sites.items() if a >= BASE + len(img)},
    }


def is_ftv_rom(rom):
    return rom[:len(FTV_ROM_PREFIX)] == FTV_ROM_PREFIX


def load_eus_rom(path):
    rom = path.read_bytes()
    if len(rom) != 0x10000 or not rom.startswith(EUS_ROM_PREFIX):
        raise ValueError(f'{path}: expected a 64 KiB RTL8188EUS code-space dump')
    # The reader ran from the payload window. Only use the known ROM below it.
    return rom[:BASE]


def inventory_eus(payload, rom, *, wowlan=False):
    """Account for v28 ranges backed by the ROM routes and the boot tables."""
    dis = _dis()
    end = BASE + len(payload)
    if wowlan:
        reset, expected_end = 0x4713, 0x7fe4
        walker, bit_masks = 0x426e, 0x4749
        copy_slots = (*EUS_WOW_COPY_TARGETS, *EUS_WOW_MOVE_TARGETS)
        detached_entries = {}
    else:
        reset, expected_end = 0x459b, 0x7b7e
        walker, bit_masks = EUS_SWITCH_WALKER, EUS_INIT_BIT_MASKS
        copy_slots = EUS_COPY_TARGETS
        detached_entries = EUS_DETACHED_ENTRIES
    if not payload.startswith(b'\x02' + reset.to_bytes(2, 'big')) or end != expected_end:
        raise ValueError('unexpected v28 RTL8188EUS payload layout')
    seeds = [BASE]
    for vector in EUS_ROM_IRQS:
        route = dis.decode(rom, vector + 3, 0)
        if route.raw[0] != 0x02 or route.target != BASE + vector:
            raise ValueError(f'ROM IRQ {vector:#06x} does not route to the expected RAM slot')
        seeds.append(route.target)

    table, entry = _walker_and_return(payload)
    if table is None:
        raise ValueError('startup record pointer could not be located')
    records = decode_init_table(payload, table)
    if not records or records[-1][0] != 'end':
        raise ValueError('startup records do not terminate')
    task_table = records[-1][1] + 1
    tasks = [int.from_bytes(payload[i - BASE:i - BASE + 2], 'big')
             for i in range(task_table, task_table + 6, 2)]
    if tasks[0] != entry or any(not BASE <= address < end - 2 for address in tasks):
        raise ValueError('invalid scheduler entry table')
    seeds.extend(tasks)

    # Each dispatcher accepts four source and destination memory spaces and
    # jumps via DPTR with index 2 * (source * 4 + destination).
    for address in copy_slots:
        opcode = 0x02 if wowlan and address == EUS_WOW_MOVE_TARGETS[-1] else 0x80
        if payload[address - BASE] != opcode:
            raise ValueError(f'not a Keil generic-copy jump slot at {address:#06x}')
    walkers = {walker: 3}
    instructions, switches, callees, conflicts = dis.descend(
        payload[:-2], BASE, (*seeds, *copy_slots), walkers,
        inline_literals=EUS_INLINE_LITERALS)
    code = {address + offset for address, instruction in instructions.items()
            for offset in range(instruction.length)}
    for address, prefix in detached_entries.items():
        if not payload.startswith(prefix, address - BASE):
            raise ValueError(f'unexpected detached instruction block at {address:#06x}')
    detached_code = set()
    if detached_entries:
        detached, _, _, detached_conflicts = dis.descend(
            payload[:-2], BASE, (*seeds, *copy_slots, *detached_entries),
            walkers, inline_literals=EUS_INLINE_LITERALS)
        detached_code = {address + offset for address, instruction in detached.items()
                         for offset in range(instruction.length)} - code
        conflicts = max(conflicts, detached_conflicts)
    data = set(range(table, task_table + 6)) | set(range(end - 2, end))
    masks = payload[bit_masks - BASE:bit_masks - BASE + 8]
    if masks != bytes(1 << bit for bit in range(8)):
        raise ValueError('unexpected startup bit-mask lookup')
    data.update(range(bit_masks, bit_masks + len(masks)))
    for start, (_, stop) in switches.items():
        data.update(range(start, stop))
    for instruction in instructions.values():
        if instruction.is_call and instruction.target in EUS_INLINE_LITERALS:
            start = instruction.addr + instruction.length
            data.update(range(start, start + EUS_INLINE_LITERALS[instruction.target]))
    reserved_vectors = {address for address in range(BASE, BASE + 0x100)
                        if address not in code and payload[address - BASE] == 0}
    classified = code | detached_code | data | reserved_vectors
    computed_jumps = sorted(address for address, instruction in instructions.items()
                            if instruction.raw[0] == 0x73)
    external = sorted(address for address in callees if not BASE <= address < end - 2)
    ranges = []
    start = None
    for address in range(BASE, end + 1):
        if address < end and address not in classified:
            if start is None:
                start = address
        elif start is not None:
            ranges.append((start, address))
            start = None
    return {
        'seeds': seeds,
        'code': len(code),
        'detached': len(detached_code),
        'detached_entries': detached_entries,
        'data': len(data),
        'padding': len(reserved_vectors),
        'unresolved': ranges,
        'conflicts': conflicts + len((code | detached_code) & data),
        'computed_jumps': computed_jumps,
        'switches': switches,
        'callees': len(callees) - len(external),
        'external': external,
    }


def inventory_lines(result, mode='NIC'):
    def addresses(items):
        return ' '.join(f'{address:04X}' for address in items) or 'none'

    ranges = result['unresolved']
    return [
        f'v28 {mode} inventory with ROM IRQ and scheduler roots:',
        f'  roots: {addresses(result["seeds"])}',
        f'  RAM callees: {result["callees"]}, inline switch tables: {len(result["switches"])}',
        f'  code bytes: {result["code"]}, data/checksum bytes: {result["data"]}, '
        f'reserved vector bytes: {result["padding"]}',
        f'  detached code bytes: {result["detached"]} at entries {addresses(result["detached_entries"])}',
        f'  unresolved bytes: {sum(stop - start for start, stop in ranges)}, '
        f'ranges: {len(ranges)}, conflicts: {result["conflicts"]}',
        f'  computed jumps: {addresses(result["computed_jumps"])}',
        f'  external call targets: {addresses(result["external"])}',
        '  unresolved ranges (inclusive):',
        *(f'    {start:04X}–{stop - 1:04X}' for start, stop in ranges),
    ]


def check_rom(rom, img):
    """Lines comparing descent targets below 0x4000 with dumped bytes."""
    if is_ftv_rom(rom):
        raise SystemExit(
            'ROM starts with the RTL8188FTV reset (LJMP 0x4F87); '
            'refusing to treat it as an 8188E ROM')
    mapped = rom_calls(img)
    lines = []
    missing = []
    for addr in sorted(mapped['below']):
        if addr >= len(rom):
            lines.append(f'{addr:04X}: past end of dump')
            missing.append(addr)
            continue
        byte = rom[addr]
        note = 'not a ROM entry' if byte == 0xFF else f'byte {byte:02X}'
        if byte == 0xFF:
            missing.append(addr)
        lines.append(f'{addr:04X} x{mapped["below"][addr]}: {note}')
    lines.append(
        f'{len(mapped["below"])} targets below 0x4000, '
        f'{len(missing)} are 0xFF or missing')
    return lines


def summary_lines(path):
    img = load_payload(path)
    mapped = rom_calls(img)
    table = mapped['table']
    lines = [
        f'{Path(path).name}: {len(img)} bytes, table={table:#06x}, '
        f'entry={mapped["entry"]:#06x}',
        f'  descent insns={mapped["insns"]} bytes={mapped["bytes"]} '
        f'conflicts={mapped["conflicts"]}',
    ]
    if table is not None:
        for kind, addr, data in decode_init_table(img, table):
            if kind == 'end':
                lines.append(f'  end at {addr:#06x}')
            elif kind == 'xdata':
                lines.append(f'  xdata {addr:#06x} {data.hex()}')
            else:
                lines.append(f'  {kind} {addr} {data.hex()}')
    below = ' '.join(f'{a:04X}x{n}' for a, n in sorted(mapped['below'].items()))
    lines.append(f'  below: {below or "none"}')
    above = ' '.join(f'{a:04X}x{n}' for a, n in sorted(mapped['above'].items()))
    lines.append(f'  above: {above or "none"}')
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wowlan', action='store_true', help='map the T-series wake image')
    args = parser.parse_args()
    rom = FIXTURES / 'rtl8188e-bootrom.bin'
    if args.wowlan:
        result = inventory_eus(load_payload(EUS_WOW_IMAGE), load_eus_rom(rom), wowlan=True)
        print('\n'.join(inventory_lines(result, 'WoWLAN')))
        if result['conflicts']:
            raise ValueError('overlapping WoWLAN code and data')
        return
    for path in (EUS_IMAGE, EF_IMAGE):
        if path.is_file():
            print('\n'.join(summary_lines(path)))
    if EUS_IMAGE.is_file() and rom.is_file():
        result = inventory_eus(load_payload(EUS_IMAGE), load_eus_rom(rom))
        print('\n'.join(inventory_lines(result)))


if __name__ == '__main__':
    main()
