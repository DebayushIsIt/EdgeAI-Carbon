# Demo day runbook: starting EdgeAI Carbon in front of the judges

How to bring the whole system up from a complete standstill **live, in front of the judges**, show that it works,
and walk them through the code. Every command is here; nothing needs to be looked up on the day.

- Part A is done **before** the judges arrive (devices and screen ready, nothing running).
- Part B is the **live start**, with what to say at each step (~8 minutes).
- Part C is the **demo scenarios** (~7 minutes). Part D is the **code tour**. Part E is the **results**.
- Part F is quick facts for questions, Part G is troubleshooting, Part H is shutdown.

Practise the whole thing at least once, end to end, with a timer.

## The setup at a glance

| Device | Who drives it | Runs | Ports |
|---|---|---|---|
| Redmi Note 9 Pro (**edge1**, real edge device) | Suryansh, from his laptop over SSH | node server (Debian in Termux, ONNX Runtime + NCNN) | 8000 |
| Debayush's laptop | Debayush | Docker: **edge2** (CPU-limited to match the phone) + 3 emulated clouds with `tc netem` WAN delay: **mumbai** (+30 ms), **us_east_1** (+270 ms), **stockholm** (+190 ms) | 8001, 8101, 8102, 8103 |
| Suryansh's laptop (the screen the judges watch) | Suryansh | **scheduler** (FastAPI), **dashboard** (Streamlit), VS Code with the code | 8080, 8501 |

All three are on one phone hotspot. Request path: client → scheduler (decide: predicted latency + predicted carbon for every node) → chosen node (inference) → scheduler (learns, logs) → client.

All laptop commands run in **Git Bash** from the repo root. In VS Code: *Terminal → New Terminal*, then pick **Git Bash** from the `+ ▾` menu.

---

# Part A — before the judges arrive

### A1. The day before
- [ ] Both laptops: `git pull` on `main`.
- [ ] Suryansh's laptop: tests pass: `.venv/Scripts/python -m pytest -q` → `82 passed` (or more).
- [ ] A fresh laptop only: `py -3.12 -m venv .venv`, then `.venv/Scripts/python -m pip install -r requirements.txt`.
- [ ] Suryansh's laptop: `.env` exists with `ELECTRICITY_MAPS_API_KEY=...` (copy `.env.example` if not). The key is not in git; keep a copy offline.
- [ ] Debayush's laptop: `./models` holds `mobilenetv2.onnx`, `yolov8n_320_ncnn_model/`, `yolov8n_640_ncnn_model/` (unzip `models_for_debayush.zip` if not).
- [ ] Debayush's laptop: `docker compose build` **on good internet** (it downloads packages; don't do this on the hotspot). On the day, `up` then needs no download.
- [ ] Phone: charged; Android battery optimisation **off** for Termux.
- [ ] GitHub: the public copy https://github.com/Suryansh-Mittal/EdgeAI-Carbon is up to date with `main` (see A4).
- [ ] Full rehearsal of Parts B–E.

