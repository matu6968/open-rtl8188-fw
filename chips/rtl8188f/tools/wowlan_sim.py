"""A WoWLAN image on an emulated controller, as seen by the driver and the air.

Models what Wake on WLAN needs: the paged windows on the RX FIFO and the TX
packet buffer, releasing received packets, and the key CAM. The controller's
crypto engine is not modelled: the ROM drives it, then AES key unwrap is computed
here, and the MIC of transmitted EAPOL frames is wrong.
"""
import struct

import _shared  # noqa: F401
import sim8051

CALL = 0xFEF0
PAYLOAD = 0x9700
RX_WINDOW, TX_WINDOW = 0xFB00, 0xFC00
ROM_AES_KEY_UNWRAP, ROM_POLL_ENGINE = 0x64FF, 0x61B0
PAGE = 128
TX_DESCRIPTOR, RX_DESCRIPTOR = 40, 24

BOUNDARY = 0x10                 # first reserved page
BSSID = bytes.fromhex('d46e0e112233')
STATION = bytes.fromhex('002e2d445566')
OTHER = bytes.fromhex('021122334455')
BROADCAST = b'\xff' * 6
OUR_IP, OTHER_IP = bytes((192, 168, 2, 50)), bytes((192, 168, 2, 1))
KCK, KEK = bytes(range(0x40, 0x50)), bytes(range(0x80, 0x90))
OLD_KEY, NEW_KEY = bytes(range(0x10, 0x20)), bytes(range(0xA0, 0xB0))
LLC = bytes.fromhex('aaaa03000000')
TX_PN, RX_PAIRWISE_PN, RX_GROUP_PN = 0x3E, 0x25, 0x36
# Reserved pages, numbered from BOUNDARY as the driver does.
NULL_PAGE, ARP_PAGE, INFO_PAGE, KEYS_PAGE, EAPOL_PAGE, SCRATCH_PAGE, REPORT_PAGE = 5, 6, 7, 8, 9, 11, 16


def ccmp_header(number, key=0):
    pn = number.to_bytes(6, 'little')
    return bytes((pn[0], pn[1], 0, 0x20 | key << 6)) + pn[2:]


def wrap_key(kek, data):
    from cryptography.hazmat.primitives.keywrap import aes_key_wrap
    return aes_key_wrap(kek, data)


