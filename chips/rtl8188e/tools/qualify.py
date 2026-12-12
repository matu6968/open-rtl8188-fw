#!/usr/bin/env python3
"""Compare stock and source firmware on an isolated USB station."""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import _shared  # noqa: F401
from firmware_image import unpack
from image_map import EUS_IMAGE
from paths import BUILD

USB = Path('/sys/bus/usb/devices')
DRIVER = Path('/sys/bus/usb/drivers/rtl8xxxu')
FIRMWARE_PATH = Path('/sys/module/firmware_class/parameters/path')
FIRMWARE_NAME = 'rtlwifi/rtl8188eufw.bin'
CANDIDATE = BUILD / 'qualification' / FIRMWARE_NAME


def run(*args, timeout=30, check=True):
    return subprocess.run(args, check=check, timeout=timeout, text=True, capture_output=True)


def wait_for(label, probe, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(0.5)
    raise RuntimeError(f'timed out waiting for {label}')


def station_device(interface):
    matches = []
    for path in DRIVER.glob('*:*'):
        real = path.resolve()
        parent = real.parent
        if interface and path.name != interface:
            continue
        if ((parent / 'idVendor').read_text().strip(),
                (parent / 'idProduct').read_text().strip()) == ('0bda', '8179'):
            matches.append(path.name)
    if len(matches) != 1:
        raise ValueError(f'expected one matching RTL8188EUS binding, found {len(matches)}')
    return matches[0]


def netdev(device):
    return next((path.name for path in (USB / device / 'net').glob('*')), None)


def set_firmware_path(value):
    # sysfs needs a nonempty write even when restoring the empty parameter.
    FIRMWARE_PATH.write_bytes(os.fsencode(value) + b'\x00')


def rebind(device, alternate_path=None):
    original = FIRMWARE_PATH.read_bytes().removesuffix(b'\n')
    try:
        if alternate_path is not None:
            set_firmware_path(alternate_path)
        if (DRIVER / device).exists():
            (DRIVER / 'unbind').write_text(device)
        (DRIVER / 'bind').write_text(device)
    finally:
        if alternate_path is not None:
            set_firmware_path(original)
    run('udevadm', 'settle', '--timeout=10')
    return wait_for('the rtl8xxxu interface', lambda: netdev(device))


def host_connection(interface, profile, config):
    profile = profile or run('nmcli', '-g', 'GENERAL.CON-UUID', 'device', 'show',
                             interface).stdout.strip()

    def field(name, *, secret=False):
        opts = ['--show-secrets'] if secret else []
        return run('nmcli', *opts, '--escape', 'no', '-g', name, 'connection',
                   'show', profile).stdout.rstrip('\n')

    ssid = field('802-11-wireless.ssid')
    mode = field('802-11-wireless-security.key-mgmt')
    if mode != 'wpa-psk':
        raise ValueError('the host interface must use a saved WPA-Personal profile')
    secret = field('802-11-wireless-security.psk', secret=True)
    if not secret:
        raise ValueError('the host Wi-Fi profile has no saved PSK')
    if re.fullmatch(r'[0-9a-fA-F]{64}', secret):
        psk = secret
    else:
        psk = hashlib.pbkdf2_hmac('sha1', secret.encode(), ssid.encode(), 4096, 32).hex()
    config.write_text(f'network={{\n ssid={ssid.encode().hex()}\n psk={psk}\n key_mgmt=WPA-PSK\n}}\n')
    config.chmod(0o600)
    return ssid


def kernel_messages(device, since):
    address = device.partition(':')[0]
    log = run('journalctl', '-k', '-b', '--no-pager', '-o', 'cat', '--since', f'@{since}').stdout
    return [line for line in log.splitlines() if f'usb {address}:' in line or f'rtl8xxxu {device}' in line]


def stop_process(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def qualify_station(name, ssid, config, dhcp_script, peer, port, args):
    namespace = f'rtl8188e-{os.getpid()}'
    phy = (Path('/sys/class/net') / name / 'phy80211' / 'name').read_text().strip()

    def ns(*command, **kwargs):
        return run('ip', 'netns', 'exec', namespace, *command, **kwargs)

    def connected():
        return 'Connected to ' in ns('iw', 'dev', name, 'link', check=False).stdout

    def transfer(reverse=False):
        command = ['iperf3', '-c', peer, '-p', str(port), '-t', str(args.tcp_seconds), '-J']
        if reverse:
            command.append('-R')
        data = json.loads(ns(*command, timeout=args.tcp_seconds + 20).stdout)
        received = data['end']['sum_received']
        if not received['bytes']:
            raise RuntimeError('the TCP trial delivered no data')
        return round(received['bits_per_second'] / 1_000_000, 2)

    run('ip', 'netns', 'add', namespace)
    try:
        run('iw', 'phy', phy, 'set', 'netns', 'name', namespace)
        try:
            ns('ip', 'link', 'set', 'lo', 'up')
            ns('ip', 'link', 'set', name, 'up')
            for _ in range(3):
                scan = ns('iw', 'dev', name, 'scan', check=False, timeout=30)
                if f'SSID: {ssid}' in scan.stdout:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('the test Wi-Fi profile was absent from the scan')

            control = config.parent / 'control'
            process = subprocess.Popen(
                ('ip', 'netns', 'exec', namespace, 'wpa_supplicant', '-i', name,
                 '-c', str(config), '-C', str(control)),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                def status():
                    reply = ns('wpa_cli', '-p', str(control), '-i', name, 'status', check=False)
                    return dict(line.split('=', 1) for line in reply.stdout.splitlines() if '=' in line)

                def authenticated():
                    return status().get('wpa_state') == 'COMPLETED' and connected()

                wait_for('WPA association', authenticated, 45)
                association = status()
                ns('busybox', 'udhcpc', '-i', name, '-n', '-q', '-f', '-t', '8', '-s',
                   str(dhcp_script), timeout=35)
                if ' inet ' not in ns('ip', '-4', '-o', 'addr', 'show', name).stdout:
                    raise RuntimeError('the test interface has no IPv4 lease')
                ns('ping', '-c', '10', '-W', '1', peer, timeout=20)
                tx = transfer()
                rx = transfer(reverse=True)

                def wpa(command):
                    response = ns('wpa_cli', '-p', str(control), '-i', name, command).stdout
                    if response.strip() != 'OK':
                        raise RuntimeError(f'wpa_supplicant rejected {command}')

                for _ in range(args.reconnects):
                    wpa('disconnect')
                    wait_for('WPA disconnection', lambda: not connected())
                    wpa('reconnect')
                    wait_for('WPA reassociation', authenticated, 45)
                    ns('ping', '-c', '2', '-W', '2', peer)
                ping = ns('ping', '-i', '1', '-c', str(args.seconds), '-W', '2', peer,
                          timeout=args.seconds + 20)
                loss = re.search(r'(\d+(?:\.\d+)?)% packet loss', ping.stdout)
                if not loss or float(loss[1]) > 5:
                    raise RuntimeError('station ping loss exceeded 5% after reconnect')
                return {'tx_mbps': tx, 'rx_mbps': rx, 'tcp_seconds_per_direction': args.tcp_seconds,
                        'reconnects': args.reconnects, 'soak_pings': args.seconds,
                        'packet_loss_percent': float(loss[1]), 'key_management': association.get('key_mgmt'),
                        'pairwise_cipher': association.get('pairwise_cipher')}
            finally:
                stop_process(process)
        finally:
            ns('iw', 'phy', phy, 'set', 'netns', '1', check=False)
    finally:
        run('ip', 'netns', 'delete', namespace)


def interrupt_trial(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--usb-interface', help='USB interface name such as 1-2:1.0')
    parser.add_argument('--host-wifi', required=True, help='connected Wi-Fi interface for the test peer')
    parser.add_argument('--profile', help='saved WPA profile for the USB station')
    parser.add_argument('--seconds', default=60, type=int, help='ping test duration after reconnect')
    parser.add_argument('--tcp-seconds', default=6, type=int, help='TCP test duration in each direction')
    parser.add_argument('--reconnects', default=1, type=int, help='number of disconnect and reconnect cycles')
    parser.add_argument('--output', type=Path, help='write the station results as JSON')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('the USB rebind and network namespace require root')
    if args.seconds < 2 or args.tcp_seconds < 1 or args.reconnects < 1:
        parser.error('specify at least two ping samples, one TCP second and one reconnect')
    signal.signal(signal.SIGTERM, interrupt_trial)
    signal.signal(signal.SIGHUP, interrupt_trial)
    try:
        device = station_device(args.usb_interface)
        if netdev(device) == args.host_wifi:
            raise ValueError('the host peer and RTL8188EUS must be separate interfaces')
        ips = json.loads(run('ip', '-j', '-4', 'addr', 'show', 'dev', args.host_wifi).stdout)
        peer = next(info['local'] for info in ips[0]['addr_info'] if info['scope'] == 'global')
        ipaddress.IPv4Address(peer)
        images = []
        for label, path, minor in (('stock', EUS_IMAGE, 0), ('source', CANDIDATE, 1)):
            image = path.read_bytes()
            if unpack(image)[0][4:8] != bytes((28, 0, minor, 0)):
                raise ValueError(f'unexpected {label} firmware revision')
            images.append((label, image, f'28.{minor}'))
        result = {'usb_interface': device, 'kernel': os.uname().release, 'trials': {}}
        with tempfile.TemporaryDirectory(prefix='rtl8188e-', dir='/run') as firmware, \
                tempfile.TemporaryDirectory(prefix='rtl8188e-exec-') as command_dir:
            stage = Path(firmware) / FIRMWARE_NAME
            stage.parent.mkdir()
            config = Path(firmware) / 'wpa.conf'
            ssid = host_connection(args.host_wifi, args.profile, config)
            dhcp_script = Path(command_dir) / 'dhcp'
            dhcp_script.write_text('#!/bin/sh\n'
                                   '[ "$1" = bound ] || [ "$1" = renew ] || exit 0\n'
                                   'exec ip addr replace "$ip/$mask" dev "$interface"\n')
            dhcp_script.chmod(0o700)
            with socket.socket() as test_socket:
                test_socket.bind((peer, 0))
                port = test_socket.getsockname()[1]
            server = subprocess.Popen(('iperf3', '-s', '-B', peer, '-p', str(port)),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for label, image, revision in images:
                    since = int(time.time())
                    stage.write_bytes(image)
                    name = rebind(device, firmware)
                    wait_for(f'firmware revision {revision}',
                             lambda: any(f'Firmware revision {revision} ' in line
                                         for line in kernel_messages(device, since)))
                    print(f'{label} firmware {revision} loaded on {name}', flush=True)
                    trial = qualify_station(name, ssid, config, dhcp_script, peer, port, args)
                    trial['firmware'] = revision
                    trial['image_sha256'] = hashlib.sha256(image).hexdigest()
                    trial['kernel_messages'] = kernel_messages(device, since)
                    result['trials'][label] = trial
                    print(f'{label} TX {trial["tx_mbps"]} Mbps, RX {trial["rx_mbps"]} Mbps, '
                          f'{trial["packet_loss_percent"]}% ping loss', flush=True)
                    if args.output:
                        args.output.write_text(json.dumps(result, indent=2) + '\n')
            finally:
                stop_process(server)
                rebind(device)
                print('Restored the original firmware path and USB binding', flush=True)
    except KeyboardInterrupt:
        parser.exit(130, 'qualification interrupted\n')
    except (OSError, RuntimeError, StopIteration, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
