#!/usr/bin/env python3
"""Station, power saving and wake tests for the booted R9542 SDIO diagnostic.

The computer drives the diagnostic shell over the serial console and reaches the
robot over a spare OpenWrt router, wired to the computer, that this script turns
into a WPA2 access point and restores afterwards. Needs the gpio-wake profile,
which carries the WPA tools. See README.md.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(PROJECT / 'chips/rtl8188f/tools'), str(PROJECT / 'tools')]
import qualify  # noqa: E402  The router backup, access point and restore.

TRIALS = ('magic', 'magic', 'magic', 'wrong-mac', 'magic', 'magic', 'wrong-mac', 'rekey')
# The driver gave up on the firmware: a command or a transmit report went missing.
SILENCE = 'fw read cmd failed|rtw_sctx_wait timeout'

DEVICE_SCRIPT = r'''
P=/proc/net/rtl8189fs/wlan0
stop() {
    wpa_cli -p /tmp/wpa -i wlan0 terminate >/dev/null 2>&1
    sleep 1
    if grep -q 8189fs /proc/modules; then ip link set wlan0 down; rmmod 8189fs || return 1; fi
    sleep 2
}
load() {
    stop || return 1
    dmesg -c >/dev/null
    img=$1; shift
    wow=/lib/firmware/rtl8189fs-$img-wowlan.bin
    [ ! -f $wow ] || set -- fw_wowlan=${wow##*/} "$@"
    insmod /lib/modules/8189fs.ko fw_nic=rtl8189fs-$img.bin rtw_wakeup_event=1 rtw_drv_log_level=3 "$@" || return 1
    n=0; while [ ! -d $P ] && [ $n -lt 20 ]; do sleep 1; n=$((n+1)); done
    ip link set wlan0 up
}
join() {
    wpa_supplicant -B -i wlan0 -c /tmp/wpa.conf >/dev/null || return 1
    n=0
    while ! wpa_cli -p /tmp/wpa -i wlan0 status | grep -q '^wpa_state=COMPLETED'; do
        n=$((n+1)); [ $n -lt 30 ] || return 1; sleep 1
    done
    udhcpc -i wlan0 -n -q -s /tmp/udhcpc.sh >/dev/null 2>&1
}
addr() { ip -4 addr show wlan0 | awk '/inet /{sub("/.*","",$2); print $2}'; }
'''

UDHCPC = '''#!/bin/sh
case "$1" in bound|renew) ifconfig "$interface" "$ip" netmask "$subnet" ;; esac
'''


class Uart:
    def __init__(self, serial):
        self.serial = serial
        self.fd = None
        self.open()

    def open(self):
        subprocess.run(['stty', '-F', self.serial, '115200', 'raw', '-echo', '-hupcl',
                        '-crtscts', '-ixon', '-ixoff'], check=True)
        self.fd = os.open(self.serial, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)

    def close(self):
        os.close(self.fd)

    def sh(self, command, timeout=30, source=True):
        """Run one shell line and return its exit status and output."""
        while select.select([self.fd], [], [], 0.05)[0]:
            os.read(self.fd, 4096)
        prefix = '. /tmp/t.sh; ' if source else ''
        joint = ' ' if command.endswith('&') else '; '
        # The markers are assembled by printf, so the echoed command never matches.
        line = (f"printf '\\nR95-%s\\n' BEG; {prefix}{command}{joint}"
                "printf '\\nR95-%s=%s\\n' END $?\n").encode()
        if len(line) >= 1000:
            raise ValueError('command too long for the shell line editor')
        while line:
            select.select([], [self.fd], [], 2)
            line = line[os.write(self.fd, line):]
        output, deadline = bytearray(), time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not select.select([self.fd], [], [], 0.2)[0]:
                continue
            output.extend(os.read(self.fd, 4096))
            text = output.decode(errors='replace').replace('\r', '')
            match = re.search(r'\nR95-BEG\n(.*)\nR95-END=(\d+)\n', text, re.S)
            if match:
                return int(match[2]), match[1].strip('\n')
        raise RuntimeError(f'no reply within {timeout}s to: {command}')

    def out(self, command, timeout=30):
        return self.sh(command, timeout)[1]

    def upload(self, path, content):
        encoded = base64.b64encode(content.encode()).decode()
        self.sh(f': > {path}.b64', source=False)
        for offset in range(0, len(encoded), 400):
            self.sh(f"printf %s '{encoded[offset:offset + 400]}' >> {path}.b64", source=False)
        rc, out = self.sh(f'base64 -d {path}.b64 > {path} && rm {path}.b64 && sha256sum {path}',
                          source=False)
        if rc or hashlib.sha256(content.encode()).hexdigest() not in out:
            raise RuntimeError(f'upload of {path} failed: {out}')


def credentials():
    return json.loads((options.work_dir / 'test-ap.json').read_text())


def host_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((options.router, 9))
        return probe.getsockname()[0]


def pings(uart, arguments, count):
    out = uart.out(f'ping {arguments} -c {count} {options.router} | tail -3', timeout=count + 30)
    match = re.search(r'(\d+) packets received', out)
    return int(match[1]) if match else 0


def host_pings(address, count):
    out = subprocess.run(['ping', '-c', str(count), '-i', '1', '-W', '2', address],
                         capture_output=True, text=True, timeout=count + 60).stdout
    match = re.search(r'(\d+) received', out)
    return int(match[1]) if match else 0


def connect_retry(address, port):
    deadline = time.monotonic() + 10
    while True:
        try:
            return socket.create_connection((address, port), timeout=60)
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.3)


def transfer(uart, address, direction, megabytes=16):
    """One checksummed TCP transfer; the robot listens, so no host firewall rule."""
    size = megabytes * 1024 * 1024
    if direction == 'down':
        data = os.urandom(size)
        uart.sh('rm -f /tmp/rx.sha; (nc -l -p 5000 </dev/null | sha256sum > /tmp/rx.sha) '
                '>/dev/null 2>&1 &')
        started = time.monotonic()
        with connect_retry(address, 5000) as link:
            link.sendall(data)
            link.shutdown(socket.SHUT_WR)
            while link.recv(4096):
                pass
        elapsed = time.monotonic() - started
        out = uart.out('while [ ! -s /tmp/rx.sha ]; do sleep 1; done; cat /tmp/rx.sha', 90)
        intact = hashlib.sha256(data).hexdigest() in out
    else:
        out = uart.out(f'dd if=/dev/urandom of=/tmp/blob bs=1048576 count={megabytes} 2>/dev/null;'
                       ' sha256sum /tmp/blob', 90)
        expected = out.split()[0]
        uart.sh('(nc -l -p 5001 </tmp/blob >/dev/null) >/dev/null 2>&1 &')
        digest, received = hashlib.sha256(), 0
        started = time.monotonic()
        with connect_retry(address, 5001) as link:
            while received < size:
                chunk = link.recv(65536)
                if not chunk:
                    break
                digest.update(chunk)
                received += len(chunk)
        elapsed = time.monotonic() - started
        intact = received == size and digest.hexdigest() == expected
        uart.sh('rm -f /tmp/blob; killall nc 2>/dev/null')
    return {'mbps': round(size * 8 / elapsed / 1e6, 1), 'intact': intact}


def counters(uart):
    """Power saving (enter, leave) counts and the driver's non-zero failure counters."""
    info = uart.out('cat $P/ps_info')
    entered = {kind: (int(enter), int(leave)) for kind, enter, leave in
               re.findall(r'(IPS|LPS) enter count:(\d+), (?:IPS|LPS) leave count:(\d+)', info)}
    debug = dict(re.findall(r'dbg_(\w+)=(\d+)', uart.out('cat $P/ps_dbg_info')))
    failures = {name: int(value) for name, value in debug.items()
                if ('fail' in name or 'error' in name or 'sreset' in name) and int(value)}
    return entered, failures


