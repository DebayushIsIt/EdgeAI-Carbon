#!/bin/bash
# Laptop-side control of the phone's node server.
#   bash scripts/phone_node.sh deploy   # copy node/ to the phone (/root/edgeai)
#   bash scripts/phone_node.sh start    # THREADS=2 by default (fastest: SM7125 has 2 big cores); e.g. THREADS=4 bash ... start
#   bash scripts/phone_node.sh stop | status | log
# Run `python scripts/find_phone.py` first if the network changed.
set -eu
cd "$(dirname "$0")/.."
IN_DEBIAN="proot-distro login debian --"
CTL="bash /root/edgeai/node/run_node.sh"
THREADS="${THREADS:-2}"

case "${1:-status}" in
  deploy)
    tar cf - node/__init__.py node/server.py node/run_node.sh \
      | ssh -o BatchMode=yes phone "$IN_DEBIAN bash -c 'mkdir -p /root/edgeai && tar xf - -C /root/edgeai && sed -i \"s/\r\$//\" /root/edgeai/node/run_node.sh'"
    echo "deployed to phone:/root/edgeai" ;;
  start)
    # wake lock: stop Android sleeping the CPU; setsid+nohup: detach from this ssh session
    ssh -o BatchMode=yes phone "termux-wake-lock; setsid nohup $IN_DEBIAN env THREADS=$THREADS $CTL serve >\$HOME/edgeai_node.log 2>&1 </dev/null & sleep 1; echo launched"
    host=$(ssh -G phone | awk '/^hostname /{print $2}')
    for _ in $(seq 60); do
      if curl -s --max-time 2 "http://$host:8000/health" >/dev/null; then
        echo "up: http://$host:8000"; curl -s "http://$host:8000/health"; echo; exit 0
      fi
      sleep 1
    done
    echo "not answering after 60 s; log:"; ssh phone 'tail -20 $HOME/edgeai_node.log'; exit 1 ;;
  stop)   ssh -o BatchMode=yes phone "$IN_DEBIAN $CTL stop" ;;
  status) ssh -o BatchMode=yes phone "$IN_DEBIAN $CTL status" ;;
  log)    ssh -o BatchMode=yes phone 'tail -30 $HOME/edgeai_node.log' ;;
  *) echo "usage: $0 deploy|start|stop|status|log"; exit 2 ;;
esac
