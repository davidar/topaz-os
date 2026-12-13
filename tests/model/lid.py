#!/usr/bin/python3 -I
"""A laptop lid for a guest that has none: an input device with the lid
switch, as the kernel's ACPI button driver would offer one, which logind
picks up like any other. Run as root (it opens /dev/uinput):

  lid.py          the lid is open; each line read from standard input
                  moves it: "close" or "open"

The device goes when the script ends, and the lid with it.
"""
import fcntl
import struct
import sys
import time

EV_SYN, EV_SW, SW_LID, BUS_VIRTUAL = 0x00, 0x05, 0x00, 0x06
UI_SET_EVBIT, UI_SET_SWBIT = 0x40045564, 0x4004556D
UI_DEV_SETUP, UI_DEV_CREATE = 0x405C5503, 0x5501


def emit(dev, kind, code, value):
    dev.write(struct.pack("llHHi", 0, 0, kind, code, value))


with open("/dev/uinput", "wb", buffering=0) as dev:
    fcntl.ioctl(dev, UI_SET_EVBIT, EV_SW)
    fcntl.ioctl(dev, UI_SET_SWBIT, SW_LID)
    # struct uinput_setup: the device's bus, vendor, product and version,
    # its name, and no force feedback.
    fcntl.ioctl(dev, UI_DEV_SETUP, struct.pack("HHHH80sI", BUS_VIRTUAL, 1, 1, 1, b"Lid Switch", 0))
    fcntl.ioctl(dev, UI_DEV_CREATE)
    # udev tags the device and logind opens it before the first move
    # counts for anything.
    time.sleep(2)
    print("lid ready", flush=True)
    for line in sys.stdin:
        move = line.strip()
        if move in ("close", "open"):
            emit(dev, EV_SW, SW_LID, int(move == "close"))
            emit(dev, EV_SYN, 0, 0)
            print(f"lid {move}", flush=True)
