# Team log

Shared notes between Suryansh and Debayush.
**Read this at the start of every session. Add an entry with every change** (see "Team and coordination" in the project notes).

Newest entries first. Each entry gives the date, who made it, what changed, and anything the other person must do.

## Open handoffs

Things waiting on someone. Remove an item, in the same commit, when it's done.

- **Debayush:** run `git remote set-url origin https://github.com/Suryansh-Mittal/EdgeAI-private.git` in your clone (repos renamed 2026-12-02). Remove this item when done.
- **Debayush:** branches `cloud-nodes`, `node-wait-ms` and `electricity-maps` are merged and deleted on GitHub. Start new work from `main` (`git fetch --prune`, then delete the local copies with `git branch -d`). Remove this item when done.
- **Suryansh:** model the shared network link in bursts (same evaluation, finding 2). The latency model counts the node's CPU queue but not uploads competing for one Wi-Fi link. Plan: count in-flight bytes per link (all of Debayush's nodes share one) and add a bandwidth term. Could also be presented as a stated limitation.
- **Both:** don't change the running nodes (re-tune, rebuild, recreate, heavy jobs on the Docker laptop) while an evaluation run is in progress. Suryansh announces each run in this list with its start time before starting; Debayush logs node changes here before making them.
- **Suryansh:** YOLO evaluation, edge2 included again (at 0.10 CPU: yolov8n_320 154 ms, yolov8n_640 594 ms vs the phone's 79 / 146).
- **Debayush:** run `python scripts/check_carbon.py` once with your own key in `.env` (all four zones should print live values), and note the result here.
- **Debayush:** rehearse your live parts of `docs/demo_startup.md` (B2 start the Docker nodes, C5 stop/start mumbai for the failover demo) and fix anything in A1/A2/B2 that doesn't match your laptop.
- **Suryansh:** review the `strip-comments` PR (all comments and docstrings removed from code files, runbook Part D line numbers updated). Merge it before the demo only if you're happy with the code tour without docstrings.

## 2026-12-02

### Suryansh: repos renamed; the public one is now `EdgeAI`
- On GitHub, the working repo is renamed `EdgeAI` → `EdgeAI-private` (still private, PRs #1–4 and all branches kept), and the public copy `EdgeAI-Carbon` → `EdgeAI`. Public link: https://github.com/Suryansh-Mittal/EdgeAI. Commits there use GitHub noreply emails.
- Keep working in `EdgeAI-private`; Suryansh refreshes the public repo from its `main`. `docs/demo_startup.md` A1/A4 updated.
- **Debayush:** point your clone at the private repo: `git remote set-url origin https://github.com/Suryansh-Mittal/EdgeAI-private.git`. The old URL now opens the public repo, and pushes there would bypass the cleanup.

### Suryansh: PR #4 merged; public copy of the repo
- Merged PR #4 (strip-comments): no comments or docstrings in the code. 82 tests pass.
- New public repo https://github.com/Suryansh-Mittal/EdgeAI-Carbon: a copy of `main`. `EdgeAI` (this repo) stays private and is where we keep working; the public copy is refreshed from it by Suryansh. `docs/demo_startup.md` A1/A4 now point the judges at the public copy.

## 2026-11-20

### Debayush: comments and docstrings removed from all code files (branch `strip-comments`)
- Every `#` comment and docstring removed from every `.py` file (46 of the 48 had some) (scheduler, node, evaluation, dashboard, scripts, tests), plus the SQL `--` comments in `decision_log.py`'s schema. Every `#` comment removed from the shell scripts, `Dockerfile` and `docker-compose.yml` (shebang lines kept). Functions whose body was only a docstring now hold `pass`.
- Not touched: `config.toml` (its comments carry units and the ⚑ estimate markers), `docs/`, `README.md`, `.env.example`, requirements files. The test fixture's sample `datetime` string is test data, kept.
- No behaviour change: 82 tests pass; all shell scripts pass `bash -n`.
- Seven scripts built their `--help` / usage text from the module docstring (`__doc__`), which is now gone and crashed them (`find_nodes.py`, `find_phone.py`, `run_eval.py`, `sensitivity.py`, `show_decision.py`, `analyze_eval.py`, `plot_eval.py`). They now carry the text as a plain string; `--help` checked on all of them.
- `docs/demo_startup.md` Part D: file:line references updated to the new line numbers (`decision.py:1` docstring is gone, so that row now points at `evaluate` / `choose`; `policies.py` at the policy list and `select`).
- The `make_provider()` docstring nit handoff is gone with the docstring.

### Suryansh: the GitHub repo stays private
- Decided: the repo is not made public for the judges. They see the code on screen (VS Code, runbook Part D) and on GitHub signed in as Suryansh; a judge who wants access later is added as a collaborator. `docs/demo_startup.md` A1/A4 updated.
- Debayush: don't change the repo's visibility.

### Suryansh: judge-day runbook, README, decision viewer
- `docs/demo_startup.md` rewritten as the full runbook for starting everything live in front of the judges: prep before they arrive (screen layout, code visibility), the live start from nothing with what to say at each step, demo scenarios (normal request, policy comparison, tight deadline, burst spill-over, node failure, own image, carbon API fallback), a code tour with file:line, the results table, quick facts for questions, troubleshooting, shutdown. The scheduler commands and snippets were tested against the live scheduler (phone only).
- `README.md` (new): GitHub landing page: what it does, result table and trade-off chart, nodes, decision rule, code map, how to run.
- `scripts/show_decision.py` (new): prints one request from the decision log with every candidate node (grid, tier, queue, predicted ms, compute/network/total µg, feasible) and the measured latency split. Read-only.
- **Debayush:** you have live parts in the runbook: B2 (`docker compose up -d` + health checks, ~20 s), C5 (`docker stop edgeai-mumbai` / `docker start edgeai-mumbai` to show failover). Rehearse them, and check section A1/A2 for your laptop. This replaces the earlier handoff about section 3.

### Suryansh: demo day startup procedure — docs/demo_startup.md
- New `docs/demo_startup.md`: the whole bring-up by hand, in order (day-before checklist, network, phone, Docker nodes, `find_phone.py` / `find_nodes.py`, phone node server, carbon check, scheduler, warm-up + `/reset`, dashboard), what each step should print, what to show in the demo, a troubleshooting table and shutdown. The warm-up and check commands were tested against the live scheduler.
- **Debayush:** read section 3 (your laptop) and the "find_nodes finds no Docker nodes" row, and fix anything that doesn't match your setup (Docker Desktop, firewall, `./models`). Section 0 asks you to `docker compose build` the day before on good internet.

### Suryansh: dashboard demo panel takes your own image (commit 6212902, logged late)
- `dashboard/app.py`: the demo panel has an optional image upload (JPEG/PNG) with a preview; without one it sends the built-in test image as before. The result box now says which image was sent and what the model saw (label counts across the burst, best confidence).
- `dashboard/data.py`: `send()` also returns `labels` (label → count) and `score` (best score). The label and score already come back from `node/server.py` through the scheduler's `/schedule` response; nothing changed there.
- Debayush: nothing required.

## 2026-11-19

### Suryansh: live dashboard with demo panel
- `dashboard/app.py` (Streamlit; run with `.venv/Scripts/python -m streamlit run dashboard/app.py`, http://localhost:8501), refreshing every 10 s:
  - Filters in one row: time window and policy.
  - Headline numbers: requests served, µg CO2 per inference, saving vs cloud-only, share within limit, decision time. The saving uses each decision's own us_east_1 candidate, so it compares the same requests.
  - Node table: up/down, queue, learned RTT and service time, live grid intensity and carbon-data tier.
  - Charts in the shared node colours: carbon per request over time, and where requests went.
  - Latest decisions table: policy, node, why, limit, latency, µg, carbon tier, attempts.
  - Sidebar demo panel: model, latency limit and policy; Send 1 or a burst of 5–60; shows what happened.
- `dashboard/data.py` holds the read-only queries (tested in `tests/test_dashboard.py`). `evaluation/palette.py` holds the node colours shared by dashboard and report charts. `.streamlit/config.toml` sets the light theme.
- Checked in the browser against the real scheduler with 5 local fake nodes: live data, the demo panel's Send 1, axis and label fixes. 82 tests pass. `streamlit` added to requirements.txt.
- Debayush: nothing required. The dashboard is mine (it was unassigned). Run it on the scheduler laptop for the demo.

### Suryansh: cleanup of merged and unused items
- Deleted on GitHub: branches `cloud-nodes`, `node-wait-ms`, `electricity-maps`. Each had 0 commits not in main, and no open PRs.
- Deleted locally on Suryansh's laptop (none of it was in git):
  - local copies of those branches and the three `backup/*-before-strip` branches; each backup's files exist in a commit on main, so only the old trailer messages are gone;
  - `models/`, a byte-identical copy of `~/Downloads/models_for_debayush.zip`; unzip it again for a one-laptop Docker demo;
  - test databases in `data/` (results live in the committed `rows.jsonl`; `scheduler.db` is recreated on start);
  - the aborted partial run.

### Suryansh: first full policy comparison (bursty × 3, live carbon) — results/20261119_201626_bursty
- 7 policies × 3 repeats, 3,493 requests, all ok, no retries; live Electricity Maps throughout. Scheduler started normally (main 754cd15).

| policy | µg/inference | vs cloud-only | over limit | p50 / p95 ms |
|---|---|---|---|---|
| carbon_aware (ours) | 41.6 ± 2.2 | −65% | 13% ± 7 | 182 / 1631 |
| edge_only | 36.5 ± 3.0 | −69% | 16% ± 20 | 225 / 10123 |
| latency_only | 57.6 ± 10.2 | −51% | 5% ± 2 | 167 / 408 |
| greenest_grid | 74.8 ± 0.6 | −37% | 26% ± 2 | 649 / 1044 |
| prd_score | 74.8 ± 0.3 | −37% | 30% ± 3 | 740 / 1046 |
| round_robin | 84.0 ± 1.0 | −29% | 30% ± 8 | 614 / 1909 |
| cloud_only | 118.4 ± 0.1 | — | 49% ± 4 | 800 / 1435 |

- Ours: 65% below cloud-only, 44% below the grid-only baselines (greenest grid, PRD score), and fewer deadline misses than every baseline except latency_only (which spends 38% more carbon). edge_only is 5 µg cleaner but has a 10 s p95 tail (its queue runs away in bursts) and 2× the spread in misses.
- Hysteresis question (repeat 1 had ours putting 79% on edge2): across 3 repeats ours misses 13% vs edge_only 16%, and edge_only skews to edge2 too (68%), so the skew comes from edge2 looking faster in the latency estimates (the phone's learned RTT runs higher), not from hysteresis. No fix needed now; noted as future work (tie-break equal-carbon nodes on latency).
- 250 ms limit is the hard case for everyone (ours 34% over, same as edge_only); that's the shared Wi-Fi link (finding 2).
- Charts in `charts/`. Trade-off chart labels fixed: each label starts past its own error bar and past any other dot at the same height, on a background, with leader lines when moved.

### Suryansh: PR #3 merged (live Electricity Maps in the scheduler)
- Reviewed PR #3:
  - `fetcher_from_env()` in `scheduler/main.py` gives the module-level `app` the live fetcher when `ELECTRICITY_MAPS_API_KEY` is set.
  - `create_app()` still defaults to offline, so tests never call the API.
  - Only the fetcher is passed; the Engine keeps its background-mode provider (refresh off the request path, back-off).
  - The key goes only in the `auth-token` header, never in URLs or logs.
  - The edge2 comment fix is in.
- Merged locally first: no conflicts, 79 tests pass. Then a live check with Suryansh's key:
  - `uvicorn scheduler.main:app` logged `carbon data: live Electricity Maps`, and `GET /carbon` showed tier `cache` for all four zones (IN-SO 568, IN-WE 671, US-MIDA-PJM 387, SE-SE3 46 g/kWh).
  - `scripts/check_carbon.py`: 4/4 zones live, and the key doesn't appear in its output.
- The temporary launcher (Debayush's fetcher loaded from the branch) is no longer needed.
- Nit for Debayush in the handoffs: the `make_provider()` docstring wording.
- Follow-up: added `NODES_HOST=` (set by `scripts/find_nodes.py`) to `.env.example`.

### Debayush: main merged into electricity-maps after PR #2; edge2 network comment
- Merged `origin/main` (PR #2 merge, policy-comparison charts) into `electricity-maps` so PR #3 merges cleanly. Conflicts: this log (kept both sides; the done "finish live carbon data" handoff is removed) and the project notes (kept main's command lines plus the live-carbon line; the Layout note that carbon is "still offline until the electricity-maps PR" now describes the wiring).
- `config.toml`: edge2's `network_kwh_per_gb = 0.0` comment no longer says "same machine as the scheduler" (Suryansh's handoff). Value unchanged.
- Tests: 79 pass.

### Suryansh: PR #2 merged (wait_ms + edge2 re-tune)
- Reviewed PR #2: the `node/server.py` `wait_ms` change is correct; `docker-compose.yml` (edge2 `THREADS=1`, `cpu_quota` 1000) and edge2's `config.toml` baselines with their sources and limitations are sound.
- Checked from the scheduler laptop: edge2 `/health` reports 1 thread; mobilenetv2 p50 **61.6 ms** with 1 s gaps (n=30), matching the phone's 61. Network p95 was 542 ms in that sample (median 58): the hotspot was spiky.
- Merged `origin/node-wait-ms` into main. The only conflict was this log (both sides added entries; kept both). Handoffs updated: the comparison run and the YOLO evaluation are unblocked; the phone gets redeployed from main.
- Phone redeployed from main: its `/root/edgeai/node/server.py` has the same SHA-256 as main's (2c6edcf6…).

### Suryansh: charts for the policy comparison
- `evaluation/compare_charts.py`, drawn by `scripts/run_eval.py` at the end of every run (into `results/<run>/charts/`), or redrawn with `scripts/plot_eval.py results/<run>`:
  1. mean actual µg CO2 per inference by policy (± sd over repeats, % below cloud-only)
  2. share of requests over their limit, per limit (250 / 1000 / 3000 ms, one-hue ordinal ramp)
  3. routing split per policy (100% bars in the node colours used everywhere)
  4. carbon vs deadline misses, one dot per policy
- Ours is drawn in ink and baselines in grey, with the same policy order in every chart (lowest carbon first). Policies that land on the same point share one label (greenest grid and the PRD score both send everything to Stockholm). Nearby labels are spread apart with leader lines.
- Checked by rendering the dry-run data (7 policies) and the aborted partial run (2 policies); fixed label and legend collisions and the title spacing on short charts. Sensitivity charts were re-rendered with the shared title-spacing fix.
- `evaluation/plotstyle.py` now sets `OPENBLAS_NUM_THREADS=1` by default: on Suryansh's laptop numpy failed to allocate per-thread buffers with only 0.5 GB of commit memory free.
- Test: rendering plus the label merge/spread logic. 74 pass.
- Debayush: PR #3 is next in Suryansh's review queue.

### Debayush: live Electricity Maps wired into the scheduler (branch `electricity-maps`)
- `scheduler/main.py`: new `fetcher_from_env()`. It reads `.env`, then returns `electricity_maps_fetcher(key)` when `ELECTRICITY_MAPS_API_KEY` is set, otherwise `offline_fetcher`, and logs which one at startup. The module-level `app` is now `create_app(fetcher=fetcher_from_env())`, so `uvicorn scheduler.main:app` uses live data with a key. `create_app()` itself still defaults to `offline_fetcher`, so tests never call the API even when a developer's `.env` has a key. Only the fetcher is passed; the Engine keeps building its own background-mode provider, as the handoff asked. `make_provider()` is left for scripts.
- Merged `origin/main` again (evaluation framework). Conflicts: this log (kept main's, re-added my entries) and the project notes commands (kept both lines; the live-carbon line now describes the scheduler wiring).
- Tests: new `test_scheduler_uses_live_data_only_when_key_set` in `tests/test_carbon_provider.py`. 72 pass.
- Checked by running the real app with a deliberately invalid key: startup logs `carbon data: live Electricity Maps`, all four fetches fail, every zone falls back to its default (tier `default`, `last_failure_s_ago` shown in `GET /carbon`), and the scheduler keeps serving. A real key wasn't tried from this session; Suryansh's key is the one used in runs.
- Suryansh: review the PR; after merging, the temporary launcher isn't needed (see handoffs).

### Debayush: main merged into electricity-maps
- Merged `origin/main` into `electricity-maps` (and into `node-wait-ms`), so both branches have this log and the coordination rules.
- Kept main's `CarbonIntensityProvider` (background refresh, back-off); `electricity_maps_fetcher` and `make_provider` sit after `static_fetcher`. `.gitignore`: main's version. One test changed for main's rename of `provider._fetch` to `provider.fetch` (`tests/test_carbon_provider.py`). Tests: 52 pass.
- Not done yet: the `create_app()` wiring (steps 2-4 of the handoff above).

### Debayush: edge2 re-tuned with one thread: 0.10 CPU (PR #2)
- Ran on Debayush's laptop 19:40-19:50 IST, plugged in, high-performance mode. **This overlapped Suryansh's comparison run (started 19:29) and is why it was aborted.** From now on node changes get logged here first, per the new "Both" handoff.
- `docker-compose.yml`: edge2 `THREADS: "1"` (commit 99b3416; the clouds keep 2) and `cpu_quota` 2200 → **1000** (0.10 CPU, 10 ms period). Rebuilt edge2 on the laptop with `docker compose up -d --force-recreate edge2`; `/health` shows `"threads":1`.
- Tuner (`scripts/tune_edge2.py --tol 0.05`, 1 s gaps, n=40 per step): 0.50 → 7 ms, 0.22 → 22, 0.15 → 38, 0.12 → 52, 0.11 → 56, 0.10 → 56-66 ms. Smooth this time, unlike the 0.12/0.13 cliff with 2 threads. Didn't get within 5% in 8 steps and kept 0.10. Full log: `measurements/edge2_retune_20261119.log`.
- edge2 at 0.10 CPU vs the phone (p50 ms):

  | | phone | edge2 | file |
  |---|---|---|---|
  | mobilenetv2, 1 s gaps | 61 | 65.8 (p95 85.7) | `measurements/edge2_mobilenetv2_t1_gap1s_20261119_194954.json` |
  | mobilenetv2, back-to-back | 30 | 79.6 (p95 159.3) | `measurements/edge2_mobilenetv2_t1_20261119_195006.json` |
  | yolov8n_320, 1 s gaps | 79 | 154.3 | tuner log (n=40) |
  | yolov8n_640, 1 s gaps | 146 | 593.8 | tuner log (n=40) |

- `config.toml` (edge2 only): `service_ms` baselines now 65.8 / 154.3 / 593.8 with their sources, and the CPU-limit comment rewritten with both known limitations (matches the phone only with gaps; YOLO 2-4x slower). `rtt_ms` unchanged; it's measured from the scheduler's laptop.
- Also merged current `origin/main` (sensitivity sweeps) into `node-wait-ms`; only this log conflicted. 73 tests pass.
- Suryansh: merge PR #2, then re-run the comparison. The YOLO evaluation can include edge2 again.

### Suryansh: sensitivity sweeps and charts (offline)
- `evaluation/sensitivity.py` + `scripts/sensitivity.py`: five sweeps computed with the scheduler's own model (`evaluate()` / `select()`), no devices needed. Output: `results/sensitivity_20261119/` (5 charts, `summary.md` tables, `summary.json`). Static grid defaults from config.toml.
- Key numbers with today's measured config:
  - **Network energy crossover: 0.88 Wh/GB** (mobilenetv2). Below it Stockholm is cleaner than the phone; config uses 2.0. For yolov8n_640 it is 2.10 Wh/GB, right at the config value, hence the YOLO near-tie. (Guide's Pi estimate: 0.96.)
  - **Wall-plug k break-even: 2.83** (mobilenetv2), **1.19** (yolov8n_640); config k = 1.25.
  - **Latency limit, edges busy (2 s queued):** below 250 ms nothing is feasible (fastest = Mumbai); 250–900 ms only Mumbai; from ~933 ms Stockholm; from 2.5 s the queued phone again. Exact thresholds are in summary.md.
  - **Idle break-even:** the phone's 0.5 W idle costs 109 µg/s and pays back at **1.2 req/s vs us-east-1** and **2.5 req/s vs Stockholm**, against a capacity of ~17 req/s. (Guide's Pi: 4.7 and 11 req/s.)
  - **Load (fluid model):** the edges absorb ~33 req/s (phone + Edge 2), then the excess spills to Stockholm. This ignores the shared Wi-Fi link, so it is an upper bound.
- Charts follow the dataviz method: fixed colour per node, palette validated (all hard checks pass; low-contrast slots get direct labels plus the summary table), checked by rendering and fixing label collisions.
- `tests/test_sensitivity.py`: crossovers agree with decide() on either side, guide's idle example (472.5 µg/s, 4.66 req/s) reproduced, limit thresholds, fluid model. A break-even k below 1 is reported as "none" (the phone is dirtier even with a lossless charger). 73 tests pass.
- Added `matplotlib` to requirements.txt.

### Suryansh: first full comparison aborted (edge2 re-tuned mid-run)
- Started 19:29 (bursty × 3, live carbon). Debayush began re-tuning edge2 during the run, which changes edge2 and loads the cloud containers' CPU, so policies would have been measured on different setups. Stopped at 19:38 after 2 of 21 policy runs (edge_only 34.6 µg, 177/178 within limit; latency_only 46.6 µg, 175/178). The partial data was later deleted (not evaluation data).
- New handoff for both of us: no node changes during an announced run. The comparison re-runs after the edge2 re-tune is committed.

### Suryansh: evaluation framework (policies, workloads, runner, analysis)
- `scheduler/policies.py`: ours (`carbon_aware`) plus the guide's baselines (`cloud_only` → us_east_1, `edge_only`, `round_robin`, `latency_only`, `greenest_grid`, `prd_score` = 0.6·CI + 0.4·ms), selected per request with `POST /schedule?policy=`. All policies choose from the same `evaluate()` candidates, so predictions and logs are comparable. Hysteresis and round-robin memory are kept per policy.
- Scheduler: replies and the SQLite log now include `policy`, `decision_us`, and `actual_gco2_ug`, the carbon of what actually ran (compute energy rescaled from the predicted EWMA service time to the measured one; network energy unchanged). New `requests` columns `policy` and `actual_ug`, migrated automatically. New endpoints: `POST /reset` (evaluation only; back to config.toml baselines, refused while tasks are in flight) and `GET /policies`.
- `evaluation/`: seeded workloads (`workload.py`; profiles smoke, quiet, bursty, heavy; limits 250/1000/3000 ms with shares 20/60/20%), the runner (`runner.py`; identical workload per policy in a repeat, `/reset` before each policy, shuffled order, cooldown), and analysis (`analyze.py`). CLIs: `scripts/run_eval.py` and `scripts/analyze_eval.py`. Output goes to `results/<timestamp>_<profile>/`.
- Tests: `tests/test_policies.py` (each baseline's choice on the frozen config, round-robin cycle, fallbacks, API policy/reset) and `tests/test_evaluation.py` (workload determinism and shape, replay timing, metrics maths). 67 pass.
- Dry run on 5 local fake nodes (smoke profile, 7 policies): the pipeline works end to end. With today's measured config, `latency_only` prefers the phone (97 ms predicted) over Mumbai (184 + 5 ms over the hotspot); the guide's "always Mumbai" assumed the old RTTs.
- Debayush: nothing to do. The node API is unchanged; just don't be surprised by `policy=` on `/schedule`.

### Debayush: main merged into node-wait-ms; PR #2 status
- Merged `origin/main` into `node-wait-ms` (and into `electricity-maps`), so both branches have this log and the coordination rules. Tests: 48 pass on this branch.
- `wait_ms` (`node/server.py`, PR #2): done. The Docker nodes on Debayush's laptop were rebuilt from this branch on 2026-11-18 and all four return `wait_ms`. Burst test, 10 concurrent mobilenetv2 requests on a local node: `wait_ms` 0.2, 9, 18, 29, 40, 49, 58, 69, 79, 91 ms with `service_ms` flat at 9-14 ms.
- `scripts/tune_edge2.py` now waits 1 s between requests by default (`--gap 0` = old back-to-back), to match how the phone's 60 ms was measured.
- edge2 re-tune, not finished. Laptop plugged in, high-performance mode:
  - At the committed 0.22 CPU, mobilenetv2 took 36 ms with 1 s gaps, faster than the phone. The 68 ms measured from Suryansh's laptop was probably on battery or a lower power mode.
  - The tuner then chose 0.13 CPU (`cpu_quota` 1300): mobilenetv2 62-73 ms, p95 141 ms; yolov8n_320 8.7 s and yolov8n_640 10.6 s (phone 79 / 146 ms). Between 0.12 and 0.13 CPU mobilenetv2 jumps from 97 to 62 ms.
  - Likely cause (untested): `THREADS=2` on a fraction of one CPU; onnxruntime and ncnn worker threads spin while waiting and use up the quota. `docker-compose.yml` now runs edge2 with `THREADS=1` (the clouds keep 2); re-tune with it, then commit `cpu_quota` and the numbers here.
  - On Debayush's laptop, `docker compose up -d --force-recreate` puts edge2 back to the committed 0.22. 0.13 was never committed.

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

### Suryansh: coordination files (this log, project notes sections)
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
