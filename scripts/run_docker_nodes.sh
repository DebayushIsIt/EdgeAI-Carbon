#!/bin/bash
# One-shot run on the laptop (Git Bash): build and start the emulated nodes,
# tune edge2 against the phone, then benchmark all four nodes.
# Output goes to the terminal and to run_docker_nodes.log (git-ignored).
#   bash scripts/run_docker_nodes.sh
set -euo pipefail
cd "$(dirname "$0")/.."
exec > >(tee run_docker_nodes.log) 2>&1

PY=.venv/Scripts/python
[ -x "$PY" ] || PY=.venv/bin/python
[ -x "$PY" ] || PY=python

echo "== build and start =="
docker compose up -d --build
for port in 8001 8101 8102 8103; do
  for i in $(seq 90); do
    curl -sf "http://127.0.0.1:$port/health" >/dev/null && break
    sleep 2
  done
  echo "health $port: $(curl -s "http://127.0.0.1:$port/health")"
done

echo "== tune edge2 =="
"$PY" scripts/tune_edge2.py

echo "== benchmark =="
NOTE_EDGE="edge2: Docker container on the laptop, CPU-limited (docker update --cpus) to emulate the phone (edge1)"
NOTE_CLOUD="laptop Docker container (cpus 2) standing in for a 2-vCPU cloud VM; WAN delay via tc netem"
for model in mobilenetv2 yolov8n_320 yolov8n_640; do
  "$PY" scripts/bench_node.py --host 127.0.0.1 --port 8001 --node edge2 --model "$model" -n 100 --note "$NOTE_EDGE"
  "$PY" scripts/bench_node.py --host 127.0.0.1 --port 8101 --node mumbai --model "$model" -n 100 --note "$NOTE_CLOUD (30 ms)"
  "$PY" scripts/bench_node.py --host 127.0.0.1 --port 8102 --node us_east_1 --model "$model" -n 100 --note "$NOTE_CLOUD (270 ms)"
  "$PY" scripts/bench_node.py --host 127.0.0.1 --port 8103 --node stockholm --model "$model" -n 100 --note "$NOTE_CLOUD (190 ms)"
done
echo "== DONE =="