### A2. Thirty minutes before
1. **Network:** hotspot on. Connect the Redmi, both laptops. No college Wi-Fi (it may isolate devices from each other). VPNs off.
2. **Power:** both laptops plugged in. Debayush's laptop: Windows power mode **Best performance** (edge2's CPU limit was tuned that way; on battery edge2 gets slower than the phone).
3. **Phone:** open **Termux**, type `sshd`, Enter (prints nothing if it worked). Leave Termux in the background; never swipe it away.
4. **Debayush's laptop:** start **Docker Desktop** and wait for "Engine running". Don't start the containers yet; that's part of the live start.
5. **Suryansh's laptop:** nothing of ours running. Check: `curl -s localhost:8080/healthz` prints nothing.
6. Optional: start the dashboard from empty charts. Delete the old decision log (it's git-ignored, recreated on start):
   ```bash
   rm -f data/scheduler.db data/scheduler.db-wal data/scheduler.db-shm
   ```

### A3. Screen layout on Suryansh's laptop
- **VS Code** open on the repo folder, Explorer on the left. Font size up (Ctrl+= twice) so judges can read it.
- Three Git Bash terminals in VS Code, renamed (right-click → Rename): **setup**, **scheduler**, **dashboard**.
- Browser tabs: `http://localhost:8501` (dashboard; will be empty until B9), the GitHub repo, and `results/20261119_201626_bursty/charts/` images if you want them ready.
- Display: mirror (Windows+P → Duplicate) if presenting on a projector.

### A4. Making the code visible to the judges
The working repo `EdgeAI` stays **private**; a public copy, https://github.com/Suryansh-Mittal/EdgeAI-Carbon (made 2026-12-02), is the one to share. The judges see the code like this:
1. **On screen (main way):** VS Code with the repo; Part D is the tour (file and line for every part of the design). Hand them the mouse if they want to browse.
2. **On GitHub, signed in as Suryansh:** open https://github.com/Suryansh-Mittal/EdgeAI-Carbon in the browser tab. The `README.md` is the landing page: what the system does, how it decides, the results and a map of the code. The commit history shows the work over time.
3. **If a judge wants access afterwards:** give them the public link above. Don't change the private repo's visibility.

---

# Part B — the live start (from complete standstill)

Say once at the start: *"Nothing is running right now. We'll start every component live: four emulated nodes, the real phone, the scheduler and the dashboard."*

### B1. Show that the logic is tested (Suryansh, terminal **setup**, ~15 s)
```bash
.venv/Scripts/python -m pytest -q
```
Expected: `82 passed`.
Say: *"These include the ten design test cases TC1–TC10 from our design document: idle edge, busy edge spills to the cloud, tight deadline filters out far clouds, nothing feasible falls back to the fastest, node down, all nodes down, carbon API down, hysteresis, zero network energy, heavy model. They run against fake nodes, no network needed."*

### B2. Start the Docker nodes (Debayush, on his laptop, ~20 s)
```bash
docker compose up -d
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
for p in 8001 8101 8102 8103; do curl -s localhost:$p/health; echo; done
```
Expected: four containers `edgeai-edge2`, `edgeai-mumbai`, `edgeai-us-east-1`, `edgeai-stockholm`, each `/health` JSON with its `"node"` name and an empty `"load_errors":{}`.
Say: *"One Docker image runs the same node server as the phone. Edge 2 is CPU-limited to 0.1 CPU so its inference time matches the phone. The three clouds add real WAN delay with Linux `tc netem`: 30, 270 and 190 ms."*

### B3. Find the phone (Suryansh, **setup**)
```bash
.venv/Scripts/python scripts/find_phone.py
```
Expected last lines: `phone is at <ip>` and `PHONE_HOST=<ip> written to .env`.
Say: *"The hotspot can't reserve IP addresses, so the phone's address changes. This finds it by scanning for its SSH port and verifying its host key, then writes the address to `.env`. Nothing is hard-coded."*

### B4. Find the Docker laptop (Suryansh, **setup**)
```bash
.venv/Scripts/python scripts/find_nodes.py
```
Expected: all four Docker nodes found at one address, `NODES_HOST=<ip>` written to `.env`. Each node is verified by the name in its `/health` reply.

### B5. Start the phone's node server (Suryansh, **setup**, ~10 s)
```bash
bash scripts/phone_node.sh start
```
Expected: `up: http://<phone ip>:8000` and JSON with `"node":"edge1"`, `"threads":2`, three models, `"load_errors":{}`.
Say: *"This is the real phone: a Redmi Note 9 Pro running Debian inside Termux. MobileNetV2 runs on ONNX Runtime, YOLOv8n on NCNN, both FP32, on the two big cores."*
(If it says `already running`, fine.)

### B6. Live carbon data (Suryansh, **setup**)
```bash
.venv/Scripts/python scripts/check_carbon.py
```
Expected: four zones, IN-SO (the phone and edge 2, Karnataka grid), IN-WE (Mumbai), US-MIDA-PJM (us-east-1), SE-SE3 (Stockholm), each with a live gCO₂/kWh next to our static default.
Say: *"Live grid carbon intensity from Electricity Maps. If the API fails, the scheduler uses the last known value, then a static default; it never stops routing."*

### B7. Start the scheduler (Suryansh, terminal **scheduler**; leave it running)
```bash
.venv/Scripts/python -m uvicorn scheduler.main:app --port 8080
```
Expected: `Uvicorn running on http://127.0.0.1:8080`. It must start **after** B3–B4: it reads the node addresses from `.env` only at start.

Back in **setup**, wait ~10 s for the health checks (every 3 s), then:
```bash
curl -s localhost:8080/nodes | .venv/Scripts/python -m json.tool | grep -E '"node"|"healthy"|"rtt_ms"'
curl -s localhost:8080/carbon | .venv/Scripts/python -m json.tool
```
Expected: five nodes, all `"healthy": true`; every zone with `"tier": "cache"` (live value under 5 minutes old).

### B8. Warm up (Suryansh, **setup**, ~20 s)
The first request after a node starts is a cold start (~200 ms on the phone) and would inflate the learned service time. Send throwaway requests to every node, then reset what the scheduler learned:
```bash
for m in mobilenetv2 yolov8n_320 yolov8n_640; do
  for i in 1 2 3 4 5; do
    curl -s -o /dev/null -w "%{http_code} " -X POST --data-binary @tests/fixtures/sample.jpg \
      "localhost:8080/schedule?model=$m&latency_limit_ms=3000&policy=round_robin"
  done
done; echo
curl -s -X POST localhost:8080/reset; echo
```
Expected: fifteen `200`s, then `{"ok":true}`.
Say: *"Round robin sends one request of each model to every node to warm them up; reset puts the learned estimates back to our measured baselines."*

### B9. Start the dashboard (Suryansh, terminal **dashboard**; leave it running)
```bash
.venv/Scripts/python -m streamlit run dashboard/app.py
```
Open http://localhost:8501. Expected: node table with five nodes up, live grid values and tier, the demo panel in the sidebar.

**The system is up.** From here on, everything is the demo.

---

# Part C — demo scenarios

Use the dashboard's sidebar demo panel (model, latency limit, policy, **Send 1** / burst), or the commands below in **setup**.
After any request, show exactly what the scheduler weighed:
```bash
.venv/Scripts/python scripts/show_decision.py
```
It prints the request, the measured latency split (service + network + queue), and **every candidate node** with its grid intensity, queue, predicted latency, compute and network carbon, and whether it was feasible. The arrow marks the chosen node.

A request from the command line (same thing the dashboard does):
```bash
curl -s -X POST --data-binary @tests/fixtures/sample.jpg "localhost:8080/schedule?model=mobilenetv2&latency_limit_ms=1000"; echo
```
The reply carries `node`, `reason`, `label` (what the model saw), `latency_ms`, `met_limit`, `gco2_ug` (predicted) and `actual_gco2_ug` (with the measured service time).

### C1. A normal request: lowest carbon that meets the deadline
Dashboard: model mobilenetv2, limit 1000 ms, policy *carbon_aware* → **Send 1**. Then `show_decision.py`.
Point out: all nodes feasible at 1000 ms; the edge wins on carbon although Stockholm's grid is ~10× cleaner, because sending the image over the WAN costs more carbon than the cleaner grid saves. *"We count network energy, not just the grid."*

### C2. Our policy vs the baselines
Same image and limit, change only the policy: *cloud_only*, then *greenest_grid*, then *carbon_aware*. Compare µg CO₂ per inference in the result box.
Say: *"greenest_grid is what most carbon-aware schedulers do: pick the cleanest grid. It ignores network energy and deadlines."*
Command-line version (10 requests each):
```bash
for p in cloud_only greenest_grid carbon_aware; do
  echo "== $p"
  for i in $(seq 10); do
    curl -s -X POST --data-binary @tests/fixtures/sample.jpg "localhost:8080/schedule?model=mobilenetv2&latency_limit_ms=1000&policy=$p" \
      | .venv/Scripts/python -c "import json,sys; r=json.load(sys.stdin); print(r['node'], round(r.get('actual_gco2_ug') or r['gco2_ug'],1), 'ug', round(r['latency_ms']), 'ms') if 'node' in r else print('error:', r)"
  done
done
```

### C3. Tight deadline: far clouds drop out
Limit **250 ms**, *carbon_aware*, Send 1, then `show_decision.py`.
Point out: feasible means predicted latency ≤ 0.9 × 250 = 225 ms. us-east-1 (~900 ms) and Stockholm (~840 ms) show `feasible: no`; only the edges and Mumbai remain.

### C4. A burst: the edge fills up and work spills over
Limit 250 ms, burst of **30**, *carbon_aware*. The routing chart and "Went to" in the result box show requests spreading out.
Say: *"Predicted latency is RTT + (queue + 1) × service time. Each request queued on the phone adds ~60 ms, so after about three in its queue the phone can't meet 225 ms and the next request goes to the next-lowest-carbon node that can."*

### C5. A node fails mid-demo (Debayush)
```bash
docker stop edgeai-mumbai
```
Within ~3 s the dashboard and `curl -s localhost:8080/nodes` show mumbai unhealthy; requests keep being served by the others. Bring it back:
```bash
docker start edgeai-mumbai
```
It shows healthy again within a few seconds (its netem delay is re-applied on start).
Say: *"The scheduler health-checks every node every 3 s, skips down nodes, and if a node dies during a request it retries on another one."*

### C6. Your own image
Dashboard sidebar → **Your image** → upload any JPEG/PNG (a judge's photo, a cat picture) → Send 1. The result shows what the model saw (MobileNetV2 ImageNet label, or YOLO's detected class).

### C7. Carbon API fallback (no live outage needed)
```bash
.venv/Scripts/python -m pytest -q -k "tc7"
```
Say: *"TC7 cuts the carbon API: the scheduler uses the last known value, and if it never had one, the static default, and keeps routing."*
And `curl -s localhost:8080/carbon` shows the tier the scheduler is using for each zone right now.

Optional: show the phone itself serving requests:
```bash
bash scripts/phone_node.sh log
```

---

# Part D — code tour (VS Code)

Open each file at the line (Ctrl+P, type the file name, then Ctrl+G and the line number).

| What to show | File : line | One sentence |
|---|---|---|
| All model parameters in one place | `config.toml` | Every node: zone, RTT, power, PUE or wall-plug factor, measured service time per model with runtime and precision. ⚑ marks estimates. |
| Decision rule | `scheduler/decision.py:41` `evaluate`, `choose` at `:71` | Feasible = L ≤ 0.9 × limit; min carbon among feasible (5% hysteresis); none feasible → fastest. |
| Latency model | `scheduler/latency.py:32` | `rtt + (queue + 1) × service_ms`. |
| Online learning | `scheduler/latency.py:35` and `:40`, relax at `:49` | EWMA of measured service time and RTT; stale estimates relax back to the baseline. |
| Carbon model | `scheduler/carbon.py:9`, `:13`, `:33` | Compute energy (P_active − P_idle) × t × k, network energy kB × kWh/GB, J → µg with the node's grid (compute) and the path's average grid (network). |
| Carbon data fallback | `scheduler/carbon_provider.py:65` | cache → stale → static default; fetched in the background, never on the request path. |
| One dispatch interface | `scheduler/dispatcher.py:30` (abstract), `:43` (HTTP) | NodeDown / NodeRejected / BadRequest drive retries. |
| Request flow | `scheduler/engine.py:105` `schedule` | decide → dispatch → learn → log, retry on another node. |
| Baselines | `scheduler/policies.py:7` (policy list) and `select` at `:23` | Ours + six baselines, chosen per request with `?policy=`. |
| API | `scheduler/main.py` | `POST /schedule`, `GET /nodes`, `GET /carbon`, `GET /policies`, `POST /reset`, `GET /healthz`. |
| Decision log | `scheduler/decision_log.py:20` | SQLite: every request and **every candidate** with its numbers. |
| Node server (phone and Docker, same code) | `node/server.py:133` health, `:144` infer | MobileNetV2 on ONNX Runtime, YOLOv8n on NCNN. |
| Tests TC1–TC10 | `tests/test_decision.py:19` onwards | The design test cases, one function each. |
| Evaluation | `evaluation/workload.py`, `evaluation/runner.py`, `evaluation/analyze.py` | Seeded Poisson + bursts, each policy replayed, analysed with mean ± sd over repeats. |
| Emulated nodes | `docker-compose.yml`, `docker/entrypoint.sh` | CPU limit for edge2, `tc netem` delay for the clouds. |
| Dashboard | `dashboard/app.py`, queries in `dashboard/data.py` | Reads the SQLite log and the scheduler API every 10 s. |

---

# Part E — results to show

- `results/20261119_201626_bursty/summary.md` — the full policy comparison: 7 policies × 3 repeats, 3,493 requests, live carbon data.
- Charts in `results/20261119_201626_bursty/charts/`: `1_carbon_by_policy.png`, `2_over_limit.png`, `3_routing_split.png`, `4_tradeoff.png`.
- Sensitivity analysis: `results/sensitivity_20261119/` (network energy, wall-plug factor, latency limit, load, idle break-even).

| policy | µg CO₂ / inference | vs cloud-only | over limit |
|---|---|---|---|
| **carbon_aware (ours)** | **41.6 ± 2.2** | **−65%** | **13% ± 7** |
| edge_only | 36.5 ± 3.0 | −69% | 16% ± 20 (p95 latency 10 s) |
| latency_only | 57.6 ± 10.2 | −51% | 5% ± 2 |
| greenest_grid | 74.8 ± 0.6 | −37% | 26% ± 2 |
| prd_score | 74.8 ± 0.3 | −37% | 30% ± 3 |
| round_robin | 84.0 ± 1.0 | −29% | 30% ± 8 |
| cloud_only | 118.4 ± 0.1 | — | 49% ± 4 |

The claim: **65% less carbon than cloud-only, 44% less than grid-only carbon-aware baselines, and fewer deadline misses than every baseline except latency-only** (which spends 38% more carbon). edge_only is slightly cleaner but its queue runs away in bursts.

---

# Part F — quick facts for questions

- **Latency:** L = rtt + (queue + 1) × EWMA service time. Feasible if L ≤ 0.9 × limit.
- **Carbon:** G = E_compute × k × CI_node + E_network × CI_path. E_compute = (P_active − P_idle) × service time. k = PUE 1.135 for cloud, wall-plug factor 1.25 for the phone (charger ~80% efficient). CI_path = average of the origin's and the node's grid. J → g: J × gCO₂/kWh / 3.6e6.
- **Choice:** min G among feasible nodes; keep the previous node if within 5% (stops flapping); none feasible → min L.
- **Phone power:** measured from the battery with Termux:API, unplugged: idle 0.5 W, fitted active 3.2 W.
- **Measured service times (phone, 1 s gaps):** MobileNetV2 60 ms (ONNX Runtime FP32), YOLOv8n-320 79 ms, YOLOv8n-640 146 ms (NCNN FP32).
- **Network energy:** 0.002 kWh/GB (published estimate, the most uncertain parameter, hence the sensitivity sweep).
- **Why the edge often wins:** the 120 kB upload over the WAN costs more carbon than the cleaner grid saves; with zero network energy the clean cloud wins (TC9).
- **Decision time:** tens of microseconds (`decided in ... us` in `show_decision.py`).
- **Limitations we state:** clouds are emulated (Docker + netem), cloud power and PUE are published estimates (⚑ in `config.toml`), the shared Wi-Fi link isn't in the latency model (the cause of most misses at 250 ms), Electricity Maps free-plan values are estimates.

---

# Part G — if something goes wrong

| Symptom | Fix |
|---|---|
| `find_phone.py` finds nothing | Phone not on the hotspot, or Termux sshd died: open Termux, `sshd`, run `find_phone.py` again. |
| `ssh phone` asks for a password | Key login only; the address points at the wrong device. Run `find_phone.py` again. |
| `phone_node.sh start`: "not answering after 60 s" | It prints the phone's log. Then `bash scripts/phone_node.sh stop` and `start`. |
| `find_nodes.py` finds no Docker nodes | Docker Desktop not running, `docker compose up -d` not run, Debayush's laptop on another network, or his Windows firewall blocks 8001/8101–8103 (allow them for private networks). Test from Suryansh's laptop: `curl <his ip>:8101/health`. |
| A node `healthy: false` in `/nodes` | `curl` its `/health` directly. If its address changed: re-run the matching `find_*.py`, then **restart the scheduler** (Ctrl+C in **scheduler**, run B7 again). |
| `/reset` says "tasks in flight" | Wait a second and repeat; it refuses while requests are queued. |
| Everything goes to one node | Normal if the others are down or infeasible; check `/nodes` and `show_decision.py`. |
| Latency far above usual (network > 100 ms to the phone) | Hotspot congestion: move devices closer to it, stop downloads, video and cloud sync on all devices. |
| Carbon tier `default` or `stale` | Electricity Maps unreachable or the key missing. Routing still works; explain it as the fallback chain (C7). |
| Termux killed / phone asleep | Open Termux, `sshd`, then `bash scripts/phone_node.sh start`. |
| Dashboard: can't reach the scheduler | The **scheduler** terminal was closed or stopped; run B7 again. |
| Port 8080 or 8501 already in use | An old copy is still running. Close its terminal, or find it: `netstat -ano | grep -E ":8080|:8501"` and end that PID in Task Manager. |
| A demo step fails and won't recover | Switch to Part E (results and charts) and Part D (code). Both work with nothing running. |

---

# Part H — shut down

1. Suryansh's laptop: Ctrl+C in **dashboard** and **scheduler**.
2. Phone:
   ```bash
   bash scripts/phone_node.sh stop
   ```
   ```bash
   ssh phone termux-wake-unlock
   ```
   (The start script took a wake lock; stopping the server doesn't release it.)
3. Debayush's laptop: `docker compose down`.
