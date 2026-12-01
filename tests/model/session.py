#!/usr/bin/python3 -I
"""The session as its user understands it: lock, screen and sleep, the
windows and which of them has the keyboard, and the things that are
simply always there.

An experiment. The machine below is not the desktop; it is the small
machine a person carries in their head about one, and it is used as a
judge. What the real session was seen to do is compared with what this
machine does under the same events, and a difference that outlasts the
time a change is allowed to take is a broken expectation.

Each concept owns one variable and declares the other variables it may
read. Anything it does not declare cannot matter to it (reading it is an
error), so "the lock does not care what is playing" is not a rule that
has to be written: it is the absence of a coupling. A variable changes
only where its concept says so, so "nothing unlocks a session but its
password" needs no rule either.

  session.py check            the model against the promises it should imply
  session.py matrix           what can change what, and for which reasons
  session.py selftest         the judge against systems made wrong on purpose
  session.py walk SEED N LOCK BLANK
                              N random actions for tests/model/walk.sh: of
                              the 200 walks from SEED on, the one that
                              exercises the most of the model
  session.py judge TRACE...   what recorded traces broke, and how much of
                              the model they exercised
"""
import copy
import json
import random
import re
import sys

# Seconds a change may take to show in the real session before the old
# value counts as wrong: (variable, new value) -> seconds.
SETTLE = {
    ("locked", True): 5, ("locked", False): 10,
    ("lit", False): 10, ("lit", True): 5,
    ("asleep", True): 30, ("asleep", False): 20,
}
SETTLE_ANY = {"windows": 10, "focus": 10, "bar": 10, "wallpaper": 10, "responds": 10}


def settle(var, new):
    return SETTLE.get((var, new), SETTLE_ANY.get(var, 5))


# What happens to the session from outside it. The acts are the user's
# own ("auth" is the user giving their password, whether or not anything
# takes it; open, close and focus name a window: "open w1"); the facts
# are about what programs are doing.
ACTS = ("input", "lock", "auth", "sleep", "wake")
WINDOW_ACTS = ("open", "close", "focus")
USER = ("input", "auth", "wake")    # the acts that show the user is there
FACTS = {
    "inhibit+": ("inhibit", True), "inhibit-": ("inhibit", False),
    "play+": ("playing", True), "play-": ("playing", False),
}


class View:
    """A concept's sight of the state: its own variable and its couplings."""

    def __init__(self, state, concept):
        object.__setattr__(self, "_state", state)
        object.__setattr__(self, "_concept", concept)

    def __getattr__(self, name):
        c = self._concept
        if name != c.var and name not in c.reads:
            raise AttributeError(f"{type(c).__name__} reads {name}, which it does not declare")
        return self._state[name]


class Some(frozenset):
    """One of these, and the user has no firm idea which until they look."""

    def __repr__(self):
        return "one of " + ", ".join(sorted(self))


class Concept:
    var = None      # the variable this concept owns
    reads = ()      # the only other variables it may depend on
    start = None    # its value when the session begins

    def on(self, s, event, t):
        """An event at time t: (new value, why), or None for no change."""

    def at(self, s):
        """The next change that comes with time alone: (when, value, why)."""


class Presence(Concept):
    """When the user was last evidently there. Their own input counts, and
    so does something they are watching: while a program holds the screen
    for them on a lit screen in an open session they are there the whole
    time. Behind the lock or on a dark screen nobody is watching, so a
    held screen counts for nothing."""
    var = "active"
    reads = ("locked", "lit", "inhibit")
    start = 0.0

    def on(self, s, event, t):
        if event in USER:
            return t, "the user did something"
        if event == "inhibit-" and not s.locked and s.lit:
            return t, "what was being watched ended"
        if event == "locked=True" and s.inhibit and s.lit:
            return t, "locked while something was being watched"


class Lock(Concept):
    """Locked when asked, when left alone for LOCK seconds, and always
    before sleep. Unlocked by the password and by nothing else."""
    var = "locked"
    reads = ("active", "lit", "inhibit", "asleep", "LOCK")
    start = False

    def on(self, s, event, t):
        if event == "lock":
            return True, "asked to lock"
        if event == "asleep=True":
            return True, "going to sleep"
        if event == "auth" and s.locked:
            return False, "the user gave their password"

    def at(self, s):
        watched = s.inhibit and s.lit
        if not s.locked and not s.asleep and not watched and s.LOCK > 0:
            return s.active + s.LOCK, True, f"left alone for {s.LOCK} s"


