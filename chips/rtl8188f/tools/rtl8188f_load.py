#!/usr/bin/env python3
"""Load an RTL8188FTV 8051 image, or pull the 64 KB code space out of one.

The download sequence matches rtl8xxxu_download_firmware / rtl8xxxu_reset_8051:
REG_MCU_FW_DL at 0x0080, 4 KB pages at 0x1000 in 128-byte writes, then the
8051 reset through REG_SYS_FUNC. The loader does not wait for
MCU_WINT_INIT_READY. It does not write eFuse.

Each upload power-cycles the dongle first. Opening /dev/ttyUSB0 releases the
relay (VCC off); closing it restores power. That is the same polarity as
fw/rtl8821c/rtl8821c_load_fw.py. rtl8xxxu is removed while VCC is down so it
does not download the stock image on the way back.

The mailbox is REG_HMEBOX_EXT0_8188F (0x01F0) and REG_HMEBOX_EXT1_8188F
(0x01F4), in the MACTOP block, not the USB system block.

  python3 chips/rtl8188f/tools/rtl8188f_load.py heartbeat
  python3 chips/rtl8188f/tools/rtl8188f_load.py dump -o fixtures/local/bootrom.bin

If the process is not root it re-executes through `sudo -A`. SUDO_ASKPASS
defaults to /usr/bin/ssh-askpass.
"""
import argparse
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager

import usb.core

import _shared  # noqa: F401
from chip_config import chip
from paths import BUILD, FIXTURES

VID = 0x0BDA
DEFAULT_PID = 0xF179
REQ = 0x05
READ = 0xC0
WRITE = 0x40

REG_SYS_FUNC = 0x0002
REG_APS_FSMCO = 0x0004
REG_RSV_CTRL = 0x001C
REG_MCU_FW_DL = 0x0080
REG_CR = 0x0100
REG_FW_START = 0x1000
PAGE = 4096
BLOCK = 128
# rtl8xxxu_power_on OR of the CR_* enable bits, excluding MAC TX/RX.
CR_ENABLE = 0x063F
HOLD = pathlib.Path('/run/modprobe.d/rtl8188f-hold.conf')
SOURCE_STATION_IMAGE = BUILD / 'rtlwifi' / 'rtl8188fufw.bin'
SOURCE_POWER_IMAGE = BUILD / 'usb-power' / 'rtlwifi' / 'rtl8188fufw.bin'

SYS_FUNC_CPU_ENABLE = 1 << 10
MCU_FW_DL_ENABLE = 1 << 0
MCU_FW_DL_READY = 1 << 1
MCU_FW_DL_CSUM_REPORT = 1 << 2
MCU_WINT_INIT_READY = 1 << 6
MCU_FW_RAM_SEL = 1 << 7

# rtl8188f_spec.h: REG_HMEBOX_EXT0_8188F / REG_HMEBOX_EXT1_8188F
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
    """Stop udev from binding rtl8xxxu the moment VCC returns."""
    HOLD.parent.mkdir(parents=True, exist_ok=True)
    HOLD.write_text('install rtl8xxxu /bin/false\n')


