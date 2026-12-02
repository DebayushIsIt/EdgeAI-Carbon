#!/bin/sh
set -e
if [ -n "${NETEM_DELAY_MS:-}" ] && [ "${NETEM_DELAY_MS}" != "0" ]; then
    tc qdisc replace dev eth0 root netem delay "${NETEM_DELAY_MS}ms"
    echo "netem: +${NETEM_DELAY_MS} ms on eth0"
fi
exec python -m uvicorn node.server:app --host 0.0.0.0 --port 8000