def unwrap_key(kek, data):
    """RFC 3394, without rejecting a wrong check value, as the engine does not."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    decryptor = Cipher(algorithms.AES(kek), modes.ECB()).decryptor()
    blocks = [data[i:i + 8] for i in range(0, len(data), 8)]
    count = len(blocks) - 1
    a, r = blocks[0], blocks[1:]
    for j in range(5, -1, -1):
        for i in range(count, 0, -1):
            t = int.from_bytes(a, 'big') ^ (count * j + i)
            plain = decryptor.update(t.to_bytes(8, 'big') + r[i - 1])
            a, r[i - 1] = plain[:8], plain[8:]
    return a + b''.join(r)


class Memory(bytearray):
    """XDATA with the windows on the RX FIFO and TX buffer."""

    def __init__(self, size):
        super().__init__(size)
        self.fifo = bytearray(0x10000)
        self.pages = bytearray(0x10000)
        self.cam = {}
        self.released = []

    def __getitem__(self, a):
        if isinstance(a, int) and RX_WINDOW <= a < TX_WINDOW + 0x100:
            if a >= TX_WINDOW:
                return self.pages[super().__getitem__(0xFD10) << 8 | a & 0xFF]
            return self.fifo[super().__getitem__(0xFD11) << 8 | a & 0xFF]
        return super().__getitem__(a)

    def __setitem__(self, a, v):
        if not isinstance(a, int):
            super().__setitem__(a, v)
        elif TX_WINDOW <= a < TX_WINDOW + 0x100:
            self.pages[super().__getitem__(0xFD10) << 8 | a & 0xFF] = v
        elif a == 0x0286 and v & 1:                         # release a packet
            super().__setitem__(a, v & 0xFE)
            super().__setitem__(0x0287, (super().__getitem__(0x0287) - 1) & 0xFF)
            self.released.append(self[0x0284] | self[0x0285] << 8)
            super().__setitem__(0x011E, self[0x0284])
            super().__setitem__(0x011F, self[0x0285])
        elif a == 0x06B4:                                   # 15.2 waits for this
            super().__setitem__(a, v & 0xF0)
        elif a == 0x0673 and v & 0x80:                      # access the key CAM
            address = self[0x0670]
            if self[0x0672] & 1:
                self.cam[address] = bytes(self[0x0674 + i] for i in range(4))
            else:
                for i, byte in enumerate(self.cam.get(address, bytes(4))):
                    super().__setitem__(0x0678 + i, byte)
            super().__setitem__(a, 0)
        else:
            super().__setitem__(a, v)

    def get(self, address, size):
        return bytes(self[address + i] for i in range(size))

    def put(self, address, data):
        for i, byte in enumerate(data):
            self[address + i] = byte


class Radio:
    """One image whose functions are called directly, without booting it. `hooks`
    holds the ROM hook settings that startup would make.
    """

    def __init__(self, image, rom, hooks, interface=1, cipher=4, group=4):
        self.sim = sim8051.Sim(bytes(image), rom=rom)
        self.sim.xdata = self.x = Memory(0x10000)
        self.calls = []
        self.unwrapping = None
        self.cipher, self.group = cipher, group
        self.x.put(0x84A1, hooks)
        self.x[0x84C5] = interface
        self.x[0x84C8] = BOUNDARY + NULL_PAGE
        self.connect()

    def connect(self):
        """The controller's state when the driver enters Wake on WLAN."""
        x = self.x
        x[0x0209] = BOUNDARY
        x[0x0286] = 0x06                                    # RX DMA paused, idle
        x[0x0610:0x0616] = STATION
        x[0x0618:0x061E] = BSSID
        x[0x0116], x[0x0117] = 0x7F, 0x3E                   # end of the RX FIFO
        x[0x0608:0x060C] = bytes.fromhex('8e610070')
        x[0x0100] = 0xFF
        x[0x041A:0x041C] = b'\xff\x07'
        x[0x0002] = 0xFF
        self.write_pages()

    # ---- the driver

    def page(self, number, data, descriptor=True):
        start = (BOUNDARY + number) * PAGE + (TX_DESCRIPTOR if descriptor else 0)
        self.x.pages[start:start + len(data)] = data

    def read_page(self, number, size):
        start = (BOUNDARY + number) * PAGE
        return bytes(self.x.pages[start:start + size])

    def write_pages(self):
        length = {4: 8, 2: 8, 1: 4, 5: 4, 0: 0}[self.cipher]
        protected = 0x41 if self.cipher else 0x01
        header = bytes((0x08, protected, 0, 0)) + BSSID + STATION + BSSID + bytes(2)
        iv = bytes(length)
        arp = (header + iv + LLC + b'\x08\x06' + bytes.fromhex('0001080006040002')
               + STATION + OUR_IP + bytes(10))
        self.page(ARP_PAGE, arp)
        reply = (header + iv + LLC + b'\x88\x8e' + bytes.fromhex('0103005f0203120010420b')
                 + bytes(88))
        self.page(EAPOL_PAGE, reply)
        self.page(NULL_PAGE, bytes((0x48, 0x01, 0, 0)) + BSSID + STATION + BSSID + bytes(2))
        info = ccmp_header(TX_PN) + bytes((0xDD, 3, 1)) + bytes(5) + ccmp_header(RX_PAIRWISE_PN)
        info += b''.join(ccmp_header(RX_GROUP_PN if key == 1 else 0, key) for key in range(4))
        self.page(INFO_PAGE, info, descriptor=False)
        self.page(KEYS_PAGE, KCK + KEK, descriptor=False)
        for i in range(4):
            self.x.cam[8 + 2 + i] = OLD_KEY[4 * i:4 * i + 4]

    def command(self, opcode, *payload):
        self.x.put(PAYLOAD, bytes(payload) + bytes(7 - len(payload)))
        self.call(0x8083, r7=opcode, r3=1, r2=PAYLOAD >> 8, r1=PAYLOAD & 0xFF)

    def arm(self, control=0x47, remote=0x0B, gpio=0x80, stay_asleep=0x08):
        """What the vendor driver sends to enter Wake on WLAN."""
        self.command(0x83, INFO_PAGE, ARP_PAGE, 0, EAPOL_PAGE, KEYS_PAGE, SCRATCH_PAGE, 0)
        self.command(0x88, 0, REPORT_PAGE)
        self.command(0x80, control, gpio)
        self.command(0x82, self.cipher, self.group)
        self.command(0x04, 0x03 | stay_asleep, 100, 5)
        self.command(0x03, 0x03, 5)
        self.command(0x81, remote, 0, 0x10)

    def disarm(self):
        self.command(0x80)
        self.command(0x81)

    # ---- the air

    def receive(self, *packets, at=0):
        x = self.x
        x[0x011E], x[0x011F] = at & 0xFF, at >> 8
        x[0x0287] = len(packets)
        size = (x[0x0117] << 8 | x[0x0116]) + 1
        for packet in packets:
            for byte in packet + bytes(-len(packet) % 8):
                x.fifo[at] = byte
                at = (at + 1) % size
        return at

    # ---- the 8051

    def call(self, address, limit=400_000, **registers):
        sim = self.sim
        sim.set_sp(0xA0)
        sim.sfr[0xD0 - 0x80] = 0
        for name, value in registers.items():
            if name == 'dpl':
                sim.sfr[2] = value
            else:
                sim.set_bank(int(name[1]), value)
        sim.push(CALL & 0xFF)
        sim.push(CALL >> 8)
        sim.pc = address
        sim.halted = None
        for _ in range(limit):
            if sim.pc == CALL:
                assert sim.sp() == 0xA0, f'stack {sim.sp():#x} after {address:#06x}'
                return sim.bank(7)
            self.step()
        raise RuntimeError(f'{address:#06x} did not return; now at {sim.pc:#06x}')

    def step(self):
        sim = self.sim
        pc = sim.pc
        if pc in self.WATCH:
            self.calls.append(pc)
        if pc == ROM_AES_KEY_UNWRAP:
            # The ROM rearranges its input, so work out the result now.
            x, stack = self.x, sim.sp()
            kek = x.get(sim.bank(2) << 8 | sim.bank(1), 16)
            source, target = (int.from_bytes(x.get(a, 2), 'big') for a in (0x8AFC, 0x8AFF))
            self.unwrapping = (sim.idata[stack] << 8 | sim.idata[stack - 1], target,
                               unwrap_key(kek, x.get(source, x[0x8B01])))
        elif self.unwrapping and pc == self.unwrapping[0]:
            self.x.put(*self.unwrapping[1:])
            self.unwrapping = None
        if pc == ROM_POLL_ENGINE:
            sim.set_bank(7, 1)
            self.ret()
        elif sim.rd_code(pc) in (0xE2, 0xE3, 0xF2, 0xF3):   # MOVX @Ri, paged by SFR 0x92
            op = sim.rd_code(pc)
            address = sim.sfr[0x92 - 0x80] << 8 | sim.bank(op & 1)
            if op < 0xF0:
                sim.set_acc(self.x[address])
            else:
                self.x[address] = sim.acc()
            sim.pc += 1
        else:
            sim.step()
            if sim.halted:
                raise RuntimeError(f'{sim.halted} at {pc:#06x}')

    # ROM routines whose use a test may want to see.
    WATCH = {0x36A9: 'ARP reply', 0x0720: 'key reply', 0x2A87: 'GPIO wake', 0x5FE9: 'wake',
             0x496F: 'null frame', 0x45F4: 'key install'}

    def seen(self):
        seen, self.calls = [self.WATCH[pc] for pc in self.calls], []
        return seen

    def ret(self):
        sim = self.sim
        high = sim.pop()
        sim.pc = high << 8 | sim.pop()