def release_driver():
    HOLD.unlink(missing_ok=True)
    subprocess.run(['modprobe', 'rtl8xxxu'],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def power_cycle(port, off_s, timeout, pid, *, bind_driver=None):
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
            if bind_driver is not None:
                raise RuntimeError('The RTL8188FTV stayed connected while the relay was released')
            print('warning: card still enumerated while the relay is released',
                  flush=True)
        hold_driver()
        if bind_driver is None:
            subprocess.run(['modprobe', '-r', 'rtl8xxxu'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            if pathlib.Path('/sys/module/rtl8xxxu').exists():
                subprocess.run(['modprobe', '-r', 'rtl8xxxu'], check=True)
            bind_driver()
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
    for attempt in range(8):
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
    for _ in range(8):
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
    """rtl8188f_disabled_to_emu + rtl8188f_emu_to_active + rtl8188fu_power_on."""
    val = read8(dev, REG_APS_FSMCO + 1)
    val &= ~((1 << 4) | (1 << 3))  # clear bits 12 and 11 of REG_APS_FSMCO
    write8(dev, REG_APS_FSMCO + 1, val)
    write8(dev, 0x00C4, read8(dev, 0x00C4) & ~(1 << 4))
    write8(dev, REG_APS_FSMCO + 1, read8(dev, REG_APS_FSMCO + 1) & ~(1 << 2))
    ready = False
    for _ in range(1000):
        if read32(dev, REG_APS_FSMCO) & (1 << 17):
            ready = True
            break
        time.sleep(0.001)
    print(f'APS_FSMCO power-ready={ready} '
          f'{read32(dev, REG_APS_FSMCO):#010x}', flush=True)
    val = read8(dev, REG_APS_FSMCO + 1)
    val &= ~(1 << 7)  # HW powerdown
    val &= ~(1 << 3)  # HW suspend
    val |= 1 << 0     # MAC enable
    write8(dev, REG_APS_FSMCO + 1, val)
    enabled = False
    for _ in range(1000):
        if (read32(dev, REG_APS_FSMCO) & (1 << 8)) == 0:
            enabled = True
            break
        time.sleep(0.001)
    print(f'APS_FSMCO mac-enable-cleared={enabled} '
          f'{read32(dev, REG_APS_FSMCO):#010x}', flush=True)
    write8(dev, 0x0027, 0x35)
    write8(dev, REG_CR, 0)
    write16(dev, REG_CR, read16(dev, REG_CR) | CR_ENABLE)


def reset_8051(dev):
    write8(dev, REG_RSV_CTRL + 1, read8(dev, REG_RSV_CTRL + 1) & ~1)
    sysf = read16(dev, REG_SYS_FUNC) & ~SYS_FUNC_CPU_ENABLE
    write16(dev, REG_SYS_FUNC, sysf)
    write8(dev, REG_RSV_CTRL + 1, read8(dev, REG_RSV_CTRL + 1) | 1)
    write16(dev, REG_SYS_FUNC, sysf | SYS_FUNC_CPU_ENABLE)


def download(dev, image):
    """rtl8xxxu_download_firmware for chips that use REG_MCU_FW_DL."""
    write8(dev, REG_SYS_FUNC + 1, read8(dev, REG_SYS_FUNC + 1) | 4)
    write16(dev, REG_SYS_FUNC, read16(dev, REG_SYS_FUNC) | SYS_FUNC_CPU_ENABLE)
    if read8(dev, REG_MCU_FW_DL) & MCU_FW_RAM_SEL:
        print('8051 already marked RAM, resetting before download', flush=True)
        write8(dev, REG_MCU_FW_DL, 0x00)
        reset_8051(dev)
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


def start_cpu(dev):
    val = read32(dev, REG_MCU_FW_DL)
    if not (val & MCU_FW_DL_CSUM_REPORT):
        # The kernel sets this bit before the pages and expects it still
        # set afterwards. A short image can leave it clear. Set it again
        # and start the 8051 anyway; the heartbeat is the real check.
        print(f'checksum flag clear ({val:#010x}), setting it', flush=True)
        write8(dev, REG_MCU_FW_DL, read8(dev, REG_MCU_FW_DL) | MCU_FW_DL_CSUM_REPORT)
        val = read32(dev, REG_MCU_FW_DL)
    val |= MCU_FW_DL_READY
    val &= ~MCU_WINT_INIT_READY
    write32(dev, REG_MCU_FW_DL, val)
    reset_8051(dev)


def probe_mailbox(dev):
    """Two reads of the scratch mailbox before it is used as the protocol."""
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


def restore_driver():
    release_driver()


def load_image(dev, image):
    power_on(dev)
    probe_mailbox(dev)
    clear_mailbox(dev)
    download(dev, image)
    clear_mailbox(dev)
    start_cpu(dev)


def cmd_heartbeat(dev):
    image = (BUILD / 'diagnostics' / 'heartbeat.bin').read_bytes()
    load_image(dev, image)
    deadline = time.monotonic() + 3.0
    last = b''
    while time.monotonic() < deadline:
        last = read(dev, MBOX, 6)
        if last[0] == HEART_A and last[1] == HEART_B and last[5] == HEART_A:
            print(f'heartbeat ok {last.hex()}', flush=True)
            return
        time.sleep(0.05)
    sys.exit(f'heartbeat missing, mailbox {last.hex()}')


def cmd_irq_pair_probe(dev):
    image = (BUILD / 'diagnostics' / 'irq_pair_probe.bin').read_bytes()
    check_mailbox_probe(dev, image, bytes.fromhex('a5 5a 31 72 00 00'), 'IRQ pair probe')


def check_mailbox_probe(dev, image, expected, description):
    load_image(dev, image)
    deadline = time.monotonic() + 3.0
    last = b''
    while time.monotonic() < deadline:
        last = read(dev, MBOX, len(expected))
        if last[:2] == expected[:2]:
            if last != expected:
                sys.exit(f'{description} returned unexpected bytes: {last.hex(" ")}')
            print(f'{description} passed: {last.hex(" ")}', flush=True)
            return
        time.sleep(0.05)
    sys.exit(f'{description} timed out: {last.hex(" ")}')


@contextmanager
def firmware_override(image):
    # Kernel release-specific updates take priority over the installed blob.
    path = pathlib.Path('/lib/firmware/updates') / os.uname().release / 'rtlwifi' / 'rtl8188fufw.bin'
    custom = pathlib.Path('/sys/module/firmware_class/parameters/path').read_text().strip()
    if custom and (pathlib.Path(custom) / 'rtlwifi' / path.name).is_file():
        raise RuntimeError('a custom firmware search path already supplies RTL8188F firmware')
    if path.with_suffix('.bin.zst').exists() or path.with_suffix('.bin.xz').exists():
        raise RuntimeError(f'a compressed firmware override already exists beside {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        try:
            stream.write(image)
            stream.close()
            yield
        finally:
            path.unlink()


def kernel_probe(serial_port, off, pid, revision, *, bind_driver=None):
    with open('/dev/kmsg', 'rb', buffering=0, opener=lambda path, flags:
              os.open(path, flags | os.O_NONBLOCK)) as log:
        log.seek(0, os.SEEK_END)
        power_cycle(serial_port, off, 20.0, pid, bind_driver=bind_driver)
        card, = nodes(pid)
        if bind_driver is None:
            restore_driver()
        deadline = time.monotonic() + 10.0
        revision_seen = False
        interface = pathlib.Path('/sys/bus/usb/devices') / f'{card[0]}:1.0'
        while time.monotonic() < deadline:
            while True:
                try:
                    record = log.read(8192)
                except BlockingIOError:
                    break
                if not record:
                    break
                record = record.decode(errors='replace')
                if f'usb {card[0]}:' in record or f'rtl8xxxu {interface.name}' in record:
                    message = record.partition(';')[2].splitlines()[0]
                    if any(term in message for term in ('firmware', 'Firmware', 'romver', 'renamed')):
                        print(message, flush=True)
                    revision_seen |= f'Firmware revision {revision} (signature {chip.SIGNATURE:#06x})' in message
            netdevs = sorted((interface / 'net').glob('*'))
            if revision_seen and netdevs:
                subprocess.run(['udevadm', 'settle', '--timeout=5'], check=True)
                netdev, = sorted((interface / 'net').glob('*'))
                print(f'kernel RTL8188FTV firmware {revision} ready on {netdev.name}', flush=True)
                return netdev.name
            time.sleep(0.1)
    raise RuntimeError(f'firmware {revision} did not produce a network interface on {interface.name}')


def qualify_irq_pair(serial_port, off, pid):
    if pid != DEFAULT_PID or len(nodes(pid)) != 1:
        raise RuntimeError('qualification requires exactly one RTL8188FTV (0bda:f179)')
    hybrid = bytearray((BUILD / 'diagnostics' / 'irq_pair_hybrid.bin').read_bytes())
    # rtl8xxxu reports this header field. The MCU receives only the payload.
    hybrid[6] = 1
    try:
        kernel_probe(serial_port, off, pid, '4.0')
        power_cycle(serial_port, off, 20.0, pid)
        dev = open_dev(pid)
        try:
            cmd_irq_pair_probe(dev)
        finally:
            usb.util.dispose_resources(dev)
        with firmware_override(hybrid):
            kernel_probe(serial_port, off, pid, '4.1')
    finally:
        try:
            kernel_probe(serial_port, off, pid, '4.0')
        finally:
            HOLD.unlink(missing_ok=True)


def qualify_source_boot(serial_port, off, pid):
    if pid != DEFAULT_PID or len(nodes(pid)) != 1:
        raise RuntimeError('qualification requires exactly one RTL8188FTV (0bda:f179)')
    image = (BUILD / 'rtl8188f-source-boot.bin').read_bytes()
    try:
        power_cycle(serial_port, off, 20.0, pid)
        dev = open_dev(pid)
        try:
            check_mailbox_probe(dev, image, bytes.fromhex('a5 18 02 9a 26 03'), 'source-only boot')
        finally:
            usb.util.dispose_resources(dev)
    finally:
        try:
            kernel_probe(serial_port, off, pid, '4.0')
        finally:
            HOLD.unlink(missing_ok=True)


@contextmanager
def station_profile(profile, interface, *, wpa2=False):
    name = f'rtl8188f-check-{uuid.uuid4().hex[:12]}'
    subprocess.run(['nmcli', 'connection', 'clone', '--temporary', 'uuid', profile, name],
                   check=True, stdout=subprocess.DEVNULL)
    try:
        settings = ['connection.interface-name', interface, 'connection.autoconnect', 'no',
                    '802-11-wireless.band', 'bg', 'ipv4.never-default', 'yes',
                    'ipv4.ignore-auto-dns', 'yes', 'ipv4.route-metric', '900', 'ipv4.may-fail', 'no',
                    'ipv6.method', 'disabled']
        if wpa2:
            settings.extend(['802-11-wireless-security.proto', 'rsn'])
        subprocess.run(['nmcli', 'connection', 'modify', '--temporary', 'id', name, *settings], check=True)
        yield name
    finally:
        subprocess.run(['nmcli', 'connection', 'delete', 'id', name], check=True, stdout=subprocess.DEVNULL)


def sustained_station_traffic(interface, gateway):
    print(f'{interface}: starting ten minutes of interface-bound gateway traffic', flush=True)
    with tempfile.TemporaryFile(mode='w+') as events:
        monitor = subprocess.Popen(['stdbuf', '-oL', 'iw', 'event', '-t'], stdout=events,
                                   stderr=subprocess.STDOUT, text=True)
        try:
            subprocess.run(['ping', '-n', '-q', '-I', interface, '-i', '1',
                            '-c', '601', '-W', '2', gateway], check=True, timeout=620)
            if monitor.poll() is not None:
                raise RuntimeError(f'Wi-Fi event monitor stopped with status {monitor.returncode}')
        finally:
            monitor.terminate()
            try:
                monitor.wait(timeout=3)
            except subprocess.TimeoutExpired:
                monitor.kill()
                monitor.wait()
        events.seek(0)
        for line in events:
            if f': {interface} (phy ' in line and any(
                    event in line for event in ('disconnected', 'deauth', 'disassoc')):
                raise RuntimeError(f'{interface} lost its association during sustained traffic')
    link = subprocess.check_output(['iw', 'dev', interface, 'link'], text=True)
    if not link.startswith('Connected to '):
        raise RuntimeError(f'{interface} is disconnected after sustained traffic')


def station_scan_parameters(profile):
    channel, _, ssid = subprocess.check_output(
        ['nmcli', '--escape', 'no', '-g', '802-11-wireless.channel,802-11-wireless.ssid',
         'connection', 'show', 'uuid', profile], text=True,
    ).partition('\n')
    if not ssid or not channel.isdecimal():
        return None
    channel = int(channel)
    if 1 <= channel <= 14:
        frequency = 2484 if channel == 14 else 2407 + 5 * channel
        return str(frequency), ssid.rstrip('\n')
    return None


def scan_station_channel(interface, frequency, ssid):
    for attempt in range(3):
        try:
            result = subprocess.run(['iw', 'dev', interface, 'scan', 'freq', frequency, 'ssid', ssid],
                                    capture_output=True, text=True, timeout=8)
        except subprocess.TimeoutExpired:
            pass
        else:
            if result.returncode == 0 and any(line.lstrip() == f'SSID: {ssid}'
                                              for line in result.stdout.splitlines()):
                return
        if attempt < 2:
            time.sleep(1)
    raise RuntimeError(f'{interface} did not see the selected network on {frequency} MHz')


def station_smoke(profile, interface, gateway, *, sustained=False, wpa2=False):
    directed = station_scan_parameters(profile) if wpa2 else None
    if not directed:
        subprocess.run(['nmcli', '--wait', '20', 'device', 'wifi', 'rescan', 'ifname', interface], check=True)
    with station_profile(profile, interface, wpa2=wpa2) as name:
        for attempt in range(2):
            if directed:
                scan_station_channel(interface, *directed)
            subprocess.run(['nmcli', '--wait', '35', 'connection', 'up', 'id', name, 'ifname', interface],
                           check=True, stdout=subprocess.DEVNULL)
            address = subprocess.check_output(['ip', '-4', '-o', 'address', 'show', 'dev', interface,
                                               'scope', 'global'], text=True).strip()
            if not address:
                raise RuntimeError(f'DHCP did not configure {interface}')
            subprocess.run(['ping', '-I', interface, '-c', '4', '-W', '2', gateway], check=True)
            print(f'{interface}: association, DHCP and gateway ping passed ({attempt + 1}/2)', flush=True)
            if sustained and attempt == 0:
                sustained_station_traffic(interface, gateway)
            subprocess.run(['nmcli', '--wait', '10', 'connection', 'down', 'id', name],
                           check=True, stdout=subprocess.DEVNULL)
            time.sleep(1.0)


def qualify_overlay(serial_port, off, profile, gateway, image_name, minor):
    if len(nodes(DEFAULT_PID)) != 1:
        raise RuntimeError('qualification requires exactly one RTL8188FTV (0bda:f179)')
    hybrid = bytearray((BUILD / image_name).read_bytes())
    hybrid[6] = minor
    try:
        interface = kernel_probe(serial_port, off, DEFAULT_PID, '4.0')
        if profile:
            station_smoke(profile, interface, gateway)
        with firmware_override(hybrid):
            interface = kernel_probe(serial_port, off, DEFAULT_PID, f'4.{minor}')
            if profile:
                station_smoke(profile, interface, gateway)
    finally:
        try:
            kernel_probe(serial_port, off, DEFAULT_PID, '4.0')
        finally:
            HOLD.unlink(missing_ok=True)


def qualify_source_station(serial_port, off, profile, gateway, *, image_path=SOURCE_STATION_IMAGE):
    if len(nodes(DEFAULT_PID)) != 1:
        raise RuntimeError('qualification requires exactly one RTL8188FTV (0bda:f179)')
    image = image_path.read_bytes()
    if len(image) <= 32 or image[:3] != bytes.fromhex('f1 88 10'):
        raise RuntimeError('invalid RTL8188FTV source station image')
    revision = f'{int.from_bytes(image[4:6], "little")}.{image[6]}'
    key_mgmt = subprocess.check_output(
        ['nmcli', '-g', '802-11-wireless-security.key-mgmt', 'connection', 'show', 'uuid', profile],
        text=True).strip()
    if key_mgmt not in ('wpa-psk', 'wpa-eap'):
        raise RuntimeError('select a saved WPA2 station profile for qualification')
    try:
        interface = kernel_probe(serial_port, off, DEFAULT_PID, '4.0')
        station_smoke(profile, interface, gateway, wpa2=True)
        with firmware_override(image):
            for attempt in range(2):
                interface = kernel_probe(serial_port, off, DEFAULT_PID, revision)
                station_smoke(profile, interface, gateway, sustained=attempt == 0, wpa2=True)
    finally:
        try:
            kernel_probe(serial_port, off, DEFAULT_PID, '4.0')
        finally:
            HOLD.unlink(missing_ok=True)


def describe(rom):
    def non_ff(chunk):
        return sum(1 for b in chunk if b != 0xFF)

    lines = [f'length {len(rom)}']
    if len(rom) >= 0x10000 and rom[:0x8000] == rom[0x8000:0x10000]:
        lines.append('0x0000-0x7FFF mirrors 0x8000-0xFFFF')
    elif len(rom) >= 0x8000 and rom[:0x4000] == rom[0x4000:0x8000]:
        lines.append('0x0000-0x3FFF mirrors 0x4000-0x7FFF')
    else:
        lines.append('no 16 KB or 32 KB mirror of the low half')
    for base, end, title in ((0, 0x8000, 'below 0x8000'),
                             (0x8000, min(len(rom), 0x10000), 'from 0x8000')):
        if end <= base or base >= len(rom):
            continue
        chunk = rom[base:end]
        present = non_ff(chunk)
        lines.append(f'{title}: {present}/{len(chunk)} bytes are not 0xFF')
    # 256-byte pages that are entirely 0xFF, collapsed into runs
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


def cmd_dump(dev, out):
    image = (BUILD / 'diagnostics' / 'romdump.bin').read_bytes()
    load_image(dev, image)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if read8(dev, PHASE) == PHASE_RUN:
            break
        time.sleep(0.05)
    else:
        sys.exit(f'dumper did not reach phase 0x11, '
                 f'mailbox {read(dev, MBOX, 6).hex()}')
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
        # The last ack lets the dumper store 0x22. Give it a moment.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and read8(dev, PHASE) != PHASE_DONE:
            time.sleep(0.01)
    missing = filled.count(0)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(mem)
    print(f'wrote {out} ({len(mem)} bytes, unfilled {missing})', flush=True)
    for line in describe(mem):
        print(line, flush=True)
    own = image
    if mem[0x8000:0x8000 + len(own)] == own:
        print('0x8000 matches the dumper image (IMEM, not BootROM)', flush=True)
    else:
        print('0x8000 does not match the dumper image', flush=True)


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
    sub.add_parser('heartbeat', parents=[common])
    sub.add_parser('probe-irq-pair', parents=[common])
    kernel = argparse.ArgumentParser(add_help=False)
    kernel.add_argument('--serial', default='/dev/ttyUSB0')
    kernel.add_argument('--off', type=float, default=2.0)
    sub.add_parser('qualify-irq-pair', parents=[kernel])
    sub.add_parser('qualify-source-boot', parents=[kernel])
    station = argparse.ArgumentParser(add_help=False)
    station.add_argument('--station-profile', help='NetworkManager Wi-Fi profile UUID for station checks')
    station.add_argument('--gateway', help='IPv4 test endpoint on that profile')
    source = sub.add_parser('qualify-source-station', parents=[kernel, station])
    source.add_argument('--power-image', action='store_true', help='Use the USB power station build')
    sub.add_parser('qualify-reset', parents=[kernel, station]).set_defaults(overlay=('diagnostics/reset_hybrid.bin', 2))
    sub.add_parser('qualify-host-mailbox', parents=[kernel, station]).set_defaults(overlay=('diagnostics/mailbox_hybrid.bin', 3))
    sub.add_parser('qualify-media-status', parents=[kernel, station]).set_defaults(
        overlay=('stock-backed/media-qualification.bin', 4))
    dump = sub.add_parser('dump', parents=[common])
    dump.add_argument('-o', '--output', type=pathlib.Path,
                      default=FIXTURES / 'bootrom.bin')
    args = ap.parse_args()
    overlay = getattr(args, 'overlay', None)
    source_station = args.cmd == 'qualify-source-station'
    if source_station:
        image_path = SOURCE_POWER_IMAGE if args.power_image else SOURCE_STATION_IMAGE
        target = 'station-power-image' if args.power_image else 'station-image'
        if not (args.station_profile and args.gateway):
            ap.error('source station qualification requires --station-profile and --gateway')
        if not image_path.is_file():
            ap.error(f'source station image is missing. Build it with make {target}')
    if overlay and bool(args.station_profile) != bool(args.gateway):
        ap.error('--station-profile and --gateway must be used together')
    ensure_root()
    if args.cmd in ('qualify-irq-pair', 'qualify-source-boot') or overlay or source_station:
        signal.signal(signal.SIGTERM, signal.getsignal(signal.SIGINT))
    if args.cmd == 'qualify-irq-pair':
        qualify_irq_pair(args.serial, args.off, DEFAULT_PID)
        return
    if args.cmd == 'qualify-source-boot':
        qualify_source_boot(args.serial, args.off, DEFAULT_PID)
        return
    if source_station:
        qualify_source_station(args.serial, args.off, args.station_profile, args.gateway, image_path=image_path)
        return
    if overlay:
        qualify_overlay(args.serial, args.off, args.station_profile, args.gateway, *overlay)
        return
    dev = None
    try:
        if not args.no_power_cycle:
            power_cycle(args.serial, args.off, 20.0, args.pid)
        dev = open_dev(args.pid)
        if args.cmd == 'heartbeat':
            cmd_heartbeat(dev)
        elif args.cmd == 'probe-irq-pair':
            cmd_irq_pair_probe(dev)
        else:
            cmd_dump(dev, args.output)
    finally:
        if dev is not None:
            usb.util.dispose_resources(dev)
        if args.no_restore:
            HOLD.unlink(missing_ok=True)
        else:
            print('modprobe rtl8xxxu', flush=True)
            restore_driver()


if __name__ == '__main__':
    main()
