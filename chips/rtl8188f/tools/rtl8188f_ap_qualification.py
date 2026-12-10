#!/usr/bin/env python3
"""Exercise WPA2 AP mode on the RTL8188FTV with an external client."""

import argparse
import json
import re
import secrets
import shutil
import signal
import string
import subprocess
import tempfile
import time
from contextlib import contextmanager, ExitStack
from pathlib import Path

import _shared  # noqa: F401
import rtl8188f_load as loader

AP_ADDRESS = '192.168.252.1'
CLIENT_RANGE = '192.168.252.10,192.168.252.30,255.255.255.0,10m'
STATION_ADDRESS = re.compile(r'(?:[\da-f]{2}:){5}[\da-f]{2}', re.IGNORECASE)
DRIVER_SRCVERSION = Path('/sys/module/rtl8xxxu/srcversion')
# This build panicked on the stock-firmware TCP run, after WPA2, DHCP and pings.
DRIVER_WITH_TCP_PANIC = 'DDB7912AE99148FD8FB5DB0'


def run_in(namespace, *command, **kwargs):
    return subprocess.run(['ip', 'netns', 'exec', namespace, *command], **kwargs)


def module_info(module, field):
    return subprocess.check_output(['modinfo', '-F', field, str(module)], text=True).strip()


def bind_test_driver(module, version):
    subprocess.run(['modprobe', 'mac80211'], check=True)
    subprocess.run(['insmod', str(module)], check=True)
    if DRIVER_SRCVERSION.read_text().strip() != version:
        raise RuntimeError('Running rtl8xxxu does not match the AP test module')
    loader.HOLD.unlink(missing_ok=True)
    print(f'AP test driver active, source version {version}', flush=True)


@contextmanager
def radio_namespace(interface):
    phy = (Path('/sys/class/net') / interface / 'phy80211').resolve(strict=True).name
    with tempfile.TemporaryDirectory(prefix='rtl8188f-ap-') as name:
        directory = Path(name)
        namespace = directory.name
        subprocess.run(['ip', 'netns', 'add', namespace], check=True)
        try:
            subprocess.run(['iw', 'phy', phy, 'set', 'netns', 'name', namespace], check=True)
            run_in(namespace, 'ip', 'link', 'set', 'lo', 'up', check=True)
            yield namespace, directory
        finally:
            subprocess.run(['ip', 'netns', 'delete', namespace], check=True)


