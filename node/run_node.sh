#!/bin/bash
# Node server control, run INSIDE Debian on the phone.
#   serve  : run the server in the foreground (keeps this proot session alive)
#   stop   : stop it          status : is it running?
#
# proot-distro kills every process when its login session ends, so the server must
# be the session's own foreground process, detached on the Termux side. Use the
# laptop helper, which does that:  bash scripts/phone_node.sh start|stop|status|log
#
# Tracks the server by PID file; never pkill by pattern (it matches its own shell).
set -u
PIDF=/root/edgeai/server.pid
running() { [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; }

case "${1:-status}" in
  serve)
    if running; then echo "already running (pid $(cat $PIDF))"; exit 0; fi
    cd /root/edgeai
    echo $$ >"$PIDF"                       # exec keeps this PID for python
    export NODE_NAME="${NODE_NAME:-edge1}" THREADS="${THREADS:-2}" MODELS_DIR="${MODELS_DIR:-/root/models}"
    exec /root/edge/bin/python -m uvicorn node.server:app --host 0.0.0.0 --port "${PORT:-8000}" ;;
  stop)
    if running; then kill "$(cat $PIDF)"; echo stopped; else echo "not running"; fi
    rm -f "$PIDF" ;;
  status)
    if running; then echo "running (pid $(cat $PIDF))"; else echo "not running"; fi ;;
  *) echo "usage: $0 serve|stop|status"; exit 2 ;;
esac