class Outputs(Concept):
    """Lit while the user is there, dark BLANK seconds after they were
    last there. Any input lights it again."""
    var = "lit"
    reads = ("active", "locked", "inhibit", "asleep", "BLANK")
    start = True

    def on(self, s, event, t):
        if event in USER:
            return True, "the user did something"

    def at(self, s):
        watched = s.inhibit and not s.locked
        if s.lit and not s.asleep and not watched and s.BLANK > 0:
            return s.active + s.BLANK, False, f"nobody there for {s.BLANK} s"


class Sleep(Concept):
    """Asleep when asked, or when left alone for SUSPEND seconds with
    nothing held and nothing audible. A program that holds the screen may
    be a call or a film's sound, which goes on behind the lock and on a
    dark screen: nobody is watching, but the machine stays awake until it
    is done. Awake again only when asked."""
    var = "asleep"
    reads = ("active", "inhibit", "playing", "SUSPEND")
    start = False

    def on(self, s, event, t):
        if event == "sleep":
            return True, "asked to sleep"
        if event == "wake":
            return False, "asked to wake"

    def at(self, s):
        if not s.asleep and not s.inhibit and not s.playing and s.SUSPEND > 0:
            return s.active + s.SUSPEND, True, f"left alone for {s.SUSPEND} s"


class Windows(Concept):
    """The windows that are open: the ones the user opened and has not
    closed. Nothing else opens or closes one, and locking, blanking and
    sleeping leave them all where they were."""
    var = "windows"
    start = ()

    def on(self, s, event, t):
        verb, _, name = event.partition(" ")
        if verb == "open":
            return s.windows + (name,), "the user opened it"
        if verb == "close":
            return tuple(w for w in s.windows if w != name), "the user closed it"


class Focus(Concept):
    """The window that has the keyboard. A window the user has just opened
    takes it, and so does one they choose. When the window that had it is
    closed, another open window gets it (which one is the desktop's
    business). It never moves otherwise, and it is the same after a lock
    as before."""
    var = "focus"
    reads = ("windows",)

    def on(self, s, event, t):
        verb, _, name = event.partition(" ")
        if verb == "open":
            return name, "a window the user has just opened"
        if verb == "focus":
            return name, "the user chose it"
        if verb == "close":
            had = s.focus if isinstance(s.focus, Some) else {s.focus}
            if name in had:
                rest = Some(w for w in s.windows if w != name)
                if len(rest) > 1:
                    return rest, "the window that had it was closed"
                return next(iter(rest), None), "the window that had it was closed"


class Always(Concept):
    """Something that is there for as long as the session is, whatever
    else happens: it reads nothing and nothing changes it."""
    start = True

    def __init__(self, var):
        self.var = var


CONCEPTS = (Presence(), Lock(), Outputs(), Sleep(), Windows(), Focus(),
            Always("bar"), Always("wallpaper"), Always("responds"))
JUDGED = tuple(c.var for c in CONCEPTS if c.var != "active")


