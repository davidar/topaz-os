#!/usr/bin/env bash
# Walk the running test guest through a list of actions and record what
# happened, for tests/model/session.py to judge:
#
#   tests/model/session.py walk 1 28 30 45 > actions
#   TOPAZ_TEST_SESSION=topaz-niri bash tests/model/walk.sh actions trace 30 45
#   tests/model/session.py judge trace
#
# The actions are a person's (wait N, key, lock, unlock, inhibit on|off).
# The trace has one JSON object a line: each act as an event when it was
# done, and once a second what the guest's own witnesses say (logind's
# LockedHint, the kernel's connector state). The idle stages run at
# LOCK and BLANK seconds through the test user's session.conf, removed
# again at the end.
set -uo pipefail

TESTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../lib.sh disable=SC1091
source "$TESTS_DIR/lib.sh"

actions=$1 trace=$2 lock=$3 blank=$4
warn=10
knobs=/home/tester/.config/topaz/session.conf
holder=topaz-model-walk-inhibit

wait_ssh 420 || exit 1
wait_user_graphical 180 || exit 1
wait_session_painted || exit 1
set_test_password || exit 1
sid=$(seat0_session)

now() { date +%s.%3N; }
event() {
    printf '{"t": %s, "event": "%s"}\n' "$(now)" "$1" >> "$trace"
    echo "+$(($(date +%s) - start)) s  $1"
}

# One line from the guest: LockedHint (yes/no), then lit or dark by the
# kernel's account of the connectors.
witness() {
    tssh "loginctl show-session $sid -p LockedHint --value
          for c in /sys/class/drm/card*-*; do
              [ \"\$(cat \$c/status)\" = connected ] && [ \"\$(cat \$c/enabled)\" = enabled ] &&
                  [ \"\$(cat \$c/dpms)\" = On ] && echo lit && exit 0
          done; echo dark" | tr '\n' ' '
}
observe() {
    local seen locked lit
    while :; do
        seen=$(witness) || seen=""
        read -r locked lit <<< "$seen"
        if [[ "$locked" =~ ^(yes|no)$ && "$lit" =~ ^(lit|dark)$ ]]; then
            [ "$locked" = yes ] && locked=true || locked=false
            [ "$lit" = lit ] && lit=true || lit=false
            printf '{"t": %s, "see": {"locked": %s, "lit": %s}}\n' "$(now)" "$locked" "$lit" >> "$trace"
        fi
        sleep 0.7
    done
}

tssh "cat > /tmp/$holder.py" << 'EOF'
import time
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.call_sync("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
              "org.freedesktop.ScreenSaver", "Inhibit",
              GLib.Variant("(ss)", ("model-walk", "something is being watched")),
              None, Gio.DBusCallFlags.NONE, 2000, None)
while True:
    time.sleep(3600)
EOF

tssh "mkdir -p $(dirname $knobs) && printf 'TOPAZ_IDLE_LOCK=%s\\nTOPAZ_IDLE_WARN=%s\\nTOPAZ_IDLE_BLANK=%s\\nTOPAZ_IDLE_SUSPEND=0\\n' $lock $warn $blank > $knobs &&
      systemctl --user restart topaz-idle.service" || exit 1
sleep 1
press_key shift
start=$(date +%s)
printf '{"t": %s, "knobs": {"LOCK": %s, "BLANK": %s, "SUSPEND": 0}}\n' "$(now)" "$lock" "$blank" > "$trace"
observe &
observer=$!

# The actions come in on their own descriptor: ssh would read them from
# standard input otherwise.
while read -r act arg <&3; do
    case "$act" in
    wait)
        sleep "$arg"
        ;;
    key)
        press_key shift
        event input
        ;;
    lock)
        tssh loginctl lock-session "$sid"
        event lock
        ;;
    unlock)
        # The first key lights the output and brings the prompt up; the
        # password follows.
        press_key shift
        event input
        sleep 2
        type_keys "$TEST_PASSWORD"
        event input
        press_enter
        event auth
        ;;
    inhibit)
        if [ "$arg" = on ]; then
            tssh "systemd-run --user --quiet --unit $holder python3 /tmp/$holder.py"
            sleep 1
            event inhibit+
        else
            tssh "systemctl --user stop $holder.service"
            event inhibit-
        fi
        ;;
    esac
done 3< "$actions"

# Leave the guest as found: no holder, unlocked, the shipped idle stages.
sleep 15
kill "$observer"
tssh "systemctl --user stop $holder.service 2>/dev/null; rm -f $knobs /tmp/$holder.py; systemctl --user restart topaz-idle.service"
if [ "$(tssh loginctl show-session "$sid" -p LockedHint --value)" = yes ]; then
    press_key shift
    sleep 2
    type_keys "$TEST_PASSWORD" && press_enter
fi
echo "trace: $trace"
