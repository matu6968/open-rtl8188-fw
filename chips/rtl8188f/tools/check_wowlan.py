#!/usr/bin/env python3
"""Check the source WoWLAN image against USB vendor WoWLAN 15.2.

Both images receive the same host commands and packets on the model in
wowlan_sim.py. The hardware does the crypto, so key renewal here tests the
parameters and results but not the engine. Needs the Python cryptography module.
"""

import itertools
from hashlib import sha256

import _shared  # noqa: F401
from firmware_image import CODE_BASE, unpack
from ihxbin import linker_symbol
from paths import BUILD, FIXTURES
from wowlan_sim import (ARP_PAGE, BROADCAST, EAPOL_PAGE, LLC, NEW_KEY, OLD_KEY, OTHER, OTHER_IP,
                        REPORT_PAGE, RX_GROUP_PN, RX_PAIRWISE_PN, STATION, Radio, System,
                        arp_frame, ccmp_header, data_frame, descriptor, key_frame,
                        management_frame)

VENDOR_HASH = '8d21b2f69b70bc4bd698d92e6652138e9c52fd25c067e93da1f481e6b3a8d60c'
VENDOR_RECEIVE, VENDOR_WAKE, VENDOR_LINK_CHECK = 0xA3E3, 0xCA20, 0xC7CD
WAKE_REASON = 0x01C7
# IDATA 0xfb up belongs to the sleeping maintenance task.
STACK_LIMIT = 0xF0

# Registers and shared state that must match.
STATE = (('CR', 0x0100, 2), ('GPIO', 0x0044, 4), ('FWIMR', 0x0130, 4), ('FTISR', 0x013C, 4),
         ('SDIO wake', 0x014D, 1), ('wake reason', WAKE_REASON, 1), ('RXDMA', 0x0284, 4),
         ('TXPAUSE', 0x0522, 1), ('TSF reset', 0x0553, 1), ('RCR', 0x0608, 4),
         ('WOW_CTRL', 0x0690, 1), ('wake state', 0x8672, 4), ('GPIO settings', 0x8676, 3),
         ('wake pending', 0x867A, 1), ('addresses', 0x867B, 12), ('IPv4', 0x869C, 4),
         ('TX number', 0x8742, 8), ('keys', 0x874C, 32), ('pages', 0x88CC, 13),
         ('keep-alive', 0x88DD, 4), ('link check', 0x88E1, 8), ('RX FIFO end', 0x85B7, 2),
         ('USB 1', 0xFD00, 1), ('USB 2', 0xFE10, 1))


class Images:
    def __init__(self):
        self.rom = (FIXTURES / 'bootrom.bin').read_bytes()[:CODE_BASE]
        vendor = (FIXTURES / 'hal8188f_fw-files' / 'mp_8188f_fw_wowlan.bin').read_bytes()
        assert sha256(vendor).hexdigest() == VENDOR_HASH, 'WoWLAN tests require USB vendor 15.2'
        self.vendor_payload = unpack(vendor)[1]
        source = BUILD / 'wowlan' / 'rtlwifi' / 'rtl8188fufw_wowlan.bin'
        self.source_payload = unpack(source.read_bytes())[1]
        self.link_map = BUILD / 'wowlan' / 'station_firmware.map'

    def symbol(self, name):
        return linker_symbol(self.link_map, name)

    def vendor(self, **options):
        radio = Radio(self.vendor_payload, self.rom, bytes.fromhex('029a260000048003'), **options)
        radio.listen = lambda: radio.call(VENDOR_RECEIVE)
        return radio

    def source(self, **options):
        # What seed_startup_config_records() sets; the system test checks it.
        radio = Radio(self.source_payload, self.rom, bytes.fromhex('0200000000008003'), **options)
        radio.listen = lambda: radio.call(self.symbol('_service_wowlan_receive'))
        return radio

    def both(self, **options):
        return self.vendor(**options), self.source(**options)


def check_state(label, vendor, source, *, ignore=()):
    for name, address, size in STATE:
        if name not in ignore:
            expected, actual = vendor.x.get(address, size), source.x.get(address, size)
            assert expected == actual, f'{label}: {name} vendor={expected.hex()} C={actual.hex()}'


def check_report(label, vendor, source):
    for radio in (vendor, source):
        radio.disarm()
    check_state(f'{label}, disarmed', vendor, source)
    expected, actual = (radio.read_page(REPORT_PAGE, 0x60) for radio in (vendor, source))
    assert expected == actual, f'{label}: report vendor={expected.hex()} C={actual.hex()}'