class Machine:
    def __init__(self, knobs, t0=0.0, concepts=CONCEPTS):
        self.concepts = concepts
        self.now = t0
        self.s = dict(LOCK=0, WARN=0, BLANK=0, SUSPEND=0)
        self.s.update(knobs)
        self.s.update(inhibit=False, playing=False)
        self.s.update({c.var: c.start for c in concepts})
        self.s["active"] = t0
        self.log = []   # (t, variable, old, new, why, cause)
        self.cause = "time"

    def _set(self, c, value, why, t):
        old = self.s[c.var]
        if old == value:
            return
        self.s[c.var] = value
        self.log.append((t, c.var, old, value, why, self.cause))
        if c.var != "active":
            self._tell(f"{c.var}={value}", t)

    def _tell(self, event, t):
        for c in self.concepts:
            change = c.on(View(self.s, c), event, t)
            if change is not None:
                self._set(c, change[0], change[1], t)

    def advance(self, t):
        """Let time pass to t, with every change that time alone brings."""
        while True:
            due = []
            for i, c in enumerate(self.concepts):
                d = c.at(View(self.s, c))
                if d is not None:
                    due.append((max(d[0], self.now), i, c, d))
            if not due:
                break
            when, _, c, d = min(due, key=lambda x: x[:2])
            if when > t:
                break
            self.now = when
            self._set(c, d[1], d[2], when)
        self.now = t

    def possible(self, event):
        """Whether the event can happen at all in the present state."""
        if self.s["asleep"]:
            return event == "wake"
        if event == "wake":
            return False
        if event == "auth":
            return self.s["locked"]
        verb, _, name = event.partition(" ")
        if verb in WINDOW_ACTS:
            # Behind the lock there are no windows to act on.
            return not self.s["locked"] and (name in self.s["windows"]) != (verb == "open")
        if event in FACTS:
            name, value = FACTS[event]
            return self.s[name] != value
        return True

    def event(self, event, t):
        """The event at time t; False when it cannot happen then."""
        self.advance(t)
        if not self.possible(event):
            return False
        if event in FACTS:
            name, value = FACTS[event]
            self.s[name] = value
        self.cause = event
        self._tell(event, t)
        self.cause = "time"
        return True

    def why(self, var):
        for t, v, _old, _new, why, _cause in reversed(self.log):
            if v == var:
                return t, why
        return None, "so from the start"


# --- the judge ---------------------------------------------------------------

def judge(trace, concepts=CONCEPTS):
    """trace: dicts in time order, each with "t" and one of "knobs"
    (first), "event" (one of ACTS or FACTS) or "see" ({variable: value}
    as witnessed). Returns the broken expectations, one per episode."""
    m = None
    broken, open_ = [], {}
    for e in trace:
        t = e["t"]
        if "knobs" in e:
            m = Machine(e["knobs"], t, concepts)
        elif "event" in e:
            m.event(e["event"], t)
        elif "see" in e:
            m.advance(t)
            for var, seen in e["see"].items():
                if isinstance(seen, list):
                    seen = tuple(seen)
                if isinstance(m.s[var], Some) and seen in m.s[var]:
                    m.log.append((t, var, m.s[var], seen, "seen to be", "look"))
                    m.s[var] = seen
                if hidden(m, var) or same(m.s[var], seen) or settling(m, var, t):
                    if var in open_:
                        broken.append(dict(open_.pop(var), until=t))
                    continue
                if var not in open_:
                    since, why = m.why(var)
                    c = next(c for c in m.concepts if c.var == var)
                    open_[var] = dict(
                        var=var, seen=seen, model=m.s[var], at=t, why=why,
                        model_since=since, until=None,
                        reads={r: m.s[r] for r in c.reads if r != "active"},
                        quiet=round(t - m.s["active"], 1))
    broken.extend(open_.values())
    judge.last = m
    return sorted(broken, key=lambda b: b["at"])


def hidden(m, var):
    """The user cannot see this variable just now, so nothing is expected
    of it: everything but sleep itself while asleep, and which window has
    the keyboard while the lock is in front of them all, or while the
    screen dims for WARN seconds to say that the lock is coming (the next
    key belongs to that warning, not to a window)."""
    if m.s["asleep"]:
        return var != "asleep"
    if var != "focus":
        return False
    lock = next(c for c in m.concepts if c.var == "locked")
    due = lock.at(View(m.s, lock))
    return m.s["locked"] or (due is not None and m.now >= due[0] - m.s["WARN"])


def same(model, seen):
    if isinstance(model, tuple):
        return sorted(model) == sorted(seen)
    return model == seen


def settling(m, var, t):
    """The model changed this variable so recently that the real session
    may still be on its way. Focus is also given time to come back from
    behind the lock or the warning."""
    for when, v, _old, new, _why, _cause in reversed(m.log):
        if v == var or (var == "focus" and v in ("locked", "active")):
            return t - when <= settle(v, new)
    return False


def reasons(m):
    """The changes a machine went through, as (variable, reason) with the
    numbers taken out, so that runs with different knobs compare."""
    return {(var, re.sub(r"\d+", "N", why)) for _t, var, _o, _n, why, cause in m.log
            if cause != "look"}


