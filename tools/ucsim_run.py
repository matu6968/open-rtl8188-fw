#!/usr/bin/env python3
"""Run an 8051 image in ucsim_51, the SDCC 8051 simulator.

Code is loaded at the chip's CODE_BASE. An optional ROM image is loaded at 0 first, and
the image is loaded over it. XRAM is cleared before the run. ucsim keeps a
10 000-record execution history, so the run is stepped in batches and the
history is collected after each batch.

This is the execution engine for firmware images. The Python profiles in
sim8051.py remain for the 8192CU replay scripts and their ROM stubs.
"""
import argparse
import pathlib
import re
import subprocess
import tempfile

from chip_config import chip

UCSIM = 'ucsim_51'
BASE = chip.CODE_BASE
SIG = chip.HEARTBEAT_ADDRESSES

HIST = re.compile(
    r'^(0x[0-9a-fA-F]+)\s+\?\s+(.+?)(?:\s+\((\d+) times\))?\s*$'
)
CALL = re.compile(r'\b(?:LCALL|ACALL|LJMP|AJMP)\s+(0x[0-9a-fA-F]+)\b')
DUMP = re.compile(r'^(0x[0-9a-fA-F]+)\s+((?:[0-9a-fA-F]{2}\s+)+)')
PC_RE = re.compile(r'\bPC=\s*(0x[0-9a-fA-F]+)')
INST_RE = re.compile(r'\bInst=\s*(\d+)')
STATE_PC = re.compile(r'^CPU state=.+ PC=\s*(0x[0-9a-fA-F]+)', re.MULTILINE)
BREAK_PC = re.compile(r'^Stop at (0x[0-9a-fA-F]+): .*Breakpoint', re.MULTILINE)


def ihex(base, data):
    lines = []
    data = bytes(data)
    for off in range(0, len(data), 16):
        chunk = data[off:off + 16]
        addr = (base + off) & 0xFFFF
        rec = bytes([len(chunk), (addr >> 8) & 0xFF, addr & 0xFF, 0x00]) + chunk
        cks = (256 - (sum(rec) & 0xFF)) & 0xFF
        lines.append(':' + rec.hex().upper() + f'{cks:02X}')
    lines.append(':00000001FF')
    return '\n'.join(lines) + '\n'


def run_until(segments, entry, stop, *, setup=(), observe=(), checkpoints=(), steps=256):
    """Load CODE segments and require the requested PC within a step budget."""
    with tempfile.TemporaryDirectory() as tmp:
        commands = []
        for index, (base, data) in enumerate(segments):
            path = pathlib.Path(tmp) / f'code{index}.ihx'
            path.write_text(ihex(base, data))
            commands.append(f'file "{path}"')
        commands.extend(setup)
        commands.append(f'pc {entry:#06x}')
        for address, actions in checkpoints:
            commands.extend((f'tbreak {address:#06x}', f'step {steps}', *actions))
        commands.extend((f'break {stop:#06x}', f'step {steps}'))
        commands.extend(observe)
        commands.extend(('state', 'quit'))
        proc = subprocess.run([UCSIM, '-q', '-R', '1', '-c', '-'],
                              input='\n'.join(commands) + '\n', text=True,
                              capture_output=True, timeout=10, check=True)
    output = proc.stdout + proc.stderr
    pc = STATE_PC.search(output)
    expected_stops = [address for address, _ in checkpoints] + [stop]
    visited_stops = [int(address, 16) for address in BREAK_PC.findall(output)]
    if pc is None or int(pc[1], 16) != stop or visited_stops != expected_stops:
        raise RuntimeError(f'uCsim did not reach {stop:#06x} through {expected_stops[:-1]}\n{output[-1800:]}')
    return output


def dump_bytes(output, address, count):
    """Extract a hex-format dump, including output interleaved with console echo."""
    match = re.search(rf'0x0*{address:x} ((?:[0-9a-f]{{2}} ){{{count}}})', output)
    if match is None:
        raise AssertionError(f'no uCsim dump at {address:#06x}\n{output[-2400:]}')
    return bytes.fromhex(match[1])


