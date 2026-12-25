#!/bin/bash
# Installs Task Manager into Termux. Run it inside Termux, or as root from a chroot on the phone.
#   bash install.sh               install or update
#   bash install.sh --uninstall   remove it, including settings, cache and log
set -eu
cd "$(dirname "$(readlink -f "$0")")"
if [[ "${PREFIX:-}" == /data/data/com.termux/* ]]; then
  MODE=termux; T=$HOME
else
  [ "$(id -u)" = 0 ] || exec sudo -n bash "$(pwd)/install.sh" "$@" || { echo "Run this as root in the chroot, or inside Termux."; exit 1; }
  MODE=chroot; T=/proc/1/root/data/data/com.termux/files/home
  [ -d "$T" ] || { echo "The Termux folder is not visible from here. Run this inside Termux."; exit 1; }
  U=$(stat -c %u "$T"); L=$(ls -dZ "$T" | awk '{print $1}')
fi
D=$T/bin/taskmanager; TASK="$T/.shortcuts/tasks/Task Manager.sh"; ICON="$T/.shortcuts/icons/Task Manager.sh.png"

if [ "${1:-}" = --uninstall ]; then
  pkill -f 'bin/taskmanager/taskmanager.py' || true
  rm -rf "$D" "$T/.cache/cc-taskmanager"; rm -f "$TASK" "$ICON" "$T/.config/cc-taskmanager.json"
  echo "Task Manager was removed."; exit 0
fi

own() { [ $MODE = termux ] || { chown -R "$U:$U" "$@"; chcon -R "$L" "$@" 2>/dev/null || true; }; }
new=()
for d in bin .config .cache .shortcuts .shortcuts/tasks .shortcuts/icons; do
  [ -d "$T/$d" ] || { mkdir -p "$T/$d"; chmod 700 "$T/$d"; new+=("$T/$d"); }
done
mkdir -p "$D/shim"; rm -f "$D/ikon.png"
cp termux/bin/taskmanager/*.py termux/bin/taskmanager/icon.png "$D/"
cp termux/bin/taskmanager/shim/termux-am "$D/shim/"
cp "termux/shortcuts/tasks/Task Manager.sh" "$TASK"; cp "termux/shortcuts/icons/Task Manager.sh.png" "$ICON"
chmod 600 "$D"/*.py "$D/icon.png" "$ICON"; chmod 700 "$D" "$D/shim" "$D/shim/termux-am" "$TASK"
own "$D" "$TASK" "$ICON" ${new[@]+"${new[@]}"}

if [ $MODE = termux ]; then
  command -v python >/dev/null || pkg install -y python
  python -c 'import PIL' 2>/dev/null || pkg install -y python-pillow
  python -c 'import termuxgui' 2>/dev/null || pip install -q termuxgui
else
  S=$(ls -d /proc/1/root/data/data/com.termux/files/usr/lib/python3*/site-packages 2>/dev/null | tail -1)
  [ -d "$S/PIL" ] && [ -d "$S/termuxgui" ] || echo "Not complete yet: in Termux run  pkg install python python-pillow && pip install termuxgui"
fi
echo "Installed. Open it with the Termux:Widget shortcut \"Task Manager\"."
