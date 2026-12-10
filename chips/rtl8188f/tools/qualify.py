#!/usr/bin/env python3
"""Hardware qualification of RTL8188F firmware against a wired OpenWrt test router.

Run as root. The adapter under test, the router (over Ethernet) and this host are
changed temporarily; `--restore` undoes everything, also after a crashed run.

Images are `open` (source station 5.1), `power` (source 5.2), `stock` (4.0, the
control for the in-tree driver) and, for power saving, `vendor` (15.2, the
control for the vendor driver). The series are station behaviour and AP mode on
Linux rtl8xxxu, suspend tests, and power saving on the patched vendor driver
(see build-vendor-module.sh). Cold starts are real replugs; no relay is used.

Build first, as your own user:  make station-image station-power-image
Then:                           sudo python3 qualify.py --suspend-tests
"""
import argparse
import contextlib
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time

import _shared  # noqa: F401
from paths import BUILD, CHIP_DIR, PROJECT as ROOT

QUAL = ROOT / 'build' / 'qual' / 'rtl8188f'
STATE_FILE = QUAL / 'state.json'
RELEASE = os.uname().release
FIRMWARE = Path('/lib/firmware/updates') / RELEASE / 'rtlwifi' / 'rtl8188fufw.bin'
# The patched vendor driver takes a firmware name relative to the firmware directory.
VENDOR_FIRMWARE_DIR = Path('/lib/firmware/updates/rtl8188f-qual')
NM_CONF = Path('/run/NetworkManager/conf.d/90-rtlqual.conf')
NM_PROFILE = 'rtlqual-sta'
# Keeps udev from loading rtl8xxxu while the vendor driver is under test.
HOLD = Path('/run/modprobe.d/rtl8188f-qual.conf')
NS = 'rtlqual'
RUN = Path('/run/rtlqual')
USB_ID = ('0bda', 'f179')
DRIVER = Path('/sys/bus/usb/drivers/rtl8xxxu')
PROC = Path('/proc/net/rtl8188fu')
ROUTER_BACKUP = '/root/qual-backup'
ROUTER_FILES = 'wireless network firewall dhcp'
AP_NET = '10.42.77'
IPERF_PORT = 5301
BCAST_PORT = 5399
GATE_MBPS = 3.75
# A source image must reach this share of stock's median in each direction.
THROUGHPUT_SHARE = 0.85
FAILED_STARTS_LIMIT = 5
USBDEVFS_RESET = 0x5514
PM_TEST = Path('/sys/power/pm_test')
PM_DELAY = Path('/sys/module/suspend/parameters/pm_test_delay')
VENDOR_KO = QUAL / '8188fu.ko'

BLOBS = [ROOT / 'fixtures' / 'local', ROOT.parent.parent / 'blobs' / 'rtl8188']
BLOB_HASHES = {
    'stock': 'e6189d6d7032b83f0ed4284629c43db66262449a866f33fd329e611239f62e1f',
    'vendor': 'ac0bb7ff18693b85ffbe7bdc03dde04595e9c0456f5f962b5f25a8d7580705ae',
}
IMAGES = {
    # What make builds; preflight refuses them if a source file is newer.
    'open': BUILD / 'rtlwifi' / 'rtl8188fufw.bin',
    'power': BUILD / 'usb-power' / 'rtlwifi' / 'rtl8188fufw.bin',
    # Reference images; preflight locates them.
    'stock': BLOBS[-1] / 'rtl8188fufw.bin',
    'vendor': BLOBS[-1] / 'hal8188f_fw-files' / 'mp_8188f_fw_nic.bin',
}
BUILT = ('open', 'power')
CANDIDATES = ['open', 'power', 'stock']       # rtl8xxxu series
POWER_IMAGES = ['power', 'vendor']            # vendor-driver power-saving series


class Fail(Exception):
    """A test step did not meet its requirement."""


def log(message):
    print(f'[{time.strftime("%H:%M:%S")}] {message}', flush=True)



LAST_NOTIFICATION = []


def as_desktop_user(*cmd):
    """Run a command on the session bus of the user who ran sudo, or return None."""
    uid = os.environ.get('SUDO_UID') or str(os.getuid())
    gid = os.environ.get('SUDO_GID') or str(os.getgid())
    bus = Path(f'/run/user/{uid}/bus')
    if uid == '0' or not bus.exists() or not shutil.which(cmd[0]):
        return None
    full = ['env', f'DBUS_SESSION_BUS_ADDRESS=unix:path={bus}', *cmd]
    # Root cannot talk to the user's session bus: drop to that user.
    if os.geteuid() == 0:
        full = ['setpriv', f'--reuid={uid}', f'--regid={gid}', '--init-groups', *full]
    return run(full, check=False, timeout=10)


def notify(summary, body='', urgent=False, keep=False):
    """Desktop notification. Never stops the run.

    Urgent ones stay until dismiss_notification(). Others expire and, unless
    keep is set, are left out of the notification history.
    """
    cmd = ['notify-send', '--print-id', '--app-name=RTL8188F tests',
           f'--urgency={"critical" if urgent else "normal"}']
    if not keep:
        cmd += ['--transient', '--expire-time=10000']
    if LAST_NOTIFICATION:
        cmd.append(f'--replace-id={LAST_NOTIFICATION[0]}')
    done = as_desktop_user(*cmd, summary, body)
    if done is None or done.returncode:
        return False
    if done.stdout.strip().isdigit():
        LAST_NOTIFICATION[:] = [done.stdout.strip()]
    return True


def dismiss_notification():
    """Remove a prompt that no longer applies. GNOME ignores expiry times."""
    if LAST_NOTIFICATION:
        as_desktop_user('gdbus', 'call', '--session', '--dest', 'org.freedesktop.Notifications',
                        '--object-path', '/org/freedesktop/Notifications', '--method',
                        'org.freedesktop.Notifications.CloseNotification', LAST_NOTIFICATION.pop())


def run(cmd, check=True, timeout=60, input_text=None):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              input=input_text)
    except subprocess.TimeoutExpired:
        if check:
            raise Fail(f'timeout after {timeout}s: {shlex.join(cmd)}')
        return subprocess.CompletedProcess(cmd, 124, '', 'timeout')
    if check and done.returncode:
        raise Fail(f'{shlex.join(cmd)} -> {done.returncode}: {done.stderr.strip()[-300:]}')
    return done


def ns(*cmd, **kwargs):
    return run(['ip', 'netns', 'exec', NS, *cmd], **kwargs)


def wait_for(what, predicate, timeout, interval=1.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise Fail(f'timed out after {timeout}s waiting for {what}')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()



# ----------------------------------------------------------- saved state

class State(dict):
    """What must be undone. Written to disk before each change."""

    def load(self):
        if STATE_FILE.exists():
            self.update(json.loads(STATE_FILE.read_text()))
        return self

    def save(self):
        QUAL.mkdir(parents=True, exist_ok=True)
        temporary = STATE_FILE.with_suffix('.tmp')
        temporary.write_text(json.dumps(self, indent=1))
        temporary.chmod(0o600)
        temporary.replace(STATE_FILE)



# ---------------------------------------------------------------- router

class Router:
    def __init__(self, address):
        self.address = address

    def sh(self, script, check=True, timeout=60):
        return run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5',
                    '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
                    '-o', 'HostKeyAlgorithms=+ssh-rsa', '-o', 'LogLevel=ERROR',
                    f'root@{self.address}', script], check=check, timeout=timeout)

    def alive(self):
        return self.sh('true', check=False, timeout=15).returncode == 0

    def backup(self):
        self.sh(f'[ -f {ROUTER_BACKUP}/.done ] || {{ mkdir -p {ROUTER_BACKUP} && '
                f'for f in {ROUTER_FILES}; do cp /etc/config/$f {ROUTER_BACKUP}/ || exit 1; '
                f'done && touch {ROUTER_BACKUP}/.done; }}')

    def restore(self):
        self.sh(f'[ -f {ROUTER_BACKUP}/.done ] || exit 0; '
                f'for f in {ROUTER_FILES}; do cp {ROUTER_BACKUP}/$f /etc/config/$f || exit 1; '
                f'done; rm -rf {ROUTER_BACKUP}; (sleep 1; /etc/init.d/network restart; wifi) '
                '</dev/null >/dev/null 2>&1 &')

    def wait(self):
        if self.alive():
            return
        print('\a\n>>> Test router unreachable: check its power and the Ethernet cable.',
              flush=True)
        notify('Test router unreachable', 'Check its power and the Ethernet cable.', urgent=True)
        wait_for('the test router', self.alive, 3600, 5)
        dismiss_notification()

    def _wireless(self, channel, options):
        self.wait()
        script = [f'uci set wireless.radio0.channel={channel}',
                  'uci set wireless.radio0.disabled=0']
        for name in ('key', 'key1', 'wpa_group_rekey', 'bssid'):
            script.append(f'uci -q delete wireless.default_radio0.{name} || true')
        script += [f'uci set wireless.default_radio0.{name}={shlex.quote(str(value))}'
                   for name, value in options.items()]
        script += ['uci commit wireless', 'wifi down', 'wifi up']
        self.sh('; '.join(script), timeout=90)

    def access_point(self, ssid, key, encryption='psk2+ccmp', channel=6, rekey=None):
        options = {'mode': 'ap', 'network': 'lan', 'ssid': ssid, 'encryption': encryption}
        if encryption.startswith('wep'):
            options.update(key='1', key1=f's:{key}')
        else:
            options['key'] = key
        if rekey:
            options['wpa_group_rekey'] = rekey
        self._wireless(channel, options)
        wait_for('router AP up', lambda: ssid in self.sh(
            'iw dev wlan0 info', check=False).stdout, 40, 2)

    def client(self, ssid, key):
        self._wireless(6, {'mode': 'sta', 'network': 'wwan', 'ssid': ssid,
                           'encryption': 'psk2', 'key': key})

    def reboot(self):
        self.sh('(sleep 1; reboot) </dev/null >/dev/null 2>&1 &')



