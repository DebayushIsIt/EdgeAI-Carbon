# Demo day: startup procedure

Everything needed to bring the whole system up from cold, check it, run the demo and shut it down.
Written to be followed by hand, top to bottom. Allow **30 minutes**; the steps themselves take about 10.

Three devices, one network:

| Device | Who | Runs |
|---|---|---|
| Redmi Note 9 Pro (edge1) | Suryansh | node server on port 8000 (Debian in Termux) |
| Debayush's laptop | Debayush | Docker: edge2 :8001, mumbai :8101, us_east_1 :8102, stockholm :8103 |
| Suryansh's laptop | Suryansh | scheduler :8080, dashboard :8501, the screen we present from |

All commands on the laptops are run in **Git Bash** from the repo root (`cd ~/EdgeAI`, or wherever the clone is).
Order matters: network → phone → Docker nodes → find addresses → scheduler → dashboard.
The scheduler reads the node addresses from `.env` **only when it starts**, so it must start after step 4.

---

## 0. The day before

- [ ] Both laptops: `git pull` on `main`, then `.venv/Scripts/python -m pytest -q` passes on Suryansh's laptop.
- [ ] Fresh laptop only: `py -3.12 -m venv .venv` then `.venv/Scripts/python -m pip install -r requirements.txt`.
- [ ] Suryansh's laptop: `.env` exists and has `ELECTRICITY_MAPS_API_KEY=...` (copy `.env.example` if not). The key is not in git; keep a copy somewhere offline.
- [ ] Debayush's laptop: the models are in `./models` (git-ignored). If missing, unzip `models_for_debayush.zip` there. It must contain `mobilenetv2.onnx`, `yolov8n_320_ncnn_model/`, `yolov8n_640_ncnn_model/`.
- [ ] Debayush's laptop: `docker compose build` once while you have good internet (the build downloads packages; don't do that on the hotspot).
- [ ] Phone: charged, Termux, Termux:API and the hotspot settings checked. In Android settings, battery optimisation **off** for Termux, so Android doesn't kill it.
- [ ] Do one full dry run of this document, start to finish.

## 1. Network

1. Turn on the hotspot.
2. Connect the Redmi, Suryansh's laptop and Debayush's laptop to it. Don't use college Wi-Fi: it may isolate clients from each other.
3. Laptops: turn off VPNs. Plug both laptops in. On Debayush's laptop set the Windows power mode to **Best performance**; edge2's CPU limit was tuned that way, and on battery edge2 gets slower than the phone.

## 2. Phone (edge1)

1. Open the **Termux** app on the phone and run:
   ```
   sshd
   ```
   (Nothing prints if it worked. If Termux was swiped away, sshd died with it; run it again.)
2. Leave Termux open in the background. Don't swipe it away for the rest of the demo.

The node server itself is started from the laptop in step 4.

## 3. Debayush's laptop (edge2 + 3 clouds)

1. Start **Docker Desktop** and wait until it says the engine is running.
2. In the repo:
   ```bash
   docker compose up -d
   ```
3. Check all four answer locally:
   ```bash
   for p in 8001 8101 8102 8103; do curl -s localhost:$p/health; echo; done
   ```
   Each line is JSON with `"node":"edge2"`, `"mumbai"`, `"us_east_1"`, `"stockholm"` and an empty `load_errors`.
   If a model shows in `load_errors`, `./models` is incomplete (see step 0).
4. Don't re-tune or rebuild today. `scripts/tune_edge2.py` and `run_docker_nodes.sh` are for measurements, not for the demo.

## 4. Suryansh's laptop: find everything, start the phone

1. Find the phone (updates `~/.ssh/config` and `PHONE_HOST` in `.env`):
   ```bash
   .venv/Scripts/python scripts/find_phone.py
   ```
   Expected last line: `PHONE_HOST=<ip> written to .env`.
2. Find Debayush's laptop (writes `NODES_HOST` to `.env`):
   ```bash
   .venv/Scripts/python scripts/find_nodes.py
   ```
   It must report all four Docker nodes found at one address.
3. Start the phone's node server:
   ```bash
   bash scripts/phone_node.sh start
   ```
   Expected: `up: http://<phone ip>:8000` and a JSON line with `"node":"edge1"`, `"threads":2`, three models, empty `load_errors`.
   If it says `already running`, that's fine. If you changed `node/server.py` since the last demo, run `bash scripts/phone_node.sh deploy` first, then `stop` and `start`.
4. Check the live carbon data:
   ```bash
   .venv/Scripts/python scripts/check_carbon.py
   ```
   All four zones (IN-SO, IN-WE, US-MIDA-PJM, SE-SE3) should show a live value. If the API fails, the demo still works: the scheduler uses the static defaults and the dashboard shows the tier as `default`.

## 5. Scheduler

