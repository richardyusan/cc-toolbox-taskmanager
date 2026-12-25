#!/data/data/com.termux/files/usr/bin/bash
# Task Manager (Termux:GUI). One window only; PATH is written in full because widgets often start with an empty environment.
export PREFIX=/data/data/com.termux/files/usr
export HOME=/data/data/com.termux/files/home
D="$HOME/bin/taskmanager"
export PATH="$D/shim:$PREFIX/bin:/system/bin"
export TMPDIR="$PREFIX/tmp"
LOG="$HOME/.cache/cc-taskmanager/log.txt"
mkdir -p "${LOG%/*}"
echo "== $(date '+%F %T') start (pid $$)" > "$LOG"
pkill -f 'bin/taskmanager/taskmanager.py' >> "$LOG" 2>&1
exec "$PREFIX/bin/python" "$D/taskmanager.py" >> "$LOG" 2>&1