# --------------------------------------------------------------- adapter

def usb_device():
    for path in Path('/sys/bus/usb/devices').iterdir():
        with contextlib.suppress(OSError):
            if ((path / 'idVendor').read_text().strip(),
                    (path / 'idProduct').read_text().strip()) == USB_ID:
                return path
    return None


def interface():
    """Interface name of the adapter while it is in the initial namespace."""
    device = usb_device()
    if device:
        with contextlib.suppress(OSError):
            for net in device.glob(f'{device.name}:*/net/*'):
                return net.name
    return None


def wait_interface():
    wait_for('adapter interface', interface, 40)
    run(['udevadm', 'settle'], check=False)
    time.sleep(2)
    return wait_for('adapter interface', interface, 20)


def phy_of(name):
    return Path(f'/sys/class/net/{name}/phy80211/name').read_text().strip()


def settle_adapter():
    """Wait until the device number stops changing."""
    seen = []

    def stable():
        device = usb_device()
        number = None
        with contextlib.suppress(OSError):
            number = device and (device / 'devnum').read_text()
        seen.append(number if number and interface() else None)
        return len(seen) >= 5 and seen[-1] and len(set(seen[-5:])) == 1

    if usb_device():
        wait_for('adapter to settle after the driver change', stable, 40)


def kernel_log(since):
    return run(['journalctl', '-k', '--no-pager', '-o', 'short-precise',
                f'--since=@{int(since)}'], check=False).stdout



def revision(image):
    """Version the drivers read from the 32-byte download header."""
    data = IMAGES[image].read_bytes()
    return f'{int.from_bytes(data[4:6], "little")}.{data[6]}'


def install_firmware(image):
    FIRMWARE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(IMAGES[image], FIRMWARE)
    if sha256(FIRMWARE) != sha256(IMAGES[image]):
        raise Fail('installed firmware does not match the candidate')


def unload_drivers():
    netns_destroy()
    run(['rmmod', 'rtl8xxxu'], check=False)
    run(['rmmod', '8188fu'], check=False)


def load_module(variant, state, ko=None, parameters=()):
    """variant: 'intree' (rtl8xxxu), 'ap' (a given rtl8xxxu build) or 'vendor'."""
    unload_drivers()
    state['module_changed'] = True
    state.save()
    HOLD.unlink(missing_ok=True)
    if variant == 'intree':
        run(['modprobe', 'rtl8xxxu'])
    elif variant == 'ap':
        run(['modprobe', 'mac80211'])
        run(['insmod', str(ko)])
    else:
        HOLD.parent.mkdir(parents=True, exist_ok=True)
        HOLD.write_text('install rtl8xxxu /bin/false\n')
        run(['modprobe', 'cfg80211'])
        run(['insmod', str(ko), *parameters])
    # This chip can fail a start; the replug that follows is what gets tested.
    with contextlib.suppress(Fail):
        settle_adapter()


STARTUP_FAILURES = re.compile(r'probe with driver rtl8xxxu failed|LLT table init failed|'
                              r'Failed to initialize RF|failed to read EFuse')


def cold_start(image, report=None):
    """Install an image and have the user replug, so the ROM loads it afresh.

    A start that the driver rejects is counted in report['failed_starts'] and
    the user is asked to replug again.
    """
    install_firmware(image)
    netns_destroy()
    expected = f'Firmware revision {revision(image)} (signature 0x88f1)'
    failures = []
    while len(failures) < FAILED_STARTS_LIMIT:
        since = time.time()
        print(f'\a\n>>> UNPLUG the RTL8188F adapter and PLUG it back in (next image: {image})',
              flush=True)
        notify('Replug the RTL8188F adapter',
               f'Unplug it and plug it back in. Next image: {image}', urgent=True)

        def outcome():
            text = kernel_log(since)
            failed = STARTUP_FAILURES.search(text)
            if failed:
                return failed.group(0)
            return expected in text and interface() and 'started'

        result = wait_for(f'a load of firmware {revision(image)}', outcome, 7 * 86400)
        dismiss_notification()
        if result == 'started':
            if report is not None:
                report['failed_starts'] = failures
            return wait_interface()
        failures.append(result)
        log(f'{image}: the adapter did not start ({result})')
        # Let the log settle so the next wait cannot match this attempt.
        time.sleep(3)
    if report is not None:
        report['failed_starts'] = failures
    raise Fail(f'{image}: {FAILED_STARTS_LIMIT} starts failed: {failures}')


def kernel_errors(text):
    bad = re.compile(r'(rtl8xxxu|rtl8188fu|RTL871X|RTW:).*(error|fail|timed? ?out|warn)|'
                     r'usb [\d.-]+:.*(Failed to|LLT table|read EFuse)|'
                     r'WARNING:.*(rtl8xxxu|8188fu)|BUG:|Oops|general protection', re.IGNORECASE)
    lines = text.splitlines()
    # After a replug, start at the new device: earlier lines are the old firmware's.
    loads = [i for i, line in enumerate(lines) if 'Firmware revision' in line]
    if loads:
        starts = [i for i in range(loads[-1]) if re.search(r'new \S+-speed USB device', lines[i])]
        lines = lines[starts[-1] if starts else 0:]
    found, unplugged = [], False
    for line in lines:
        if 'USB disconnect' in line:
            unplugged = True
        elif re.search(r'new \S+-speed USB device', line):
            unplugged = False
        if bad.search(line) and not unplugged:
            found.append(line)
    return found[:20]


def usb_node():
    device = usb_device()
    return '/dev/bus/usb/%03d/%03d' % (int((device / 'busnum').read_text()),
                                       int((device / 'devnum').read_text()))


def usb_reset():
    with open(usb_node(), 'wb') as handle:
        try:
            fcntl.ioctl(handle, USBDEVFS_RESET, 0)
        except OSError as error:
            if error.errno != errno.ENODEV:
                raise
            return True
    return False


# ------------------------------------------------ NetworkManager / netns

def nm_unmanage(name):
    NM_CONF.parent.mkdir(parents=True, exist_ok=True)
    NM_CONF.write_text(f'[keyfile]\nunmanaged-devices=interface-name:{name}\n')
    run(['nmcli', 'general', 'reload'])
    run(['nmcli', 'device', 'set', name, 'managed', 'no'], check=False)
    time.sleep(2)


def nm_manage(name):
    NM_CONF.unlink(missing_ok=True)
    run(['nmcli', 'general', 'reload'])
    time.sleep(1)
    run(['nmcli', 'device', 'set', name, 'managed', 'yes'], check=False)


def netns_destroy():
    if NS not in run(['ip', 'netns', 'list']).stdout.split():
        return
    for pid in run(['ip', 'netns', 'pids', NS], check=False).stdout.split():
        with contextlib.suppress(OSError):
            os.kill(int(pid), signal.SIGTERM)
    time.sleep(1)
    run(['ip', 'netns', 'del', NS], check=False)
    time.sleep(2)


def netns_create(name):
    netns_destroy()
    nm_unmanage(name)
    RUN.mkdir(mode=0o700, exist_ok=True)
    phy = phy_of(name)
    run(['ip', 'netns', 'add', NS])
    run(['iw', 'phy', phy, 'set', 'netns', 'name', NS])
    ns('ip', 'link', 'set', 'lo', 'up')
    ns('ip', 'link', 'set', name, 'up')
    return phy


class Station:
    """The adapter as a client inside the namespace."""

    def __init__(self, name, ssid, key, host_ip, results_dir, security='ccmp'):
        self.name, self.ssid, self.key = name, ssid, key
        self.host_ip, self.security = host_ip, security
        self.wpa_log = results_dir / 'wpa_supplicant.log'

    def start(self):
        netns_create(self.name)
        scan = ''
        for _ in range(5):
            scan = ns('iw', 'dev', self.name, 'scan', check=False, timeout=30).stdout
            if f'SSID: {self.ssid}' in scan:
                break
            time.sleep(3)
        else:
            raise Fail('test SSID not found in scan')
        if self.security == 'wep':
            ns('iw', 'dev', self.name, 'connect', self.ssid, 'keys', f'd:0:{self.key}')
        else:
            proto, cipher = {'ccmp': ('RSN', 'CCMP'), 'wpa-tkip': ('WPA', 'TKIP'),
                             'wpa2-tkip': ('RSN', 'TKIP')}[self.security]
            config = RUN / 'wpa.conf'
            config.write_text(
                f'ctrl_interface={RUN}/wpa\nnetwork={{\n ssid="{self.ssid}"\n psk="{self.key}"\n'
                f' key_mgmt=WPA-PSK\n proto={proto}\n pairwise={cipher}\n group={cipher}\n}}\n')
            config.chmod(0o600)
            ns('wpa_supplicant', '-B', '-t', '-i', self.name, '-c', str(config),
               '-f', str(self.wpa_log))
        self.wait_connected()
        self.dhcp()

    def connected(self):
        if self.security == 'wep':
            return 'Connected to' in ns('iw', 'dev', self.name, 'link', check=False).stdout
        status = ns('wpa_cli', '-p', f'{RUN}/wpa', '-i', self.name, 'status', check=False).stdout
        return 'wpa_state=COMPLETED' in status

    def wait_connected(self, timeout=45):
        wait_for('association', self.connected, timeout)

    def wpa(self, command):
        ns('wpa_cli', '-p', f'{RUN}/wpa', '-i', self.name, command)

    def dhcp(self):
        script = QUAL / 'udhcpc.sh'  # /run is mounted noexec
        script.write_text('#!/bin/sh\n[ "$1" = bound ] || [ "$1" = renew ] || exit 0\n'
                          'ip addr flush dev "$interface"\n'
                          'ip addr add "$ip/$mask" dev "$interface"\n')
        script.chmod(0o700)
        ns('busybox', 'udhcpc', '-i', self.name, '-n', '-q', '-f', '-t', '8', '-s', str(script))
        # udhcpc succeeds even if its script fails; that is not a firmware result.
        if ' inet ' not in ns('ip', '-4', '-o', 'addr', 'show', self.name).stdout:
            raise RuntimeError('DHCP lease obtained but no address was configured')

    def address(self):
        out = ns('ip', '-4', '-o', 'addr', 'show', self.name).stdout
        return re.search(r'inet ([\d.]+)', out).group(1)

    def ping(self, count=20, interval='0.2'):
        out = ns('ping', '-c', str(count), '-i', interval, '-W', '2', self.host_ip,
                 check=False, timeout=count * 12 + 20).stdout
        match = re.search(r'(\d+) received', out)
        return int(match.group(1)) if match else 0

    def flow(self, seconds, reverse=False, udp=False):
        return iperf(['ip', 'netns', 'exec', NS, 'iperf3'], self.host_ip, seconds, reverse, udp)



