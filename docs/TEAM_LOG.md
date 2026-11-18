# Team log

Shared notes between Suryansh and Debayush.
**Read this at the start of every session. Add an entry with every change** (see "Team and coordination" in the project notes).

Newest entries first. Each entry gives the date, who made it, what changed, and anything the other person must do.

## Open handoffs

Things waiting on someone. Remove an item, in the same commit, when it's done.

- **Debayush:** finish PR #2 (`node-wait-ms`): edge2 re-tune results into `docker-compose.yml` / `config.toml`, then rebuild the Docker nodes from that branch. Your live nodes didn't send `wait_ms` yet as of 2026-11-18 evening.
- **Suryansh:** review and merge PR #2 once the re-tune is in. Then redeploy the phone: `bash scripts/phone_node.sh deploy` then `start`.
- **Debayush:** finish live carbon data end to end on `electricity-maps`, then open a PR (Suryansh reviews):
  1. Bring the branch up to date with current `main`. It's based on an old main; resolve conflicts, keeping main's project notes and TEAM_LOG.
  2. Wire it into the scheduler. The scheduler still uses `engine.offline_fetcher`. Make `create_app()` in `scheduler/main.py` use the Electricity Maps fetcher when `ELECTRICITY_MAPS_API_KEY` is set, and `offline_fetcher` otherwise. Keep the change in `scheduler/` to that wiring; the cache / stale / default chain in `CarbonIntensityProvider` stays as it is.
  3. ~~Verify the zone keys~~ Done by Suryansh on 2026-11-18: all four work on the free plan (see log entry). Still run `scripts/check_carbon.py` once with your own key.
  4. Never commit the key: `.env` only; `.env.example` gets a placeholder.

## 2026-11-18

### Suryansh: Electricity Maps key works; all four zone keys verified
- Suryansh has his own Electricity Maps account. The key is in his `.env` as `ELECTRICITY_MAPS_API_KEY` (never committed). Debayush uses his own key in his own `.env`. The scheduler runs on Suryansh's laptop, so his key is the one used in the demo and in evaluation runs.
- Called `v3/carbon-intensity/latest` for every zone in `config.toml`. All four answered on the free plan (2026-11-18 14:00 UTC, gCO2eq/kWh):

  | zone | live | static default |
  |---|---|---|
  | IN-SO | 593 | 630 |
  | IN-WE | 710 | 660 |
  | US-MIDA-PJM | 403 | 390 |
  | SE-SE3 | 37 | 35 |

- All four values come back with `isEstimated=true` (methods TIME_SLICER_AVERAGE / FORECASTS_HIERARCHY), i.e. estimated rather than measured grid data. Say so in the report.

### Suryansh: live carbon data assigned to Debayush
- Decided: Debayush owns Electricity Maps end to end, including the small wiring change in `scheduler/main.py`. That's an agreed exception to "Suryansh owns `scheduler/`". Steps are in the open handoffs.

