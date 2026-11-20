# EdgeAI Carbon

Carbon-aware scheduling of AI inference across an edge device and three cloud regions.
B.Tech capstone, VIT-AP — Suryansh Mittal and Debayush.

A scheduler receives an image and a latency limit, predicts for every available node how long the inference
will take and how much CO₂ it will emit (from live grid carbon intensity), and sends the work to the
**lowest-carbon node that still meets the deadline**.

## Result

Full comparison, 7 policies × 3 repeats, 3,493 requests, live Electricity Maps data
([summary](results/20261119_201626_bursty/summary.md), [charts](results/20261119_201626_bursty/charts/)):

| policy | µg CO₂ / inference | vs cloud-only | over latency limit |
|---|---|---|---|
| **carbon_aware (ours)** | **41.6 ± 2.2** | **−65%** | **13% ± 7** |
| edge_only | 36.5 ± 3.0 | −69% | 16% ± 20 |
| latency_only | 57.6 ± 10.2 | −51% | 5% ± 2 |
| greenest_grid | 74.8 ± 0.6 | −37% | 26% ± 2 |
| prd_score | 74.8 ± 0.3 | −37% | 30% ± 3 |
| round_robin | 84.0 ± 1.0 | −29% | 30% ± 8 |
| cloud_only | 118.4 ± 0.1 | — | 49% ± 4 |

![carbon vs deadline misses](results/20261119_201626_bursty/charts/4_tradeoff.png)

## Nodes

| Node | Hardware | Grid zone |
|---|---|---|
| edge1 | Redmi Note 9 Pro (Debian in Termux; ONNX Runtime and NCNN) | IN-SO |
| edge2 | Docker container, CPU-limited to match the phone | IN-SO |
| mumbai | Docker, 2 CPUs, +30 ms WAN delay (`tc netem`) | IN-WE |
| us_east_1 | Docker, 2 CPUs, +270 ms | US-MIDA-PJM |
| stockholm | Docker, 2 CPUs, +190 ms | SE-SE3 |

Models: MobileNetV2 (classification), YOLOv8n at 320 and 640 px (detection).

## How it decides

For every healthy node:

- **Latency** `L = rtt + (queue + 1) × service_time` — RTT and service time are learned online (EWMA) from every reply.
- **Carbon** `G = E_compute × k × CI_node + E_network × CI_path` — `E_compute = (P_active − P_idle) × service_time`;
  `k` is the PUE (cloud) or wall-plug factor (phone); `CI` is live grid intensity from Electricity Maps,
  with a cache → last known → static default fallback.
- Keep nodes with `L ≤ 0.9 × limit`, pick the minimum `G` (5% hysteresis against flapping). If none is feasible, pick the minimum `L`.
- Every decision and **every candidate** is logged to SQLite; a live dashboard reads it.

All parameters, measured or estimated (⚑), are in [`config.toml`](config.toml).

## Code map

| Path | What |
|---|---|
| [`scheduler/decision.py`](scheduler/decision.py) | the decision rule |
| [`scheduler/latency.py`](scheduler/latency.py) | latency model, online learning |
| [`scheduler/carbon.py`](scheduler/carbon.py) | energy and carbon per inference |
| [`scheduler/carbon_provider.py`](scheduler/carbon_provider.py) | live carbon data with fallback |
| [`scheduler/engine.py`](scheduler/engine.py) | decide → dispatch → learn → log, retries, health checks |
| [`scheduler/policies.py`](scheduler/policies.py) | our policy and six baselines |
| [`scheduler/main.py`](scheduler/main.py) | FastAPI service |
| [`node/server.py`](node/server.py) | inference server (same code on the phone and in Docker) |
| [`dashboard/`](dashboard/) | Streamlit live dashboard |
| [`evaluation/`](evaluation/) | workload generator, runner, analysis |
| [`tests/`](tests/) | design test cases TC1–TC10 and formula checks |
| [`docker-compose.yml`](docker-compose.yml), [`docker/`](docker/) | emulated edge2 and clouds |
| [`measurements/`](measurements/), [`results/`](results/) | benchmark and evaluation data |
| [`docs/demo_startup.md`](docs/demo_startup.md) | how to start and demo the whole system |

## Run it

```bash
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m uvicorn scheduler.main:app --port 8080
.venv/Scripts/python -m streamlit run dashboard/app.py
```

Nodes, phone setup and the full procedure: [`docs/demo_startup.md`](docs/demo_startup.md).