# ---------------------------------------------------------------- iperf3

def parse_iperf(text, udp):
    data = json.loads(text)
    if data.get('error'):
        return {'mbps': 0.0, 'error': data['error']}
    end = data['end']
    received = end.get('sum_received')
    if received and received.get('bits_per_second'):
        bits = received['bits_per_second']
    else:
        total = end['sum']
        bits = total['bits_per_second'] * (1 - total.get('lost_percent', 0) / 100)
    result = {'mbps': round(bits / 1e6, 2)}
    if udp:
        result['lost_percent'] = round(end.get('sum', received or {}).get('lost_percent', 0), 2)
    return result


def iperf(client, server, seconds, reverse, udp, executor=None):
    args = ['-c', server, '-p', str(IPERF_PORT), '-t', str(seconds), '-J',
            *(['-R'] if reverse else []), *(['-u', '-b', '5M'] if udp else [])]
    retried = []
    while True:
        time.sleep(1)
        started = time.monotonic()
        if executor:
            done = executor(shlex.join([*client, *args]), check=False, timeout=seconds + 30)
        else:
            done = run([*client, *args], check=False, timeout=seconds + 30)
        try:
            result = parse_iperf(done.stdout, udp)
        except (ValueError, KeyError):
            result = {'mbps': 0.0, 'error': (done.stderr or 'no result').strip()[-200:]}
        setup_error = (time.monotonic() - started < 10 and re.search(
            'Connection refused|Connection reset by peer|server is busy',
            result.get('error', '')))
        if not setup_error or len(retried) == 2:
            if retried:
                result['retried'] = retried
            return result
        retried.append(result['error'])
        time.sleep(2)


