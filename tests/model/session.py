#!/usr/bin/python3 -I
"""The session as its user understands it: lock, screen and sleep.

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
  session.py selftest         the judge against systems made wrong on purpose
  session.py walk SEED N      N random actions for tests/model/walk.sh
  session.py judge TRACE      what a recorded trace broke
"""
import copy
import json
import random
import sys

# Seconds a change may take to show in the real session before the old
# value counts as wrong: (variable, new value) -> seconds.
SETTLE = {
    ("locked", True): 5, ("locked", False): 10,
    ("lit", False): 10, ("lit", True): 5,
    ("asleep", True): 30, ("asleep", False): 20,
}

# What happens to the session from outside it. The first five are the
# user's own acts; the rest are facts about what programs are doing.
ACTS = ("input", "lock", "auth", "sleep", "wake")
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


class Concept:
    var = None      # the variable this concept owns
    reads = ()      # the only other variables it may depend on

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

    def on(self, s, event, t):
        if event == "lock":
            return True, "asked to lock"
        if event == "asleep=True":
            return True, "going to sleep"
        if event == "auth" and s.locked:
            return False, "the password was accepted"

    def at(self, s):
        watched = s.inhibit and s.lit
        if not s.locked and not s.asleep and not watched and s.LOCK > 0:
            return s.active + s.LOCK, True, f"left alone for {s.LOCK} s"


class Outputs(Concept):
    """Lit while the user is there, dark BLANK seconds after they were
    last there. Any input lights it again."""
    var = "lit"
    reads = ("active", "locked", "inhibit", "asleep", "BLANK")

    def on(self, s, event, t):
        if event in USER:
            return True, "the user did something"

    def at(self, s):
        watched = s.inhibit and not s.locked
        if s.lit and not s.asleep and not watched and s.BLANK > 0:
            return s.active + s.BLANK, False, f"nobody there for {s.BLANK} s"


class Sleep(Concept):
    """Asleep when asked, or when left alone for SUSPEND seconds with
    nothing watched and nothing audible. Awake again only when asked."""
    var = "asleep"
    reads = ("active", "locked", "lit", "inhibit", "playing", "SUSPEND")

    def on(self, s, event, t):
        if event == "sleep":
            return True, "asked to sleep"
        if event == "wake":
            return False, "asked to wake"

    def at(self, s):
        watched = s.inhibit and not s.locked and s.lit
        if not s.asleep and not watched and not s.playing and s.SUSPEND > 0:
            return s.active + s.SUSPEND, True, f"left alone for {s.SUSPEND} s"


CONCEPTS = (Presence(), Lock(), Outputs(), Sleep())
JUDGED = ("locked", "lit", "asleep")


class Machine:
    def __init__(self, knobs, t0=0.0, concepts=CONCEPTS):
        self.concepts = concepts
        self.now = t0
        self.s = dict(LOCK=0, BLANK=0, SUSPEND=0)
        self.s.update(knobs)
        self.s.update(locked=False, lit=True, asleep=False,
                      inhibit=False, playing=False, active=t0)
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
                asleep = m.s["asleep"] and var != "asleep"
                if asleep or seen == m.s[var] or settling(m, var, t):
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
    return sorted(broken, key=lambda b: b["at"])


def settling(m, var, t):
    """The model changed this variable so recently that the real session
    may still be on its way."""
    for when, v, _old, new, _why, _cause in reversed(m.log):
        if v == var:
            return t - when <= SETTLE[(var, new)]
    return False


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
        quiet = not s["playing"] and not (s["inhibit"] and not s["locked"])
        if s["SUSPEND"] > 0 and quiet and not left_alone(m, s["SUSPEND"]).s["asleep"]:
            yield "a quiet session left alone for SUSPEND is asleep"
    for _t, var, old, new, _why, cause in m.log[seen_log:]:
        if var == "locked" and old and not new and cause != "auth":
            yield "only the password unlocks"
        if var == "lit" and not new and cause != "time":
            yield "the screen goes dark only by being left alone"
        if var == "asleep" and not new and cause != "wake":
            yield "only the user wakes it"


def check(depth=5):
    steps = list(ACTS) + list(FACTS) + [1, 4, 10]
    failures = {}
    count = 0
    for knobs in (dict(LOCK=3, BLANK=6, SUSPEND=9), dict(LOCK=6, BLANK=3, SUSPEND=0),
                  dict(LOCK=0, BLANK=3, SUSPEND=0), dict(LOCK=3, BLANK=0, SUSPEND=6)):
        stack = [(Machine(knobs), (), 0)]
        while stack:
            m, path, seen_log = stack.pop()
            count += 1
            for name in promises(m, path[-1] if path else None, seen_log):
                failures.setdefault(name, (knobs, path))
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
    return tuple(replacement if isinstance(replacement, type(c)) else c for c in CONCEPTS)


def selftest():
    knobs = dict(LOCK=300, BLANK=600, SUSPEND=0)
    night = ["inhibit+", 30, "lock", 900, "input", 5, "input", "auth", 60]
    cases = (
        ("the model's own behaviour", CONCEPTS, night, knobs, None),
        ("a video holds the screen behind the lock", swap(HeldBehindTheLock()), night, knobs, "lit"),
        ("no lock before sleep", swap(WakesOpen()), [20, "sleep", 60, "wake", 30], knobs, "locked"),
        ("never sleeps when left alone", swap(NeverSleepsIdle()), [200],
         dict(LOCK=30, BLANK=60, SUSPEND=120), "asleep"),
    )
    good = True
    for name, concepts, script, k, expect in cases:
        broken = judge(stand_in(concepts, script, k))
        found = sorted({b["var"] for b in broken})
        ok = found == ([expect] if expect else [])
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
    while len(out) < n:
        m.advance(t)
        locked, held = m.s["locked"], m.s["inhibit"]
        choices = ["wait"] * 4 + ["key"] + ["inhibit off" if held else "inhibit on"] * 2
        choices += ["unlock"] * 3 if locked else ["lock"] * 2
        act = rng.choice(choices)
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
    return out


def main(argv):
    if argv[1:2] == ["check"]:
        return 0 if check() else 1
    if argv[1:2] == ["selftest"]:
        return 0 if selftest() else 1
    if argv[1:2] == ["walk"]:
        knobs = dict(LOCK=int(argv[4]), BLANK=int(argv[5]), SUSPEND=0)
        print("\n".join(walk(int(argv[2]), int(argv[3]), knobs)))
        return 0
    if argv[1:2] == ["judge"]:
        with open(argv[2]) as f:
            trace = [json.loads(line) for line in f if line.strip()]
        trace.sort(key=lambda e: e["t"])
        broken = judge(trace)
        seen = sum(1 for e in trace if "see" in e)
        events = [e for e in trace if "event" in e]
        print(f"{len(events)} events, {seen} observations over {trace[-1]['t'] - trace[0]['t']:.0f} s")
        for line in say(broken, trace[0]["t"]):
            print(line)
        if not broken:
            print("nothing broken")
        return 1 if broken else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