def check_kernel_log(uart, data):
    """Count firmware silences since the image first started, and keep the telling lines.

    Without verbose logging only missing transmit reports would show.
    """
    data['silences'] = int(uart.out(f"dmesg | grep -cE '{SILENCE}'", 40))
    # The small ring buffer drops its oldest lines first: while the first download
    # is still there, so is everything the running firmware could have caused.
    data['log_complete'] = uart.out(f"dmesg | grep -cF '{data['first_download']}'", 40) == '1'
    # The whole log is too slow to read back at 115200 baud.
    log = uart.out(f"dmesg | grep -E 'Selected RTL|Cannot|will not be loaded|8051 ready|firmware RAM|{SILENCE}|"
                   "FW VER|wake_reason|[Ee]rror|[Ff]ail|BUG|Oops' | tail -60", 40)
    (options.results / f"{data['image']}-{data['test']}.log").write_text(log + '\n')
    return not data['silences'] and data['log_complete']


def start(uart, data, parameters, verbose=True):
    """Load the driver. It reports commands that the firmware did not collect
    only among its information messages, which would slow the transfer tests."""
    image = data['image']
    if verbose:
        parameters += ' rtw_drv_log_level=4'
    rc, out = uart.sh(f'load {image} {parameters}', timeout=60)
    if rc:
        raise RuntimeError(f'driver load failed: {out}')
    boot = uart.out("dmesg | grep -E 'Selected RTL|8051 ready' | head -2")
    data['firmware'] = uart.out('grep FW $P/fw_info')
    data['bytes'] = int(uart.out(f'stat -c %s /lib/firmware/rtl8189fs-{image}.bin'))
    if (f"rtl8189fs-{image}.bin ({data['bytes']} bytes)" not in boot
            or '8051 ready status 1' not in boot):
        raise RuntimeError(f'image did not start: {boot}')
    data['first_download'] = boot.split(']')[0] + ']'  # its kernel timestamp