@contextlib.contextmanager
def iperf_server(prefix, bind):
    process = subprocess.Popen([*prefix, 'iperf3', '-s', '-B', bind, '-p', str(IPERF_PORT)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    try:
        if process.poll() is not None:
            raise Fail('iperf3 server did not start')
        yield
    finally:
        process.terminate()
        process.wait(timeout=10)


def passing(flows):
    return all(not f.get('error') and f['mbps'] >= GATE_MBPS for f in flows.values())



# --------------------------------------------------------- station tests

def traffic(station, seconds):
    with iperf_server([], station.host_ip):
        return {'tcp_up': station.flow(seconds), 'tcp_down': station.flow(seconds, reverse=True),
                'udp_up': station.flow(seconds, udp=True),
                'udp_down': station.flow(seconds, reverse=True, udp=True)}


def after_recovery(station, seconds):
    pings = station.ping()
    with iperf_server([], station.host_ip):
        flow = station.flow(seconds)
    return {'pings_of_20': pings, 'tcp_up': flow,
            'ok': pings >= 19 and passing({'tcp_up': flow})}


def test_cold(ctx, station):
    flows = traffic(station, ctx.duration(35, 6))
    return passing(flows), flows


def test_recovery(ctx, station):
    seconds, data = ctx.duration(35, 6), {}
    station.wpa('disconnect')
    time.sleep(3)
    station.wpa('reconnect')
    station.wait_connected()
    data['supplicant_reconnect'] = after_recovery(station, seconds)

    ns('ip', 'link', 'set', station.name, 'down')
    time.sleep(3)
    ns('ip', 'link', 'set', station.name, 'up')
    station.wpa('reconnect')
    station.wait_connected()
    station.dhcp()
    data['interface_cycle'] = after_recovery(station, seconds)

    netns_destroy()
    wait_interface()
    reenumerated = usb_reset()
    time.sleep(3)
    station.name = wait_interface()
    station.start()
    data['usb_reset'] = after_recovery(station, seconds)
    data['usb_reset']['reenumerated'] = reenumerated
    return all(item['ok'] for item in data.values()), data


class Broadcasts:
    """Group-addressed frames from the wired side, counted by the adapter."""

    def __init__(self, host_ip):
        self.target = host_ip.rsplit('.', 1)[0] + '.255'
        self.sent, self.stop = 0, threading.Event()

    def __enter__(self):
        code = ('import socket,time\n'
                's=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\n'
                f's.bind(("",{BCAST_PORT}))\n'
                'while True:\n s.recv(64); print(time.time(),flush=True)\n')
        self.receiver = subprocess.Popen(['ip', 'netns', 'exec', NS, sys.executable, '-c', code],
                                         stdout=subprocess.PIPE, text=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sender = threading.Thread(target=self._send, daemon=True)
        self.sender.start()
        return self

    def _send(self):
        while not self.stop.wait(1):
            with contextlib.suppress(OSError):
                self.sock.sendto(b'rtlqual', (self.target, BCAST_PORT))
                self.sent += 1

    def __exit__(self, *_):
        self.stop.set()
        self.sender.join()
        self.sock.close()
        self.receiver.terminate()
        self.times = [float(line) for line in self.receiver.communicate()[0].split()]


def soak_segments(seconds, segment, one_flow):
    """Alternate directions until the soak time is used up."""
    segments, end, reverse = [], time.monotonic() + seconds, False
    while time.monotonic() < end - 1:
        result = one_flow(segment, reverse)
        result['reverse'] = reverse
        segments.append(result)
        reverse = not reverse
        if result.get('error'):
            time.sleep(5)
    return segments


def summarize_segments(segments, tx_when_reverse):
    bad = [s for s in segments if s.get('error') or s['mbps'] < GATE_MBPS]
    rates = [s['mbps'] for s in segments]
    def mean(values):
        values = [v for v in values if v]
        return round(sum(values) / len(values), 2) if values else None

    return {'retried_segments': sum('retried' in s for s in segments),
            'card_tx_mbps': mean([s['mbps'] for s in segments
                                  if s['reverse'] == tx_when_reverse]),
            'card_rx_mbps': mean([s['mbps'] for s in segments
                                  if s['reverse'] != tx_when_reverse]),
            'segments': len(segments), 'failed_segments': len(bad),
            'min_mbps': min(rates, default=0),
            'failures': bad[:10]}


def broadcasts_after_rekey(rekeys, received, observed_until):
    """Broadcasts received after the last rekey that left time to receive any."""
    observable = [t for t in rekeys if t < observed_until]
    return sum(t > observable[-1] + 1 for t in received) if observable else 0


def test_soak(ctx, station):
    """Traffic soak while the AP renews the group key every 60 seconds."""
    seconds = ctx.duration(900, 150)
    ctx.router.access_point(ctx.ssid, ctx.key, rekey=60)
    station.start()
    offset = station.wpa_log.stat().st_size
    with iperf_server([], station.host_ip), Broadcasts(station.host_ip) as group:
        segments = soak_segments(seconds, ctx.duration(60, 20),
                                 lambda s, r: station.flow(s, reverse=r))
    # A rekey in the final seconds leaves no time to observe a broadcast after it.
    observed_until = time.time() - 10
    (station.wpa_log.parent / 'broadcast-times.json').write_text(json.dumps(group.times))
    events = station.wpa_log.read_bytes()[offset:].decode(errors='replace')
    rekeys = [float(t) for t in re.findall(r'^(\d+\.\d+): .*Group rekeying completed',
                                           events, re.MULTILINE)]
    data = summarize_segments(segments, tx_when_reverse=False)
    data.update(group_rekeys=len(rekeys), disconnects=events.count('CTRL-EVENT-DISCONNECTED'),
                broadcasts_sent=group.sent, broadcasts_received=len(group.times),
                broadcasts_after_last_rekey=broadcasts_after_rekey(
                    rekeys, group.times, observed_until))
    ok = (not data['failed_segments'] and not data['disconnects']
          and len(rekeys) >= max(1, seconds // 60 - 2)
          and len(group.times) >= 0.8 * group.sent and data['broadcasts_after_last_rekey'] > 0)
    return ok, data


def test_idle(ctx, station):
    ns('iw', 'dev', station.name, 'set', 'power_save', 'on', check=False)
    setting = ns('iw', 'dev', station.name, 'get', 'power_save', check=False).stdout.strip()
    count = ctx.duration(60, 6)
    received = station.ping(count, '10')
    return received >= 0.95 * count, {'pings_sent': count, 'pings_received': received,
                                      'iw_reports': setting,
                                      'note': 'linked power saving is tested with the vendor driver'}


def test_cipher(ctx, name, results_dir, cipher):
    encryption, security, key = {
        'wpa-tkip': ('psk+tkip', 'wpa-tkip', ctx.key),
        'wpa2-tkip': ('psk2+tkip', 'wpa2-tkip', ctx.key),
        'wep40': ('wep-open', 'wep', ctx.key[:5]),
        'wep104': ('wep-open', 'wep', ctx.key[:13]),
    }[cipher]
    try:
        ctx.router.access_point(ctx.ssid, key, encryption=encryption)
    except Fail as error:
        return None, {'not_run': f'router did not bring up {encryption}: {error}'}
    station = Station(name, ctx.ssid, key, ctx.host_ip, results_dir, security)
    station.start()
    pings = station.ping()
    with iperf_server([], ctx.host_ip):
        flows = {'tcp_up': station.flow(ctx.duration(15, 5)),
                 'tcp_down': station.flow(ctx.duration(15, 5), reverse=True)}
    # No rate gate: TKIP and WEP run without 802.11n rates.
    ok = pings >= 19 and all(not f.get('error') and f['mbps'] > 0.5 for f in flows.values())
    return ok, {'pings_of_20': pings, **flows}



def test_throughput(ctx, station):
    """Repeated TCP in both directions, for comparison with stock on the same link."""
    rounds, seconds = ctx.duration(5, 1), ctx.duration(30, 8)
    up, down, rates = [], [], []
    with iperf_server([], station.host_ip):
        for _ in range(rounds):
            sample = threading.Timer(seconds / 2, lambda: rates.append(
                ns('iw', 'dev', station.name, 'station', 'dump', check=False).stdout))
            sample.start()
            up.append(station.flow(seconds))
            sample.join()
            down.append(station.flow(seconds, reverse=True))
    bitrates = [m for text in rates for m in re.findall(r'tx bitrate:\s*(.+)', text)]
    data = {'tcp_up': up, 'tcp_down': down, 'tx_bitrate_during_upload': bitrates,
            'median_up_mbps': statistics.median(f['mbps'] for f in up),
            'median_down_mbps': statistics.median(f['mbps'] for f in down)}
    return not any(f.get('error') for f in up + down), data


def compare_throughput(results):
    """Records comparing each source image's medians with stock's."""
    records = {}
    stock = results.get('station.stock.throughput')
    for image in BUILT:
        mine = results.get(f'station.{image}.throughput')
        if not stock or not mine or 'median_up_mbps' not in mine['data'] \
                or 'median_up_mbps' not in stock['data']:
            continue
        shares = {key: round(mine['data'][key] / stock['data'][key], 2) if stock['data'][key] else 0
                  for key in ('median_up_mbps', 'median_down_mbps')}
        records[f'compare.{image}.throughput'] = (
            all(share >= THROUGHPUT_SHARE for share in shares.values()),
            {'share_of_stock': shares, 'required': THROUGHPUT_SHARE,
             'image': {k: mine['data'][k] for k in shares},
             'stock': {k: stock['data'][k] for k in shares}})
    return records


def nm_link(name, ctx):
    link = run(['iw', 'dev', name, 'link'], check=False).stdout
    if f'SSID: {ctx.ssid}' not in link:
        return {'associated': False, 'address': None, 'ping': False}
    out = run(['ip', '-4', '-o', 'addr', 'show', name], check=False).stdout
    match = re.search(r'inet ([\d.]+)', out)
    ping = match and not run(['ping', '-I', name, '-c', '1', '-W', '1', ctx.router.address],
                             check=False).returncode
    return {'associated': True, 'address': match.group(1) if match else None, 'ping': bool(ping)}


def nm_connect(ctx, name):
    netns_destroy()
    name = wait_interface()
    nm_manage(name)
    run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)
    run(['nmcli', 'connection', 'add', 'save', 'no', 'type', 'wifi', 'ifname', name,
         'con-name', NM_PROFILE, 'ssid', ctx.ssid, 'wifi-sec.key-mgmt', 'wpa-psk',
         'wifi-sec.psk', ctx.key, 'ipv4.never-default', 'yes', 'ipv4.route-metric', '20000',
         'ipv6.method', 'disabled', 'connection.autoconnect', 'yes',
         'connection.autoconnect-priority', '100'])
    time.sleep(3)
    wait_for('NetworkManager activation', lambda: not run(
        ['nmcli', '-w', '30', 'connection', 'up', NM_PROFILE], check=False).returncode, 90, 5)
    wait_for('ping over the adapter', lambda: nm_link(name, ctx)['ping'], 30)
    return name


def count_pings(name, target, count=20):
    out = run(['ping', '-I', name, '-c', str(count), '-i', '0.2', '-W', '2', target],
              check=False, timeout=90).stdout
    match = re.search(r'(\d+) received', out)
    return int(match.group(1)) if match else 0


def test_router_reboot(ctx, name, channel):
    """Nobody touches the adapter or NetworkManager during this test."""
    ctx.router.access_point(ctx.ssid, ctx.key)
    wait_for('ping before reboot', lambda: nm_link(name, ctx)['ping'], 90)
    # Saved but not applied: the router comes back on this channel.
    ctx.router.sh(f'uci set wireless.radio0.channel={channel}; uci commit wireless')
    start = time.monotonic()
    ctx.router.reboot()
    wait_for('link loss', lambda: not nm_link(name, ctx)['ping'], 60, 0.5)
    lost = time.monotonic()
    wait_for('disassociation', lambda: not nm_link(name, ctx)['associated'], 60, 0.5)
    data = {'disassociated_s_after_loss': round(time.monotonic() - lost, 1)}
    for field, label in (('associated', 'reassociated'), ('address', 'dhcp_lease'),
                         ('ping', 'ping_restored')):
        try:
            wait_for(label, lambda: nm_link(name, ctx)[field], 240 - (time.monotonic() - start))
        except Fail:
            data['final_state'] = nm_link(name, ctx)
            data['nm_state'] = run(['nmcli', '-t', '-f', 'DEVICE,STATE,CONNECTION', 'device'],
                                   check=False).stdout
            return False, data
        data[f'{label}_s_after_loss'] = round(time.monotonic() - lost, 1)
    freq = re.search(r'freq: (\d+)', run(['iw', 'dev', name, 'link'], check=False).stdout)
    data['freq_after_mhz'] = int(freq.group(1)) if freq else None
    data['pings_of_20'] = count_pings(name, ctx.router.address)
    wait_for('router SSH', ctx.router.alive, 120, 3)
    return data['pings_of_20'] >= 19, data



# --------------------------------------------------------------- suspend

def suspended_seconds():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def freeze(seconds):
    """Suspend through systemd, with an RTC alarm to wake up again."""
    print('\a\n>>> THIS COMPUTER WILL SUSPEND IN 20 SECONDS. Save your work. It should wake by '
          f'itself within {seconds} s.\n>>> Ctrl-C now stops the run.', flush=True)
    notify('This computer will SUSPEND in 20 seconds',
           f'Save your work. It should wake by itself within {seconds} s. '
           'Press Ctrl-C in the test terminal to stop.', urgent=True)
    time.sleep(20)
    os.sync()
    before = suspended_seconds()
    run(['rtcwake', '-m', 'no', '-s', str(seconds)])
    run(['systemctl', 'suspend'])
    wait_for('suspend and resume', lambda: suspended_seconds() - before > 1, 120)
    time.sleep(3)
    dismiss_notification()
    return round(suspended_seconds() - before, 1)



def detach_if_broken(since):
    """After a resume: a failing adapter is detached before it can stall networking."""
    time.sleep(8)
    if not STARTUP_FAILURES.search(kernel_log(since)):
        return False
    device = usb_device()
    print('\a\n>>> The adapter failed after resume. UNPLUG it now.', flush=True)
    notify('Unplug the RTL8188F adapter', 'It failed after resume.', urgent=True)
    if device:
        with contextlib.suppress(OSError):
            (DRIVER / 'unbind').write_text(f'{device.name}:1.0')
    wait_for('unplug', lambda: not usb_device(), 600)
    dismiss_notification()
    return True


def test_suspend(ctx, name):
    cycles = []
    for _ in range(1 if ctx.smoke else 3):
        wait_for('ping before suspend', lambda: nm_link(name, ctx)['ping'], 60)
        since = time.time()
        slept = freeze(30)
        if detach_if_broken(since):
            cycles.append({'slept_s': slept, 'adapter_failed': True, 'pings_of_20': 0})
            break
        resumed = time.monotonic()
        try:
            wait_for('adapter', interface, 30)
            wait_for('ping after resume', lambda: nm_link(name, ctx)['ping'], 120)
            cycle = {'slept_s': slept, 'ping_restored_s': round(time.monotonic() - resumed, 1),
                     'pings_of_20': count_pings(name, ctx.router.address)}
        except Fail as error:
            cycle = {'slept_s': slept, 'error': str(error), 'pings_of_20': 0}
        cycles.append(cycle)
    return all(c['pings_of_20'] >= 19 for c in cycles), {'cycles': cycles}


def test_usb_suspend(ctx, name):
    """Suspend only the adapter's USB port; the computer stays awake."""
    device = usb_device()
    power = device / 'power'
    saved = ctx.state.setdefault('usb_power', {})
    for node in (power / 'control', power / 'autosuspend_delay_ms'):
        saved.setdefault(str(node), node.read_text().strip())
    ctx.state.save()
    cycles = []
    for _ in range(ctx.args.cycles):
        netns_destroy()
        name = wait_interface()
        nm_unmanage(name)
        run(['ip', 'link', 'set', name, 'down'])
        (power / 'autosuspend_delay_ms').write_text('1000')
        (power / 'control').write_text('auto')
        try:
            wait_for('the port to suspend',
                     lambda: (power / 'runtime_status').read_text().strip() == 'suspended', 20)
        except Fail:
            nm_manage(name)
            (power / 'control').write_text('on')
            return None, {'not_run': 'the port never suspended; the driver does not allow '
                                     'USB autosuspend'}
        time.sleep(ctx.duration(30, 5))
        (power / 'control').write_text('on')
        time.sleep(2)
        try:
            name = nm_connect(ctx, wait_interface())
            cycles.append({'pings_of_20': count_pings(name, ctx.router.address)})
        except Fail as error:
            cycles.append({'error': str(error), 'pings_of_20': 0})
        run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)
    return all(c['pings_of_20'] >= 19 for c in cycles), {'cycles': cycles}


def test_pm(ctx, name):
    """Run the kernel's full device suspend and resume, without entering sleep."""
    name = nm_connect(ctx, name)
    ctx.state['pm_test'] = PM_DELAY.read_text().strip()
    ctx.state.save()
    print('\a\n>>> In 20 seconds all devices are suspended and resumed. The screen may go '
          'black for about 30 seconds. Save your work.', flush=True)
    notify('Device suspend test in 20 seconds',
           'The screen may go black for about 30 seconds. Save your work.', urgent=True)
    time.sleep(20)
    os.sync()
    since = time.time()
    try:
        PM_TEST.write_text('platform')
        PM_DELAY.write_text('30')
        run(['systemctl', 'suspend'])
        wait_for('resume', lambda: 'PM: suspend exit' in kernel_log(since), 150)
    finally:
        PM_TEST.write_text('none')
        PM_DELAY.write_text(ctx.state['pm_test'])
    dismiss_notification()
    if detach_if_broken(since):
        return False, {'adapter_failed': True}
    data = {}
    try:
        wait_for('adapter', interface, 30)
        wait_for('ping after resume', lambda: nm_link(interface(), ctx)['ping'], 90)
        data['pings_of_20'] = count_pings(interface(), ctx.router.address)
    except Fail as error:
        data['no_connection'] = str(error)
    return data.get('pings_of_20', 0) >= 19, data


# --------------------------------------------- power saving, vendor driver

def vendor_proc(name):
    return PROC / interface() / name


def parse_ps_info(text):
    counts = {}
    for kind in ('IPS', 'LPS'):
        match = re.search(rf'{kind} enter count:\s*(\d+), {kind} leave count:\s*(\d+)', text)
        if not match:
            raise Fail(f'ps_info has no {kind} counters')
        counts[kind.lower()] = (int(match.group(1)), int(match.group(2)))
    return counts


def parse_ps_debug(text):
    return {name: int(value) for name, value in re.findall(r'dbg_(\w+?)=(\d+)', text)}


def ps_info():
    return parse_ps_info(vendor_proc('ps_info').read_text())


def set_power_mode(kind, level):
    """kind 1 is linked power saving, 2 idle power saving; level 0 disables."""
    vendor_proc('ps_info').write_text(f'{kind} {level}\n')


def read_register(address, width):
    node = vendor_proc('read_reg')
    node.write_text(f'{address:x} {width:x}\n')
    match = re.search(r'=0x([0-9a-fA-F]+)', node.read_text())
    if not match:
        raise Fail(f'cannot read register {address:#06x}')
    return int(match.group(1), 16)


def mac_state():
    return {'cr': read_register(0x0100, 1), 'txpause': read_register(0x0522, 1),
            'rcr_ps': read_register(0x0608, 4) & 0x00070000}


def mac_quiesced():
    state = mac_state()
    return state if state['cr'] == 0x3f and state['txpause'] == 0xff else None


def mac_active():
    state = mac_state()
    return state if state['cr'] == 0xff and state['txpause'] == 0x00 else None


def vendor_cold_start(ctx, image, report):
    """Load the patched vendor driver with this image and connect after a replug."""
    VENDOR_FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(IMAGES[image], VENDOR_FIRMWARE_DIR / f'{image}.bin')
    firmware = f'{VENDOR_FIRMWARE_DIR.name}/{image}.bin'
    load_module('vendor', ctx.state, VENDOR_KO,
                (f'fw_nic={firmware}', 'rtw_ips_mode=0', 'rtw_power_mgnt=0', 'rtw_lps_level=0'))
    since = time.time()
    print(f'\a\n>>> UNPLUG the RTL8188F adapter and PLUG it back in (vendor driver, {image})',
          flush=True)
    notify('Replug the RTL8188F adapter', f'Vendor driver, image {image}', urgent=True)
    wait_for('unplug', lambda: not usb_device(), 7 * 86400, 0.5)
    wait_for('the vendor driver interface', interface, 7 * 86400)
    dismiss_notification()
    name = nm_connect(ctx, wait_interface())
    if f'Selected RTL8188F NIC image {firmware}' not in kernel_log(since):
        raise Fail('the driver did not report loading the requested image')
    report['firmware'] = firmware
    return name


def firmware_silences(since):
    """Times the vendor driver gave up on the firmware: a command it did not
    collect, or a transmit report it did not send."""
    text = kernel_log(since)
    return {'commands_not_collected': text.count('fw read cmd failed'),
            'tx_report_timeouts': text.count('rtw_sctx_wait timeout')}


# Registers that say why firmware stopped answering. The debug bytes keep their
# flags until the next reset.
DIAGNOSTIC_REGISTERS = (
    ('mcutst_01c0', 0x01c0, 4),     # bit 1: mailbox counters out of step; bit 8: queue full
    ('trace_01c4', 0x01c4, 4),      # last function the firmware marked
    ('pending_mailboxes', 0x01cc, 1),
    ('expected_mailbox', 0x008a, 1),
    ('mcu_download', 0x0080, 1),
    ('interrupt_mask', 0x0130, 4),
    ('interrupt_status', 0x0134, 4),
)


def firmware_registers():
    state = {name: f'{read_register(address, width):#0{2 + 2 * width}x}'
             for name, address, width in DIAGNOSTIC_REGISTERS}
    seen = {state['trace_01c4']}
    for _ in range(10):
        time.sleep(0.2)
        seen.add(f'{read_register(0x01c4, 4):#010x}')
    state['trace_values_over_2s'] = sorted(seen)
    return state


@contextlib.contextmanager
def router_iperf(ctx):
    ctx.router.sh(f'iperf3 -s -D -p {IPERF_PORT}', check=False)
    time.sleep(1)
    try:
        yield
    finally:
        ctx.router.sh('killall iperf3', check=False)


def test_lps(ctx, name):
    cycles, router, since = [], ctx.router.address, time.time()
    wait_for('active MAC before power saving', mac_active, 30)
    set_power_mode(1, 2)
    try:
        for _ in range(ctx.duration(5, 1)):
            before = ps_info()['lps']
            cycle = {}
            try:
                # Background traffic can delay the first idle window.
                cycle['asleep'] = wait_for('linked power saving', mac_quiesced, 90, 0.5)
                replies = count_burst(name, router)
                cycle['burst_replies_of_100'] = replies
                cycle['leaves'] = ps_info()['lps'][1] - before[1]
                cycle['woke'] = bool(wait_for('active MAC', mac_active, 5, 0.2))
            except Fail as error:
                cycle['error'] = str(error)
            cycles.append(cycle)
        with router_iperf(ctx):
            flows = {direction: iperf(['iperf3', '--bind-dev', name], router,
                                      ctx.duration(30, 8), direction == 'tcp_down', False)
                     for direction in ('tcp_up', 'tcp_down')}
        count = ctx.duration(601, 20)
        received = count_pings_slowly(name, router, count)
        associated = nm_link(name, ctx)['associated']
        debug = parse_ps_debug(vendor_proc('ps_dbg_info').read_text())
        counters = ps_info()['lps']
    finally:
        set_power_mode(1, 0)
    # Include the commands sent while leaving power saving.
    time.sleep(10)
    silences = firmware_silences(since)
    registers = firmware_registers()
    data = {'cycles': cycles, **flows, 'idle_pings_sent': count, 'idle_pings_received': received,
            'associated_at_end': associated, 'lps_enter_leave': counters,
            'leave_failures': debug.get('leave_lps_fail_cnt'), **silences,
            'firmware_registers': registers}
    ok = (not any(silences.values()) and all('error' not in c and c['burst_replies_of_100'] >= 95 and c['leaves'] > 0
              for c in cycles)
          and passing(flows) and received >= 0.95 * count and associated
          and data['leave_failures'] == 0)
    return ok, data


def count_burst(name, target):
    out = run(['ping', '-I', name, '-c', '100', '-i', '0.04', '-W', '2', target],
              check=False, timeout=60).stdout
    match = re.search(r'(\d+) received', out)
    return int(match.group(1)) if match else 0


def count_pings_slowly(name, target, count):
    out = run(['ping', '-I', name, '-c', str(count), '-i', '1', '-W', '2', target],
              check=False, timeout=count + 60).stdout
    match = re.search(r'(\d+) received', out)
    return int(match.group(1)) if match else 0


def test_ips(ctx, name):
    """Firmware-managed idle power saving while unassociated, woken by a scan."""
    cycles, since = [], time.time()
    for _ in range(ctx.duration(5, 1)):
        cycle = {}
        try:
            run(['nmcli', 'connection', 'down', NM_PROFILE], check=False)
            # Unmanaged, so that background scans do not end idle power saving.
            nm_unmanage(name)
            run(['ip', 'link', 'set', name, 'up'])
            before = ps_info()['ips']
            set_power_mode(2, 2)
            wait_for('idle power saving', lambda: ps_info()['ips'][0] > ps_info()['ips'][1]
                     and ps_info()['ips'][0] > before[0], 90, 1)
            cycle['asleep'] = {**mac_state(), 'mcufwdl': read_register(0x0080, 1),
                               'hmetfr': read_register(0x01cc, 1)}
            scan = run(['iw', 'dev', name, 'scan', 'freq', '2437', 'passive'],
                       check=False, timeout=30).stdout
            cycle['scan_found_ap'] = f'SSID: {ctx.ssid}' in scan
            cycle['left'] = ps_info()['ips'][1] > before[1]
            set_power_mode(2, 0)
            nm_manage(name)
            name = nm_connect(ctx, name)
            cycle['pings_of_3'] = count_pings(name, ctx.router.address, 3)
        except Fail as error:
            cycle['error'] = str(error)
            with contextlib.suppress(OSError, TypeError):
                set_power_mode(2, 0)
            nm_manage(name)
        cycles.append(cycle)
    debug = parse_ps_debug(vendor_proc('ps_dbg_info').read_text())
    data = {'cycles': cycles, 'card_disables': debug.get('carddisable_cnt'),
            'leave_failures': debug.get('leave_ips_fail_cnt'),
            'firmware_reloads': kernel_log(since).count('Selected RTL8188F NIC image'),
            **firmware_silences(since)}
    ok = (not data['commands_not_collected'] and not data['tx_report_timeouts'] and all('error' not in c and c['scan_found_ap'] and c['left'] and c['pings_of_3'] == 3
              and c['asleep']['cr'] == 0x3f and c['asleep']['txpause'] == 0xff
              and c['asleep']['mcufwdl'] == 0xc6 and c['asleep']['hmetfr'] == 0 for c in cycles)
          and data['card_disables'] == 0 and data['leave_failures'] == 0
          and data['firmware_reloads'] == 0)
    return ok, data


# -------------------------------------------------------------- AP tests

class AccessPoint:
    def __init__(self, name, ssid, key, results_dir):
        self.name, self.ssid, self.key, self.dir = name, ssid, key, results_dir
        self.processes = []

    def start(self):
        netns_create(self.name)
        ns('ip', 'addr', 'add', f'{AP_NET}.1/24', 'dev', self.name)
        self.start_hostapd()
        self._spawn('dnsmasq', ['dnsmasq', '-k', '--conf-file=/dev/null', '--port=0',
                                '--user=root', f'--interface={self.name}', '--bind-interfaces',
                                f'--dhcp-range={AP_NET}.10,{AP_NET}.50,1h',
                                f'--dhcp-leasefile={RUN}/leases', '--log-dhcp',
                                '--log-facility=-'])

    def _spawn(self, label, command):
        with open(self.dir / f'{label}.log', 'a') as handle:
            process = subprocess.Popen(['ip', 'netns', 'exec', NS, *command],
                                       stdout=handle, stderr=subprocess.STDOUT)
        self.processes.append(process)
        time.sleep(2)
        if process.poll() is not None:
            raise Fail(f'{label} exited; see {label}.log')
        return process

    def start_hostapd(self):
        config = RUN / 'hostapd.conf'
        config.write_text(f'interface={self.name}\ndriver=nl80211\nssid={self.ssid}\n'
                          'hw_mode=g\nchannel=6\nieee80211n=1\nwmm_enabled=1\nwpa=2\n'
                          'wpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\n'
                          f'wpa_passphrase={self.key}\n')
        config.chmod(0o600)
        self.hostapd = self._spawn('hostapd', ['hostapd', '-t', str(config)])

    def restart_hostapd(self):
        self.hostapd.terminate()
        self.hostapd.wait(timeout=10)
        time.sleep(3)
        self.start_hostapd()

    def stop(self):
        for process in self.processes:
            process.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=10)


def wait_router_client(ctx, timeout=90):
    wait_for('router joined the adapter AP', lambda: not ctx.router.sh(
        f'ping -c 1 -W 1 {AP_NET}.1', check=False, timeout=15).returncode, timeout, 2)


def test_ap(ctx, name, results_dir):
    ap = AccessPoint(name, ctx.ssid, ctx.key, results_dir)
    try:
        ap.start()
        ctx.router.client(ctx.ssid, ctx.key)
        wait_router_client(ctx)

        def one_flow(seconds, reverse):
            # Without -R the router transmits and the adapter receives.
            return iperf(['iperf3'], f'{AP_NET}.1', seconds, reverse, False,
                         executor=ctx.router.sh)

        with iperf_server(['ip', 'netns', 'exec', NS], f'{AP_NET}.1'):
            segments = soak_segments(ctx.duration(900, 60), ctx.duration(60, 20), one_flow)
            data = {'soak': summarize_segments(segments, tx_when_reverse=True),
                    'reconnects': [], 'ap_restarts': []}
            for _ in range(1 if ctx.smoke else 5):
                ctx.router.sh('wifi down; wifi up')
                data['reconnects'].append(recovered(ctx))
            for _ in range(1 if ctx.smoke else 2):
                ap.restart_hostapd()
                data['ap_restarts'].append(recovered(ctx))
            data['flow_at_end'] = one_flow(ctx.duration(30, 10), False)
        ok = (not data['soak']['failed_segments'] and passing({'end': data['flow_at_end']})
              # Compared with None: a recovery time can round to 0.0 seconds.
              and None not in data['reconnects'] and None not in data['ap_restarts'])
        return ok, data
    finally:
        ap.stop()


def recovered(ctx):
    """Seconds until the router reaches the adapter again, or None."""
    start = time.monotonic()
    try:
        wait_router_client(ctx)
    except Fail:
        return None
    return round(time.monotonic() - start, 1)



# ---------------------------------------------------------------- runner

class Context:
    def __init__(self, args, state):
        self.args, self.state, self.smoke = args, state, args.smoke
        self.wired = None  # interface towards the router, set by preflight
        self.router = Router(args.router)
        self.results_dir = QUAL / ('results-smoke' if args.smoke else 'results')
        self.results_file = self.results_dir / 'results.json'
        self.results = (json.loads(self.results_file.read_text())
                        if self.results_file.exists() and not args.rerun else {})
        if args.retry_failed:
            self.results = {k: v for k, v in self.results.items() if v['status'] not in ('FAIL', 'HUNG')}
        self.supersede(args.redo)
        self.ssid = state.setdefault('ssid', 'rtlqual-' + secrets.token_hex(3))
        self.key = state.setdefault('key', secrets.token_hex(8))

    @property
    def host_ip(self):
        return wait_for('wired link to the router',
                        lambda: wired_route(self.router.address), 90)[1]

    def supersede(self, test_ids):
        """Forget named results so they run again, keeping the old records."""
        history = self.results_dir / 'superseded.json'
        old = json.loads(history.read_text()) if history.exists() else []
        known = set(self.results) | {record['test'] for record in old}
        unknown = [i for i in test_ids if i not in known]
        if unknown:
            raise SystemExit(f'no result to redo for: {", ".join(unknown)}')
        present = [i for i in test_ids if i in self.results]
        if present:
            old += [{'test': i, **self.results.pop(i)} for i in present]
            history.write_text(json.dumps(old, indent=1))

    def duration(self, full, smoke):
        return smoke if self.smoke else full

    def pending(self, ids):
        return [i for i in ids if i not in self.results or self.results[i]['status'] == 'ERROR']

    def record(self, test_id, status, data):
        self.results[test_id] = {'status': status, 'time': time.strftime('%F %T'), 'data': data}
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self.results_file.write_text(json.dumps(self.results, indent=1))
        log(f'{status:7} {test_id}')

    def test(self, test_id, function, may_hang=False):
        """Run one test; a failure never stops the series."""
        if not self.pending([test_id]):
            return
        if may_hang:
            self.record(test_id, 'HUNG', {'note': 'the host did not come back from this test'})
            os.sync()
        directory = self.results_dir / test_id
        directory.mkdir(parents=True, exist_ok=True)
        log(f'start   {test_id}')
        since = time.time()
        try:
            ok, data = function(directory)
            status = ('INFO' if ok == 'INFO' else 'NOT RUN' if ok is None
                      else 'PASS' if ok else 'FAIL')
        except Fail as error:
            status, data = 'FAIL', {'error': str(error)}
        except Exception as error:  # harness problem, not a firmware result
            status, data = 'ERROR', {'error': repr(error)}
        except BaseException:  # stopped by the user, not hung
            if may_hang:
                del self.results[test_id]
                self.results_file.write_text(json.dumps(self.results, indent=1))
            raise
        text = kernel_log(since)
        (directory / 'kernel.log').write_text(text)
        data['kernel_errors'] = kernel_errors(text)
        # Reboot and suspend tests take the link down on purpose.
        if (status == 'FAIL' and self.wired
                and not re.search(r'\.reboot|\.suspend|^pm\.', test_id)
                and f'{self.wired}: Link is Down' in text):
            status = 'ERROR'
            data['invalid'] = 'the wired link to the router dropped during this test'
        self.record(test_id, status, data)



SERIES = ('station', 'ap', 'power', 'usbsuspend', 'pm')


def station_series(ctx, image):
    colds = [f'station.{image}.cold{n}' for n in range(1, 2 if ctx.smoke else 4)]
    names = ('throughput', 'recovery', 'soak') if ctx.smoke else (
        'throughput', 'recovery', 'soak', 'idle')
    suspends = ctx.args.suspend_tests and not ctx.smoke
    names += ('suspend',) if suspends else ()
    later = [f'station.{image}.{n}' for n in names]
    reboots = [f'station.{image}.reboot{n}' for n in range(1, 2 if ctx.smoke else 4)]
    kinds = () if ctx.smoke else ('wpa-tkip', 'wpa2-tkip', 'wep40', 'wep104')
    ciphers = [f'cipher.{image}.{c}' for c in kinds]
    if not ctx.pending(colds + later + reboots + ciphers):
        return
    load_module('intree', ctx.state)
    ctx.router.access_point(ctx.ssid, ctx.key)
    booted = {'name': None}

    def make_station(directory):
        return Station(booted['name'], ctx.ssid, ctx.key, ctx.host_ip, directory)

    for test_id in ctx.pending(colds):
        def cold(directory):
            report = {}
            try:
                booted['name'] = cold_start(image, report)
                station = make_station(directory)
                station.start()
                ok, flows = test_cold(ctx, station)
            except Fail as error:
                return False, {'error': str(error), **report}
            # A rejected start is a failure a user would see, also if a retry worked.
            return ok and not report['failed_starts'], {**flows, **report}
        ctx.test(test_id, cold)
    if booted['name'] is None:
        try:
            booted['name'] = cold_start(image)
        except Fail as error:
            for test_id in ctx.pending(later + reboots + ciphers):
                ctx.record(test_id, 'ERROR', {'error': f'no cold start: {error}'})
            return

    suspend_id = f'station.{image}.suspend'
    if suspends and ctx.pending([suspend_id]):
        # Before the long tests, so that a suspend failure shows early.
        ctx.router.access_point(ctx.ssid, ctx.key)
        ctx.test(suspend_id, lambda d: test_suspend(ctx, nm_connect(ctx, booted['name'])),
                 may_hang=True)
        run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)
        if ctx.results.get(suspend_id, {}).get('status') != 'PASS':
            log(f'stopping {image} station tests: suspend did not pass')
            return

    def connected(function):
        def inner(directory):
            ctx.router.access_point(ctx.ssid, ctx.key)
            netns_destroy()
            booted['name'] = wait_interface()
            station = make_station(directory)
            station.start()
            return function(ctx, station)
        return inner

    for suffix, function in (('throughput', test_throughput), ('recovery', test_recovery),
                             ('soak', test_soak), ('idle', test_idle)):
        if f'station.{image}.{suffix}' in later:
            ctx.test(f'station.{image}.{suffix}', connected(function))

    for test_id, cipher in zip(ciphers, kinds):
        def run_cipher(directory, cipher=cipher):
            netns_destroy()
            return test_cipher(ctx, wait_interface(), directory, cipher)
        ctx.test(test_id, run_cipher)

    if ctx.pending(reboots):
        ctx.router.access_point(ctx.ssid, ctx.key)
        for number, test_id in enumerate(reboots, 1):
            # The last reboot also moves the AP to another channel.
            channel = 11 if number == len(reboots) else 6
            ctx.test(test_id, lambda d, c=channel: test_router_reboot(
                ctx, nm_connect(ctx, booted['name']), c))
        run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)