def say(broken, t0):
    lines = []
    for b in broken:
        length = "to the end of the trace" if b["until"] is None else f"for {b['until'] - b['at']:.0f} s"
        since = "" if b["model_since"] is None else f" since +{b['model_since'] - t0:.0f} s"
        reads = " ".join(f"{k}={v}" for k, v in b["reads"].items())
        lines.append(
            f"BROKEN {b['var']}: seen {b['seen']} at +{b['at'] - t0:.0f} s {length}; "
            f"the model has {b['model']}{since} ({b['why']}); "
            f"quiet {b['quiet']} s, {reads}")
    return lines


# --- the model against the promises it should imply ----------------------------

def left_alone(m, seconds):
    """A copy of the machine after that long with nothing happening."""
    later = copy.deepcopy(m)
    later.advance(m.now + seconds)
    return later


def promises(m, event, seen_log):
    """The promises that must hold of every state the machine can reach.
    Yields the name of each one that does not."""
    s = m.s
    if event == "wake" and not s["locked"]:
        yield "a session wakes locked"
    if not s["asleep"]:
        if not s["lit"] and s["BLANK"] > 0 and m.now - s["active"] < s["BLANK"]:
            yield "the screen is not dark while the user was there less than BLANK ago"
        if s["locked"] and s["BLANK"] > 0 and left_alone(m, s["BLANK"]).s["lit"]:
            yield "a locked session goes dark within BLANK of being left alone"
        if s["LOCK"] > 0 and not s["inhibit"] and not left_alone(m, s["LOCK"]).s["locked"]:
            yield "a session left alone for LOCK is locked, unless something is being watched"
        quiet = not s["playing"] and not s["inhibit"]
        if s["SUSPEND"] > 0 and quiet and not left_alone(m, s["SUSPEND"]).s["asleep"]:
            yield "a quiet session left alone for SUSPEND is asleep"
    focus, windows = s["focus"], s["windows"]
    on_open = focus <= set(windows) and len(focus) > 1 if isinstance(focus, Some) else focus in windows
    if not on_open and (windows or focus is not None):
        yield "the keyboard is in an open window whenever one is open"
    for _t, var, old, new, _why, cause in m.log[seen_log:]:
        verb = cause.partition(" ")[0]
        if var == "locked" and old and not new and cause != "auth":
            yield "only the password unlocks"
        if var == "lit" and not new and cause != "time":
            yield "the screen goes dark only by being left alone"
        if var == "asleep" and not new and cause != "wake":
            yield "only the user wakes it"
        if var == "windows" and verb not in ("open", "close"):
            yield "a window opens or closes only when the user opens or closes it"
        if var == "focus" and verb not in WINDOW_ACTS:
            yield "the keyboard moves only when the user opens, chooses or closes a window"
        if var in ("bar", "wallpaper", "responds"):
            yield "the bar, the wallpaper and the session's answering never go away"


def explore(depth=5):
    """Every state within depth steps, as (machine, path, knobs, where its
    last step began in its log). Windows and focus read nothing of lock,
    screen and sleep and are read by none of them, so the two groups are
    explored apart: the first with its own acts over four orders of the
    knobs, the second with the window acts and enough of the first's to
    lock, unlock, blank and sleep around them."""
    session = list(ACTS) + list(FACTS) + [1, 4, 10]
    windows = [f"{verb} {w}" for verb in WINDOW_ACTS for w in ("w1", "w2", "w3")]
    windows += ["lock", "auth", "input", "sleep", "wake", 4]
    runs = [(k, session, depth) for k in (
        dict(LOCK=3, BLANK=6, SUSPEND=9), dict(LOCK=6, BLANK=3, SUSPEND=0),
        dict(LOCK=0, BLANK=3, SUSPEND=0), dict(LOCK=3, BLANK=0, SUSPEND=6))]
    runs.append((dict(LOCK=3, BLANK=6, SUSPEND=9), windows, depth))
    for knobs, steps, depth in runs:
        stack = [(Machine(knobs), (), 0)]
        while stack:
            m, path, seen_log = stack.pop()
            yield m, path, knobs, seen_log
            if len(path) == depth:
                continue
            for step in steps:
                n = copy.deepcopy(m)
                if isinstance(step, str):
                    if not n.event(step, n.now):
                        continue
                else:
                    n.advance(n.now + step)
                stack.append((n, path + (step,), len(m.log)))


def universe():
    """Every (variable, reason) the model can go through, and every
    (cause, variable) pair: the filled cells of acts against variables."""
    why, cells = set(), {}
    for m, _path, _knobs, seen_log in explore():
        why |= reasons(m)
        for _t, var, _old, _new, reason, cause in m.log[seen_log:]:
            cells.setdefault((cause.partition(" ")[0], var), set()).add(re.sub(r"\d+", "N", reason))
    return why, cells


