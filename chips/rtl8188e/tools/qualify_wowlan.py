#!/usr/bin/env python3
"""Qualify a RAM-loaded RTL8188EUS vendor module with an RTC fallback."""

import argparse
import errno
import json
import os
import re
import select
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from qualify import DRIVER, USB, host_connection, netdev, run, station_device, stop_process, wait_for


VENDOR = Path('/sys/bus/usb/drivers/8188eu')
ALARM = Path('/sys/class/rtc/rtc0/wakealarm')
MAGIC_REASON = 0x21


def sleep_clock():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def kernel_log(start):
    return run('journalctl', '-k', '-b', '--no-pager', '-o', 'cat',
               '--since', f'@{start}').stdout


def station(args, device, tmp):
    interface = wait_for('vendor interface', lambda: netdev(device))
    phy = (Path('/sys/class/net') / interface / 'phy80211' / 'name').read_text().strip()
    config = tmp / 'wpa.conf'
    host_connection(interface, args.profile, config)
    # Leave the adapter unaddressed. The vendor wiphy rejects namespace moves.
    run('nmcli', 'device', 'set', interface, 'managed', 'no')
    run('ip', 'link', 'set', interface, 'up')

    def link():
        data = run('iw', 'dev', interface, 'link', check=False).stdout
        return data.strip() if 'Connected to ' in data else None

    with (tmp / 'supplicant.log').open('w+') as log:
        process = subprocess.Popen(['wpa_supplicant', '-i', interface, '-c', str(config)],
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            before = wait_for('WPA association', link, 45)
            mac = (Path('/sys/class/net') / interface / 'address').read_text().strip()
            run('iw', 'phy', phy, 'wowlan', 'enable', 'any')
            return wake_trial(args, tmp, before, link, interface, mac)
        finally:
            stop_process(process)


def wake_trial(args, tmp, before, link, interface, mac):
    user = os.environ.get('SUDO_USER')
    if not user or user == 'root':
        raise ValueError('run with sudo so the waker can use the invoking user’s SSH key')
    ssh = ('runuser', '-u', user, '--', 'ssh', '-o', 'BatchMode=yes',
           '-o', 'ConnectTimeout=5', '-o', 'ServerAliveInterval=0', '--', args.waker)
    target = '02:11:22:33:44:55' if args.wrong_mac else mac
    delay, alarm = args.waker_delay, args.waker_delay + 28
    command = shlex.join(['wakeonlan', '-i', args.broadcast, '-p', '9', target])
    # Keep the SSH login open because the waker stops its jobs on logout.
    # The log can be recovered with a fresh connection after the DUT resumes.
    script = ('log=$(mktemp /tmp/rtl8188e-wake.XXXXXXXX) || exit $?; '
              'printf "%s\\n" "$log"; exec >"$log" 2>&1; '
              f'sleep {delay}; date +%s; {command}; sleep 2; {command}')
    process = subprocess.Popen([*ssh, script], stdout=subprocess.PIPE, text=True)
    try:
        readable, _, _ = select.select([process.stdout], [], [], 10)
        remote = process.stdout.readline().strip() if readable else ''
        if not re.fullmatch(r'/tmp/rtl8188e-wake\.[a-zA-Z0-9]+', remote):
            raise RuntimeError('the SSH waker did not confirm the scheduled packet')
        return suspend_and_check(args, tmp, before, link, interface, mac, target,
                                 delay, alarm, ssh, remote)
    finally:
        stop_process(process)


def suspend_and_check(args, tmp, before, link, interface, mac, target, delay, alarm, ssh, remote):
    start = int(time.time())
    elapsed_before = sleep_clock()
    try:
        run('rtcwake', '-m', 'no', '-s', str(alarm))
        run('systemctl', 'suspend')
        elapsed = round(wait_for('suspend/resume', lambda: (
            duration if (duration := sleep_clock() - elapsed_before) > 0.5 else None), 90), 2)
    finally:
        run('rtcwake', '-m', 'disable')
        (tmp / 'kernel.log').write_text(kernel_log(start))
    # The kernel can finish driver callbacks before journald reads their output.
    try:
        wait_for('kernel suspend exit', lambda: 'PM: suspend exit' in kernel_log(start), 10)
    except RuntimeError:
        pass
    after = link()

    def sent():
        result = run(*ssh, 'cat -- ' + shlex.quote(remote), check=False)
        return result.stdout.strip() if 'Sending magic packet' in result.stdout else None

    try:
        report = wait_for('waker packet log', sent, 30)
    except RuntimeError:
        report = None
    finally:
        run(*ssh, 'rm -- ' + shlex.quote(remote), check=False)
    kernel = kernel_log(start)
    (tmp / 'kernel.log').write_text(kernel)
    reason = re.findall(r'\bwakeup_reason: (0x[0-9a-fA-F]+)', kernel)
    reason = int(reason[-1], 16) if reason else None
    if reason is None:
        reason_file = next(Path('/proc/net').glob(f'*/{interface}/wowlan_last_wake_reason'), None)
        if reason_file:
            try:
                value = re.search(r'0x[0-9a-fA-F]+', reason_file.read_text())
                reason = int(value[0], 16) if value else None
            except OSError:
                pass  # The device may have disconnected after the resume callback.
    # systemd may take a few seconds to enter s2idle after the waker is scheduled.
    expected_wake = ((elapsed >= alarm - 10 and reason == 0) if args.wrong_mac else
                     (delay - 10 <= elapsed < alarm - 10 and reason == MAGIC_REASON))
    return {'associated_before': before, 'associated_after': after, 'mac': mac, 'target': target,
            'wake_reason': reason, 'slept_seconds': elapsed, 'rtc_seconds': alarm,
            'waker_log': report, 'wake_passed': bool(report and expected_wake),
            'passed': bool(report and expected_wake and after and link())}


def qualify(args, tmp):
    device = station_device(args.usb_interface)
    parent = USB / device.partition(':')[0]
    wakeup = parent / 'power/wakeup'
    saved_wakeup = wakeup.read_text().strip()
    if VENDOR.exists() or ALARM.read_text().strip():
        raise RuntimeError('the vendor driver or RTC wake alarm is already in use')
    if not re.search(r'\[s2idle\]', Path('/sys/power/mem_sleep').read_text()):
        raise RuntimeError('expected s2idle as the selected suspend mode')
    print(f'Using {device} and the saved {args.profile} profile', file=sys.stderr, flush=True)
    try:
        (DRIVER / 'unbind').write_text(device)
        run('insmod', str(args.module), 'rtw_drv_log_level=4')
        run('udevadm', 'settle', '--timeout=10')
        if not (VENDOR / device).exists():
            raise RuntimeError('vendor module did not bind the test adapter')
        wakeup.write_text('enabled')
        return station(args, device, tmp)
    finally:
        if VENDOR.exists():
            if (VENDOR / device).exists():
                (VENDOR / 'unbind').write_text(device)
            run('rmmod', '8188eu')

        def bind_stock():
            if (DRIVER / device).exists():
                return True
            if (USB / device).exists():
                try:
                    (DRIVER / 'bind').write_text(device)
                except OSError as error:
                    if error.errno != errno.ENODEV:
                        raise
            return (DRIVER / device).exists()

        wait_for('the rtl8xxxu binding', bind_stock, 40)
        wakeup.write_text(saved_wakeup)
        run('udevadm', 'settle', '--timeout=10')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module', required=True, type=Path)
    parser.add_argument('--profile', required=True, help='saved NetworkManager WPA-Personal profile')
    parser.add_argument('--waker', required=True, help='SSH destination running wakeonlan')
    parser.add_argument('--broadcast', required=True, help='IPv4 broadcast address for the test LAN')
    parser.add_argument('--usb-interface', help='USB interface sysfs name')
    parser.add_argument('--waker-delay', type=int, default=17, help='seconds until the first packet')
    parser.add_argument('--wrong-mac', action='store_true', help='expect the RTC fallback')
    parser.add_argument('--kernel-log', type=Path, help='retain the suspend interval’s kernel log')
    args = parser.parse_args()
    if args.waker_delay < 10:
        parser.error('--waker-delay must allow at least 10 seconds for suspend entry')
    with tempfile.TemporaryDirectory(prefix='rtl8188e-wake-', dir='/run') as work:
        tmp = Path(work)
        try:
            result = qualify(args, tmp)
        finally:
            if args.kernel_log and (tmp / 'kernel.log').exists():
                args.kernel_log.write_text((tmp / 'kernel.log').read_text())
        print(json.dumps(result, indent=2))
        return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