class RunningMemory(Memory):
    """Adds write-one-to-clear status registers and the analog ready status."""

    CLEARED = {*range(0x0134, 0x0138), *range(0x013C, 0x0140), 0x01CC}

    def __setitem__(self, a, v):
        if isinstance(a, int):
            if a in self.CLEARED:
                v = self[a] & ~v & 0xFF
            elif a == 0x0199:
                v = 0x10
        super().__setitem__(a, v)

    def raise_bits(self, a, v):
        bytearray.__setitem__(self, a, self[a] | v)


class System(Radio):
    """An image booted from the ROM's reset vector, with interrupts."""

    def __init__(self, image, rom, interface=1):
        self.sim = sim8051.Sim(bytes(image), rom=rom)
        self.sim.xdata = self.x = RunningMemory(0x10000)
        self.calls = []
        self.unwrapping = None
        self.cipher = self.group = 4
        self.in_interrupt = False
        self.mailbox = 0
        self.deepest = 0
        self.x[0x0080] = 0x06
        self.x[0x00F3] = 4 if interface == 1 else 0
        self.sim.pc = 0
        self.run(1_500_000)
        self.connect()

    def run(self, steps):
        for _ in range(steps):
            returning = self.sim.rd_code(self.sim.pc) == 0x32
            self.step()
            if returning:
                self.in_interrupt = False
            self.deepest = max(self.deepest, self.sim.sp())

    def interrupt(self, vector=0x0013):
        sim = self.sim
        for _ in range(200_000):
            if sim.sfr[0xA8 - 0x80] & 0x80 and not self.in_interrupt:
                break
            self.run(1)
        else:
            raise RuntimeError(f'interrupts stay off; at {sim.pc:#06x}')
        self.in_interrupt = True
        sim.push(sim.pc & 0xFF)
        sim.push(sim.pc >> 8)
        sim.pc = vector

    def command(self, opcode, *payload):
        payload = bytes(payload) + bytes(7 - len(payload))
        self.x.put(0x01D0 + 4 * self.mailbox, bytes((opcode,)) + payload[:3])
        self.x.put(0x01F0 + 4 * self.mailbox, payload[3:])
        self.x.raise_bits(0x01CC, 1 << self.mailbox)
        self.mailbox = (self.mailbox + 1) & 3
        self.x.raise_bits(0x0134, 0x10)
        self.interrupt()
        self.run(40_000)
        assert self.x[0x01CC] == 0, f'command {opcode:#04x} was not collected'

    def air(self, *packets, at=0):
        self.receive(*packets, at=at)
        if self.x[0x0130] & 0x08:
            self.x.raise_bits(0x0134, 0x08)
            self.interrupt()
        self.run(60_000)

    def beacon(self):
        self.x.raise_bits(0x0136, 0x02)
        self.interrupt()
        self.run(6_000)


