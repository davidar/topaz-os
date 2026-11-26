#!/usr/bin/env bash
# Walk the running test guest through a list of actions and record what
# happened, for tests/model/session.py to judge:
#
#   tests/model/session.py walk 1 28 30 45 > actions
#   TOPAZ_TEST_SESSION=topaz-niri bash tests/model/walk.sh actions trace 30 45
#   tests/model/session.py judge trace
#
# The actions are a person's (wait N, key, lock, unlock, inhibit on|off,
# open|close|focus NAME for a window). The trace has one JSON object a
# line: each act as an event when it was done, and about once a second
# what the guest's own witnesses say (tests/model/guest.py). Windows are
# opened, chosen and closed through the compositor's IPC with a key
# pressed first, as a person's hand would be on the keyboard; the path
# from a key binding to the compositor is not walked. The idle stages run at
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

guest=/tmp/topaz-model-guest.py
tssh "cat > $guest" < "$TESTS_DIR/model/guest.py" || exit 1
tssh "cat > /tmp/topaz-model-window.py" < "$TESTS_DIR/model/window.py" || exit 1
observe() {
    local seen
    while :; do
        seen=$(tssh "python3 -I $guest see $sid") || seen=""
        [[ "$seen" == "{"*"}" ]] && printf '{"t": %s, "see": %s}\n' "$(now)" "$seen" >> "$trace"
        sleep 0.5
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
printf '{"t": %s, "knobs": {"LOCK": %s, "WARN": %s, "BLANK": %s, "SUSPEND": 0}}\n' \
    "$(now)" "$lock" "$warn" "$blank" > "$trace"
observe &
observer=$!

# The actions come in on their own descriptor: ssh would read them from
# standard input otherwise.
while read -r act arg <&3; do
    # A person does one thing at a time: a second between acts, as the
    # walk was planned.
    [ "$act" = wait ] || sleep 1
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
    open)
        press_key shift
        event input
        event "open $arg"
        tssh "systemd-run --user --quiet --collect --unit topaz-model-walk-$arg python3 -I /tmp/topaz-model-window.py $arg"
        sleep 1
        ;;
    close | focus)
        press_key shift
        event input
        event "$act $arg"
        tssh "python3 -I $guest $act $arg"
        sleep 1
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

# Leave the guest as found: no holder, no windows, unlocked, the shipped
# idle stages.
sleep 15
kill "$observer"
tssh "systemctl --user stop $holder.service 'topaz-model-walk-w*.service' 2>/dev/null
      rm -f $knobs /tmp/$holder.py $guest /tmp/topaz-model-window.py; systemctl --user restart topaz-idle.service"
if [ "$(tssh loginctl show-session "$sid" -p LockedHint --value)" = yes ]; then
    press_key shift
    sleep 2
    type_keys "$TEST_PASSWORD" && press_enter
fi
echo "trace: $trace"
