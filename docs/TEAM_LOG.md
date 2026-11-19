# Team log

Shared notes between Suryansh and Debayush.
**Read this at the start of every session. Add an entry with every change** (see "Team and coordination" in the project notes).

Newest entries first. Each entry gives the date, who made it, what changed, and anything the other person must do.

## Open handoffs

Things waiting on someone. Remove an item, in the same commit, when it's done.

- **Debayush:** finish PR #2 (`node-wait-ms`): re-tune edge2 (planned: `THREADS=1`, then `scripts/tune_edge2.py` with 1 s gaps) and commit the result to `docker-compose.yml` and `config.toml` with a TEAM_LOG entry. The 0.13 CPU limit your containers run now exists only on your laptop; GitHub still says 0.22. Until then, edge2 YOLO takes ~10 s, so Suryansh runs YOLO tests without edge2.
- **Suryansh:** review and merge PR #2 once the re-tune is in. The phone already runs PR #2's `server.py` (deployed from the branch on 2026-11-18); redeploy from main after the merge.
- **Suryansh:** model the shared network link in bursts (same evaluation, finding 2). The latency model counts the node's CPU queue but not uploads competing for one Wi-Fi link. Plan: count in-flight bytes per link (all of Debayush's nodes share one) and add a bandwidth term. Could also be presented as a stated limitation.
- **Suryansh:** first full policy comparison on the real setup (`scripts/run_eval.py --profile bursty --repeats 3`, ~70 min, both laptops + phone on the hotspot, background apps closed). Live carbon through the temporary launcher until the `electricity-maps` PR is merged.
- **Suryansh:** YOLO evaluation after the edge2 re-tune.
- **Suryansh:** sensitivity sweeps (network kWh/GB, k, latency limit, load, idle power) and charts.
- **Debayush:** run `python scripts/check_carbon.py` once with your own key in `.env` (all four zones should print live values), and note the result here.
- **Suryansh:** review and merge the `electricity-maps` PR. After the merge, start the scheduler normally (`uvicorn scheduler.main:app`) instead of the temporary launcher; the startup log says `carbon data: live Electricity Maps` and `GET /carbon` shows tier `cache` for every zone.

## 2026-11-19

