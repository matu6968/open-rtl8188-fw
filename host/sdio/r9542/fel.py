"""Allwinner FEL transport for the RAM-only SDIO diagnostic."""

import struct

import usb.core
import usb.util

CHUNK_TIMEOUT = 5000


class Fel:
    def __init__(self):
        devices = list(usb.core.find(find_all=True, idVendor=0x1F3A, idProduct=0xEFE8))
        if len(devices) != 1:
            raise RuntimeError(f"Expected one FEL device, found {len(devices)}")
        self.device = devices[0]
        interface = self.device.get_active_configuration()[(0, 0)]
        endpoints = {usb.util.endpoint_direction(ep.bEndpointAddress): ep for ep in interface
                     if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK}
        self.input = endpoints[usb.util.ENDPOINT_IN]
        self.output = endpoints[usb.util.ENDPOINT_OUT]

    def __enter__(self):
        usb.util.claim_interface(self.device, 0)
        return self

    def __exit__(self, *_):
        usb.util.dispose_resources(self.device)

    def send(self, data):
        if self.output.write(data, CHUNK_TIMEOUT) != len(data):
            raise RuntimeError("Short FEL USB write")

    def receive(self, size):
        data = self.input.read(size, CHUNK_TIMEOUT).tobytes()
        if len(data) != size:
            raise RuntimeError(f"Short FEL USB read ({len(data)} of {size} bytes)")
        return data

    def awuc(self, kind, size):
        self.send(struct.pack("<8sIIHI10x", b"AWUC", size, 0x0C000000, kind, size))

    def awus(self):
        if self.receive(13)[:5] != b"AWUS\0":
            raise RuntimeError("Invalid FEL USB response")

    def usb_write(self, data):
        self.awuc(0x12, len(data))
        self.send(data)
        self.awus()

    def usb_read(self, size):
        self.awuc(0x11, size)
        data = self.receive(size)
        self.awus()
        return data

    def request(self, opcode, address=0, size=0):
        self.usb_write(struct.pack("<4I", opcode, address, size, 0))

    def status(self):
        status = self.usb_read(8)
        if status[4:] != b"\0" * 4:
            raise RuntimeError(f"Unexpected FEL status: {status.hex()}")

    def version(self):
        self.request(1)
        version = self.usb_read(32)
        self.status()
        return version

    def read(self, address, size):
        self.request(0x103, address, size)
        data = self.usb_read(size)
        self.status()
        return data

    def write(self, address, data):
        self.request(0x101, address, len(data))
        self.usb_write(data)
        self.status()

    def execute(self, address):
        self.request(0x102, address)
        self.status()
