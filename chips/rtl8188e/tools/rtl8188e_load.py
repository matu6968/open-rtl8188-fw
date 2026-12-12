#!/usr/bin/env python3
"""Load an RTL8188EUS 8051 image, or pull the 64 KB code space out of one.

The download sequence matches rtl8xxxu_download_firmware for this chip:
REG_MCU_FW_DL at 0x0080, 4 KB pages at 0x1000 in 128-byte writes. The 8051
reset is rtl8188eu_reset_8051 (SYS_FUNC CPU enable only). --vendor-reset
uses _8051Reset88E instead. This is not the RTL8188FTV RSV_CTRL bit 0
sequence. The loader does not write eFuse.

Each upload power-cycles the dongle first. Opening /dev/ttyUSB0 releases
the relay (VCC off); closing it restores power. rtl8xxxu, 8188eu and
r8188eu are removed while VCC is down.

The mailbox is REG_HMEBOX_EXT_0 (0x01F0) and REG_HMEBOX_EXT_1 (0x01F4).

  python3 chips/rtl8188e/tools/rtl8188e_load.py heartbeat
  python3 chips/rtl8188e/tools/rtl8188e_load.py dump -o fixtures/local/rtl8188e-bootrom.bin
  python3 chips/rtl8188e/tools/rtl8188e_load.py stock
  python3 chips/rtl8188e/tools/rtl8188e_load.py check-rom fixtures/local/rtl8188e-bootrom.bin

If the process is not root it re-executes through `sudo -A`. SUDO_ASKPASS
defaults to /usr/bin/ssh-askpass. check-rom does not need root.
"""
import argparse
import os
import pathlib
import subprocess
import sys
import time

import _shared  # noqa: F401
import image_map

import usb.core

from paths import BUILD, FIXTURES

VID = 0x0BDA
DEFAULT_PID = 0x8179
REQ = 0x05
READ = 0xC0
WRITE = 0x40

REG_SYS_FUNC = 0x0002
REG_APS_FSMCO = 0x0004
REG_RSV_CTRL = 0x001C
REG_AFE_XTAL_CTRL = 0x0024
REG_LPLDO_CTRL = 0x0023
REG_MCU_FW_DL = 0x0080
REG_CR = 0x0100
REG_FW_START = 0x1000
PAGE = 4096
BLOCK = 128
# rtl8188eu_power_on CR bits, excluding MAC TX/RX.
CR_ENABLE = 0x063F
HOLD = pathlib.Path('/run/modprobe.d/rtl8188e-hold.conf')
HELD_MODULES = ('rtl8xxxu', '8188eu', 'r8188eu')

SYS_FUNC_CPU_ENABLE = 1 << 10
SYS_FUNC_BBRSTB = 1 << 0
SYS_FUNC_BB_GLB_RSTN = 1 << 1
MCU_FW_DL_ENABLE = 1 << 0
MCU_FW_DL_READY = 1 << 1
MCU_FW_DL_CSUM_REPORT = 1 << 2
MCU_WINT_INIT_READY = 1 << 6
MCU_FW_RAM_SEL = 1 << 7

MBOX = 0x01F0
ACK = 0x01F4
PHASE = 0x01F5
PHASE_RUN = 0x11
PHASE_DONE = 0x22
HEART_A = 0xA5
HEART_B = 0x5A


def ensure_root():
    if os.geteuid() == 0:
        return
    import site
    askpass = os.environ.get('SUDO_ASKPASS', '/usr/bin/ssh-askpass')
    if not pathlib.Path(askpass).is_file():
        sys.exit(f'{askpass} is missing; set SUDO_ASKPASS')
    os.environ['SUDO_ASKPASS'] = askpass
    user_site = site.getusersitepackages()
    previous = os.environ.get('PYTHONPATH', '')
    pythonpath = user_site if not previous else user_site + os.pathsep + previous
    print(f're-exec as root via sudo -A ({askpass})', flush=True)
    os.execvpe('sudo', ['sudo', '-A', 'env', f'PYTHONPATH={pythonpath}',
                        sys.executable, *sys.argv], os.environ)