def execute(img, rom, steps, base=BASE, entry=None):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        files = []
        if rom is not None:
            (tmp / 'rom.ihx').write_text(ihex(0, rom))
            files.append(tmp / 'rom.ihx')
        (tmp / 'image.ihx').write_text(ihex(base, img))
        files.append(tmp / 'image.ihx')
        # ROM first, then the image, so the load address holds the image and not the
        # dumper bytes that the dump file stores in that window.
        start = base if entry is None else entry
        cmd = [f'file "{path}"' for path in files]
        cmd += ['fill xram 0x0000 0xffff 0', f'pc {start:#06x}',
                f'step {steps}', 'history list 10000',
                'state', 'dump xram 0x0000 0x0fff', 'quit']
        proc = subprocess.run(
            [UCSIM, '-q', '-c', '-'],
            input='\n'.join(cmd) + '\n',
            text=True, capture_output=True, check=False,
        )
    text = proc.stdout + proc.stderr
    return parse(text, steps)


def parse(text, steps):
    calls = {}
    executed = {}
    xram = {}
    pc = None
    inst = None
    notes = []
    in_dump = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('dump xram'):
            in_dump = True
            continue
        if in_dump:
            m = DUMP.match(stripped)
            if m:
                addr = int(m.group(1), 16)
                for i, byte in enumerate(m.group(2).split()):
                    val = int(byte, 16)
                    if val:
                        xram[addr + i] = val
                continue
        hm = HIST.match(stripped)
        if hm:
            addr = int(hm.group(1), 16)
            body = hm.group(2)
            times = int(hm.group(3) or 1)
            if addr < BASE:
                executed[addr] = executed.get(addr, 0) + times
            cm = CALL.search(body)
            if cm:
                target = int(cm.group(1), 16)
                if target < BASE:
                    calls[target] = calls.get(target, 0) + times
            continue
        if stripped.startswith(('Stack overflow', 'Erroneous', 'Stop at',
                                'Warning:')):
            notes.append(stripped)
        pm = PC_RE.search(stripped)
        if pm and 'frequency=' in stripped:
            pc = int(pm.group(1), 16)
        im = INST_RE.search(stripped)
        if im:
            inst = int(im.group(1))
    sig = tuple(xram.get(a, 0) for a in SIG)
    return {
        'pc': pc,
        'inst': inst,
        'steps': steps,
        'calls': calls,
        'executed': executed,
        'xram': xram,
        'sig': sig,
        'sig_ok': sig == (0xA5, 0x5A, 0xA5),
        'notes': notes,
    }


def fmt_counts(counts, n=12):
    if not counts:
        return 'none'
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    head = ' '.join(f'{a:04X}x{c}' for a, c in items[:n])
    extra = '' if len(items) <= n else f' (+{len(items) - n} more)'
    sites = sum(counts.values())
    return f'{len(counts)} addresses, {sites} events: {head}{extra}'


def fmt_xram(xram, limit=0x1000, n=12):
    items = [(a, v) for a, v in sorted(xram.items()) if a < limit]
    if not items:
        return 'none'
    head = ' '.join(f'{a:04X}={v:02X}' for a, v in items[:n])
    extra = '' if len(items) <= n else f' (+{len(items) - n} more)'
    return f'{len(items)} non-zero bytes: {head}{extra}'


def report(name, result, signature):
    pc = f'{result["pc"]:04X}' if result['pc'] is not None else 'unknown'
    note = '; '.join(result.get('notes') or []) or 'none'
    lines = [
        f'{name}: ucsim inst-counter={result["inst"]} stop-PC={pc}',
        f'  simulator: {note}',
        f'  calls below {BASE:#06x}: {fmt_counts(result["calls"])}',
        f'  instructions below {BASE:#06x}: {fmt_counts(result["executed"])}',
        f'  XRAM < 0x1000: {fmt_xram(result["xram"])}',
    ]
    if signature:
        a, b, c = result['sig']
        lines.append(
            '  signature ' + '/'.join(f'{x:04X}' for x in SIG) + f'={a:02X}/{b:02X}/{c:02X}'
            f' expected A5/5A/A5 {"ok" if result["sig_ok"] else "missing"}'
        )
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('--rom')
    ap.add_argument('--steps', type=int, default=20000)
    ap.add_argument('--base', type=lambda x: int(x, 0), default=BASE)
    args = ap.parse_args()
    img = pathlib.Path(args.image).read_bytes()
    rom = pathlib.Path(args.rom).read_bytes() if args.rom else None
    result = execute(img, rom, args.steps, args.base)
    print('\n'.join(report('image', result, signature=True)))


if __name__ == '__main__':
    main()