def associate(uart):
    rc, _ = uart.sh('join', timeout=60)
    address = uart.out('addr')
    if rc or not address:
        status = uart.out('wpa_cli -p /tmp/wpa -i wlan0 status | grep wpa_state')
        raise RuntimeError(f'association or DHCP failed (rc={rc}, {status})')
    return address


def scan_finds_ap(uart):
    found = uart.out(f"iw dev wlan0 scan | grep -c 'SSID: {credentials()['ssid']}$'", 40)
    return found not in ('', '0')


def test_station(uart, data):
    start(uart, data, 'rtw_ips_mode=0 rtw_power_mgnt=0', verbose=False)
    data['scans_finding_ap_of_5'] = sum(scan_finds_ap(uart) for _ in range(5))
    address = associate(uart)
    data['signal'] = uart.out("iw dev wlan0 link | grep -E 'signal|freq|bitrate'")
    data['pings_of_200'] = pings(uart, '-i 0.05', 200)
    data['large_pings_of_100'] = pings(uart, '-i 0.1 -s 1400', 100)
    for direction in ('down', 'up'):
        data[direction] = [transfer(uart, address, direction) for _ in range(3)]
    data['reassociations'] = []
    for _ in range(5):
        uart.sh('wpa_cli -p /tmp/wpa -i wlan0 terminate >/dev/null; sleep 2')
        associate(uart)
        data['reassociations'].append(pings(uart, '-i 0.2', 10))
    data['signal_at_end'] = uart.out("iw dev wlan0 link | grep -E 'signal|bitrate'")
    clean = check_kernel_log(uart, data)
    return (clean and data['scans_finding_ap_of_5'] >= 4 and data['pings_of_200'] >= 190
            and data['large_pings_of_100'] >= 95
            and all(t['intact'] for d in ('down', 'up') for t in data[d])
            and all(n >= 9 for n in data['reassociations']))


