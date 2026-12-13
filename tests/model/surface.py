#!/usr/bin/python3 -I
"""How much of the session the model in session.py covers.

The surface is everything a person at this machine can see of the
session and everything they can do to it. The list is meant to be
closed: a thing missing from it is a mistake in this file, and a thing
on it without a model, a witness or a driver is a gap that can be
counted. The incidents are the failures the desktop has actually had,
each named by what its user would have seen; they test the list (an
incident that fits no row means a row is missing) and the model (an
incident on a modelled row must be caught when it is replayed).

  surface.py              the surface, and what is missing for each row
  surface.py incidents    the incidents, replayed through the judge
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402

# (what, the model's variable or event, seen in the test guest by, seen
#  on a real machine by, driven in the test guest by). None is a gap.
SEES = (
    ("the screen is lit", "lit", "kernel connector state", "kernel connector state"),
    ("the session is locked", "locked", "logind LockedHint", "logind LockedHint"),
    ("the machine is asleep", "asleep", None, "logind PrepareForSleep"),
    ("the session responds", "responds", "compositor IPC answers", "compositor IPC answers"),
    ("the bar is there", "bar", "compositor layer list", "compositor layer list"),
    ("the wallpaper is there", "wallpaper", "compositor layer list", "compositor layer list"),
    ("which windows are open", "windows", "compositor window list", "compositor window list"),
    ("which window has the keyboard", "focus", "compositor window list", "compositor window list"),
    ("what the bar says (time, battery, network, volume, windows)", None, None, None),
    ("where each window is (workspace, order, size, floating)", None, None, None),
    ("which workspace is shown", None, None, None),
    ("windows draw and keep drawing", None, None, None),
    ("how it looks (theme, blur, corners, pictures)", None, None, None),
    ("the pointer", None, None, None),
    ("screen and keyboard backlight", None, None, None),
    ("sound (volume, mute, where it plays)", None, None, None),
    ("notifications", None, None, None),
    ("prompts (password, authorisation, keyring, file chooser)", None, None, None),
    ("the clipboard", None, None, None),
    ("battery and charging", None, None, None),
    ("network and Bluetooth connections", None, None, None),
    ("external displays", None, None, None),
    ("logging in gives a session", None, None, None),
    ("the windows of last time come back at login", None, None, None),
    ("logging out, shutting down, restarting", None, None, None),
    ("the system is the same until restarted, and updated after", None, None, None),
    ("nothing wastes the battery", None, None, None),
)
DOES = (
    ("presses a key", "input", "QMP key", None, "QMP key"),
    ("moves or clicks the pointer", "input", None, None, None),
    ("makes a touchpad gesture", None, None, None, None),
    ("uses a key binding", None, None, None, None),
    ("gives their password", "auth", "typed by the harness", None, "QMP keys"),
    ("gives their fingerprint", "auth", None, None, None),
    ("asks for the lock", "lock", "asked by the harness", "logind Lock signal", "loginctl"),
    ("asks for sleep, or closes the lid", "sleep", None, "logind PrepareForSleep", None),
    ("wakes it (key, lid, power button)", "wake", None, "logind PrepareForSleep", None),
    ("opens a window", "open", "launched by the harness", "compositor event stream", "compositor IPC"),
    ("closes a window", "close", "closed by the harness", "compositor event stream", "compositor IPC"),
    ("chooses a window", "focus", "chosen by the harness", "compositor event stream", "compositor IPC"),
    ("plugs something in or out (power, display, audio, USB)", None, None, None, None),
    ("a program holds the screen for them", "inhibit+", "held by the harness", "session bus, portal", "bus client"),
    ("a program plays something audible", "play+", None, "PipeWire", None),
)

# (date, incident, section of the postmortem, verdict, detail). Verdicts:
#   judged   on a modelled row; detail is (the variable that must be
#            flagged, a reconstruction of what the witnesses would have
#            shown). A reconstruction is this file's reading of the
#            postmortem, not a recording.
#   witness  on a modelled row, but its witness would have said all was well
#   row      something a user sees that no concept owns; detail is the row
#   inside   inside one application, where the model does not look
#   none     nothing a user would have seen
DAY = dict(LOCK=300, BLANK=600, SUSPEND=0)
FROZEN = [(30, {"responds": True}), (60, {"responds": False})]
NO_WAY_IN = ["lock", (5, {"locked": True}), "input", "auth", (60, {"locked": True})]
NEVER_IDLE = [(700, {"locked": False, "lit": True})]
INCIDENTS = (
    ("<=07-25", "GTK4 Vulkan enumeration wakes the dGPU", "4.3", "row", "nothing wastes the battery"),
    ("07-25", "i2c probe poisons the panel, session freezes at login", "4.1", "judged", ("responds", FROZEN)),
    ("07-25", "PSR and overlay planes wedge the session after resume", "4.2", "judged", ("responds", FROZEN)),
    ("07-27", "three-finger swipe captured and dropped", "7.1", "row", "makes a touchpad gesture"),
    ("07-27", "66 hardcoded constants catalogued", "7.2", "none", ""),
    ("07-27", "image paste into Discord fails", "5.7", "row", "the clipboard"),
    ("07-28", "fingerprint denied at the lock", "3.4", "judged", ("locked", NO_WAY_IN)),
    ("07-28", "fingerprint works once per lock", "3.5", "judged", ("locked", NO_WAY_IN)),
    ("07-29", "builder glibc mismatch, black screen at login", "2.5", "row", "logging in gives a session"),
    ("07-31", "version guard trips on a Fedora bump", "-", "none", ""),
    ("08-01", "DRM master dropped twice at a lock cycle", "3.7", "none", ""),
    ("08-11", "a burst of notifications kills the panel", "5.5", "judged",
     ("bar", [(30, {"bar": True}), (60, {"bar": False})])),
    ("08-11", "toolkit crash at teardown, no repro", "10", "none", ""),
    ("08-12", "memory thrash freezes the compositor", "4.4", "judged", ("responds", FROZEN)),
    ("08-15", "greeter to session DRM race, black screen at login", "2.1", "row", "logging in gives a session"),
    ("08-15", "session manager lives on without a compositor", "2.3", "judged", ("responds", FROZEN)),
    ("08-16", "grey lock screen", "3.6", "row", "how it looks (theme, blur, corners, pictures)"),
    ("08-16", "upstream PR closed and reimplemented", "9", "none", ""),
    ("08-17", "a protocol error kills a client at random", "5.6", "judged",
     ("windows", ["open w1", (20, {"windows": ["w1"]}), (60, {"windows": []})])),
    ("08-18", "survey: gestures absent from policy mechanisms", "7.3", "none", ""),
    ("08-18", "survey: clients do not survive a compositor restart", "5.9", "none", ""),
    ("08-21", "dock empty: hard bind to a protocol", "5.1", "row",
     "what the bar says (time, battery, network, volume, windows)"),
    ("08-21", "idle daemon crash-loops: no lock, no blank", "5.3", "judged", ("locked", NEVER_IDLE)),
    ("08-22", "idle daemon crash-loops again", "5.3", "judged", ("lit", NEVER_IDLE)),
    ("08-22", "dock empty: sandboxed socket hides the windows", "5.2", "row",
     "what the bar says (time, battery, network, volume, windows)"),
    ("08-22", "stale portal: 38 s before a launched window shows", "2.2", "judged",
     ("windows", ["open w1", (38, {"windows": []}), (20, {"windows": ["w1"]})])),
    ("08-22", "compositor logs lost", "2.4", "none", ""),
    ("08-22", "NO_COLOR leaks into every program", "2.4", "inside", ""),
    ("08-22", "workspaces overlay button does nothing", "5.4", "row", "uses a key binding"),
    ("08-22", "no session restore", "5.8", "row", "the windows of last time come back at login"),
    ("08-22", "two maximize modes", "6.3", "row", "where each window is (workspace, order, size, floating)"),
    ("08-22", "41 hardcoded constants", "7.2", "none", ""),
    ("08-22", "blur punches a hole to the wallpaper", "6.1", "row", "how it looks (theme, blur, corners, pictures)"),
    ("08-22", "square blur corners", "6.2", "row", "how it looks (theme, blur, corners, pictures)"),
    ("08-22", "lock abandoned at suspend: resumed unlocked", "3.1", "judged",
     ("locked", [20, "sleep", 600, "wake", (60, {"locked": False})])),
    ("08-22", "locker believes it is locked while the screen is open", "3.2", "witness",
     "LockedHint said locked; the compositor's own account of the lock is not read"),
    ("08-23", "second locker dies holding the lock", "3.3", "judged", ("locked", NO_WAY_IN)),
)


def trace(script, knobs=DAY):
    """Events at their moment, and what was seen once a second."""
    out, t = [dict(t=0.0, knobs=knobs)], 0.0
    for step in script:
        if isinstance(step, str):
            out.append(dict(t=t, event=step))
        elif isinstance(step, int):
            t += step
        else:
            for _ in range(step[0]):
                t += 1.0
                out.append(dict(t=t, see=step[1]))
    return out


def consistent():
    """The surface and the model name the same things."""
    wrong = []
    variables = {c.var for c in session.CONCEPTS} - {"active"}
    events = set(session.ACTS) | set(session.FACTS) | set(session.WINDOW_ACTS)
    listed = {row[1] for row in SEES if row[1]}
    wrong += [f"the model's {v} is not on the surface" for v in sorted(variables - listed)]
    wrong += [f"the surface's {v} is not in the model" for v in sorted(listed - variables)]
    wrong += [f"the surface's {row[1]} is not an event of the model" for row in DOES
              if row[1] and row[1] not in events]
    rows = {row[0] for row in SEES + DOES if row[1] is None}
    wrong += [f"incident '{i[1]}' names no unowned row: {i[4]}" for i in INCIDENTS
              if i[3] == "row" and i[4] not in rows]
    return wrong


def surface():
    print("what the user sees                                           model      in the guest   on a machine")
    for what, var, vm, real in SEES:
        print(f"  {what:<58} {var or '-':<10} {'yes' if vm else '-':<14} {'yes' if real else '-'}")
    print("\nwhat the user does, and what programs do                     model      in the guest   on a machine   driven")
    for what, var, vm, real, driver in DOES:
        print(f"  {what:<58} {var or '-':<10} {'yes' if vm else '-':<14} {'yes' if real else '-':<14} "
              f"{'yes' if driver else '-'}")
    owned = [r for r in SEES if r[1]]
    print(f"\n{len(SEES)} things seen: {len(owned)} have a concept, "
          f"{sum(1 for r in owned if r[2])} of those a witness in the guest")
    acts = [r for r in DOES if r[1]]
    print(f"{len(DOES)} things done: {len(acts)} are events of the model, "
          f"{sum(1 for r in acts if r[4])} of those are driven in the guest, "
          f"{sum(1 for r in acts if r[3])} could be witnessed on a real machine")
    for line in consistent():
        print("INCONSISTENT: " + line)
    return not consistent()


def incidents():
    good = True
    tally = {}
    for date, name, section, verdict, detail in INCIDENTS:
        tally[verdict] = tally.get(verdict, 0) + 1
        note = detail
        if verdict == "judged":
            var, script = detail
            found = {b["var"] for b in session.judge(trace(script))}
            good &= var in found
            note = f"flagged on {', '.join(sorted(found))}" if var in found else f"NOT FLAGGED on {var}"
        print(f"  {date:<8} {section:<4} {name:<58} {verdict:<8} {note}")
    print(f"\n{len(INCIDENTS)} incidents: {tally.get('judged', 0)} flagged when replayed, "
          f"{tally.get('witness', 0)} the witness would have missed, "
          f"{tally.get('row', 0)} on a row no concept owns, "
          f"{tally.get('inside', 0)} inside an application, "
          f"{tally.get('none', 0)} nothing a user would have seen")
    unowned = {}
    for i in INCIDENTS:
        if i[3] == "row":
            unowned[i[4]] = unowned.get(i[4], 0) + 1
    print("rows without a concept, by incidents:")
    for row, n in sorted(unowned.items(), key=lambda x: -x[1]):
        print(f"  {n}  {row}")
    return good and not consistent()


if __name__ == "__main__":
    if sys.argv[1:2] == ["incidents"]:
        sys.exit(0 if incidents() else 1)
    sys.exit(0 if surface() else 1)