def matrix():
    _why, cells = universe()
    causes = sorted({c for c, _ in cells}, key=lambda c: (c == "time", c))
    cols = [v for v in ("active",) + JUDGED]
    print("what can change what (rows: what happened; columns: what changed)\n")
    print(" " * 10 + "".join(f"{v:>10}" for v in cols))
    for c in causes:
        print(f"{c:<10}" + "".join(f"{'x' if (c, v) in cells else '.':>10}" for v in cols))
    print("\nand for which reasons:")
    for (c, v), rs in sorted(cells.items(), key=lambda x: (x[0][1], x[0][0])):
        print(f"  {v:<9} on {c:<9} {'; '.join(sorted(rs))}")
    never = [e for e in list(ACTS) + list(FACTS) + list(WINDOW_ACTS) if e not in causes]
    print(f"\nchange nothing by themselves: {', '.join(never) or 'none'}")
    print(f"{len(cells)} of {len(causes) * len(cols)} cells filled")


def check(depth=5):
    failures = {}
    count = 0
    if True:
        for m, path, knobs, seen_log in explore(depth):
            count += 1
            for name in promises(m, path[-1] if path else None, seen_log):
                failures.setdefault(name, (knobs, path))
    print(f"{count} states reached in {depth} steps")
    for name, (knobs, path) in failures.items():
        print(f"DOES NOT FOLLOW: {name}\n    {knobs}\n    after {' , '.join(map(str, path))}")
    if not failures:
        print("every promise follows from the model")
    return not failures


# --- the judge against systems made wrong on purpose ---------------------------

class HeldBehindTheLock(Outputs):
    """Last night's desktop: a held screen counts behind the lock too."""

    def at(self, s):
        if s.lit and not s.asleep and not s.inhibit and s.BLANK > 0:
            return s.active + s.BLANK, False, "idle"


class WakesOpen(Lock):
    """A session that does not lock before sleep."""

    def on(self, s, event, t):
        if event != "asleep=True":
            return super().on(s, event, t)


class NeverSleepsIdle(Sleep):
    def at(self, s):
        return None


class UnlockMovesTheKeyboard(Focus):
    """A desktop that hands the keyboard to the newest window at unlock."""
    reads = ("windows", "locked")

    def on(self, s, event, t):
        if event == "locked=False" and s.windows:
            return s.windows[-1], "unlocked"
        return super().on(s, event, t)


class LaunchLost(Windows):
    """A desktop where a launch now and then shows nothing."""

    def on(self, s, event, t):
        if event != "open w2":
            return super().on(s, event, t)


class BarDiesAtLock(Always):
    reads = ("locked",)

    def on(self, s, event, t):
        if event == "locked=True":
            return False, "the bar's client died"


def stand_in(concepts, script, knobs):
    """The trace a system built from these concepts would leave: the
    scripted events, and what it shows once a second."""
    m = Machine(knobs, 0.0, concepts)
    trace = [dict(t=0.0, knobs=knobs)]
    t = 0.0
    for step in script:
        if isinstance(step, str):
            m.event(step, t)
            trace.append(dict(t=t, event=step))
            continue
        for _ in range(step):
            t += 1.0
            m.advance(t)
            trace.append(dict(t=t, see={v: m.s[v] for v in JUDGED}))
    return trace


def swap(replacement):
    return tuple(replacement if replacement.var == c.var else c for c in CONCEPTS)