def test_lps(uart, data):
    """Linked power saving: sleep between bursts, then slow traffic and bulk traffic."""
    start(uart, data, 'rtw_ips_mode=0 rtw_power_mgnt=2')
    address = associate(uart)
    data['cycles'] = []
    for _ in range(5):
        before = counters(uart)[0]['LPS']
        time.sleep(12)
        asleep = counters(uart)[0]['LPS']
        replies = pings(uart, '-i 0.04', 100)
        after = counters(uart)[0]['LPS']
        data['cycles'].append({'asleep_when_sampled': asleep[0] > asleep[1],
                               'entered': after[0] - before[0], 'left': after[1] - before[1],
                               'replies_of_100': replies})
    count = data['idle_pings_sent'] = options.idle_pings
    data['incoming_pings_received'] = host_pings(address, count)
    data['robot_pings_received'] = pings(uart, '-i 1', count)
    data['down'] = transfer(uart, address, 'down')
    data['up'] = transfer(uart, address, 'up')
    entered, data['failure_counters'] = counters(uart)
    data['lps_enter_leave'] = entered['LPS']
    time.sleep(10)  # Include the commands sent while leaving power saving.
    clean = check_kernel_log(uart, data)
    data['associated_at_end'] = 'Connected' in uart.out('iw dev wlan0 link')
    return (clean and all(c['entered'] > 0 and c['left'] > 0 and c['replies_of_100'] >= 95
                          for c in data['cycles'])
            and data['incoming_pings_received'] >= 0.95 * count
            and data['robot_pings_received'] >= 0.95 * count
            and data['down']['intact'] and data['up']['intact']
            and not data['failure_counters'] and data['associated_at_end'])


def test_ips(uart, data):
    """Idle power saving. Over SDIO the driver powers the radio down and downloads
    the image again on waking, so this also tests repeated downloads."""
    start(uart, data, 'rtw_ips_mode=1 rtw_power_mgnt=0')
    data['cycles'] = []
    for _ in range(5):
        before = counters(uart)[0]['IPS']
        deadline = time.monotonic() + 40
        while True:
            now = counters(uart)[0]['IPS']
            if now[0] > now[1] or time.monotonic() > deadline:
                break
            time.sleep(2)
        found = scan_finds_ap(uart)
        data['cycles'].append({'slept': now[0] > now[1], 'scan_found_ap': found,
                               'left': counters(uart)[0]['IPS'][1] > before[1]})
    associate(uart)
    data['pings_after_of_20'] = pings(uart, '-i 0.2', 20)
    entered, data['failure_counters'] = counters(uart)
    data['ips_enter_leave'] = entered['IPS']
    data['downloads'] = int(uart.out("dmesg | grep -c 'Selected RTL8188F'"))
    data['downloads_started'] = int(uart.out("dmesg | grep -c '8051 ready status 1'"))
    clean = check_kernel_log(uart, data)
    return (clean and all(c['slept'] and c['scan_found_ap'] and c['left']
                          for c in data['cycles'])
            and data['pings_after_of_20'] >= 19 and not data['failure_counters']
            and data['downloads'] == data['downloads_started'])


def wake_interrupts(uart):
    out = uart.out("grep -E ' (wlan|rtc)$' /proc/interrupts | awk '{print $NF\"=\"$2}'")
    return {name: int(count) for name, count in (line.split('=') for line in out.split())}


def renewal_counter(report):
    """The counter of the last key renewal that the firmware answered. The driver
    prints it after a title, on the same line or the next."""
    lines = [re.sub(r'^\[[\s\d.]+\]\s*', '', line) for line in report.splitlines()]
    text = '\n'.join(lines).rpartition('Replay counter of EA')[2]   # some versions cut it there
    match = re.match(r'(?:POL key - )?\s*(?:RTW: )?((?:[0-9A-Fa-f]{2}\s+){7}[0-9A-Fa-f]{2})\b', text)
    return int.from_bytes(bytes.fromhex(match[1]), 'little') if match else 0


def wake_trial_passed(trial, image):
    """Asleep until the packet or the alarm, and still connected after."""
    wake_image = 'rtl8189fs-source-wowlan.bin' if image == 'source' else 'SDK (0 loads)'
    woke_by = 'radio' if trial['mode'] in ('magic', 'rekey') else 'rtc'
    return (trial['timing_ok'] and trial['woke_by'] == woke_by
            and trial['wake_image'] == wake_image and trial.get('rekeyed', True)
            and trial['associated'] and trial['pings_after_of_10'] >= 9)


