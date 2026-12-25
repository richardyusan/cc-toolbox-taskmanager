#!/data/data/com.termux/files/usr/bin/bash
#   bash demo/run.sh [light]
# Opens Task Manager with invented apps and numbers. No root needed; your own settings and log are not touched.
cd "$(dirname "$(readlink -f "$0")")"
export PREFIX=/data/data/com.termux/files/usr
export TM_HOME="$PREFIX/tmp/taskmanager-demo" TM_COLLECTOR="$PWD/collector.py"
export TM_APP="$PWD/../termux/bin/taskmanager"
[ -d "$TM_APP" ] || TM_APP=$HOME/bin/taskmanager
export PATH="$TM_APP/shim:$PREFIX/bin:/system/bin"
rm -rf "$TM_HOME"; mkdir -p "$TM_HOME/.config" "$TM_HOME/.cache/cc-taskmanager"
[ "${1:-}" = light ] && T=terang || T=gelap
echo "{\"root\": true, \"tema\": \"$T\"}" > "$TM_HOME/.config/cc-taskmanager.json"
python "$TM_COLLECTOR" --journal "$TM_HOME/.cache/cc-taskmanager/journal.json"
exec python "$TM_APP/taskmanager.py"
