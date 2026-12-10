#!/usr/bin/env python3
"""Compare the hardware-visible behaviour of two station builds.

Run after a change that should alter code generation but not behaviour. Both
linked images execute the same functions with the boot ROM from the same states
in tools/sim8051.py. The check requires the same ordered trace of XDATA writes
(with the interrupt-enable bit) and hardware register reads, and the same stack
depth, interrupt enable and shared internal RAM on return.

The states are the ones the stock differential tests set up, recorded while
those tests run, plus random variations of the bytes each function reads. It
does not model interrupt preemption. Inputs that make the firmware index past
its tables into compiled code are dropped, since the result then depends on the
layout. Build both trees first; the usual entry is
`make check-equivalence REF=<commit>`.
"""
import argparse
import contextlib
import importlib
import io
import multiprocessing
import random
import re
import sys
import zlib
from pathlib import Path

import _shared  # noqa: F401
import sim8051
from firmware_image import CODE_BASE
from ihxbin import parse_ihx
from paths import BUILD, FIXTURES

CALL = 0xFEF0
RETURN = CALL + 3
STEP_LIMIT = 150_000
# Tests whose states are recorded. Each calls functions in the station build.
SEED_TESTS = ('check_rate_reports', 'check_station_interrupts', 'check_power_transition',
              'check_h2c')
# The only RAM code bytes that both builds hold at the same address as data.
FIXED_TABLES = range(0x8200, 0x8387)
MOVED_CODE = 'reads code that moved'
# Generic pointers to the ROM's rate tables, as initialize_station_defaults()
# leaves them. Without them the ROM reads its "tables" from its caller's
# registers, which no running device does.
TABLE_POINTERS = {0x891e: 0x8200, 0x8921: 0x823f, 0x8927: 0x82e1, 0x892a: 0x82f5,
                  0x892d: 0x831d, 0x8933: 0x8331, 0x8936: 0x8359, 0x8939: 0x8381}
# Variations leave the generic pointers to CODE tables alone.
KEEP = range(0x891e, 0x893c)
INTERESTING = (0, 1, 2, 3, 4, 5, 7, 8, 0x10, 0x11, 0x20, 0x40, 0x7f, 0x80, 0x93, 0xff)
BRANCHES = {0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, *range(0xB4, 0xC0), 0xD5, *range(0xD8, 0xE0)}


def global_symbols(link_map):
    return {name: int(address, 16) for address, name in
            re.findall(r'^C:\s+([0-9A-F]{8})\s+(\S+)', link_map.read_text(), re.M)}


class Build:
    def __init__(self, directory):
        memory = parse_ihx((directory / 'station_firmware.ihx').read_text())
        self.image = bytearray(0x10000 - CODE_BASE)
        for address, byte in memory.items():
            self.image[address - CODE_BASE] = byte
        self.symbols = global_symbols(directory / 'station_firmware.map')


def record_seeds():
    """Run the differential tests and keep each (function, state) they call."""
    import check_slice
    import ihxbin

    names = {}
    seeds = []
    real_symbol, real_snapshot = ihxbin.linker_symbol, check_slice.snapshot
    station = set(global_symbols(BUILD / 'station_firmware.map'))

    def linker_symbol(link_map, name):
        address = real_symbol(link_map, name)
        names[address] = name
        return address

    def snapshot(segments, entry, stop, setup, fields, steps, **extra):
        for base, data in segments:
            if base == entry and bytes(data[:1]) == b'\x12':
                target = int.from_bytes(bytes(data[1:3]), 'big')
                name = names.get(target)
                if name in station or (name is None and CODE_BASE <= target < CODE_BASE + 0x60):
                    seeds.append((name or target, tuple(setup)))
            elif len(data) == 3 and bytes(data[:1]) == b'\x02':
                # A test that reaches rebuilt code through a hook in the stock image.
                name = names.get(int.from_bytes(bytes(data[1:3]), 'big'))
                if name in station:
                    seeds.append((name, tuple(setup)))
        return real_snapshot(segments, entry, stop, setup, fields, steps, **extra)

    ihxbin.linker_symbol, check_slice.snapshot = linker_symbol, snapshot
    for test in SEED_TESTS:
        module = importlib.import_module(test)
        for attribute, value in (('linker_symbol', linker_symbol), ('snapshot', snapshot)):
            if hasattr(module, attribute):
                setattr(module, attribute, value)
        with contextlib.redirect_stdout(io.StringIO()):
            module.main()
    ihxbin.linker_symbol, check_slice.snapshot = real_symbol, real_snapshot
    return list(dict.fromkeys(seeds))