def check_commands(images):
    count = 0
    networks = ((0, 0), (1, 1), (5, 5), (2, 2), (4, 2), (4, 4))
    for interface, control, remote in itertools.product(
            (1, 2), (0x01, 0x05, 0x09, 0x47, 0x67, 0xC7), (0x01, 0x03, 0x0B)):
        for gpio in (0x00, 0x05, 0x80):
            if interface == 2 and gpio == 0x80:
                continue        # with the SDIO data pin, 15.2 keeps a stale GPIO number
            pairwise, group = networks[count % len(networks)]
            # 15.2 also loads the rekey keys to make a TKIP MIC. This image sends none.
            vendor, source = images.both(interface=interface, cipher=pairwise, group=group)
            label = f'arm {interface} {control:#04x} {remote:#04x} {gpio:#04x}'
            for radio in (vendor, source):
                radio.arm(control, remote, gpio)
            check_state(label, vendor, source)
            check_report(label, vendor, source)
            count += 1
    print(f'WoWLAN arming, disarming and report match vendor 15.2 in {count} configurations')


def check_packets(images):
    ordinary = data_frame(LLC + b'\x08\x00' + bytes(40))
    blob = data_frame(bytes(60))
    cases = {
        'ordinary packet': [descriptor(ordinary)],
        'magic packet': [descriptor(blob, wake=0x80)],
        'unicast match': [descriptor(blob, wake=0x40)],
        'pattern match': [descriptor(blob, wake=0x20)],
        'all matches': [descriptor(blob, wake=0xE0)],
        'null frame': [descriptor(b'\x48\x02' + bytes(22))],
        'beacon': [descriptor(b'\x80\x00' + bytes(60))],
        'no driver info': [descriptor(ordinary, driver_info=0)],
        'shifted': [descriptor(ordinary, shift=2)],
        'magic after others': [descriptor(ordinary), descriptor(b'\x80\x00' + bytes(61)),
                               descriptor(blob, wake=0x80), descriptor(ordinary)],
        'ARP request': [descriptor(arp_frame())],
        'unicast ARP request': [descriptor(arp_frame(to=STATION))],
        'ARP request for another': [descriptor(arp_frame(target=OTHER_IP))],
        'replayed ARP request': [descriptor(arp_frame(number=RX_GROUP_PN))],
        'old ARP request': [descriptor(arp_frame(number=RX_GROUP_PN - 1))],
        'ARP request after many': [descriptor(arp_frame(number=0x010000000000))],
        'pairwise key': [descriptor(key_frame(info=0x13CA))],
    }
    for (label, packets), at in itertools.product(cases.items(), (0, 0x3E30)):
        vendor, source = images.both()
        for radio in (vendor, source):
            radio.arm()
            radio.seen()
            radio.receive(*packets, at=at)
            radio.listen()
        check_state(label, vendor, source)
        assert vendor.x.released == source.x.released, label
        assert vendor.seen() == source.seen(), label
        assert vendor.read_page(ARP_PAGE, 128) == source.read_page(ARP_PAGE, 128), label
        check_report(label, vendor, source)

    # Without offloads, key renewal wakes the host, and so does losing the link if asked to.
    for label, packet, options in (
            ('rekey without offload', key_frame(), {'remote': 0x03}),
            ('disassociation', management_frame(0xA0), {'control': 0xC7})):
        vendor, source = images.both()
        for radio in (vendor, source):
            radio.arm(**options)
            radio.receive(descriptor(packet))
            radio.listen()
        check_state(label, vendor, source)
    print(f'WoWLAN reception matches vendor 15.2 for {len(cases) + 2} kinds of traffic')