def test_wow(uart, data):
    """Suspend-to-idle, woken by GPIO or the RTC alarm.

    The source image uses the source wake image, and stock the SDK's. In a rekey
    trial the access point renews the group key during the sleep.
    """
    start(uart, data, 'rtw_ips_mode=0 rtw_power_mgnt=0')
    associate(uart)
    rc, out = uart.sh('iw phy "phy$(iw dev wlan0 info | awk \'/wiphy/{print $2}\')" '
                      'wowlan enable any')
    if rc:
        raise RuntimeError(f'could not enable WoWLAN: {out}')
    mac = uart.out('cat /sys/class/net/wlan0/address')
    broadcast = options.router.rsplit('.', 1)[0] + '.255'
    data['trials'] = []
    router = qualify.Router(options.router)
    for number, mode in enumerate(options.trials):
        if mode == 'rekey':
            router.access_point(**credentials(), channel=options.channel, rekey=30)
            uart.sh('wpa_cli -p /tmp/wpa -i wlan0 terminate >/dev/null; sleep 2; join', 60)
            if not pings(uart, '-i 0.2', 10):
                raise RuntimeError('no link to the access point that renews keys')
        before = wake_interrupts(uart)
        log = options.results / f"{data['image']}-wow-{number}-{mode}.uart.log"
        command = [sys.executable, str(HERE / 'wake-trial.py'),
                   'magic' if mode == 'rekey' else mode,
                   '--log', str(log), '--serial', options.serial]
        if mode != 'rtc':
            command += ['--mac', mac, '--source', host_address(), '--broadcast', broadcast]
        if mode == 'rekey':
            command += ['--delay', '75', '--rtc', '110']
        uart.close()
        done = subprocess.run(command, capture_output=True, text=True, timeout=180)
        time.sleep(3)
        uart.open()
        elapsed = re.search(r'suspend elapsed ([\d.]+) s', done.stdout)
        trial = {'mode': mode, 'timing_ok': not done.returncode,
                 'elapsed_s': float(elapsed[1]) if elapsed else None,
                 'error': done.stderr.strip().splitlines()[-1] if done.returncode else None}
        data['trials'].append(trial)
        # One download for each trial so far.
        loaded = uart.out("dmesg | grep -F 'Selected RTL8188F WoWLAN image'", 40).splitlines()
        trial['wake_image'] = (loaded[-1].split('image ')[-1].split(' ')[0]
                               if len(loaded) == number + 1 else f'SDK ({len(loaded)} loads)')
        trial['wake_reason'] = uart.out('cat $P/wowlan_last_wake_reason').split()[-1]
        after = wake_interrupts(uart)
        woke_by_radio = after['wlan'] > before['wlan'] and after['rtc'] == before['rtc']
        trial['woke_by'] = ('radio' if woke_by_radio
                            else 'rtc' if after['rtc'] > before['rtc'] else 'other')
        time.sleep(4)
        trial['associated'] = 'Connected' in uart.out('iw dev wlan0 link')
        trial['pings_after_of_10'] = pings(uart, '-i 0.2', 10)
        if mode == 'rekey':
            trial['report'] = uart.out("dmesg | grep -F 'AOAC-RPT' -A 1 | tail -40", 40)
            trial['rekeyed'] = renewal_counter(trial['report']) > 0
        trial['ok'] = wake_trial_passed(trial, data['image'])
        print(json.dumps(trial), flush=True)
        if not trial['ok']:
            break       # leave time to find out why before the power is cut
    return check_kernel_log(uart, data) and all(t['ok'] for t in data['trials'])


def test_upload(uart, data):
    """Upload rate only, for comparing the images in alternating runs."""
    start(uart, data, 'rtw_ips_mode=0 rtw_power_mgnt=0', verbose=False)
    address = associate(uart)
    data['up'] = [transfer(uart, address, 'up') for _ in range(3)]
    return all(t['intact'] for t in data['up'])


