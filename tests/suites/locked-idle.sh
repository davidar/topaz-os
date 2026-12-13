#!/usr/bin/env bash
# Suite: a locked screen goes dark on schedule and stays dark, and what
# asked for it to stay on keeps the machine awake all the same.
# A program that asks for the screen to be kept on (a video in a browser
# tab, through org.freedesktop.ScreenSaver) is not being watched once the
# session is locked. Two ways that used to go wrong are walked: locking
# while such a request is held, when the screen never blanked, and a
# request made behind the lock after the screen had blanked, which
# turned it back on. The walk is tests/model/walk.sh's, and the verdict
# is the model's (tests/model/session.py): what the guest's own witnesses
# saw, against what the session's user expects of it.
# The program may be a call or a film's sound, so behind the lock niri
# blocks sleep for it through logind, and the idle suspend waits: the
# second half asks logind, without ever letting the guest sleep.
# topaz-niri only: the idle unit is gated on that session.
set -uo pipefail

TESTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../lib.sh disable=SC1091
source "$TESTS_DIR/lib.sh"

echo "waiting for ssh..."
wait_ssh 420 || exit 1
t0=$(tssh date +%s)

# The idle lock is put out of the way (300 s); the screen blanks 20 s
# after the user was last there.
blank=20
mkdir -p "$RUN_ART"
actions=$RUN_ART/locked-idle.actions trace=$RUN_ART/locked-idle.trace
rm -f "$trace"
cat > "$actions" << EOF
key
inhibit on
wait 5
lock
wait $((blank + 15))
inhibit off
wait 5
inhibit on
wait 15
inhibit off
wait 5
unlock
EOF

bash "$TESTS_DIR/model/walk.sh" "$actions" "$trace" 300 "$blank"
walked=$?
check "the walk ran to its end" [ "$walked" -eq 0 ]
verdict=$(python3 -I "$TESTS_DIR/model/session.py" judge "$trace" 2>&1)
judged=$?
echo "$verdict" | sed -n '/never driven/q; p'
check "the session did what its user expects of it" [ "$judged" -eq 0 ]
# The model would also pass a screen that never changed while nothing was
# asked of it, so the walk is held to having shown both edges.
saw() { grep -q "\"see\": {[^}]*$1" "$trace"; }
check "the locked screen was seen dark" saw '"locked": true, "lit": false'
check "the screen was seen lit again after the unlock" \
    bash -c 'tail -n 5 "$1" | grep -q "\"locked\": false, \"lit\": true"' _ "$trace"

# The other half: what holds the screen holds off sleep behind the lock.
sid=$(seat0_session)
hold=topaz-locked-idle-hold
# niri's block on sleep, as logind lists it.
blocked() { tssh "systemd-inhibit --list --no-legend --no-pager" | grep -Eq '^niri .* sleep .* block *$'; }
not_blocked() { ! blocked; }
is_locked() { [ "$(tssh loginctl show-session "$sid" -p LockedHint --value)" = yes ]; }
not_locked() { ! is_locked; }
waits() { tssh "journalctl --user -u topaz-idle-suspend.service --since @$t1 2>/dev/null | grep -q 'not suspending yet'"; }
tssh "cat > /tmp/$hold.py" < "$TESTS_DIR/model/hold.py"
tssh "systemd-run --user --quiet --unit $hold python3 /tmp/$hold.py"
sleep 3
check_not "held in an open session: nothing blocks sleep (the idle timers stand still instead)" blocked
tssh loginctl lock-session "$sid"
check "locked" wait_for 10 is_locked
check "behind the lock, niri blocks sleep for what holds the screen" wait_for 10 blocked
if blocked; then
    t1=$(tssh date +%s)
    check_not "logind refuses a suspend meanwhile" tssh systemctl suspend --check-inhibitors=yes
    # The idle stage's unit, started as swayidle would start it.
    tssh systemctl --user start topaz-idle-suspend.service
    check "the idle suspend waits, and says why" wait_for 10 waits
    check "the idle suspend is still waiting" units_active topaz-idle-suspend.service
    tssh systemctl --user stop topaz-idle-suspend.service
else
    check "logind refuses a suspend meanwhile (not reached: nothing blocks sleep)" false
fi
tssh "systemctl --user stop $hold.service; rm -f /tmp/$hold.py"
check "the block goes when the program is done" wait_for 10 not_blocked
press_key shift
sleep 2
type_keys "$TEST_PASSWORD" && press_enter
check "unlocked within 10 s of the password" wait_for 10 not_locked

check_not "no coredumps during the suite" \
    tssh coredumpctl -q --no-pager list --since "@$t0"

suite_verdict locked-idle