def selftest():
    knobs = dict(LOCK=300, BLANK=600, SUSPEND=0)
    night = ["inhibit+", 30, "lock", 900, "input", 5, "input", "auth", 60]
    desk = ["open w1", 5, "open w2", 20, "focus w1", 20, "lock", 30, "input", "auth", 30,
            "close w1", 30, "open w3", 30, "close w3", 30]
    cases = (
        ("the model's own behaviour", CONCEPTS, night, knobs, None),
        ("a video holds the screen behind the lock", swap(HeldBehindTheLock()), night, knobs, "lit"),
        ("no lock before sleep", swap(WakesOpen()), [20, "sleep", 60, "wake", 30], knobs, "locked"),
        ("never sleeps when left alone", swap(NeverSleepsIdle()), [200],
         dict(LOCK=30, BLANK=60, SUSPEND=120), "asleep"),
        ("the model's own behaviour, with windows", CONCEPTS, desk, knobs, None),
        ("unlocking moves the keyboard", swap(UnlockMovesTheKeyboard()), desk, knobs, "focus"),
        ("a launch shows nothing", swap(LaunchLost()), desk, knobs, "focus windows"),
        ("the bar dies at the lock", swap(BarDiesAtLock("bar")), desk, knobs, "bar"),
    )
    good = True
    for name, concepts, script, k, expect in cases:
        broken = judge(stand_in(concepts, script, k))
        found = sorted({b["var"] for b in broken})
        ok = found == (expect.split() if expect else [])
        good &= ok
        print(f"[{'ok' if ok else 'WRONG'}] {name}: {', '.join(found) or 'nothing broken'}")
        for line in say(broken, 0.0):
            print("    " + line)
    return good


# --- a random walk for the test guest ------------------------------------------

def walk(seed, n, knobs):
    """N actions a person could take, chosen with the model's own idea of
    where the session is, so that the password is typed at a lock."""
    rng = random.Random(seed)
    m = Machine(knobs)
    t = 0.0
    out = []
    opened = 0
    while len(out) < n:
        m.advance(t)
        locked, held, windows = m.s["locked"], m.s["inhibit"], m.s["windows"]
        choices = ["wait"] * 4 + ["key"] + ["inhibit off" if held else "inhibit on"] * 2
        choices += ["unlock"] * 3 if locked else ["lock"] * 2
        if not locked:
            choices += ["open"] * (2 if len(windows) < 4 else 0)
            choices += ["close", "focus"] if windows else []
        act = rng.choice(choices)
        if act in WINDOW_ACTS:
            opened += act == "open"
            name = f"w{opened}" if act == "open" else rng.choice(windows)
            m.event("input", t)
            m.event(f"{act} {name}", t + 1)
            out.append(f"{act} {name}")
            t += 3
            continue
        if act == "wait":
            seconds = rng.choice((8, 20, 40, 70))
            out.append(f"wait {seconds}")
            t += seconds
        elif act == "key":
            m.event("input", t)
            out.append("key")
            t += 1
        elif act == "lock":
            m.event("lock", t)
            out.append("lock")
            t += 1
        elif act == "unlock":
            m.event("input", t)
            m.event("auth", t + 5)
            out.append("unlock")
            t += 6
        else:
            m.event("inhibit-" if held else "inhibit+", t)
            out.append(act)
            t += 2
    return out, m


def widest_walk(seeds, n, knobs):
    """Of the walks from these seeds, the one that takes the model
    through the most of what it can go through."""
    return max((walk(seed, n, knobs) for seed in seeds), key=lambda w: len(reasons(w[1])))


def main(argv):
    if argv[1:2] == ["check"]:
        return 0 if check() else 1
    if argv[1:2] == ["matrix"]:
        matrix()
        return 0
    if argv[1:2] == ["selftest"]:
        return 0 if selftest() else 1
    if argv[1:2] == ["walk"]:
        knobs = dict(LOCK=int(argv[4]), BLANK=int(argv[5]), SUSPEND=0)
        first = int(argv[2])
        print("\n".join(widest_walk(range(first, first + 200), int(argv[3]), knobs)[0]))
        return 0
    if argv[1:2] == ["judge"]:
        bad, went = 0, set()
        for path in argv[2:]:
            with open(path) as f:
                trace = [json.loads(line) for line in f if line.strip()]
            trace.sort(key=lambda e: e["t"])
            broken = judge(trace)
            went |= reasons(judge.last)
            seen = sum(1 for e in trace if "see" in e)
            events = [e for e in trace if "event" in e]
            print(f"{path}: {len(events)} events, {seen} observations over "
                  f"{trace[-1]['t'] - trace[0]['t']:.0f} s")
            for line in say(broken, trace[0]["t"]):
                print("  " + line)
            if not broken:
                print("  nothing broken")
            bad += len(broken)
        can, _cells = universe()
        print(f"\nexercised {len(went & can)} of the {len(can)} changes the model can go through; never driven:")
        for var, why in sorted(can - went):
            print(f"  {var}: {why}")
        return 1 if bad else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