### Suryansh: scheduler subtracts wait_ms (pairs with Debayush's PR #2)
- `scheduler/dispatcher.py`: `net_ms = e2e_ms - service_ms - wait_ms`. A missing `wait_ms` counts as 0, so nodes without PR #2 behave exactly as before.
- `/schedule` replies now include `wait_ms` (None if the node doesn't report it) and `net_ms`.
- SQLite: new `requests.wait_ms` column (NULL when not reported). Existing databases get the column added automatically on open.
- Tests: `tests/test_wait_ms.py` (subtraction, missing value, never negative, old-database migration) plus an API test. 35 pass.
- Read PR #2: the `node/server.py` change matches the contract (timer starts after the body is received; other fields unchanged). Its base is the rewritten main, so the history-reset handoff is done.
- Live check, 2026-11-18 evening: the Docker nodes on Debayush's laptop are still the old build (no `wait_ms`). Their service times were also unusual (edge2 424 ms, mumbai 37 ms), probably because the edge2 re-tune was running. Re-measure only after the rebuild.

### Suryansh: coordination files (this log, project-notes sections)
- Added this log, plus a "Team and coordination" section in the project notes. Every change from now on gets an entry here.
- Corrected outdated project-notes lines: the Docker nodes are not necessarily on the scheduler's laptop; the RTT figures are re-measured.

### Suryansh: RTT learning counts queue wait as network time (bug, fix split between us)
- The live burst test (40 concurrent requests across both laptops) showed edge1's learned `rtt_ms` jump from 37 to 754 ms, and edge2's to 1321 ms.
- Cause: `node/server.py` runs one inference at a time behind a lock. Time spent waiting for the lock isn't in `service_ms`, so the scheduler's `net_ms = e2e_ms - service_ms` includes it. The latency model already counts waiting as `queue * service_ms`, so waiting is counted twice.
- Fix contract:
  - The node adds `wait_ms` to the `/infer` JSON: from right after the request body is fully received until the lock is acquired.
  - The scheduler computes `net_ms = e2e_ms - service_ms - wait_ms`, treating a missing `wait_ms` as 0.
  - Every other field stays the same.
- Also seen: under a burst only 19/40 requests met a 1 s limit. The latency model treats `rtt` as fixed, but 40 simultaneous 113 KB uploads share the Wi-Fi. This is a known limitation, not fixed yet.

### Suryansh: NODES_HOST and scripts/find_nodes.py (commit 79841e5)
- In `config.toml`, the Docker nodes take their address from `NODES_HOST` in `.env`, falling back to `127.0.0.1` when it's unset (all nodes on one laptop).
- `python scripts/find_nodes.py` scans the hotspot, checks each node by the name its `/health` returns, and writes `NODES_HOST`. Run it after joining a network, together with `scripts/find_phone.py`.
- Demo plan: a phone hotspot, not Tailscale (college Wi-Fi may isolate clients, and Tailscale would then relay over the internet).

### Suryansh: RTTs re-measured with reused connections (commits 14e50c0, 8b912ed, e7a03eb)
- `scripts/bench_node.py` used to open a new TCP connection per request (handshake plus slow start each time), which inflated `net_ms` about 3-5x. It now reuses the connection like the scheduler. `--new-connection` gives the old behaviour and `--gap S` adds idle time between requests.
- **Measure from the laptop that runs the scheduler**, against the node's real address. Measurements against localhost miss the Wi-Fi hop.
- `rtt_ms` in `config.toml` now uses p50 with a reused connection and 1 s gaps (ms):

  | node | rtt_ms | back-to-back |
  |---|---|---|
  | edge1 | 37 | 24 |
  | edge2 | 56 | 67 |
  | mumbai | 184 | 65 |
  | us_east_1 | 897 | 314 |
  | stockholm | 833 | 219 |

  After 1 s idle, TCP restarts slow start, so the gaps erase most of the gain on high-delay links.
- Service time depends on load. The phone's mobilenetv2 takes 30 ms back-to-back (the CPU clocks up) and 61 ms with gaps. Throttled edge2 goes the other way: 88 ms back-to-back, 68 ms with gaps.

### Debayush: Docker nodes merged (PR #1)
- `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh` (tc netem), `requirements-node.txt` (pinned to the phone's versions), `scripts/tune_edge2.py` and `scripts/run_docker_nodes.sh`.
- edge2 is limited to 0.22 CPU with a 10 ms CFS period. It matches the phone for mobilenetv2 only; YOLO runs 1.5-3x slower than on the phone.

## 2026-11-17

### Debayush: live Electricity Maps (branch `electricity-maps`, not merged)
- `electricity_maps_fetcher()` reads the v3 `carbon-intensity/latest` endpoint, with the key from `.env` (`ELECTRICITY_MAPS_API_KEY`). `make_provider()` uses it when a key is set.
- Adds `scripts/check_carbon.py` and `tests/test_carbon_provider.py`.
- The scheduler still uses `engine.offline_fetcher` until this is merged and wired into `create_app`.

### Suryansh: dispatcher, scheduler API, SQLite log (commit 26f953d)
- `POST /schedule`, `GET /nodes`, retries on another node, a health loop, and the `requests` / `candidates` tables in `data/scheduler.db`.