def single_start(ctx, image, test_ids):
    """Load rtl8xxxu and cold start an image; record ERROR for the tests if that fails."""
    load_module('ap' if ctx.args.ap_module and test_ids[0].startswith('ap.') else 'intree',
                ctx.state, ctx.args.ap_module)
    try:
        return cold_start(image)
    except Fail as error:
        for test_id in test_ids:
            ctx.record(test_id, 'ERROR', {'error': f'no cold start: {error}'})
        return None


def ap_series(ctx, image):
    test_id = f'ap.{image}'
    if not ctx.pending([test_id]) or not single_start(ctx, image, [test_id]):
        return
    log('AP mode: an earlier AP run of this chip ended in a host kernel panic. If this '
        'computer panics, reboot and run again; the test is then recorded as HUNG.')
    os.sync()

    def ap(directory):
        netns_destroy()
        return test_ap(ctx, wait_interface(), directory)

    ctx.test(test_id, ap, may_hang=True)


def usb_suspend_series(ctx, image):
    test_id = f'usbsuspend.{image}'
    if not ctx.pending([test_id]):
        return
    ctx.router.access_point(ctx.ssid, ctx.key)
    name = single_start(ctx, image, [test_id])
    if name:
        ctx.test(test_id, lambda directory: test_usb_suspend(ctx, name))