def apply_setup(sim, setup):
    hooks = {}
    spaces = {'xram': sim.xdata, 'iram': sim.idata}
    for command in setup:
        words = command.split()
        if words[0] == 'fill':
            memory = spaces[words[1]]
            first, last, value = (int(word, 0) for word in words[2:5])
            memory[first:last + 1] = bytes((value,)) * (last + 1 - first)
        elif words[:2] == ['set', 'memory']:
            space, address = words[2], int(words[3], 0)
            for offset, word in enumerate(words[4:]):
                value = int(word, 0)
                if space == 'sfr':
                    sim.wr_dir(address + offset, value)
                elif space == 'rom':
                    sim.extra_code[address + offset] = value
                else:
                    spaces[space][address + offset] = value
        elif (match := re.fullmatch(r'break (0x\w+) 1 if "xram\[(0x\w+)\]=(\w+)"', command)):
            hooks[int(match[1], 0)] = (int(match[2], 0), int(match[3], 0))
        else:
            raise ValueError(f'unsupported setup command: {command}')
    return hooks


class Tracing(bytearray):
    def __init__(self, sim):
        super().__init__(0x10000)
        self.sim = sim
        self.on = False
        self.trace = []
        self.read = set()

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if self.on and isinstance(key, int):
            self.read.add(key)
            if key < 0x8000 or key >= 0xFC00:
                self.trace.append(('r', key, value))
        return value

    def __setitem__(self, key, value):
        if self.on and isinstance(key, int):
            self.trace.append(('w', key, value, self.sim.sfr[0x28] >> 7))
        super().__setitem__(key, value)


class Sim(sim8051.Sim):
    def __init__(self, image, rom):
        super().__init__(image, rom=rom)
        self.extra_code = {}
        self.xdata = Tracing(self)

    def rd_code(self, address):
        if address in self.extra_code:
            return self.extra_code[address]
        return super().rd_code(address)


def execute(build, rom, function, setup, changes=(), ignore=frozenset()):
    """Run one call. Returns (outcome, reason); outcome is None if it did not return."""
    target = function if isinstance(function, int) else build.symbols[function]
    image = bytearray(build.image)
    image[CALL - CODE_BASE:CALL - CODE_BASE + 5] = bytes((0x12, target >> 8, target & 0xff, 0x80, 0xfe))
    sim = Sim(image, rom)
    hooks = apply_setup(sim, setup)
    for address, table in TABLE_POINTERS.items():
        if not any(sim.xdata[address:address + 3]):
            sim.xdata[address:address + 3] = bytes((0xff, table >> 8, table & 0xff))
    for address, value in changes:
        sim.xdata[address] = value
    if not any(c.startswith('set memory sfr 0x81') for c in setup):
        sim.set_sp(0xa0)
    sim.pc = CALL
    sim.xdata.on = True
    branches = {}
    for _ in range(STEP_LIMIT):
        pc = sim.pc
        if pc == RETURN:
            break
        if pc in hooks:
            address, value = hooks[pc]
            sim.xdata.on = False
            sim.xdata[address] = value
            sim.xdata.on = True
        opcode = sim.rd_code(pc)
        if opcode in (0x83, 0x93):      # MOVC: a data read from CODE
            address = (sim.acc() + (pc + 1 if opcode == 0x83 else sim.dptr)) & 0xffff
            if address >= CODE_BASE and address not in FIXED_TABLES and address not in sim.extra_code:
                return None, MOVED_CODE
        if not sim.step() or sim.halted:
            return None, sim.halted or 'stopped'
        if opcode in BRANCHES and pc >= CODE_BASE:
            fall_through = pc + (2 if opcode in (0x40, 0x50, 0x60, 0x70, *range(0xD8, 0xE0)) else 3)
            branches.setdefault(pc, set()).add(sim.pc != fall_through)
    else:
        return None, 'step limit'
    sim.xdata.on = False
    trace = [event for event in sim.xdata.trace if event[1] not in ignore]
    state = (sim.sp(), sim.sfr[0x28], bytes(sim.idata[0x20:0x80]))
    return (trace, state, sim.xdata.read - ignore, branches), ''