Open a **new Git Bash window** for it and leave it open the whole time:
```bash
.venv/Scripts/python -m uvicorn scheduler.main:app --port 8080
```
Wait for `Uvicorn running on http://127.0.0.1:8080`. Then, in another window:
```bash
curl -s localhost:8080/healthz; echo
curl -s localhost:8080/nodes; echo
curl -s localhost:8080/carbon; echo
```
- `/healthz` → `{"ok":true}`
- `/nodes` → all five nodes with `"healthy":true` (the health check runs every 3 s; give it 10 s after start).
- `/carbon` → each zone with its value and tier (`cache` = live).

## 6. Warm up

The first request a node serves after starting is a cold start (about 200 ms on the phone), and it briefly inflates the scheduler's learned service time. Send a few throwaway requests for every model, then reset the learned estimates:
```bash
for m in mobilenetv2 yolov8n_320 yolov8n_640; do
  for i in 1 2 3 4 5; do
    curl -s -X POST --data-binary @tests/fixtures/sample.jpg "localhost:8080/schedule?model=$m&latency_limit_ms=3000&policy=round_robin" >/dev/null
  done
done
curl -s -X POST localhost:8080/reset; echo
```
`round_robin` spreads the warm-up over all five nodes. `/reset` puts the learned estimates back to the config values and clears hysteresis.

Then one real request; it should come back with `"node"`, `"label":"pinwheel"` and `gco2_ug`:
```bash
curl -s -X POST --data-binary @tests/fixtures/sample.jpg "localhost:8080/schedule?model=mobilenetv2&latency_limit_ms=1000"; echo
```

## 7. Dashboard

New Git Bash window, leave it open:
```bash
.venv/Scripts/python -m streamlit run dashboard/app.py
```
Open http://localhost:8501 in the browser. Check:
- the node table shows all five nodes up, with live grid values;
- the sidebar demo panel: **Send 1** comes back with where it went, what the model saw and µg CO₂.

The dashboard refreshes every 10 s. It reads `data/scheduler.db`, so earlier requests (including the warm-up) show up too. To start the charts empty, stop the scheduler, delete `data/scheduler.db*`, and start the scheduler again (it recreates the file); then warm up again.

**Ready.** Final check, 5 minutes before presenting: `/nodes` all healthy, dashboard live, phone still on the network.

---

## During the demo

- Sidebar demo panel: pick model, latency limit and policy, then **Send 1** or a burst.
- Good things to show:
  - **Carbon-aware vs cloud-only** at a 1000 ms limit: ours goes to the low-carbon nodes, cloud-only pays about 3× the carbon.
  - **Tight limit (250 ms):** the far clouds (us-east-1, Stockholm) drop out as infeasible; only nodes that can meet the deadline are kept.
  - **A burst of 30:** the phone's queue grows, its predicted latency passes the limit, and requests spill to other nodes.
  - **Upload your own image** in the panel; the result shows the predicted label.
- Results from the full evaluation (for the slides): `results/20261119_201626_bursty/` (`summary.md`, `charts/`).
- Don't touch Debayush's Docker nodes or run heavy jobs on his laptop while presenting.

## If something goes wrong

| Symptom | Fix |
|---|---|
| `find_phone.py` finds nothing | Phone not on the hotspot, or Termux sshd is dead: open Termux, run `sshd`, run `find_phone.py` again. |
| `ssh phone` asks for a password | Key login only; password auth is off. It's not the phone or the key is missing; re-run `find_phone.py`. |
| `phone_node.sh start` says "not answering after 60 s" | It prints the log. Check `bash scripts/phone_node.sh status`; try `stop` then `start`. |
| `find_nodes.py` finds no Docker nodes | Docker Desktop not running, `docker compose up -d` not run, Debayush's laptop on another network, or the Windows firewall on his laptop blocks ports 8001/8101–8103 (allow them for private networks). Test from Suryansh's laptop: `curl <his ip>:8101/health`. |
| A node shows `healthy: false` in `/nodes` | Check its `/health` directly (phone: `curl <PHONE_HOST>:8000/health`). If an address changed: re-run the matching `find_*.py`, then **restart the scheduler** (it reads `.env` only at start). |
| Everything goes to one node | Normal if the others are down or infeasible. Check `/nodes`. |
| Latency much higher than usual | Hotspot congestion. Move the phone and laptops closer to the hotspot; close downloads, video, cloud sync. |
| Carbon tier `default` or `stale` | Electricity Maps unreachable or the key missing; routing still works on the stored values. Mention it as the fallback chain working. |
| Phone screen off / Termux killed | The start script takes a wake lock. If Android killed Termux anyway: open Termux, `sshd`, then `bash scripts/phone_node.sh start`. |
| Dashboard says it can't reach the scheduler | The scheduler window was closed. Start it again (step 5). |

## Shut down

1. Suryansh's laptop: Ctrl+C in the dashboard and scheduler windows.
2. Phone: `bash scripts/phone_node.sh stop`, then `ssh phone termux-wake-unlock` (the start script took a wake lock; stopping the server doesn't release it).
3. Debayush's laptop: `docker compose down`.
