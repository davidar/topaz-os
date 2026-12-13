#!/usr/bin/python3 -I
"""The walk's eyes and hands inside the guest (tests/model/walk.sh copies
this in and runs it over ssh).

  guest.py see SESSION     one JSON object: what the guest's own witnesses
                           say of each variable of the model
  guest.py close NAME      close the window tests/model/window.py NAME shows
  guest.py focus NAME      give it the keyboard

The witnesses: logind's LockedHint; the kernel's connector state (lit
while any connected connector is enabled with DPMS on); the compositor's
lists of windows and layer surfaces. A compositor that does not answer in
three seconds is the session not responding, and then nothing else it
would have said is reported.
"""
import glob
import json
import os
import subprocess
import sys

BAR, WALLPAPER = "caustics-bar", "caustics-canvas"


def run(*argv):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=3)
    except subprocess.TimeoutExpired:
        return None
    return done.stdout if done.returncode == 0 else None


def read(path):
    with open(path) as f:
        return f.read().strip()


def niri(*argv):
    if "NIRI_SOCKET" not in os.environ:
        for line in (run("systemctl", "--user", "show-environment") or "").splitlines():
            if line.startswith("NIRI_SOCKET="):
                os.environ["NIRI_SOCKET"] = line.partition("=")[2]
    return run("niri", "msg", *argv)


def windows():
    out = niri("-j", "windows")
    return None if out is None else [w for w in json.loads(out)
                                     if (w["app_id"] or "").startswith("model.")]


def see(session):
    seen = {}
    hint = (run("loginctl", "show-session", session, "-p", "LockedHint", "--value") or "").strip()
    if hint in ("yes", "no"):
        seen["locked"] = hint == "yes"
    seen["lit"] = any(
        read(f"{c}/status") == "connected" and read(f"{c}/enabled") == "enabled"
        and read(f"{c}/dpms") == "On" for c in glob.glob("/sys/class/drm/card*-*"))
    open_, layers = windows(), niri("-j", "layers")
    seen["responds"] = open_ is not None and layers is not None
    if seen["responds"]:
        names = {layer["namespace"] for layer in json.loads(layers)}
        seen["bar"] = BAR in names
        seen["wallpaper"] = WALLPAPER in names
        seen["windows"] = sorted(w["app_id"][len("model."):] for w in open_)
        seen["focus"] = next((w["app_id"][len("model."):] for w in open_ if w["is_focused"]), None)
    print(json.dumps(seen))


def act(verb, name):
    ids = [w["id"] for w in windows() or [] if w["app_id"] == f"model.{name}"]
    if not ids:
        sys.exit(f"no window named {name}")
    action = {"close": "close-window", "focus": "focus-window"}[verb]
    if niri("action", action, "--id", str(ids[0])) is None:
        sys.exit(f"niri refused {action}")


if sys.argv[1] == "see":
    see(sys.argv[2])
else:
    act(sys.argv[1], sys.argv[2])