def nodes(pid):
    found = []
    root = pathlib.Path('/sys/bus/usb/devices')
    if not root.is_dir():
        return found
    for node in root.iterdir():
        try:
            vid = int((node / 'idVendor').read_text(), 16)
            product = int((node / 'idProduct').read_text(), 16)
            devnum = (node / 'devnum').read_text().strip()
        except (OSError, ValueError):
            continue
        if vid == VID and product == pid:
            found.append((node.name, devnum))
    return found


def hold_driver():
    """Stop udev from binding a driver the moment VCC returns."""
    HOLD.parent.mkdir(parents=True, exist_ok=True)
    HOLD.write_text(''.join(f'install {name} /bin/false\n' for name in HELD_MODULES))


def release_driver():
    HOLD.unlink(missing_ok=True)
    subprocess.run(['modprobe', 'rtl8xxxu'],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def unload_drivers():
    for name in HELD_MODULES:
        subprocess.run(['modprobe', '-r', name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def power_cycle(port, off_s, timeout, pid):
    """Open the serial port to drop VCC, close it to restore power."""
    import serial

    before = nodes(pid)
    print(f'relay release {port} for {off_s:.1f}s (was {before or "absent"})',
          flush=True)
    ser = serial.Serial(port)
    try:
        deadline = time.monotonic() + off_s
        while time.monotonic() < deadline:
            time.sleep(0.05)
        if nodes(pid):
            print('warning: card still enumerated while the relay is released',
                  flush=True)
        hold_driver()
        unload_drivers()
    finally:
        ser.close()
    print('relay closed, waiting for the card', flush=True)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        now = nodes(pid)
        if now and now != before:
            print(f'card back {VID:04x}:{pid:04x} {now[0][0]} devnum {now[0][1]}',
                  flush=True)
            time.sleep(0.4)
            return
        time.sleep(0.1)
    sys.exit(f'card did not return within {timeout:.0f}s of closing {port}')


def read(dev, addr, n):
    last = None
    for _attempt in range(8):
        try:
            data = bytes(dev.ctrl_transfer(READ, REQ, addr, 0, n, timeout=1000))
        except usb.core.USBError as exc:
            last = exc
            time.sleep(0.2)
            continue
        if len(data) == n:
            return data
        last = usb.core.USBError(f'short read {addr:#06x}: {len(data)}/{n}')
        time.sleep(0.2)
    raise last


def write(dev, addr, data):
    last = None
    for _attempt in range(8):
        try:
            wrote = dev.ctrl_transfer(WRITE, REQ, addr, 0, data, timeout=1000)
        except usb.core.USBError as exc:
            last = exc
            time.sleep(0.2)
            continue
        if wrote == len(data):
            return
        last = usb.core.USBError(f'short write {addr:#06x}: {wrote}/{len(data)}')
        time.sleep(0.2)
    raise last


def read8(dev, addr):
    return read(dev, addr, 1)[0]


def write8(dev, addr, val):
    write(dev, addr, bytes([val & 0xFF]))


def read16(dev, addr):
    return int.from_bytes(read(dev, addr, 2), 'little')


def write16(dev, addr, val):
    write(dev, addr, (val & 0xFFFF).to_bytes(2, 'little'))


def read32(dev, addr):
    return int.from_bytes(read(dev, addr, 4), 'little')


def write32(dev, addr, val):
    write(dev, addr, (val & 0xFFFFFFFF).to_bytes(4, 'little'))


def claim(dev):
    if dev.is_kernel_driver_active(0):
        dev.detach_kernel_driver(0)
    dev.set_configuration()
    usb.util.claim_interface(dev, 0)


def power_on(dev):
    """rtl8188e_disabled_to_emu + rtl8188e_emu_to_active + rtl8188eu_power_on."""
    val = read16(dev, REG_APS_FSMCO)
    val &= ~((1 << 11) | (1 << 12))
    write16(dev, REG_APS_FSMCO, val)
    ready = False
    for _ in range(1000):
        if read32(dev, REG_APS_FSMCO) & (1 << 17):
            ready = True
            break
        time.sleep(0.001)
    print(f'APS_FSMCO power-ready={ready} '
          f'{read32(dev, REG_APS_FSMCO):#010x}', flush=True)
    sysf = read8(dev, REG_SYS_FUNC) & ~(SYS_FUNC_BBRSTB | SYS_FUNC_BB_GLB_RSTN)
    write8(dev, REG_SYS_FUNC, sysf)
    write32(dev, REG_AFE_XTAL_CTRL, read32(dev, REG_AFE_XTAL_CTRL) | (1 << 23))
    fsm = read16(dev, REG_APS_FSMCO) & ~(1 << 15)
    write16(dev, REG_APS_FSMCO, fsm)
    fsm = read16(dev, REG_APS_FSMCO) & ~((1 << 11) | (1 << 12))
    write16(dev, REG_APS_FSMCO, fsm)
    write32(dev, REG_APS_FSMCO, read32(dev, REG_APS_FSMCO) | (1 << 8))
    enabled = False
    for _ in range(1000):
        if (read32(dev, REG_APS_FSMCO) & (1 << 8)) == 0:
            enabled = True
            break
        time.sleep(0.001)
    print(f'APS_FSMCO mac-enable-cleared={enabled} '
          f'{read32(dev, REG_APS_FSMCO):#010x}', flush=True)
    write8(dev, REG_LPLDO_CTRL, read8(dev, REG_LPLDO_CTRL) & ~(1 << 4))
    write16(dev, REG_CR, CR_ENABLE)


def reset_8051_eu(dev):
    """rtl8188eu_reset_8051: toggle SYS_FUNC CPU enable. No RSV_CTRL write."""
    sysf = read16(dev, REG_SYS_FUNC) & ~SYS_FUNC_CPU_ENABLE
    write16(dev, REG_SYS_FUNC, sysf)
    write16(dev, REG_SYS_FUNC, sysf | SYS_FUNC_CPU_ENABLE)


def reset_8051_vendor(dev):
    """_8051Reset88E: MCU IO wrapper, then the same CPU enable bit."""
    write8(dev, REG_RSV_CTRL, read8(dev, REG_RSV_CTRL) & ~0x02)
    write8(dev, REG_RSV_CTRL + 1, read8(dev, REG_RSV_CTRL + 1) & ~0x08)
    write8(dev, REG_SYS_FUNC + 1, read8(dev, REG_SYS_FUNC + 1) & ~0x04)
    write8(dev, REG_RSV_CTRL, read8(dev, REG_RSV_CTRL) & ~0x02)
    write8(dev, REG_RSV_CTRL + 1, read8(dev, REG_RSV_CTRL + 1) | 0x08)
    write8(dev, REG_SYS_FUNC + 1, read8(dev, REG_SYS_FUNC + 1) | 0x04)


def download(dev, image):
    write8(dev, REG_SYS_FUNC + 1, read8(dev, REG_SYS_FUNC + 1) | 0x04)
    write16(dev, REG_SYS_FUNC, read16(dev, REG_SYS_FUNC) | SYS_FUNC_CPU_ENABLE)
    if read8(dev, REG_MCU_FW_DL) & MCU_FW_RAM_SEL:
        print('8051 already marked RAM, resetting before download', flush=True)
        write8(dev, REG_MCU_FW_DL, 0x00)
        reset_8051_eu(dev)
    write8(dev, REG_MCU_FW_DL, read8(dev, REG_MCU_FW_DL) | MCU_FW_DL_ENABLE)
    write32(dev, REG_MCU_FW_DL, read32(dev, REG_MCU_FW_DL) & ~(1 << 19))
    write8(dev, REG_MCU_FW_DL, read8(dev, REG_MCU_FW_DL) | MCU_FW_DL_CSUM_REPORT)
    pages = (len(image) + PAGE - 1) // PAGE
    for i in range(pages):
        page = image[i * PAGE:(i + 1) * PAGE]
        write8(dev, REG_MCU_FW_DL + 2,
               (read8(dev, REG_MCU_FW_DL + 2) & 0xF8) | (i & 7))
        off = 0
        while off < len(page):
            chunk = page[off:off + BLOCK]
            write(dev, REG_FW_START + off, chunk)
            off += len(chunk)
    write16(dev, REG_MCU_FW_DL, read16(dev, REG_MCU_FW_DL) & ~MCU_FW_DL_ENABLE)
    print(f'REG_MCU_FW_DL after download {read32(dev, REG_MCU_FW_DL):#010x}',
          flush=True)


def start_cpu(dev, vendor_reset):
    val = read32(dev, REG_MCU_FW_DL)
    if not (val & MCU_FW_DL_CSUM_REPORT):
        print(f'checksum flag clear ({val:#010x}), setting it', flush=True)
        write8(dev, REG_MCU_FW_DL, read8(dev, REG_MCU_FW_DL) | MCU_FW_DL_CSUM_REPORT)
        val = read32(dev, REG_MCU_FW_DL)
    val |= MCU_FW_DL_READY
    val &= ~MCU_WINT_INIT_READY
    write32(dev, REG_MCU_FW_DL, val)
    if vendor_reset:
        print('8051 reset: vendor _8051Reset88E', flush=True)
        reset_8051_vendor(dev)
    else:
        print('8051 reset: rtl8188eu_reset_8051', flush=True)
        reset_8051_eu(dev)


def probe_mailbox(dev):
    first = read(dev, MBOX, 6)
    time.sleep(0.02)
    second = read(dev, MBOX, 6)
    print(f'mailbox 0x{MBOX:04X} before download '
          f'{first.hex()} then {second.hex()}', flush=True)


def clear_mailbox(dev):
    write(dev, MBOX, bytes(6))


def open_dev(pid):
    dev = usb.core.find(idVendor=VID, idProduct=pid)
    if dev is None:
        sys.exit(f'no {VID:04x}:{pid:04x} after power cycle')
    claim(dev)
    return dev


def load_image(dev, image, vendor_reset):
    power_on(dev)
    probe_mailbox(dev)
    clear_mailbox(dev)
    download(dev, image)
    clear_mailbox(dev)
    start_cpu(dev, vendor_reset)


def cmd_heartbeat(dev, vendor_reset):
    image = (BUILD / 'diagnostics' / 'heartbeat.bin').read_bytes()
    load_image(dev, image, vendor_reset)
    if wait_heartbeat(dev):
        return
    if vendor_reset:
        sys.exit('heartbeat missing after vendor reset')
    print('EU reset did not publish the signature, trying vendor reset',
          flush=True)
    start_cpu(dev, True)
    if not wait_heartbeat(dev):
        sys.exit('heartbeat missing after vendor reset')


def wait_heartbeat(dev):
    deadline = time.monotonic() + 3.0
    last = b''
    while time.monotonic() < deadline:
        last = read(dev, MBOX, 6)
        if last[0] == HEART_A and last[1] == HEART_B and last[5] == HEART_A:
            print(f'heartbeat ok {last.hex()}', flush=True)
            return True
        time.sleep(0.05)
    print(f'heartbeat missing, mailbox {last.hex()}', flush=True)
    return False


def poll_ready(dev):
    """Checksum report, then WINTINI_RDY, as rtl8xxxu_start_firmware does."""
    deadline = time.monotonic() + 0.05
    val = read32(dev, REG_MCU_FW_DL)
    while time.monotonic() < deadline:
        val = read32(dev, REG_MCU_FW_DL)
        if val & MCU_FW_DL_CSUM_REPORT:
            break
        time.sleep(0.001)
    print(f'checksum report {(val & MCU_FW_DL_CSUM_REPORT) != 0} '
          f'REG_MCU_FW_DL={val:#010x}', flush=True)
    deadline = time.monotonic() + 0.2
    while time.monotonic() < deadline:
        val = read32(dev, REG_MCU_FW_DL)
        if val & MCU_WINT_INIT_READY:
            print(f'WINTINI_RDY set REG_MCU_FW_DL={val:#010x}', flush=True)
            return True
        time.sleep(0.001)
    print(f'WINTINI_RDY clear REG_MCU_FW_DL={val:#010x}', flush=True)
    return False


def cmd_stock(dev, image_path, vendor_reset):
    image = image_map.load_payload(image_path)
    load_image(dev, image, vendor_reset)
    if poll_ready(dev):
        return
    if vendor_reset:
        sys.exit('stock image did not set WINTINI_RDY')
    print('EU reset did not set WINTINI_RDY, trying vendor reset', flush=True)
    start_cpu(dev, True)
    if not poll_ready(dev):
        sys.exit('stock image did not set WINTINI_RDY')


def describe(rom):
    def non_ff(chunk):
        return sum(1 for b in chunk if b != 0xFF)

    lines = [f'length {len(rom)}']
    if image_map.is_ftv_rom(rom):
        lines.append('starts with the RTL8188FTV reset; not an 8188E ROM')
    if len(rom) >= 0x8000 and rom[:0x4000] == rom[0x4000:0x8000]:
        lines.append('0x0000-0x3FFF mirrors 0x4000-0x7FFF')
    else:
        lines.append('low 16 KB does not mirror the next 16 KB')
    for base, end, title in ((0, 0x4000, 'below 0x4000'),
                             (0x4000, min(len(rom), 0x8000), '0x4000-0x7FFF'),
                             (0x8000, min(len(rom), 0x10000), 'from 0x8000')):
        if end <= base or base >= len(rom):
            continue
        chunk = rom[base:end]
        present = non_ff(chunk)
        lines.append(f'{title}: {present}/{len(chunk)} bytes are not 0xFF')
    ff_pages = []
    for page in range(0, len(rom), 256):
        if rom[page:page + 256] == b'\xFF' * len(rom[page:page + 256]):
            ff_pages.append(page)
    if ff_pages:
        runs = []
        start = prev = ff_pages[0]
        for page in ff_pages[1:]:
            if page == prev + 256:
                prev = page
                continue
            runs.append((start, prev + 256))
            start = prev = page
        runs.append((start, prev + 256))
        shown = ' '.join(f'{a:#06x}-{b:#06x}' for a, b in runs[:12])
        extra = '' if len(runs) <= 12 else f' (+{len(runs) - 12} more)'
        lines.append(f'all-0xFF 256 B pages: {shown}{extra}')
    else:
        lines.append('no all-0xFF 256 B page')
    return lines


def report_dump(rom, image, out):
    for line in describe(rom):
        print(line, flush=True)
    own = image
    if rom[0x4000:0x4000 + len(own)] == own:
        print('0x4000 matches the dumper image (IMEM, not BootROM)', flush=True)
    else:
        print('0x4000 does not match the dumper image', flush=True)
    payload = image_map.load_payload(image_map.EUS_IMAGE)
    print('static ROM calls:', flush=True)
    try:
        for line in image_map.check_rom(rom, payload):
            print(line, flush=True)
    except SystemExit as exc:
        print(exc, flush=True)
    if out is not None:
        print(f'wrote {out}', flush=True)


def cmd_dump(dev, out, vendor_reset):
    image = (BUILD / 'diagnostics' / 'romdump.bin').read_bytes()
    load_image(dev, image, vendor_reset)
    if not wait_phase(dev) and not vendor_reset:
        print('EU reset did not reach phase 0x11, trying vendor reset',
              flush=True)
        start_cpu(dev, True)
        if not wait_phase(dev):
            sys.exit('dumper did not reach phase 0x11')
    elif not wait_phase(dev):
        sys.exit('dumper did not reach phase 0x11')
    mem = bytearray(0x10000)
    filled = bytearray(0x10000)
    expect = 1
    count = 0
    stall = time.monotonic()
    while count < 0x10000:
        block = read(dev, MBOX, 4)
        seq, data, addr = block[0], block[1], block[2] | (block[3] << 8)
        if seq == 0 or seq != expect or addr != count:
            if time.monotonic() - stall > 5.0:
                sys.exit(f'stalled at {count:#06x}, saw seq {seq:#04x} '
                         f'addr {addr:#06x}, expected seq {expect:#04x}')
            continue
        check = read(dev, MBOX, 4)
        if check[0] != seq or check[2] | (check[3] << 8) != addr or check[1] != data:
            continue
        mem[addr] = data
        filled[addr] = 1
        write8(dev, ACK, seq)
        count += 1
        expect = 1 if seq == 255 else seq + 1
        stall = time.monotonic()
        if count % 4096 == 0:
            print(f'dumped {count:#06x}', flush=True)
    if read8(dev, PHASE) != PHASE_DONE:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and read8(dev, PHASE) != PHASE_DONE:
            time.sleep(0.01)
    missing = filled.count(0)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(mem)
    print(f'wrote {out} ({len(mem)} bytes, unfilled {missing})', flush=True)
    report_dump(mem, image, None)


def wait_phase(dev):
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if read8(dev, PHASE) == PHASE_RUN:
            return True
        time.sleep(0.05)
    print(f'dumper phase not 0x11, mailbox {read(dev, MBOX, 6).hex()}',
          flush=True)
    return False


def cmd_check_rom(path):
    rom = path.read_bytes()
    payload = image_map.load_payload(image_map.EUS_IMAGE)
    image = BUILD / 'diagnostics' / 'romdump.bin'
    own = image.read_bytes() if image.is_file() else b''
    for line in describe(rom):
        print(line)
    if own and rom[0x4000:0x4000 + len(own)] == own:
        print('0x4000 matches the dumper image (IMEM, not BootROM)')
    for line in image_map.check_rom(rom, payload):
        print(line)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--serial', default='/dev/ttyUSB0')
    common.add_argument('--off', type=float, default=2.0)
    common.add_argument('--pid', type=lambda x: int(x, 0), default=DEFAULT_PID)
    common.add_argument('--no-power-cycle', action='store_true')
    common.add_argument('--no-restore', action='store_true',
                        help='leave rtl8xxxu unloaded')
    common.add_argument('--vendor-reset', action='store_true',
                        help='use _8051Reset88E instead of rtl8188eu_reset_8051')
    sub.add_parser('heartbeat', parents=[common])
    stock = sub.add_parser('stock', parents=[common])
    stock.add_argument('--image', type=pathlib.Path, default=image_map.EUS_IMAGE)
    dump = sub.add_parser('dump', parents=[common])
    dump.add_argument('-o', '--output', type=pathlib.Path,
                      default=FIXTURES / 'rtl8188e-bootrom.bin')
    check = sub.add_parser('check-rom')
    check.add_argument('rom', type=pathlib.Path,
                       default=FIXTURES / 'rtl8188e-bootrom.bin', nargs='?')
    args = ap.parse_args()
    if args.cmd == 'check-rom':
        cmd_check_rom(args.rom)
        return
    ensure_root()
    dev = None
    try:
        if not args.no_power_cycle:
            power_cycle(args.serial, args.off, 20.0, args.pid)
        dev = open_dev(args.pid)
        if args.cmd == 'heartbeat':
            cmd_heartbeat(dev, args.vendor_reset)
        elif args.cmd == 'stock':
            cmd_stock(dev, args.image, args.vendor_reset)
        else:
            cmd_dump(dev, args.output, args.vendor_reset)
    finally:
        if dev is not None:
            usb.util.dispose_resources(dev)
        if args.no_restore:
            HOLD.unlink(missing_ok=True)
        else:
            print('modprobe rtl8xxxu', flush=True)
            release_driver()


if __name__ == '__main__':
    main()