def check_rekey(images):
    vendor, source = images.both()
    for radio in (vendor, source):
        radio.arm()
        radio.receive(descriptor(key_frame(counter=1)))
        radio.listen()
    check_state('rekey', vendor, source)
    assert vendor.x.cam == source.x.cam
    assert b''.join(source.x.cam[16 + 2 + i] for i in range(4)) == NEW_KEY
    # 15.2 replaces the ROM's reply to write other key information. The source
    # image uses the ROM's, so compare the rest, and what the MIC covers.
    expected, actual = vendor.read_page(EAPOL_PAGE, 256), source.read_page(EAPOL_PAGE, 256)
    for start, end in ((40, 85), (89, 97)):
        assert expected[start:end] == actual[start:end], (start, expected.hex(), actual.hex())
    frame, mic_input = actual[80:80 + 99], source.x.get(0x8C77, 99)
    assert frame[:81] == mic_input[:81] and mic_input[81:] == bytes(18)
    check_report('rekey', vendor, source)
    report = source.read_page(REPORT_PAGE, 0x60)
    assert report[0x10:0x20] == NEW_KEY and report[0x30] == 2 and report[0x34] & 1

    # Behaviour of our own.
    def listen(*packets, **options):
        radio = images.source()
        radio.arm(**options)
        radio.seen()
        for packet in packets:
            radio.receive(descriptor(packet))
            radio.listen()
        return radio, radio.seen(), radio.x[WAKE_REASON]

    first = key_frame(counter=1)
    _, seen, _ = listen(first, key_frame(counter=2, number=RX_PAIRWISE_PN + 2))
    assert seen == ['key install', 'key reply', 'key reply'], f'repeated message: {seen}'
    _, seen, _ = listen(first, key_frame(counter=1, key=OLD_KEY, number=RX_PAIRWISE_PN + 2))
    assert seen == ['key install', 'key reply'], f'replayed counter: {seen}'
    _, seen, _ = listen(first, key_frame(counter=2, key=OLD_KEY, index=1))
    assert seen == ['key install', 'key reply'], f'replayed packet number: {seen}'
    for label, packet in (
            ('unprotected', key_frame(protected=False)),
            ('from another transmitter', key_frame(transmitter=OTHER)),
            ('to another station', key_frame(to=OTHER)),
            ('to everyone', key_frame(to=BROADCAST, number=RX_GROUP_PN + 1))):
        radio, seen, reason = listen(packet)
        assert seen == [] and reason == 0, f'key frame {label}: {seen} {reason:#x}'
    for label, packet in (
            ('wrapped with another key', key_frame(kek=bytes(16))),
            ('with two keys', key_frame(key_data=bytes(64))),
            ('for WPA', key_frame(descriptor_type=0xFE)),
            ('with an AES-CMAC MIC', key_frame(info=0x1383))):
        radio, seen, reason = listen(packet)
        assert 'key install' not in seen and 'key reply' not in seen, f'key {label}: {seen}'
        assert reason == 2, f'key {label}: wake reason {reason:#x}'
        report = radio.x.get(0x957A, 16)
        assert report == OLD_KEY, f'key {label} changed the report'
    _, seen, _ = listen(key_frame(number=0x0100), key_frame(counter=2, key=OLD_KEY, number=0x00FF))
    assert seen == ['key install', 'key reply'], f'older packet number: {seen}'
    radio, _, _ = listen(key_frame(rsc=0x0605040302))
    assert radio.x.get(0x95AA + 16, 8) == ccmp_header(0x0605040302, 2)
    print('WoWLAN key renewal matches vendor 15.2, and forged, replayed and unsupported ones fail')


def check_filtering(images):
    """Packets that 15.2 handles differently."""
    def listen(packet, **options):
        radio = images.source(**{k: options.pop(k) for k in ('cipher', 'group') if k in options})
        radio.arm(**options)
        radio.seen()
        radio.receive(packet)
        radio.listen()
        return radio, radio.seen(), radio.x[WAKE_REASON]

    for error in (1, 2, 3):
        radio, seen, _ = listen(descriptor(data_frame(bytes(60)), wake=0x80, error=error))
        assert seen == [], f'corrupt packet {error}: {seen}'
    for label, packet in (('ARP reply', descriptor(arp_frame(operation=2))),
                          ('unprotected ARP', descriptor(arp_frame(protected=False))),
                          ('undecrypted ARP', descriptor(arp_frame(), decrypted=False)),
                          ('foreign ARP', descriptor(arp_frame(transmitter=OTHER)))):
        _, seen, reason = listen(packet)
        assert seen == [] and reason == 0, f'{label}: {seen} {reason:#x}'
    _, seen, _ = listen(descriptor(arp_frame(protected=False)), cipher=0, group=0)
    assert seen == ['ARP reply'], 'open network ARP'
    _, seen, _ = listen(descriptor(arp_frame(cipher_header=bytes(4))), cipher=1, group=1)
    assert seen == ['ARP reply'], 'WEP ARP'
    for kind, asleep, awake in ((0xA0, 0xB2, 0x04), (0xC0, 0xB3, 0x08)):
        for to in (STATION, BROADCAST):
            _, seen, reason = listen(descriptor(management_frame(kind, to)))
            assert seen == [] and reason == asleep, f'{kind:#x}: {seen} {reason:#x}'
            _, seen, reason = listen(descriptor(management_frame(kind, to)), control=0xC7)
            assert seen[:1] == ['wake'] and reason == awake, f'{kind:#x}: {seen} {reason:#x}'
        for packet in (management_frame(kind, OTHER), management_frame(kind, transmitter=OTHER)):
            _, seen, reason = listen(descriptor(packet), control=0xC7)
            assert seen == [] and reason == 0, f'foreign {kind:#x}: {seen} {reason:#x}'
    print('WoWLAN ignores corrupt, foreign and unprotected packets')


