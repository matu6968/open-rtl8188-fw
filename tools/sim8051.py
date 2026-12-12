#!/usr/bin/env python3
"""8051 emulator profiles for the CUS, RTL8188FTV and RTL8188E images.

The opcode core is the interpreter in third_party/rtl8192cu/sim8051.py. This
module does not change that file. A profile selects the load address, the
halt slots, and what a fetch below the image does.

  python3 sim8051.py --chip 8188f IMAGE [--rom bootrom.bin] [--steps N]
  python3 sim8051.py --chip 8188e IMAGE [--rom bootrom.bin] [--steps N]
  python3 sim8051.py --chip 8192cu IMAGE --script COMMANDS

8188F fetches below 0x8000, and 8188E fetches below 0x4000, are logged and
returned from until --rom is given. They do not use the CUS helpers at
0x29D9 / 0x3754 / 0x2A7F / 0x2FD9.
"""
import argparse
import importlib.util
import pathlib
import sys

_CUS = pathlib.Path(__file__).resolve().parent / 'third_party' / 'rtl8192cu' / 'sim8051.py'
_spec = importlib.util.spec_from_file_location('cus_sim8051', _CUS)
cus = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cus)

CHIPS = {
    '8192cu': {
        'base': 0x4000,
        'entry': 0x5559,
        'sp': 0x40,
        'sentinel': True,
        'halt_slots': set(cus.HALT_SLOTS),
        'stubs': True,
    },
    '8188f': {
        'base': 0x8000,
        'entry': 0x8000,
        'sp': 0x07,
        'sentinel': False,
        'halt_slots': set(),
        'stubs': False,
    },
    '8188e': {
        'base': 0x4000,
        'entry': 0x4000,
        'sp': 0x07,
        'sentinel': False,
        'halt_slots': set(),
        'stubs': False,
    },
}

# Header signatures whose 32-byte prefix is not code. Mask is the chip nibble.
HEADER_SIG = {
    '8188f': 0x88F0,
    '8188e': 0x88E0,
}


class Sim(cus.Sim):
    def __init__(self, img, chip='8188f', rom=None, rom_stop=False, base=None):
        if chip not in CHIPS:
            raise ValueError(chip)
        self.chip = chip
        self.profile = CHIPS[chip]
        if base is None:
            base = self.profile['base']
        super().__init__(img, base, rom_stop)
        self.rom = rom
        self.halt_slots = set(self.profile['halt_slots'])
        self.stubs = self.profile['stubs']
        if not self.stubs:
            self.W1C = set()
        self.watch = set()
        self.hit = set()

    def rd_code(self, a):
        if self.base <= a < self.base + len(self.img):
            return self.img[a - self.base]
        if self.rom is not None and 0 <= a < len(self.rom):
            return self.rom[a]
        return None

    def chk_halt(self, t):
        if t in self.halt_slots:
            self.halted = f'halt slot {t:04X}'
            return False
        return True

    def rom_call(self, addr):
        if self.stubs:
            return super().rom_call(addr)
        self.rom_calls[addr] = self.rom_calls.get(addr, 0) + 1
        self.steps += 1
        if self.rom_stop:
            self.halted = f'ROM call {addr:04X} (rom-stop)'
            return False
        return True

    def step(self):
        if self.pc in self.watch:
            self.hit.add(self.pc)
        prev = self.pc
        ok = super().step()
        if (self.rom is not None and prev >= self.base and self.pc < self.base
                and self.pc < len(self.rom)):
            self.rom_calls[self.pc] = self.rom_calls.get(self.pc, 0) + 1
        return ok


def push_sentinel(sim):
    sim.push(0xDE)
    sim.push(0x7E)