TESTS = {'station': test_station, 'lps': test_lps, 'ips': test_ips, 'wow': test_wow,
         'upload': test_upload}


def router_ap():
    path = options.work_dir / 'test-ap.json'
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(json.dumps(
            {'ssid': f'r9542-{secrets.token_hex(3)}', 'key': secrets.token_hex(12)}))
    router = qualify.Router(options.router)
    router.backup()
    router.access_point(**credentials(), channel=options.channel)
    print(f'The router is a WPA2 access point on channel {options.channel}')


def router_restore():
    qualify.Router(options.router).restore()
    (options.work_dir / 'test-ap.json').unlink(missing_ok=True)
    print('Router restore started')


def setup():
    uart = Uart(options.serial)
    access_point = credentials()
    # This wpa_supplicant build takes only the derived key, not a passphrase.
    psk = hashlib.pbkdf2_hmac('sha1', access_point['key'].encode(),
                              access_point['ssid'].encode(), 4096, 32).hex()
    uart.sh('dmesg -n 1; mkdir -p /tmp/wpa', source=False)
    uart.upload('/tmp/t.sh', DEVICE_SCRIPT)
    uart.upload('/tmp/udhcpc.sh', UDHCPC)
    uart.upload('/tmp/wpa.conf', 'ctrl_interface=/tmp/wpa\nnetwork={\n'
                f'  ssid="{access_point["ssid"]}"\n  psk={psk}\n'
                '  key_mgmt=WPA-PSK\n  proto=RSN\n  pairwise=CCMP\n}\n')
    uart.sh('chmod 755 /tmp/udhcpc.sh; chmod 600 /tmp/wpa.conf', source=False)
    print('Helpers installed')


def run():
    options.results.mkdir(exist_ok=True)
    uart = Uart(options.serial)
    failed = False
    for image in options.images:
        data = {'test': options.test, 'image': image, 'pass': False}
        started = time.monotonic()
        try:
            data['pass'] = TESTS[options.test](uart, data)
        except Exception as error:  # Keep what was measured and go on to the next image.
            data['error'] = str(error)
        data['seconds'] = round(time.monotonic() - started)
        failed = failed or not data['pass']
        path = options.results / f'{image}-{options.test}.json'
        path.write_text(json.dumps(data, indent=1) + '\n')
        print(json.dumps(data, indent=1), flush=True)
    return int(failed)


def parse_arguments(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--work-dir', type=Path, required=True,
                        help='the diagnostic work directory; results go in its results folder')
    common.add_argument('--serial', default='/dev/ttyACM0')
    common.add_argument('--router', default='192.168.2.1', help='its LAN address')
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest='action', required=True)
    access_point = actions.add_parser('router-ap', parents=[common],
                                      help='back up the router and make it a WPA2 AP')
    access_point.add_argument('--channel', type=int, default=6)
    actions.add_parser('setup', parents=[common], help='upload helpers to the booted diagnostic')
    actions.add_parser('router-restore', parents=[common], help='put the router back')
    test = actions.add_parser('run', parents=[common], help='run one test on each image')
    test.add_argument('test', choices=TESTS)
    test.add_argument('images', nargs='+', choices=('source', 'stock'))
    test.add_argument('--idle-pings', type=int, default=300,
                      help='lps: pings at 1 s in each direction (default %(default)s)')
    test.add_argument('--trials', nargs='+', default=TRIALS, choices=('rtc', 'magic', 'wrong-mac', 'rekey'),
                      help='wow: suspend trials in order')
    test.add_argument('--channel', type=int, default=6, help='wow: of the access point')
    return parser.parse_args(argv)


def main():
    global options
    options = parse_arguments()
    options.work_dir = options.work_dir.resolve(strict=True)
    options.results = options.work_dir / 'results'
    return {'router-ap': router_ap, 'router-restore': router_restore,
            'setup': setup, 'run': run}[options.action]()


if __name__ == '__main__':
    sys.exit(main())