### Debayush: live Electricity Maps wired into the scheduler (branch `electricity-maps`)
- `scheduler/main.py`: new `fetcher_from_env()`. It reads `.env`, then returns `electricity_maps_fetcher(key)` when `ELECTRICITY_MAPS_API_KEY` is set, otherwise `offline_fetcher`, and logs which one at startup. The module-level `app` is now `create_app(fetcher=fetcher_from_env())`, so `uvicorn scheduler.main:app` uses live data with a key. `create_app()` itself still defaults to `offline_fetcher`, so tests never call the API even when a developer's `.env` has a key. Only the fetcher is passed; the Engine keeps building its own background-mode provider, as the handoff asked. `make_provider()` is left for scripts.
- Merged `origin/main` again (evaluation framework). Conflicts: this log (kept main's, re-added my entries) and project-notes commands (kept both lines; the live-carbon line now describes the scheduler wiring).
- Tests: new `test_scheduler_uses_live_data_only_when_key_set` in `tests/test_carbon_provider.py`. 72 pass.
- Checked by running the real app with a deliberately invalid key: startup logs `carbon data: live Electricity Maps`, all four fetches fail, every zone falls back to its default (tier `default`, `last_failure_s_ago` shown in `GET /carbon`), and the scheduler keeps serving. A real key wasn't tried from this session; Suryansh's key is the one used in runs.
- Suryansh: review the PR; after merging, the temporary launcher isn't needed (see handoffs).

### Debayush: main merged into electricity-maps
- Merged `origin/main` into `electricity-maps` (and into `node-wait-ms`), so both branches have this log and the coordination rules.
- Kept main's `CarbonIntensityProvider` (background refresh, back-off); `electricity_maps_fetcher` and `make_provider` sit after `static_fetcher`. `.gitignore`: main's version. One test changed for main's rename of `provider._fetch` to `provider.fetch` (`tests/test_carbon_provider.py`). Tests: 52 pass.
- Not done yet: the `create_app()` wiring (steps 2-4 of the handoff above).

### Suryansh: evaluation framework (policies, workloads, runner, analysis)
- `scheduler/policies.py`: ours (`carbon_aware`) plus the guide's baselines (`cloud_only` → us_east_1, `edge_only`, `round_robin`, `latency_only`, `greenest_grid`, `prd_score` = 0.6·CI + 0.4·ms), selected per request with `POST /schedule?policy=`. All policies choose from the same `evaluate()` candidates, so predictions and logs are comparable. Hysteresis and round-robin memory are kept per policy.
- Scheduler: replies and the SQLite log now include `policy`, `decision_us`, and `actual_gco2_ug`, the carbon of what actually ran (compute energy rescaled from the predicted EWMA service time to the measured one; network energy unchanged). New `requests` columns `policy` and `actual_ug`, migrated automatically. New endpoints: `POST /reset` (evaluation only; back to config.toml baselines, refused while tasks are in flight) and `GET /policies`.
- `evaluation/`: seeded workloads (`workload.py`; profiles smoke, quiet, bursty, heavy; limits 250/1000/3000 ms with shares 20/60/20%), the runner (`runner.py`; identical workload per policy in a repeat, `/reset` before each policy, shuffled order, cooldown), and analysis (`analyze.py`). CLIs: `scripts/run_eval.py` and `scripts/analyze_eval.py`. Output goes to `results/<timestamp>_<profile>/`.
- Tests: `tests/test_policies.py` (each baseline's choice on the frozen config, round-robin cycle, fallbacks, API policy/reset) and `tests/test_evaluation.py` (workload determinism and shape, replay timing, metrics maths). 67 pass.
- Dry run on 5 local fake nodes (smoke profile, 7 policies): the pipeline works end to end. With today's measured config, `latency_only` prefers the phone (97 ms predicted) over Mumbai (184 + 5 ms over the hotspot); the guide's "always Mumbai" assumed the old RTTs.
- Debayush: nothing to do. The node API is unchanged; just don't be surprised by `policy=` on `/schedule`.

### Suryansh: Debayush's branches don't have the team log yet
- Checked on 2026-11-19: `node-wait-ms` (base 79841e5) and `electricity-maps` (base c86d420) were both created before `docs/TEAM_LOG.md` and the coordination section existed. Sessions on those branches read the old project notes. Debayush's 2026-11-18 status reached Suryansh as a pasted message, and its key points were copied into the handoffs by hand.
- New first handoff for Debayush: merge `origin/main` into both branches.

## 2026-11-18

### Suryansh: stale-estimate fix confirmed live; dispatcher keep-alive set to 3 s
- Live check, the same setup as the first evaluation (live Electricity Maps, phone on PR #2, Debayush's Docker nodes). Results: `measurements/eval_relax_mobilenetv2_20261118_210614.json`.

  | phase | routed to | within limit | p50 / p95 ms | mean µg |
  |---|---|---|---|---|
  | burst 40 @ 1000 ms | edge1 28, edge2 10, stockholm 2 | 31/40 | 712 / 1759 | 32.6 |
  | light traffic, 60 s (1 per 5 s) | edge1 12 | 12/12 | 166 / 200 | 33.2 |
  | burst 40 @ 1000 ms again | edge1 20, edge2 9, **stockholm 10**, mumbai 1 | 23/40 | 554 / 1850 | 51.7 |

- Learned RTT for stockholm: 833 at start, 920 after burst 1 (over the 900 ms budget), 874 after 30 s, 847 after 60 s. edge2: 718 → 372 → 163. So the second burst spilled to Stockholm again (10 vs 2), which wouldn't have happened without relaxation (stuck at 920).
- Found during the run: the dispatcher's httpx client kept idle connections for 5 s, the same as uvicorn's keep-alive timeout on the nodes. A request sent at that instant hits a closing socket (`ReadError`), which would mark a healthy node down. It didn't happen in either evaluation (0 retries, 0 node_down), because health checks every 3 s keep connections fresh. Now `KEEPALIVE_EXPIRY_S = 3.0` in `scheduler/dispatcher.py`, with a test that it stays below uvicorn's default. 48 tests pass.
- Deadline misses in bursts (finding 2, the shared Wi-Fi link) remain; that handoff is still open.

### Suryansh: stale estimates relax toward the measured baseline (fixes finding 1)
- Problem (live evaluation, finding 1): the scheduler learns only from nodes it dispatches to, so after a burst, unused nodes kept their worst learned RTT forever. Stockholm was stuck at 1169 ms, over a 1 s limit's budget, so later bursts couldn't spill to it.
- Fix in `scheduler/latency.py` (`NodeState.relax`): when a node hasn't replied for `estimate_grace_s` (5 s), its learned RTT and service times move toward the baseline in `config.toml`, the gap halving every `estimate_half_life_s` (20 s). Never-learned estimates are untouched, and nodes with tasks in flight (queue > 0) don't relax. If the node is still slow, its next replies teach that again.
- `scheduler/engine.py`: `relax_estimates()` runs before every decision. The Engine takes a `clock` (for tests); `record_rtt` / `record_service` take `now`. New settings `estimate_half_life_s` and `estimate_grace_s` under `[scheduler]` in config.toml.
- Health checks were considered as an RTT source and rejected: `/health` carries no image, so it measures plain round-trip time, not the upload-heavy `rtt` the model uses. Probe inferences would spend energy (and carbon) on measuring.
- `tests/test_stale_estimates.py` (6 tests), including a replay of the evaluation failure: after a burst Stockholm is skipped; 60 s later it takes the spill again. A copy without the fix fails that test. 47 tests pass.
- Debayush: nothing to do. Scheduler-internal; the node API is unchanged.

### Suryansh: first live evaluation (mobilenetv2, all five nodes, live Electricity Maps)
- Setup:
  - Scheduler on Suryansh's laptop, with live carbon from Debayush's unmerged `electricity_maps_fetcher` (loaded from the branch for this run only).
  - Phone running PR #2's `server.py`.
  - edge2 and the clouds on Debayush's laptop (node-wait-ms build, edge2 at 0.13 CPU), all on one phone hotspot.
  - Live grid at the time (g/kWh): IN-SO 606, IN-WE 717, US-MIDA-PJM 398, SE-SE3 36. Every decision used tier `cache` (live).
- Results file: `measurements/eval_live_mobilenetv2_20261118_203457.json`. All 125 requests succeeded and all carried `wait_ms`.

| phase | routed to | within limit | p50 / p95 ms | mean µg |
|---|---|---|---|---|
| quiet, 20 seq, 1 s gaps | edge1 10, edge2 10 | 20/20 | 167 / 278 | 35.6 |
| burst 40 @ 1000 ms | edge1 21, edge2 13, stockholm 6 | 25/40 | 579 / 1876 | 44.3 |
| recovery, 15 seq | edge1 15 | 15/15 | 202 / 312 | 31.1 |
| burst 40 @ 250 ms | edge1 4, mumbai 36 | **0/40** | 1585 / 1978 | 152.8 |
| recovery, 10 seq | edge1 10 | 10/10 | 200 / 296 | 33.9 |

- **wait_ms works.** In the 1000 ms burst, requests waited up to 1270 ms at edge2 and 183 ms at the phone; that's now kept out of RTT. The phone's learned RTT peaked at 371 ms (754 before the fix) and returned to ~140 ms during recovery. What remains in RTT under bursts is real network time: many simultaneous 113 KB uploads on one hotspot.
- **Finding 1, stuck estimates (serious).** After the bursts, nodes that are no longer chosen keep their worst learned RTT: stockholm 1169, mumbai 1892, edge2 563 ms. Stockholm's predicted latency now exceeds the 900 ms budget, so **the next 1 s burst can't spill to Stockholm**, which breaks the main result. The cause: the scheduler only learns from nodes it dispatches to. Fix assigned to Suryansh (open handoffs).
- **Finding 2, the shared link.** In the 250 ms burst, mumbai was the only feasible node (predicted 189 ms), so 36 requests went there and 0/40 met the limit. Mumbai's CPU queue is tiny (5 ms per request); the bottleneck was 36 uploads at once over the Wi-Fi to Debayush's laptop. The model has no term for that.
- The phone's quiet-time RTT was higher than measured earlier today (learned ~137 ms vs `rtt_ms` 37; quiet p50 latency 167 ms). Hotspot conditions vary through the day; record the time with every measurement.
- edge2's learned mobilenetv2 service time was 143 ms (at 0.13 CPU, re-tune pending), so its numbers here aren't final.

### Suryansh: carbon data can no longer stall routing (provider back-off + background refresh)
- Raised by Debayush: the provider fetched synchronously inside each request, and a failed fetch wasn't remembered. With the API slow or down, every request retried every zone.
- Measured before the fix (test with a fetcher that hangs 1.5 s, then fails): **10 requests took 90 s**. After: **under 1 s** in total.
- `scheduler/carbon_provider.py`, `CarbonIntensityProvider`:
  - **Back-off.** After a failed fetch, a zone isn't retried for `retry_after_s` (60 s, `[carbon]` in config.toml). Reads return the last known value (`stale`) or the default meanwhile.
  - **Background mode** (`background=True`). `get()` never fetches. New methods: `needs_refresh` / `record_success` / `record_failure` / `refresh` / `read` / `status`. Inline mode (the default) still fetches in `get()` for scripts and tests; TC7 is unchanged.
  - `fetch` is now a public attribute (was `_fetch`).
- `scheduler/engine.py`: the Engine builds the provider in background mode for every zone in config. It fetches all zones at startup (in parallel with the first health check), then a task checks every `refresh_check_s` (10 s) and fetches due zones in worker threads, each capped at 10 s. Requests only read memory.
- Tier meanings in the logs now: `cache` = a live value fetched less than `cache_ttl_s` ago; `stale` = an older live value (refreshes failing); `default` = never fetched. `live` appears only in inline mode.
- New endpoint `GET /carbon`: per zone value, tier, age and last failure, plus `fetch_calls`.
- `tests/test_carbon_refresh.py` (6 tests): back-off, recovery, stale during back-off, background reads, startup fetch with live values, and the slow-API case above. A temporary copy without background mode fails it (90 s). 41 tests pass.
- Affects Debayush's `electricity-maps` PR: see the updated open handoff. Pass only the fetcher into `create_app`.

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