def descriptor(frame, wake=0, error=0, decrypted=True, driver_info=32, shift=0):
    first = len(frame) | error << 14 | (driver_info // 8) << 16 | shift << 24
    if not decrypted:
        first |= 1 << 27
    return (struct.pack('<IIII', first, 0, 0, wake << 24) + bytes(8)
            + bytes(driver_info + shift) + frame)


def data_frame(payload, to=STATION, number=RX_PAIRWISE_PN + 1, key=0, protected=True, qos=False,
               source=BSSID, transmitter=BSSID, cipher_header=None):
    header = bytes((0x88 if qos else 0x08, 0x42 if protected else 0x02, 0, 0))
    header += to + transmitter + source + bytes(2) + (bytes(2) if qos else b'')
    if protected:
        header += ccmp_header(number, key) if cipher_header is None else cipher_header
    return header + payload + (bytes(8) if protected else b'')


def arp_frame(target=OUR_IP, operation=1, sender_ip=OTHER_IP, **options):
    payload = (LLC + b'\x08\x06' + bytes.fromhex('000108000604') + operation.to_bytes(2, 'big')
               + OTHER + sender_ip + bytes(6) + target)
    options.setdefault('to', BROADCAST)
    if options['to'] == BROADCAST:
        options.setdefault('number', RX_GROUP_PN + 1)
        options.setdefault('key', 1)
    return data_frame(payload, **options)


def key_frame(counter=1, info=0x1382, key=NEW_KEY, index=2, kek=KEK, descriptor_type=2,
              key_data=None, rsc=0, **options):
    if key_data is None:
        element = bytes.fromhex('dd16000fac01') + bytes((index, 0)) + key
        key_data = wrap_key(kek, element)
    body = (bytes((descriptor_type,)) + struct.pack('>HHQ', info, 16, counter) + bytes(32)
            + bytes(16) + rsc.to_bytes(8, 'little') + bytes(8) + bytes(16)
            + struct.pack('>H', len(key_data)) + key_data)
    payload = LLC + b'\x88\x8e' + bytes((2, 3)) + struct.pack('>H', len(body)) + body
    return data_frame(payload, **options)


def management_frame(kind, to=STATION, transmitter=BSSID):
    return bytes((kind, 0, 0, 0)) + to + transmitter + BSSID + bytes(2) + b'\x07\x00'
