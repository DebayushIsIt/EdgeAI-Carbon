#!/bin/bash
# Laptop-side control of the phone's XFCE desktop over VNC (TigerVNC display :1, port 5901).
#   bash scripts/phone_vnc.sh start | stop | status
# Run `python scripts/find_phone.py` first if the network changed.
#
# The phone's /root/startvnc.sh starts Xtigervnc in the background and exits, and
# proot-distro kills every process when its session ends. So `start` keeps a detached
# proot session alive for as long as Xtigervnc runs (process name is Xtigervnc, not Xvnc).
set -eu
cd "$(dirname "$0")/.."
IN_DEBIAN="proot-distro login debian --"
PORT=5901

host() { ssh -G phone 2>/dev/null | awk '/^hostname /{print $2}'; }
port_open() { timeout 3 bash -c "</dev/tcp/$(host)/$PORT" 2>/dev/null; }
vnc_running() { ssh -T -o BatchMode=yes phone "$IN_DEBIAN pgrep -x Xtigervnc" >/dev/null 2>&1; }

case "${1:-status}" in
  start)
    if vnc_running; then echo "already running: $(host):$PORT"; exit 0; fi
    ssh -T -o BatchMode=yes phone "termux-wake-lock; setsid nohup $IN_DEBIAN bash -c 'sh /root/startvnc.sh; sleep 3; while pgrep -x Xtigervnc >/dev/null; do sleep 30; done' >\$HOME/vnc_session.log 2>&1 </dev/null & sleep 1"
    for _ in $(seq 30); do
      if port_open; then echo "up: connect a VNC viewer to $(host):$PORT (display :1)"; exit 0; fi
      sleep 1
    done
    echo "not reachable after 30 s; log:"; ssh phone 'tail -20 $HOME/vnc_session.log'; exit 1 ;;
  stop)
    ssh -T -o BatchMode=yes phone "$IN_DEBIAN vncserver -kill :1" 2>&1 | tail -1 || true
    # release the wake lock only if the inference server doesn't still need it
    if ssh -T -o BatchMode=yes phone "$IN_DEBIAN bash /root/edgeai/node/run_node.sh status" 2>/dev/null | grep -q "^running"; then
      echo "node server still running: wake lock kept"
    else
      ssh -T -o BatchMode=yes phone termux-wake-unlock && echo "wake lock released"
    fi ;;
  status)
    if vnc_running; then
      port_open && echo "running: $(host):$PORT" || echo "Xtigervnc running but port $PORT not reachable from laptop"
    else
      echo "not running"
    fi ;;
  *) echo "usage: $0 start|stop|status"; exit 2 ;;
esac