def pm_series(ctx, image):
    test_id = f'pm.{image}'
    if not ctx.pending([test_id]):
        return
    ctx.router.access_point(ctx.ssid, ctx.key)
    name = single_start(ctx, image, [test_id])
    if name:
        ctx.test(test_id, lambda directory: test_pm(ctx, name), may_hang=True)
        run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)


def power_series(ctx, image):
    """Each test starts from a replug, so one failure cannot spoil the next."""
    for test_id, function in ((f'power.{image}.lps', test_lps), (f'power.{image}.ips', test_ips)):
        if not ctx.pending([test_id]):
            continue
        ctx.router.access_point(ctx.ssid, ctx.key)
        report = {}
        try:
            name = vendor_cold_start(ctx, image, report)
        except Fail as error:
            ctx.record(test_id, 'ERROR', {'error': f'no vendor driver start: {error}'})
            continue

        def run_power(directory, name=name, function=function, report=report):
            ok, data = function(ctx, name)
            return ok, {**report, **data}

        ctx.test(test_id, run_power)
        run(['nmcli', 'connection', 'delete', NM_PROFILE], check=False)


def summary(ctx):
    for test_id, (ok, data) in compare_throughput(ctx.results).items():
        ctx.record(test_id, 'PASS' if ok else 'FAIL', data)
    lines = ['| Test | Result |', '| --- | --- |']
    lines += [f'| {key} | {value["status"]} |' for key, value in sorted(ctx.results.items())]
    ctx.results_dir.mkdir(parents=True, exist_ok=True)
    (ctx.results_dir / 'summary.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


# --------------------------------------------------------- setup / restore

def wired_route(router):
    """(interface, source address) if the router is reached without Wi-Fi."""
    out = run(['ip', '-4', '-o', 'route', 'get', router], check=False).stdout
    match = re.search(r'dev (\S+) src ([\d.]+)', out)
    if not match or Path(f'/sys/class/net/{match.group(1)}/phy80211').exists():
        return None
    return match.group(1), match.group(2)


def await_router(router, timeout=90):
    """Wait for a cable just plugged in or a router still booting."""
    address = router.address
    if not wired_route(address) or not router.alive():
        log(f'waiting up to {timeout} s for {address} on the wired port...')
    try:
        wired = wait_for('wired route', lambda: wired_route(address), timeout, 2)
    except Fail:
        raise SystemExit(f'no wired path to {address}: is the router powered, the cable '
                         'plugged in, and does the wired port have an address in its subnet? '
                         'See: ip -br addr')
    try:
        wait_for('SSH', router.alive, timeout, 3)
    except Fail:
        raise SystemExit(f'{address} is on {wired[0]} but SSH to root@{address} fails')
    return wired


def head_commit():
    head = (ROOT / '.git' / 'HEAD').read_text().strip()
    if not head.startswith('ref: '):
        return head
    ref = ROOT / '.git' / head[5:]
    return ref.read_text().strip() if ref.exists() else head


def give_back_ownership():
    uid, gid = os.environ.get('SUDO_UID'), os.environ.get('SUDO_GID')
    if uid:
        run(['chown', '-R', f'{uid}:{gid}', str(QUAL)], check=False)



def source_hash():
    """Identifies the firmware sources, also when they are not committed."""
    digest = hashlib.sha256()
    paths = [*CHIP_DIR.glob('src/*/*'), *CHIP_DIR.glob('include/*'),
             *ROOT.glob('common/include/*'), *ROOT.glob('mk/*'), CHIP_DIR / 'chip.mk']
    for path in sorted(paths):
        digest.update(str(path.relative_to(ROOT)).encode() + b'\0' + path.read_bytes())
    return digest.hexdigest()


def build_is_stale(images):
    """Whether make would rebuild any of these images."""
    built = [str(IMAGES[i].relative_to(ROOT)) for i in images if i in BUILT]
    return bool(built) and run(['make', '-q', '-C', str(ROOT), *built], check=False).returncode != 0


def locate_references(fixtures):
    """Point stock and vendor at files with the expected contents."""
    searched = [fixtures] if fixtures else BLOBS
    for image, relative in (('stock', 'rtl8188fufw.bin'),
                            ('vendor', 'hal8188f_fw-files/mp_8188f_fw_nic.bin')):
        for directory in searched:
            path = directory / relative
            if path.is_file() and sha256(path) == BLOB_HASHES[image]:
                IMAGES[image] = path
                break
        else:
            IMAGES[image] = searched[0] / relative


def selected_images(args):
    images = list(args.images) if set(args.only) - {'power'} else []
    if 'power' in args.only:
        images += [i for i in args.power_images if i not in images]
    return images


def preflight(ctx):
    tools = ('iw', 'ip', 'wpa_supplicant', 'wpa_cli', 'busybox', 'iperf3', 'hostapd', 'dnsmasq',
             'systemctl', 'ssh', 'nmcli', 'journalctl', 'rtcwake', 'make')
    for tool in tools:
        if not shutil.which(tool):
            raise SystemExit(f'missing host tool: {tool}')
    images = selected_images(ctx.args)
    for image in images:
        path = IMAGES[image]
        if not path.is_file():
            hint = ('build it (without sudo): make station-image station-power-image'
                    if image in BUILT else 'give its directory with --fixtures')
            raise SystemExit(f'missing image: {path}; {hint}')
        if image in BLOB_HASHES and sha256(path) != BLOB_HASHES[image]:
            raise SystemExit(f'{path} is not the expected {image} reference image')
    if build_is_stale(images):
        raise SystemExit('the firmware is older than its sources; run (without sudo): '
                         'make station-image station-power-image')
    for image in images:
        log(f'{image}: revision {revision(image)}, SHA-256 {sha256(IMAGES[image])[:8]}, '
            f'{IMAGES[image]}')
    if 'power' in ctx.args.only and not VENDOR_KO.is_file():
        raise SystemExit(f'missing module: {VENDOR_KO}; build it (without sudo) with '
                         'chips/rtl8188f/tools/build-vendor-module.sh, or leave power out of --only')
    if ctx.args.ap_module and not ctx.args.ap_module.is_file():
        raise SystemExit(f'missing module: {ctx.args.ap_module}')
    if not usb_device():
        raise SystemExit('RTL8188F adapter (0bda:f179) is not plugged in')
    wired = await_router(ctx.router)
    for label, check in (('iperf3', 'which iperf3'),
                         ('wireless.radio0', 'uci -q get wireless.radio0'),
                         ('wireless.default_radio0', 'uci -q get wireless.default_radio0'),
                         ('network.wwan', 'uci -q get network.wwan')):
        if ctx.router.sh(check, check=False).returncode:
            raise SystemExit(f'router is missing {label}')
    release = ctx.router.sh('. /etc/openwrt_release; echo $DISTRIB_DESCRIPTION; '
                            'cat /tmp/sysinfo/model').stdout.split('\n')
    facts = {'host_kernel': RELEASE, 'router': release[:2],
             'commit': head_commit(), 'source_sha256': source_hash(),
             'images': {i: {'sha256': sha256(IMAGES[i]), 'bytes': IMAGES[i].stat().st_size}
                        for i in images}}
    for label, module in (('vendor_module_sha256', VENDOR_KO if 'power' in ctx.args.only else None),
                          ('ap_module_sha256', ctx.args.ap_module)):
        if module:
            facts[label] = sha256(module)
    ctx.results_dir.mkdir(parents=True, exist_ok=True)
    record = ctx.results_dir / 'environment.json'
    if record.exists() and not ctx.args.rerun:
        earlier = json.loads(record.read_text())
        # Results are only comparable if each image is still the one tested before.
        for image, info in earlier.get('images', {}).items():
            if facts['images'].setdefault(image, info) != info:
                raise SystemExit(f'{image} changed since the earlier results; use --rerun')
    record.write_text(json.dumps(facts, indent=1))
    ctx.wired = wired[0]
    log(f'router: {" / ".join(release[:2])}; wired peer {wired[1]} on {wired[0]}')


def prepare(ctx):
    state = ctx.state
    state['router'] = ctx.router.address
    if 'firmware' not in state:
        backup = QUAL / 'original-override.bin'
        if FIRMWARE.exists():
            shutil.copyfile(FIRMWARE, backup)
            state['firmware'] = str(backup)
        else:
            state['firmware'] = None
    sysctls = state.setdefault('sysctls', {})
    # Two interfaces share the router subnet: stop ARP replies from the wrong one.
    for name, value in (('arp_ignore', '1'), ('arp_announce', '2')):
        node = Path(f'/proc/sys/net/ipv4/conf/all/{name}')
        sysctls.setdefault(str(node), node.read_text().strip())
        state.save()
        node.write_text(value)
    # Keep other saved Wi-Fi networks from capturing the adapter while the test AP is down.
    active = run(['nmcli', '-t', '-f', 'UUID', 'connection', 'show', '--active']).stdout.split()
    paused = state.setdefault('autoconnect', [])
    listing = run(['nmcli', '-t', '-f', 'UUID,TYPE,AUTOCONNECT', 'connection', 'show']).stdout
    for line in listing.splitlines():
        uuid, kind, auto = line.split(':')
        if kind == '802-11-wireless' and auto == 'yes' and uuid not in active:
            paused.append(uuid)
    # The adapter's own profile, if active, must be paused too.
    if interface():
        own = run(['nmcli', '-g', 'GENERAL.CON-UUID', 'device', 'show', interface()], check=False)
        if own.stdout.strip() and own.stdout.strip() not in paused:
            paused.append(own.stdout.strip())
    state.save()
    for uuid in paused:
        run(['nmcli', 'connection', 'modify', '--temporary', 'uuid', uuid,
             'connection.autoconnect', 'no'], check=False)
    ctx.router.backup()
    state['router_changed'] = True
    state.save()


def restore(state, router_address):
    log('restoring host and router')
    problems = []

    def step(label, function):
        try:
            function()
        except Exception as error:
            problems.append(f'{label}: {error}')

    step('namespace', netns_destroy)
    step('NetworkManager profile', lambda: run(
        ['nmcli', 'connection', 'delete', NM_PROFILE], check=False))
    if state.get('firmware'):
        step('firmware', lambda: shutil.copyfile(state['firmware'], FIRMWARE))
    elif 'firmware' in state:
        step('firmware', lambda: FIRMWARE.unlink(missing_ok=True))
    step('vendor firmware', lambda: shutil.rmtree(VENDOR_FIRMWARE_DIR, ignore_errors=True))
    step('driver hold', lambda: HOLD.unlink(missing_ok=True))
    if state.get('module_changed'):
        step('driver', lambda: (unload_drivers(), run(['modprobe', 'rtl8xxxu'])))
    for node, value in [*state.get('sysctls', {}).items(), *state.get('usb_power', {}).items()]:
        if Path(node).exists():
            step(node, lambda node=node, value=value: Path(node).write_text(value))
    for uuid in state.get('autoconnect', []):
        step('autoconnect', lambda uuid=uuid: run(
            ['nmcli', 'connection', 'modify', '--temporary', 'uuid', uuid,
             'connection.autoconnect', 'yes'], check=False))
    step('NetworkManager', lambda: (NM_CONF.unlink(missing_ok=True),
                                    run(['nmcli', 'general', 'reload'])))
    if state.get('router_changed'):
        def router():
            device = Router(state.get('router', router_address))
            wait_for('router SSH', device.alive, 150, 3)
            device.restore()
        step('router', router)
    if 'pm_test' in state:
        step('pm_test', lambda: (PM_TEST.write_text('none'),
                                 PM_DELAY.write_text(state['pm_test'])))
    shutil.rmtree(RUN, ignore_errors=True)
    if problems:
        print('RESTORE INCOMPLETE, fix and rerun with --restore:\n  ' + '\n  '.join(problems))
        notify('Test run ended: RESTORE INCOMPLETE', 'See the terminal.', urgent=True, keep=True)
        return False
    STATE_FILE.unlink(missing_ok=True)
    print('\a>>> Restored. Replug the adapter once to load your original firmware.')
    notify('Test run ended, settings restored',
           'Replug the adapter once to load your original firmware.', keep=True)
    return True


def plan(args):
    print(f"""Dry run: nothing is executed or contacted.

Temporary changes: {FIRMWARE} (backed up),
{VENDOR_FIRMWARE_DIR}, rtl8xxxu and vendor modules, netns '{NS}', {NM_CONF},
in-memory NetworkManager autoconnect flags, all.arp_ignore/arp_announce, the adapter's
USB power settings, and on root@{args.router}: {ROUTER_FILES} in /etc/config
(backed up to {ROUTER_BACKUP}; radio switched between AP and client; reboots).
""")
    for image in args.images:
        if 'station' in args.only:
            if args.smoke:
                print(f'  [{image}] rtl8xxxu: 1 cold start, throughput, recovery, 150 s soak, '
                      '1 router reboot (1 replug)')
            else:
                extra = ', 3 suspends' if args.suspend_tests else ''
                print(f'  [{image}] rtl8xxxu: 3 cold starts (3 replugs), throughput, recovery, '
                      f'15 min soak with rekey, 10 min idle, TKIP/WEP, 3 router reboots{extra}')
        if 'usbsuspend' in args.only:
            print(f'  [{image}] suspend only the adapter USB port (1 replug)')
        if 'pm' in args.only:
            print(f'  [{image}] suspend and resume all devices without sleeping (1 replug)')
    if 'power' in args.only:
        for image in args.power_images:
            print(f'  [{image}] vendor driver (2 replugs): linked and idle power saving cycles, '
                  f'{"20 s" if args.smoke else "10 min"} of traffic with power saving')
    if 'ap' in args.only:
        for image in args.images:
            print(f'  [{image}] AP mode (1 replug), run last: a past AP run panicked a host')


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--router', default='192.168.2.1')
    parser.add_argument('--images', nargs='+', default=CANDIDATES,
                        help=f'images for the rtl8xxxu series: {", ".join(CANDIDATES)}')
    parser.add_argument('--power-images', nargs='+', default=POWER_IMAGES,
                        help=f'images for the vendor driver series: {", ".join(POWER_IMAGES)}')
    parser.add_argument('--image', action='append', default=[], metavar='NAME=PATH',
                        help='name another image, to give to --images or --power-images')
    parser.add_argument('--only', nargs='+', choices=SERIES,
                        help='series to run; default station, power and ap, plus usbsuspend '
                             'and pm with --suspend-tests')
    parser.add_argument('--fixtures', type=Path, help='directory with the reference images')
    parser.add_argument('--ap-module', type=Path,
                        help='rtl8xxxu.ko to use for AP mode instead of the installed one')
    parser.add_argument('--smoke', action='store_true', help='short run of one image')
    parser.add_argument('--rerun', action='store_true', help='ignore earlier results')
    parser.add_argument('--retry-failed', action='store_true', help='repeat FAIL and HUNG results')
    parser.add_argument('--suspend-tests', action='store_true',
                        help='also run the suspend tests; they suspend this computer')
    parser.add_argument('--redo', nargs='+', default=[], metavar='TEST',
                        help='run these tests again, for example after a power cut')
    parser.add_argument('--cycles', type=int, default=1,
                        help='port suspends per image in the usbsuspend test')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--test-notification', action='store_true',
                        help='send one desktop notification and exit')
    parser.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    for entry in args.image:
        name, separator, path = entry.partition('=')
        if not separator or not re.fullmatch(r'[a-z0-9-]+', name) or name in IMAGES:
            parser.error(f'--image needs a new NAME=PATH, not {entry!r}')
        IMAGES[name] = Path(path).resolve()
    unknown = [i for i in (*args.images, *args.power_images) if i not in IMAGES]
    if unknown:
        parser.error(f'unknown images: {", ".join(unknown)}')
    if args.only is None:
        args.only = ['station', 'power', 'ap'] + (['usbsuspend', 'pm'] if args.suspend_tests else [])
    if args.smoke and args.images == CANDIDATES:
        args.images = ['open']
    if args.smoke and args.power_images == POWER_IMAGES:
        args.power_images = ['power']
    if args.ap_module:
        args.ap_module = args.ap_module.resolve()
    locate_references(args.fixtures)
    if args.dry_run:
        return plan(args)
    if args.test_notification:
        sent = notify('RTL8188F test notification', 'Prompts and warnings will look like this.')
        print('sent' if sent else 'could not send a desktop notification')
        return None if sent else 1
    if os.geteuid():
        raise SystemExit('run with sudo (or use --dry-run)')
    os.umask(0o022)
    state = State().load()
    if args.restore:
        ok = restore(state, args.router)
        give_back_ownership()
        return None if ok else 1
    if 'firmware' in state:
        raise SystemExit('an earlier run was not restored: run with --restore first')

    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: sys.exit(1))
    ctx = Context(args, state)
    preflight(ctx)
    try:
        prepare(ctx)
        for image in args.images:
            if 'usbsuspend' in args.only:
                usb_suspend_series(ctx, image)
            if 'pm' in args.only:
                pm_series(ctx, image)
        for image in args.images:
            if 'station' in args.only:
                station_series(ctx, image)
        if 'power' in args.only:
            for image in args.power_images:
                power_series(ctx, image)
        # Last: a host panic here must not lose the other results.
        if 'ap' in args.only:
            for image in args.images:
                ap_series(ctx, image)
    finally:
        summary(ctx)
        restore(state, args.router)
        give_back_ownership()
    return None


if __name__ == '__main__':
    sys.exit(main())