@contextmanager
def service(namespace, log, *command):
    with log.open('w') as stream:
        process = subprocess.Popen(['ip', 'netns', 'exec', namespace, *command],
                                   stdout=stream, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class AccessPoint:
    def __init__(self, namespace, interface, directory):
        self.namespace = namespace
        self.interface = interface
        self.directory = directory
        self.hostapd_log = directory / 'hostapd.log'
        self.leases = directory / 'leases'

    def control(self, *args):
        return run_in(self.namespace, 'hostapd_cli', '-p', str(self.directory / 'control'),
                      '-i', self.interface, *args, capture_output=True, text=True, timeout=5)

    def authorised(self):
        result = self.control('all_sta')
        stations = set()
        address = None
        for line in result.stdout.splitlines():
            if STATION_ADDRESS.fullmatch(line):
                address = line.lower()
            elif address and line.startswith('flags=') and '[AUTHORIZED]' in line:
                stations.add(address)
        return stations

    def wait_for_client(self, timeout, *, expected=None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            authorised = self.authorised()
            if self.leases.is_file():
                for lease in self.leases.read_text().splitlines():
                    fields = lease.split()
                    if len(fields) >= 3 and fields[1] in authorised and expected in (None, fields[1]):
                        return fields[1], fields[2]
            time.sleep(1)
        recent = '\n'.join(self.hostapd_log.read_text().splitlines()[-12:])
        raise RuntimeError(f'No authorised WPA2 client with a DHCP lease\n{recent}')

    def ping_client(self, address, ip, count):
        log_offset = self.hostapd_log.stat().st_size
        run_in(self.namespace, 'ping', '-n', '-q', '-I', self.interface, '-c', str(count),
               '-W', '2', ip, timeout=count + 10, check=True)
        with self.hostapd_log.open() as log:
            log.seek(log_offset)
            if f'AP-STA-DISCONNECTED {address}' in log.read() or address not in self.authorised():
                raise RuntimeError('AP client disconnected during the traffic test')


@contextmanager
def start_ap(interface, ssid, passphrase, channel):
    with radio_namespace(interface) as (namespace, directory), ExitStack() as services:
        ap = AccessPoint(namespace, interface, directory)
        run_in(namespace, 'ip', 'address', 'add', f'{AP_ADDRESS}/24', 'dev', interface, check=True)
        configuration = directory / 'hostapd.conf'
        configuration.write_text(
            f'interface={interface}\ndriver=nl80211\nctrl_interface={directory / "control"}\n'
            f'ssid={ssid}\nhw_mode=g\nchannel={channel}\nieee80211n=1\nwmm_enabled=1\n'
            f'auth_algs=1\nwpa=2\nwpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\n'
            f'wpa_passphrase={passphrase}\n'
        )
        hostapd = services.enter_context(service(namespace, ap.hostapd_log, 'hostapd', str(configuration)))
        deadline = time.monotonic() + 15
        while 'AP-ENABLED' not in ap.hostapd_log.read_text():
            if hostapd.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError(f'hostapd failed to enable the AP\n{ap.hostapd_log.read_text()}')
            time.sleep(0.25)
        dhcp_log = directory / 'dnsmasq.log'
        dhcp = services.enter_context(service(
            namespace, dhcp_log, 'dnsmasq', '--keep-in-foreground', '--conf-file=/dev/null',
            '--port=0', '--no-hosts', '--bind-interfaces', f'--interface={interface}',
            '--user=root', f'--dhcp-range={CLIENT_RANGE}', f'--dhcp-leasefile={ap.leases}',
            '--dhcp-option=6', '--log-dhcp',
        ))
        time.sleep(0.25)
        if dhcp.poll() is not None:
            raise RuntimeError(f'dnsmasq failed to start\n{dhcp_log.read_text()}')
        yield ap


class TestClient:
    def __init__(self, namespace, interface, directory, process):
        self.namespace = namespace
        self.interface = interface
        self.directory = directory
        self.process = process

    def control(self, *args):
        result = run_in(self.namespace, 'wpa_cli', '-p', str(self.directory / 'control'),
                        '-i', self.interface, *args, capture_output=True, text=True, timeout=5)
        return result.stdout.strip()

    def connect(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and self.process.poll() is None:
            if 'wpa_state=COMPLETED' in self.control('status').splitlines():
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f'The test client did not associate\n'
                               f'{(self.directory / "wpa.log").read_text()}')
        run_in(self.namespace, 'busybox', 'udhcpc', '-f', '-n', '-q', '-t', '5', '-T', '2',
               '-i', self.interface, '-s', str(self.directory / 'lease.sh'), timeout=15, check=True)

    def reconnect(self, timeout):
        if self.control('disconnect') != 'OK':
            raise RuntimeError('The test client could not disconnect')
        run_in(self.namespace, 'ip', '-4', 'address', 'flush', 'dev', self.interface, check=True)
        time.sleep(1)
        if self.control('reconnect') != 'OK':
            raise RuntimeError('The test client could not reconnect')
        self.connect(timeout)

    def ping_gateway(self, count):
        run_in(self.namespace, 'ping', '-n', '-q', '-I', self.interface, '-c', str(count),
               '-W', '2', AP_ADDRESS, timeout=count + 10, check=True)


@contextmanager
def test_client(interface, ssid, passphrase, channel):
    with radio_namespace(interface) as (namespace, directory):
        config = directory / 'wpa.conf'
        config.write_text(
            f'ctrl_interface={directory / "control"}\np2p_disabled=1\n'
            f'network={{\n    ssid="{ssid}"\n    psk="{passphrase}"\n'
            f'    key_mgmt=WPA-PSK\n    proto=RSN\n    scan_freq={2407 + 5 * channel}\n}}\n'
        )
        lease = directory / 'lease.sh'
        lease.write_text(
            '#!/bin/sh\ncase "$1" in\n'
            '  bound|renew) ip address replace "$ip/24" dev "$interface" ;;\n'
            'esac\n'
        )
        lease.chmod(0o700)
        with service(namespace, directory / 'wpa.log', 'wpa_supplicant', '-Dnl80211',
                     '-i', interface, '-c', str(config)) as process:
            yield TestClient(namespace, interface, directory, process)


def exercise_tcp(ap, client, revision):
    for direction, options in (('upload', ()), ('download', ('--reverse',))):
        logfile = ap.directory / f'iperf-{direction}.log'
        with service(ap.namespace, logfile, 'iperf3', '--server', '--one-off',
                     '--bind', AP_ADDRESS) as server:
            deadline = time.monotonic() + 5
            while True:
                sockets = run_in(ap.namespace, 'ss', '-Hlt', 'sport = :5201', check=True,
                                 capture_output=True, text=True, timeout=2)
                if sockets.stdout.strip():
                    break
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f'iperf3 server failed to listen\n{logfile.read_text()}')
                time.sleep(0.1)
            stats = run_in(client.namespace, 'iperf3', '--client', AP_ADDRESS, '--time', '8',
                           '--bitrate', '2M', '--omit', '1', '--json', *options,
                           capture_output=True, text=True, timeout=20)
            if stats.returncode:
                raise RuntimeError(f'{revision} TCP {direction} failed\n{stats.stdout}{stats.stderr}')
            received = json.loads(stats.stdout)['end']['sum_received']
            if received['bytes'] < 1024 * 1024:
                raise RuntimeError(f'{revision} TCP {direction} delivered {received["bytes"]} bytes')
            print(f'{revision} TCP {direction} received {received["bytes"]} bytes at '
                  f'{received["bits_per_second"] / 1e6:.2f} Mbit/s', flush=True)


def qualify_client(ap, revision, client, timeout, reconnect, tcp):
    client.connect(timeout)
    address, ip = ap.wait_for_client(timeout)
    print(f'{revision} WPA2 client {address} received DHCP address {ip}', flush=True)
    client.ping_gateway(31)
    if tcp:
        exercise_tcp(ap, client, revision)
    if address not in ap.authorised():
        raise RuntimeError('The client disconnected during the traffic test')
    if reconnect:
        client.reconnect(timeout)
        ap.wait_for_client(timeout, expected=address)
        client.ping_gateway(21)
        if tcp:
            exercise_tcp(ap, client, revision)
        print(f'{revision} WPA2, DHCP and gateway traffic resumed after reconnect', flush=True)


def report_client_failure(ap, client):
    for radio in (ap, client):
        try:
            state = run_in(radio.namespace, 'iw', 'dev', radio.interface, 'station', 'dump',
                           capture_output=True, text=True, timeout=5)
        except subprocess.TimeoutExpired:
            continue
        if state.stdout.strip():
            print(state.stdout, flush=True)
    for log in (ap.hostapd_log, ap.directory / 'dnsmasq.log', client.directory / 'wpa.log'):
        recent = '\n'.join(log.read_text().splitlines()[-12:])
        if recent:
            print(f'{log.name}\n{recent}', flush=True)


def qualify(interface, revision, ssid, passphrase, channel, timeout, *, reconnect=False,
            peer=None, tcp=False):
    with start_ap(interface, ssid, passphrase, channel) as ap:
        print(f'{revision} AP ready on channel {channel}, SSID {ssid}, WPA2 key {passphrase}', flush=True)
        if peer:
            with test_client(peer, ssid, passphrase, channel) as client:
                try:
                    qualify_client(ap, revision, client, timeout, reconnect, tcp)
                except (RuntimeError, subprocess.SubprocessError):
                    report_client_failure(ap, client)
                    raise
            return
        address, ip = ap.wait_for_client(timeout)
        print(f'{revision} WPA2 client {address} received DHCP address {ip}', flush=True)
        ap.ping_client(address, ip, 61)
        if reconnect:
            result = ap.control('disassociate', address)
            if result.stdout.strip() != 'OK':
                raise RuntimeError(f'Hostapd could not disassociate the test client: {result.stdout}')
            deadline = time.monotonic() + 5
            while address in ap.authorised():
                if time.monotonic() >= deadline:
                    raise RuntimeError('The test client did not disassociate')
                time.sleep(0.1)
            print(f'{revision} client disassociated. Rejoin {ssid} if it does not reconnect automatically.',
                  flush=True)
            address, ip = ap.wait_for_client(timeout, expected=address)
            print(f'{revision} WPA2 client {address} reconnected at {ip}', flush=True)
            ap.ping_client(address, ip, 21)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', default='/dev/ttyUSB0')
    parser.add_argument('--off', type=float, default=2)
    parser.add_argument('--channel', type=int, choices=range(1, 14), default=6)
    parser.add_argument('--client-timeout', type=int, default=120)
    parser.add_argument('--peer', help='Use a separate idle Wi-Fi adapter as the test client')
    parser.add_argument('--driver-module', type=Path, help='Temporarily use the patched rtl8xxxu.ko')
    parser.add_argument('--tcp', action='store_true', help='Also verify TCP in both directions')
    args = parser.parse_args()
    if args.client_timeout < 1:
        parser.error('--client-timeout must be positive')
    if args.tcp and not (args.peer and args.driver_module):
        parser.error('--tcp requires --peer and the receive-bounds-patched --driver-module')
    binaries = ['ip', 'iw', 'hostapd', 'hostapd_cli', 'dnsmasq', 'ping']
    if args.tcp:
        binaries.extend(('iperf3', 'ss'))
    if args.driver_module:
        binaries.extend(('modinfo', 'modprobe', 'insmod'))
    if args.peer:
        binaries.extend(('wpa_supplicant', 'wpa_cli', 'busybox'))
    for binary in binaries:
        if shutil.which(binary) is None:
            parser.error(f'{binary} is required')

    bind_driver = None
    stock_version = None
    if args.driver_module:
        module = args.driver_module.resolve()
        if not module.is_file():
            parser.error('--driver-module must be a local rtl8xxxu.ko file')
        stock = 'rtl8xxxu'
        stock_version = module_info(stock, 'srcversion')
        version = module_info(module, 'srcversion')
        if (module_info(module, 'name') != stock
                or module_info(module, 'vermagic') != module_info(stock, 'vermagic')
                or not stock_version or not version or version == stock_version):
            parser.error('--driver-module must be a rebuilt rtl8xxxu module for the running kernel')
        if args.tcp and version == DRIVER_WITH_TCP_PANIC:
            parser.error('This driver build panicked during TCP validation')

        def bind_driver():
            bind_test_driver(module, version)

    if not Path(args.serial).exists():
        parser.error(f'The USB relay is unavailable at {args.serial}')
    if args.peer:
        if not (Path('/sys/class/net') / args.peer / 'phy80211').exists():
            parser.error('--peer must identify an available Wi-Fi interface')
        for address_family in ('-4', '-6'):
            if subprocess.check_output(['ip', address_family, 'route', 'show', 'default',
                                        'dev', args.peer], text=True).strip():
                parser.error('--peer must not carry a default route')
    if not loader.SOURCE_STATION_IMAGE.is_file():
        parser.error('Build the source firmware with make station-image')
    image = loader.SOURCE_STATION_IMAGE.read_bytes()
    if len(image) <= 32 or image[:2] != bytes.fromhex('f1 88'):
        parser.error('The source binary does not have an RTL8188FTV firmware header')
    revision = f'{int.from_bytes(image[4:6], "little")}.{image[6]}'
    pid = loader.DEFAULT_PID
    devices = loader.nodes(pid)
    if len(devices) != 1:
        parser.error('AP qualification requires one RTL8188FTV (0bda:f179)')
    dut = Path('/sys/bus/usb/devices') / f'{devices[0][0]}:1.0'
    if args.driver_module:
        driver = Path('/sys/bus/usb/drivers/rtl8xxxu')
        if driver.is_dir() and any(
                node.name != dut.name for node in driver.glob('*:*') if node.is_symlink()):
            parser.error('The RTL8188FTV must be the only device bound to rtl8xxxu')
    if args.peer:
        if (dut / 'net' / args.peer).exists():
            parser.error('--peer must be a separate Wi-Fi radio from the RTL8188FTV')

    loader.ensure_root()
    signal.signal(signal.SIGTERM, signal.getsignal(signal.SIGINT))
    ssid = f'RTL8188FTV-AP-{secrets.token_hex(2)}'
    passphrase = ''.join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(12))
    try:
        interface = loader.kernel_probe(args.serial, args.off, pid, '4.0', bind_driver=bind_driver)
        qualify(interface, '4.0', ssid, passphrase, args.channel, args.client_timeout, peer=args.peer,
                reconnect=bool(args.peer), tcp=args.tcp)
        with loader.firmware_override(image):
            interface = loader.kernel_probe(args.serial, args.off, pid, revision, bind_driver=bind_driver)
            qualify(interface, revision, ssid, passphrase, args.channel, args.client_timeout,
                    reconnect=True, peer=args.peer, tcp=args.tcp)
    finally:
        try:
            loader.kernel_probe(args.serial, args.off, pid, '4.0')
            if stock_version and DRIVER_SRCVERSION.read_text().strip() != stock_version:
                raise RuntimeError('The system rtl8xxxu module was not restored')
        finally:
            loader.HOLD.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
