#!/bin/bash
# Runs on the emulator in GitHub Actions: installs the APK, uses every page, and tests the collector with and without root.
set -eu
APK=$1; P=io.github.richardyusan.taskmanager; OUT=${2:-smoke-out}; mkdir -p "$OUT"
LOG=/data/data/$P/files/home/.cache/cc-taskmanager/log.txt
shot() { adb exec-out screencap -p > "$OUT/$1.png"; }
gagal() { echo "FAILED: $1"; shot failed; adb shell cat $LOG || true; adb logcat -d > "$OUT/logcat.txt"; exit 1; }
adb root; sleep 3; adb wait-for-device
adb shell settings put global hide_error_dialogs 1          # the launcher of a slow emulator may hang; not our app
adb install -r "$APK"; adb logcat -c
adb shell am start -W -n $P/.MainActivity
for i in $(seq 90); do adb shell cat $LOG 2>/dev/null | grep -q "collector ready" && break; sleep 1; done
adb shell cat $LOG | grep -q "collector ready" || gagal "the collector did not start"
sleep 8; shot 1-apps
read -r W H < <(adb shell wm size | grep -oE '[0-9]+x[0-9]+' | tail -1 | tr x ' ')
adb shell input swipe $((W / 2)) $((H * 7 / 10)) $((W / 2)) $((H * 3 / 10)) 300; sleep 2; shot 2-scrolled
adb shell cmd uimode night yes; sleep 5; shot 3-dark
adb shell cmd uimode night no; sleep 4
adb shell settings put system accelerometer_rotation 0; adb shell settings put system user_rotation 1; sleep 6; shot 4-landscape
adb shell settings put system user_rotation 0; sleep 6; shot 5-portrait

echo "== collector as root"
D=/data/data/$P/files/tm; L=$(adb shell pm path $P | head -1 | sed 's/package://;s/\r//;s#/base.apk##')
S=$(adb shell ls "$L/lib" | head -1 | tr -d '\r')
CMD=$(python3 android/smoke/root_command.py "$D" "$L/lib/$S" "/data/data/$P/files/home")
echo "$CMD" > "$OUT/root-command.sh"; adb push "$OUT/root-command.sh" /data/local/tmp/tm-root.sh > /dev/null
adb shell "(echo '{\"id\":1,\"cmd\":\"sampel\",\"sistem\":true,\"kernel\":true}'; sleep 3; echo '{\"id\":2,\"cmd\":\"sampel\",\"sistem\":true,\"kernel\":true}'; sleep 6) | \
  sh /data/local/tmp/tm-root.sh" > "$OUT/root.txt"
python3 - "$OUT/root.txt" <<'P'
import json, sys
r = {d["id"]: d["r"] for d in map(json.loads, open(sys.argv[1], encoding="utf-8"))}
assert r[0]["root"], r[0]
assert "galat" not in r[2] and len(r[2]["grup"]) > 10, str(r[2])[:500]
print("root collector:", len(r[2]["grup"]), "groups,", r[2]["nproses"], "processes")
P

echo "== minimized, then closed by itself"
adb shell input keyevent HOME; sleep 13
adb shell cat $LOG | grep -q "collector stopped" || gagal "the collector still runs while minimized"
sleep 55
[ -z "$(adb shell pidof $P | tr -d '\r')" ] || gagal "the app did not close itself"
adb shell cat $LOG > "$OUT/log-1.txt"
adb shell am start -W -n $P/.MainActivity; sleep 12; shot 6-reopened
[ -n "$(adb shell pidof $P)" ] || gagal "the app does not open again"
adb shell input keyevent BACK; sleep 5; shot 7-back
adb shell cat $LOG > "$OUT/log-2.txt"
adb logcat -d > "$OUT/logcat.txt"
cat "$OUT"/log-*.txt
! grep -n "Traceback" "$OUT"/log-*.txt || gagal "Python error"
! grep -nE "FATAL EXCEPTION|ANR in $P" "$OUT/logcat.txt" || gagal "crash"
echo "SMOKE TEST PASSED"
