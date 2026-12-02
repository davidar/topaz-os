#!/usr/bin/env bash
# Suite: the machine sleeps when it should, with a program asking for the
# screen behind the lock. niri blocks sleep for such a program
# (tests/suites/locked-idle.sh), and two things must hold around that
# block: a closed lid suspends regardless, or a laptop would go into a
# bag awake, and once the program is done the idle stage's unit
# (topaz-idle-suspend.service) puts the machine to sleep. Both are let
# happen here: the guest gets a lid (tests/model/lid.py), sleeps to idle,
# and is woken by its power button.
# What is asked afterwards is asked of logind and the kernel's log only.
# One sleep to a boot, and run it last: this guest's display does not
# survive a resume. A commit left pending on the virtio-gpu device stalls
# every mode set after it, and a second suspend hangs before it freezes
# anything, at the kernel's switch to its own console, with logind
# waiting in that mode set and so answering no login. That is the
# hypervisor's display, not the session's, so the guest is reset between
# the two sleeps.
# topaz-niri only: the idle unit is gated on that session.
set -uo pipefail

TESTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../lib.sh disable=SC1091
source "$TESTS_DIR/lib.sh"

echo "waiting for ssh..."
wait_ssh 420 || exit 1
wait_user_graphical 180 || exit 1
wait_session_painted || exit 1
check "test password set" set_test_password
t0=$(tssh date +%s)
sid=$(seat0_session)
hold=topaz-sleep-hold lid=topaz-sleep-lid

blocked() { tssh "systemd-inhibit --list --no-legend --no-pager" | grep -Eq '^niri .* sleep .* block *$'; }
not_blocked() { ! blocked; }
is_locked() { [ "$(tssh loginctl show-session "$sid" -p LockedHint --value)" = yes ]; }
not_locked() { [ "$(tssh loginctl show-session "$sid" -p LockedHint --value)" = no ]; }
# Asleep, the guest answers nothing. Its power button is pressed only
# then: awake, it would be an order. A guest that answers nothing may
# also be stuck, so what counts afterwards is the kernel's own word that
# it went all the way down and came back.
asleep() { ! tssh true; }
awake() { tssh true; }
wake() { asleep && qmp system_powerdown > /dev/null; }
sleeps_since() { tssh "journalctl -b -k --since @$1 --no-pager | grep -c 'PM: suspend exit'"; }
# To idle, not S3: a resume from S3 never comes back in QEMU here.
to_idle() { tssh "echo s2idle | sudo tee /sys/power/mem_sleep > /dev/null"; }

to_idle
tssh "cat > /tmp/$lid.py" < "$TESTS_DIR/model/lid.py"
tssh "cat > /tmp/$hold.py" < "$TESTS_DIR/model/hold.py"

check "not locked before the test" not_locked
tssh "systemd-run --user --quiet --unit $hold python3 /tmp/$hold.py"
tssh loginctl lock-session "$sid"
check "locked" wait_for 10 is_locked
check "behind the lock, niri blocks sleep for what holds the screen" wait_for 10 blocked

# The lid closes three seconds on and opens when the guest is awake
# again.
t1=$(tssh date +%s)
tssh "sudo systemd-run --quiet --unit $lid bash -c '(sleep 3; echo close; sleep 20; echo open; sleep 3) | python3 -I /tmp/$lid.py'"
check "the lid closes and the guest sleeps, whatever blocks sleep" wait_for 30 asleep
wake
check "awake again" wait_for 30 awake
check "it slept and woke once" [ "$(sleeps_since "$t1")" = 1 ]
check "still locked after the sleep" is_locked
check "and niri still blocks sleep" blocked
tssh "systemctl --user stop $hold.service"
check "the block goes when the program is done" wait_for 10 not_blocked
check_not "no coredumps before the reset" \
    tssh coredumpctl -q --no-pager list --since "@$t0"

# A new boot for the second sleep; this one's journal is kept first.
tssh sudo journalctl -b --no-pager -o short-monotonic > "$RUN_ART/journal-system-first-sleep.log" 2>&1
tssh sync
qmp system_reset > /dev/null
sleep 10
check "the guest is back after its reset" wait_ssh 420
wait_user_graphical 180 || exit 1
wait_session_painted || exit 1
sid=$(seat0_session)
to_idle

# Nothing asks for the screen now. The idle stage's unit, started as
# swayidle would start it, but a moment later: the guest must not fall
# asleep with this ssh still open.
check "nothing blocks sleep" not_blocked
t2=$(tssh date +%s)
tssh "systemd-run --user --quiet --unit $lid-idle bash -c 'sleep 3; systemctl --user start --no-block topaz-idle-suspend.service'"
check "the idle suspend sleeps once nothing blocks it" wait_for 30 asleep
wake
check "awake again" wait_for 30 awake
check "it slept and woke once" [ "$(sleeps_since "$t2")" = 1 ]

check_not "no coredumps after the reset" \
    tssh coredumpctl -q --no-pager list --since "@$t2"

suite_verdict sleep