def run_script(sim, path):
    """CUS H2C/FWISR replay. Command addresses are the 8192CU map."""
    for line in open(path):
        line = line.split('#')[0].strip()
        if not line:
            continue
        parts = line.split()
        n0 = len(sim.reg_writes)
        if parts[0] == 'idpoke':
            a = int(parts[1], 16)
            b = bytes.fromhex(parts[2])
            for i, v in enumerate(b):
                sim.idata[a + i] = v
            print(f'[idpok] idata {a:02X} <= {parts[2]}')
            continue
        if parts[0] == 'poke':
            a = int(parts[1], 16)
            b = bytes.fromhex(parts[2])
            for i, v in enumerate(b):
                sim.xdata[a + i] = v
            print(f'[poke ] 0x{a:04X} <= {parts[2]} (hw latch)')
            continue
        if parts[0] == 'ext':
            a = int(parts[1], 16)
            b = bytes.fromhex(parts[2])
            for i, v in enumerate(b):
                sim.xdata[a + i] = v
            print(f'[ext  ] 0x{a:04X} <= {parts[2]}')
            continue
        if parts[0] == 'state':
            print(f'[state] 01C6={sim.xdata[0x01C6]:02X} 01CC={sim.xdata[0x01CC]:02X} '
                  f'TXPAUSE={sim.xdata[0x0522]:02X} 013C-F={sim.xdata[0x013C:0x0140].hex()} '
                  f'8B0C/0D/10={sim.xdata[0x8B0C]:02X}/{sim.xdata[0x8B0D]:02X}/{sim.xdata[0x8B10]:02X} '
                  f'8B2C-37={sim.xdata[0x8B2C:0x8B38].hex()} 8B51={sim.xdata[0x8B51]:02X} '
                  f'IDATA21/22={sim.idata[0x21]:02X}/{sim.idata[0x22]:02X}')
            continue
        if parts[0] == 'box':
            n = int(parts[1])
            b = bytes.fromhex(parts[2])
            for i, v in enumerate(b[:4]):
                sim.xdata[0x01D0 + 4 * n + i] = v
            sim.xdata[0x01CC] |= 1 << n
            entry, tag = 0x5559, f'box {n} {parts[2]}'
        elif parts[0] == 'call':
            entry, tag = int(parts[1], 16), f'call {parts[1]}'
        elif parts[0] == 'fwisr':
            bb = bytes.fromhex(parts[1].replace(':', ''))
            for i in range(4):
                sim.xdata[0x0134 + i] = bb[i] if i < len(bb) else 0
            sim.idata[0x28:0x2C] = b'\xff' * 4
            sim.xdata[0x01CF] = bb[0]
            sim.sfr[0xA8 - 0x80] = 0x80
            entry, tag = 0x60F2, f'fwisr {parts[1]}'
        else:
            print(f'[?    ] {line}')
            continue
        sim.halted = None
        sim.set_sp(0x40)
        sim.push(0xDE)
        sim.push(0x7E)
        sim.pc = entry
        sim.run(200000)
        w = sim.reg_writes[n0:]
        print(f'[{tag[:14]:14s}] {sim.steps:7d} steps  halt={sim.halted}  '
              f'regwrites={len(w)}: ' + ' '.join(
                  f'{a:04X}<={v:02X}@{pc:04X}' for _, a, v, pc in w[:14]))


def prepare(sim, entry, sp, sentinel):
    sim.set_sp(sp)
    if sentinel:
        push_sentinel(sim)
    sim.pc = entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('img')
    ap.add_argument('--chip', choices=sorted(CHIPS), default='8188f')
    ap.add_argument('--base', type=lambda x: int(x, 0))
    ap.add_argument('--steps', type=int, default=200000)
    ap.add_argument('--entry', type=lambda x: int(x, 0))
    ap.add_argument('--sp', type=lambda x: int(x, 0))
    ap.add_argument('--rom', help='CODE bytes at address 0, overlaid by the image')
    ap.add_argument('--trace', action='store_true')
    ap.add_argument('--script', help='8192CU H2C/FWISR replay script')
    ap.add_argument('--rom-stop', action='store_true')
    ap.add_argument('--watch', default='', help='comma-separated PCs to record')
    args = ap.parse_args()

    img = pathlib.Path(args.img).read_bytes()
    header = HEADER_SIG.get(args.chip)
    if header is not None and len(img) >= 32:
        sig = int.from_bytes(img[:2], 'little')
        if sig & 0xFFF0 == header:
            img = img[32:]
    rom = pathlib.Path(args.rom).read_bytes() if args.rom else None
    sim = Sim(img, chip=args.chip, rom=rom, rom_stop=args.rom_stop, base=args.base)
    if args.watch:
        sim.watch = {int(x, 0) for x in args.watch.split(',') if x}
    prof = sim.profile
    entry = prof['entry'] if args.entry is None else args.entry
    sp = prof['sp'] if args.sp is None else args.sp
    if args.script:
        if args.chip != '8192cu':
            sys.exit('replay scripts are the 8192CU mailbox map; pass --chip 8192cu')
        prepare(sim, entry, sp, True)
        run_script(sim, args.script)
        return
    prepare(sim, entry, sp, prof['sentinel'] if args.entry is None else prof['sentinel'])
    h = sim.run(args.steps, trace=args.trace)
    print(f'chip={args.chip} base={sim.base:#06x} ran {sim.steps} steps, halted: {h}')
    if sim.hit:
        print('  hit: ' + ' '.join(f'{a:04X}' for a in sorted(sim.hit)))
    if sim.rom_calls:
        print('  ROM calls: ' + ' '.join(f'{a:04X}x{n}' for a, n in
                                         sorted(sim.rom_calls.items())))
    if sim.reg_writes:
        print('  reg writes (last 10): ' + ' '.join(
            f'{a:04X}<={v:02X}' for _, a, v, _ in sim.reg_writes[-10:]))


if __name__ == '__main__':
    main()
