#!/usr/bin/python3
"""Ask for the screen to be kept on, as a video player does
(org.freedesktop.ScreenSaver), and hold the request until killed."""
import time

from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.call_sync("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
              "org.freedesktop.ScreenSaver", "Inhibit",
              GLib.Variant("(ss)", ("model-walk", "something is being watched")),
              None, Gio.DBusCallFlags.NONE, 2000, None)
while True:
    time.sleep(3600)