def check_link_check(images):
    confirm = images.symbol('_confirm_link_check')
    for tries, acknowledged, limit, stay in itertools.product((0, 1, 4, 5, 6), (False, True), (3, 5),
                                                              (0x00, 0x08)):
        vendor, source = images.both()
        label = f'link check {tries} {acknowledged} {limit} {stay:#x}'
        for radio in (vendor, source):
            radio.arm(stay_asleep=stay)
            radio.x[0x88E6], radio.x[0x88E3] = tries, limit
            radio.x[0x04E0] = 1 if acknowledged else 0
        vendor.call(VENDOR_LINK_CHECK, r7=0)
        source.call(confirm, dpl=1)
        assert vendor.seen() == source.seen(), label
        lost = source.x[WAKE_REASON] == 0xB5
        assert lost == (tries >= limit and tries > 0 and not acknowledged and stay == 8), label
        check_state(label, vendor, source, ignore=('wake reason',) if lost else ())
    print('WoWLAN loss of the access point matches vendor 15.2')


def check_wake_signal(images):
    signal = images.symbol('_signal_host_wake')
    for interface, gpio, request in itertools.product((1, 2), (0x00, 0x05, 0x80), (0, 1)):
        vendor, source = images.both(interface=interface)
        for radio in (vendor, source):
            radio.x[0x8676], radio.x[0x88E1], radio.x[0x0100] = gpio, 0x0B, 0x3F
        vendor.call(VENDOR_WAKE, r7=request)
        source.call(signal, dpl=request)
        label = f'wake signal {interface} {gpio:#04x} {request}'
        assert vendor.seen() == source.seen(), label
        check_state(label, vendor, source)
    print('WoWLAN wake signals match vendor 15.2 over USB and SDIO')


def check_system(images):
    for interface in (1, 2):
        system = System(images.source_payload, images.rom, interface)
        assert system.x[0x0080] & 0x40, 'WoWLAN image did not start'
        assert system.x.get(0x84A1, 8) == bytes.fromhex('0200000000008003')
        assert system.x[0x84C5] == interface
        system.command(0x01, 1, 0)
        system.arm(gpio=0x00)
        assert system.x[0x0690] & 2 and system.x[0x0130] & 8
        system.air(descriptor(data_frame(LLC + b'\x08\x00' + bytes(40))))
        for _ in range(60):
            system.beacon()
        system.air(descriptor(arp_frame()))
        system.air(descriptor(key_frame(number=RX_PAIRWISE_PN + 2)))
        seen = system.seen()
        assert seen.count('null frame') >= 1, 'no keep-alive'
        assert [s for s in seen if s != 'null frame'] == ['ARP reply', 'key install', 'key reply']
        assert system.x[WAKE_REASON] == 0 and not system.x[0x0690] & 1
        system.air(descriptor(data_frame(bytes(60), to=BROADCAST, number=1, key=2), wake=0x80))
        assert system.seen()[-2:] == ['wake', 'GPIO wake']
        assert system.x[WAKE_REASON] == 0x21
        if interface == 1:
            assert system.x[0x0690] & 1
        system.disarm()
        assert system.x[0x0690] & 2 == 0
        assert system.x.get(0x01C0, 2) == b'\0\0', 'the firmware reported an error'
        report = system.read_page(REPORT_PAGE, 0x60)
        assert report[0x10:0x20] == NEW_KEY and report[0x30] == 2
        assert system.deepest <= STACK_LIMIT, f'stack reaches {system.deepest:#x}'
    print(f'WoWLAN image boots, sleeps, wakes and reports; its stack reaches {system.deepest:#04x}')


def main():
    images = Images()
    check_commands(images)
    check_packets(images)
    check_rekey(images)
    check_filtering(images)
    check_link_check(images)
    check_wake_signal(images)
    check_system(images)


if __name__ == '__main__':
    main()