def describe(old, new):
    for index, (a, b) in enumerate(zip(old[0], new[0])):
        if a != b:
            return f'access {index} differs: reference {a} new {b}'
    if len(old[0]) != len(new[0]):
        return f'trace length {len(old[0])} became {len(new[0])}'
    for label, a, b in zip(('stack pointer', 'interrupt enable', 'internal RAM'), old[1], new[1]):
        if a != b:
            if label == 'internal RAM':
                where = [f'{0x20 + i:#04x}' for i in range(len(a)) if a[i] != b[i]]
                return f'internal RAM differs at {where[:8]}'
            return f'{label} {a:#04x} became {b:#04x}'
    return None


WORK = {}


def compare_seed(job):
    index, variations = job
    old, new, rom, ignore = WORK['old'], WORK['new'], WORK['rom'], WORK['ignore']
    function, setup = WORK['seeds'][index]
    rng = random.Random(zlib.crc32(repr((function, setup)).encode()))
    result = {'function': function, 'runs': 0, 'skipped': {}, 'failure': None, 'branches': {}}
    base, reason = execute(old, rom, function, setup, ignore=ignore)
    pool = sorted(a for a in base[2] if a not in KEEP) if base else []
    for number in range(variations + 1):
        changes = ()
        if number:
            if not pool:
                break
            chosen = rng.sample(pool, min(len(pool), rng.randint(1, 6)))
            changes = tuple((a, rng.choice(INTERESTING) if rng.random() < 0.8 else rng.randrange(256))
                            for a in chosen)
        reference, reason = execute(old, rom, function, setup, changes, ignore)
        if reference is None:
            result['skipped'][reason] = result['skipped'].get(reason, 0) + 1
            continue
        candidate, reason = execute(new, rom, function, setup, changes, ignore)
        if reason == MOVED_CODE:
            result['skipped'][reason] = result['skipped'].get(reason, 0) + 1
            continue
        problem = reason if candidate is None else describe(reference, candidate)
        if problem:
            result['failure'] = f'{problem}; changes {[(hex(a), v) for a, v in changes]}; state {setup[-6:]}'
            return result
        result['runs'] += 1
        for pc, outcomes in reference[3].items():
            result['branches'].setdefault(pc, set()).update(outcomes)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, required=True, help='reference build/<chip> directory')
    parser.add_argument('--variations', type=int, default=40, help='random variations per state')
    parser.add_argument('--ignore', default='', help='comma-separated XDATA scratch addresses')
    parser.add_argument('--jobs', type=int, default=multiprocessing.cpu_count())
    args = parser.parse_args()

    WORK.update(old=Build(args.reference), new=Build(BUILD),
                rom=(FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE],
                ignore=frozenset(int(a, 0) for a in args.ignore.split(',') if a),
                seeds=record_seeds())
    seeds = WORK['seeds']
    with multiprocessing.get_context('fork').Pool(args.jobs) as pool:
        results = pool.map(compare_seed, [(i, args.variations) for i in range(len(seeds))], chunksize=1)

    summary = {}
    for result in results:
        name = result['function']
        name = name if isinstance(name, str) else f'vector {name:#06x}'
        entry = summary.setdefault(name, {'states': 0, 'runs': 0, 'skipped': 0, 'failures': [], 'reasons': set()})
        entry['states'] += 1
        entry['runs'] += result['runs']
        entry['skipped'] += sum(result['skipped'].values())
        entry['reasons'].update(result['skipped'])
        entry['moved'] = entry.get('moved', 0) + result['skipped'].get(MOVED_CODE, 0)
        if result['failure']:
            entry['failures'].append(result['failure'])

    failed, unchecked = [], []
    for name, entry in sorted(summary.items()):
        status = 'DIFFERS' if entry['failures'] else 'same' if entry['runs'] else 'UNCHECKED'
        print(f"{status:9} {name:44} {entry['states']:4} states {entry['runs']:6} runs "
              f"{entry['skipped'] - entry['moved']:5} not returning {entry['moved']:4} layout-dependent")
        if entry['failures']:
            failed.append(name)
            print(f"          {entry['failures'][0]}")
        elif not entry['runs']:
            unchecked.append(name)
            print(f"          {sorted(entry['reasons'])[:3]}")

    seen = {}
    for result in results:
        for pc, outcomes in result['branches'].items():
            seen.setdefault(pc, set()).update(outcomes)
    both = sum(len(outcomes) == 2 for outcomes in seen.values())
    print(f'{sum(e["runs"] for e in summary.values())} identical runs; of {len(seen)} reference branches '
          f'reached, {both} went both ways')
    if unchecked:
        print(f'not checked: {", ".join(unchecked)}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
