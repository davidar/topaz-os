#!/usr/bin/python3 -I
"""A window with a name, for the walk to open, choose and close:
window.py w3 shows an empty window whose app id is model.w3."""
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

name = sys.argv[1]
app = Gtk.Application(application_id=f"model.{name}", flags=Gio.ApplicationFlags.NON_UNIQUE)


def show(app):
    window = Gtk.ApplicationWindow(application=app, title=name)
    window.set_child(Gtk.Label(label=name))
    window.present()


app.connect("activate", show)
app.run(None)
