# Presenter guide: Carbon-Aware Scheduling of AI Inference Across Edge and Cloud

This guide goes with `EdgeAI_Carbon_Review.pptx` (25 slides). It covers:

1. The whole idea in one minute
2. The workflows: how a request moves through the system, how the scheduler decides, how carbon data is fetched, how the numbers are worked out, and how the project will be built and evaluated
3. A slide-by-slide explanation: what each slide says, why it is there, and what to say
4. How to work out every number on the results slides by hand
5. Likely examiner questions, with answers

All numbers in the deck are **analytical estimates**. They come from a formula plus published figures. Nothing has been measured or simulated yet. Say this early and say it plainly, because examiners trust it more than vague claims.

---

## 1. The whole idea in one minute

When someone sends an AI inference request (here, an image to classify with MobileNetV2), it can run in several places:

- **Edge:** a Raspberry Pi 4 on your desk, powered by the South Indian grid.
- **Cloud:** a data centre in Mumbai (nearest), us-east-1 in Virginia (the cloud the original PRD used), or Stockholm (a very clean grid).

Each place has a different **grid carbon intensity** (grams of CO₂ per kWh), a different **energy cost per inference**, a different **network distance**, and a different **queue**.

The obvious approach is "send it to the cleanest grid". That is wrong. What matters is **grams of CO₂ for this one task**:

> gCO₂ per task = energy used for this task × carbon intensity of the electricity used

A Pi uses only about 0.23 J per inference. Sending a 120 KB image across the internet to a cloud costs about 0.86 J of network energy. So the Pi, even on a dirty grid, emits less per inference (≈40 µg) than any cloud (82–187 µg).

The scheduler:

1. predicts each node's latency,
2. drops any node that would be too slow for this request,
3. picks the lowest gCO₂ per task among the rest.

When the Pi gets busy and its queue would push latency past the limit, work spills over to the cleanest cloud that is still fast enough (Stockholm).

**One-line pitch:** *"Carbon-aware routing has to count energy per task, not just grid intensity. Once you do, a tiny edge device beats a cleaner-grid cloud, and the scheduler only uses the cloud when the edge is too busy."*

---

## 2. Workflows

### 2.1 Request lifecycle (end to end)

This is the main workflow. It matches the architecture on slide 11.

```
 1. Client ──POST /schedule {image, latency_limit_ms}──▶ Scheduler (FastAPI)
 2. Scheduler reads carbon intensity for each node's zone   (Carbon cache)
 3. Scheduler predicts latency for each healthy node        (Latency estimator)
 4. Scheduler computes gCO₂/task for each node              (Decision function)
 5. Scheduler filters by latency, picks min gCO₂            (Decision function)
 6. Scheduler sends the task to the chosen node             (Dispatcher: HTTP or MQTT)
 7. Node runs MobileNetV2 INT8, returns {label, service_time_ms}
 8. Scheduler updates that node's moving-average service time and queue count
 9. Scheduler logs the decision: all candidates' latency + gCO₂, the choice,
    the actual latency, carbon data age              → SQLite
10. Client receives {prediction, routed_to, latency_ms, gco2}
11. Streamlit dashboard reads SQLite every 10 s → live charts
```

The four parts inside the scheduler:

| Part | Job | Detail |
|---|---|---|
| **Carbon cache** | Know each zone's gCO₂/kWh right now | Electricity Maps API, cached for 5 minutes, with a fallback chain (2.3) |
| **Latency estimator** | Predict how long each node would take | `RTT + (tasks already queued + 1) × average service time`. The average is an EWMA (exponentially weighted moving average), so it adapts as the node gets faster or slower. |
| **Decision function** | Choose the node | Filter, then minimise carbon (2.2) |
| **Dispatcher** | Send the task | One interface, `dispatch(node, task)`, so HTTP and MQTT nodes look the same to the rest of the code |

Why log every candidate and not only the winner? Because the log becomes your evaluation dataset. Later you can show *why* each choice was made.

### 2.2 Decision workflow (the core algorithm, slide 12)

```
for each healthy node i:
    L_i = rtt_i + (queue_i + 1) × svc_i          # predicted latency (ms)
    G_i = E_i·PUE_i·CI_i + E_net·CI_path         # predicted gCO₂ for this task

feasible = { i : L_i ≤ 0.9 × latency_limit }
if feasible:
    choose argmin G_i        (5% hysteresis)
else:
    choose argmin L_i        (fallback)
```

Step by step:

1. **Skip unhealthy nodes.** A node that misses heartbeats is marked down and never considered.
2. **Predict latency.** Network round trip (including image upload) plus waiting for the tasks ahead of it plus its own run time. Queueing is the reason a busy Pi can end up slower than a faraway cloud.
3. **Predict carbon.** Use the per-task formula (2.4).
4. **Filter.** Keep only nodes predicted to finish within **90%** of the request's limit. The 10% headroom absorbs prediction error.
5. **Minimise.** Among feasible nodes, pick the lowest gCO₂. Break ties on latency.
6. **Hysteresis.** If the node used last time is within 5% of the best, keep using it. This stops routing from flipping back and forth between two almost-equal nodes ("flapping").
7. **Fallback.** If no node can meet the limit, pick the fastest one. A late answer beats no answer, and the miss is logged.

The academic name for this is the **ε-constraint method**: optimise one objective (carbon) and turn the other (latency) into a constraint. It is better than a weighted sum because you never have to justify arbitrary weights, and it matches what users actually want ("answer within X ms; after that, be as green as possible").

**Example walk-through (slide 17 logic):**

- *Quiet period, limit 1 s:* every node is feasible. The Pi has the lowest gCO₂ (40 µg), so the Pi is chosen.
- *Burst, the Pi has 2 s of queued work, limit 1 s:* the Pi is predicted at ~2,070 ms and gets filtered out. Feasible nodes are Mumbai (187 µg), Stockholm (82 µg) and us-east-1 (141 µg). Stockholm is chosen.
- *Burst, limit 250 ms:* us-east-1 (~298 ms) is also filtered out, and Stockholm (~218 ms) is still chosen.
- *Limit 5 ms:* nothing is feasible, so the fallback picks the fastest node, Mumbai.

### 2.3 Carbon-data workflow (fallback chain)

```
need CI for zone Z
 ├─ cached value younger than 5 min?  → use it             ("cache")
 ├─ else call Electricity Maps API
 │     ├─ success → store + use                              ("live")
 │     └─ failure/timeout:
 │           ├─ have a previous value? → use it, log its age ("stale")
 │           └─ else → use static default for Z              ("default")
```

Why: a free API can be slow, rate-limited or down. The scheduler must never stop routing because of it. Logging which tier was used shows how fresh the carbon data was for every decision. Test case TC7 checks this.

### 2.4 Carbon-accounting workflow (how a node's gCO₂ is worked out)

```
E_compute = (P_active − P_idle) × service_time × PUE      [joules]
E_network = data_size_GB × network_kWh_per_GB × 3.6e6     [joules]
CI_path   = (CI_origin + CI_node) / 2                      [gCO₂/kWh]

gCO₂ = (E_compute × CI_node + E_network × CI_path) / 3.6e6
```

- **Marginal energy:** `P_active − P_idle` counts only the *extra* power used because of this task. Idle power is handled separately in the break-even analysis (slide 19).
- **PUE (Power Usage Effectiveness):** cloud data centres spend extra energy on cooling and power delivery. We use 1.135. On a Pi on a desk it is 1.0.
- **Network energy** is charged at the average of the two ends' grids, because the path crosses both. This is a simplification, and slide 22 admits it.
- **3.6 × 10⁶** converts joules to kWh (1 kWh = 3,600,000 J).

### 2.5 Build workflow (testbed, slide 13, budget = one Pi 4)

| Node | How it is built | Why |
|---|---|---|
| Edge 1 | Real Raspberry Pi 4 running the inference container | Real hardware for real latency/power |
| Edge 2 | Same container in Docker on a laptop, limited to Pi-like CPU, with the Pi's power profile | A second edge node without buying a second Pi |
| Cloud ×3 | Docker containers on the laptop, each tagged with a carbon zone (Mumbai / us-east-1 / Stockholm), with realistic network delay added by `tc netem` | Emulating cloud regions is common in research and costs nothing |
| Real cloud (later) | Azure for Students ($100 credit, no card) or another free tier | One genuine cloud node for validation |
| Power | Published Pi 4 figures (2.7 W idle, 6.4 W loaded); a USB power meter if the college lab has one | codecarbon can't read real power on a Pi |

### 2.6 Evaluation workflow (slides 13 and 23)

1. **Measure** (Week 1): Pi service time and power, laptop node service time, network RTTs.
2. **Replace estimates** in the model with the measured numbers.
3. **Run the workload:** Poisson arrivals (random, like real traffic) with a daytime peak and short bursts. Each task gets a limit of 250 ms, 1 s or 3 s.
4. **Run each policy** on the same workload: cloud-only, edge-only, round-robin, latency-only, greenest-grid, the original PRD score, and ours.
5. **Measure** µg CO₂ per inference, p50/p95 latency, the share of tasks over their limit, routing split and decision overhead.
6. **Sensitivity sweeps:** network energy, latency limit, load, Pi idle power.
7. **Report** with repeated runs (mean ± spread).

### 2.7 Development workflow (time plan, slide 23)

| Phase | Dates | Output | Milestone |
|---|---|---|---|
| Design & analysis | 9–13 Oct | PRD review, corrected model, test plan, this deck | **Done** |
| Week 1: Hardware | 14–20 Oct | Pi set up, Docker nodes running, power/latency measured | Real numbers replace estimates |
| Week 2: Scheduler core | 21–27 Oct | Decision function, latency estimator, mock carbon provider, unit tests TC1–TC10 | All tests pass |
| Week 3: Integration | 28 Oct–3 Nov | Electricity Maps live, Streamlit dashboard, free cloud node | Live end-to-end demo |
| Week 4: Evaluation | 4–10 Nov | Baseline comparison, sensitivity sweeps, report | Results & report |

---

## 3. Slide by slide

**Timing.** For a 15-minute first review, cover slides 1–10 and 23 (about 1 minute each), then skip to 24. For a 25-minute second review, go through everything and spend extra time on 15–20.

### Slide 1: Title
Introduce yourself and the project in one sentence. Say straight away that the design is complete and the numbers are analytical estimates. Saying it first protects you from "did you measure this?" later.

### Slide 2: What this talk covers
A map from each marking criterion to slides. Point at it for 10 seconds: "so you can see where each criterion is covered". Examiners mark faster when they can tick boxes.

### Slide 3: Why this matters *(Motivation)*
Three numbers:
- **~1.5%** of global electricity goes to data centres (IEA, *Energy and AI*, 2025), and AI is the fastest-growing part.
- **~60%** of Google's ML energy went to inference, not training (Patterson et al., 2022). Inference runs millions of times, so it dominates.
- **18×**: Sweden's grid is ~35 g/kWh and South India's is ~630 g/kWh. The same computation can have very different emissions depending on where it runs.

Close with the question at the bottom of the slide.

### Slide 4: Problem statement *(Motivation)*
The diagram: a request goes to the scheduler, which chooses between four nodes. Explain the trade-off. Mumbai is fastest, Stockholm is cleanest, the Pi uses the least energy, and us-east-1 is what the original plan used. No single node is best on everything, which is why a scheduler is needed.

### Slide 5: Objectives
Five verbs, each measurable:
1. **Build:** a working scheduler on one real Pi plus emulated nodes.
2. **Model:** carbon per task, per node.
3. **Constrain:** the latency limit is a hard rule, not a weight.
4. **Reduce:** at least 30% less CO₂ than cloud-only, with under 1% of tasks over their limit.
5. **Evaluate:** five-plus baselines and sensitivity tests.

### Slide 6: Hypotheses
- **H1:** Per-task carbon, not grid intensity, decides the greenest node. *Testable:* compare µg per inference across nodes.
- **H2:** Carbon-aware routing cuts emissions by at least 30% against cloud-only while keeping limit violations under 1%. *Testable:* run the policies on the same workload.
- **H3:** Grid-only and mixed-unit scores pick the wrong node. *Testable:* they choose Stockholm, but Stockholm is not the lowest-carbon node.

If asked "why these hypotheses", say H1 is the scientific claim, H2 is the engineering target, and H3 tests the original design.

### Slide 7: Problem survey *(related work)*
Two research groups and one metric:
- **Carbon-aware computing:** Google CICS (Radovanović 2022) shifts batch load to cleaner hours. *Let's Wait Awhile* (Wiesner 2021) delays flexible cloud jobs. CarbonScaler (Hanafy 2024) scales resources with carbon. Ecovisor (Souza 2023) gives apps a view of energy and carbon. **All of them are cloud-only and mostly for delay-tolerant work.**
- **Carbon-aware inference:** Clover (Li 2023) is the closest, but it works inside one data centre.
- **Edge offloading:** Neurosurgeon (Kang 2017) splits a neural network between phone and cloud to save latency and energy, **but ignores where the electricity comes from.**
- **Metric:** the Green Software Foundation's SCI = (E·I + M)/R, now ISO/IEC 21031:2024. We use it to define carbon per inference.

### Slide 8: The gap
Carbon work knows the grid but not the edge. Edge work knows the device but not the grid. This project joins them, per request. The bottom line on the slide is a strong talking point: *our own first plan had the same blind spot.*

### Slide 9: Subject knowledge, the building blocks
Six concepts, about 15 seconds each:
1. **Carbon intensity:** g/kWh, varies by region and hour. Sources: Electricity Maps, WattTime.
2. **Average vs marginal:** average is the mix of all plants; marginal is the plant that ramps up for extra load. Marginal is arguably more correct for decisions, but average is what the free API gives. Say so.
3. **Energy per inference:** extra power × time.
4. **PUE:** the data-centre overhead multiplier, ~1.1–1.2.
5. **Network energy:** moving data costs energy. Recent estimates are around 0.002 kWh/GB (older studies give much higher figures). For small models it dominates.
6. **Queueing latency:** latency = round trip + queue wait + service time.

### Slide 10: Carbon per task, the model
**This is the most important slide. Know it cold.**
- The formula: see workflow 2.4.
- **What the PRD got wrong:**
  - `0.6 × CI + 0.4 × latency` adds g/kWh to milliseconds. Different units can't be added. Change ms to s and the result flips, so the 0.6/0.4 weights mean nothing.
  - It assumed 0.001 kWh = 3,600 J per inference for *every* node. A Pi really uses ≈0.23 J, so the figure was ~10,000× too high, and using the same value for all nodes hides the Pi's advantage.
  - With those numbers, the edge grid (620) is dirtier than the cloud grid (450), so every task sent to the edge counted as a carbon *loss*. The ≥30% goal was impossible.
- **The fix:** rank nodes by gCO₂ per task, use per-node energy, and treat latency as a filter.

### Slide 11: System architecture *(Methodology)*
Walk through workflow 2.1 using the picture: client, scheduler with its four parts, the three node types, and logging to SQLite feeding the Streamlit dashboard.

### Slide 12: Decision algorithm *(Methodology)*
Walk through workflow 2.2: predict, filter, minimise, fall back. Name the ε-constraint method.

### Slide 13: Testbed and evaluation plan *(Methodology)*
The left table is workflow 2.5. The right side is workflow 2.6. Stress that the only cost is one Pi 4, and that emulated nodes are standard practice in research.

### Slide 14: Results divider
Say: "Everything in this section comes from the model on slide 10, using published figures. These are predictions the experiments will test."

### Slide 15: Worked example, carbon per inference *(table)*
Per-node numbers (worked out in section 4):

| Node | Grid | Compute µg | Network µg | Total µg | Latency ms |
|---|---|---|---|---|---|
| Pi 4 | 630 | 40.1 | 0 | **40** | 72 |
| Mumbai | 660 | 32.2 | 154.8 | 187 | 58 |
| us-east-1 | 390 | 19.0 | 122.4 | 141 | 298 |
| Stockholm | 35 | 1.7 | 79.8 | 82 | 218 |

Three takeaways (on the slide): the Pi is lowest despite the dirtiest grid (≈72% below us-east-1), network transfer dominates cloud emissions, and the fastest node is the dirtiest.

Point out the units: **micrograms**. The PRD's example of 12.3 g per task was about 100,000× too high.

### Slide 16: Per-inference CO₂ by node *(graph)*
The same data as a stacked bar chart. Green is compute and orange is network. The visual point is that the orange (network) part is what makes the cloud expensive.

### Slide 17: Expected behaviour of each policy *(table)*
How each routing policy behaves:
- **Cloud-only (us-east-1):** ≈141 µg, ~300 ms. It misses the 250 ms interactive limit every time.
- **Latency-only:** always Mumbai. Fastest, but the worst carbon (≈187).
- **Greenest grid / PRD score:** both pick Stockholm (≈82) because they look at grid intensity alone. That proves H3.
- **Edge-only:** ≈40, but a Pi serves at most ~16 requests/s (1 ÷ 0.062 s), and beyond that its queue grows without limit.
- **Ours:** ≈40 when quiet, and up to ~61 (halfway between the Pi and Stockholm) when bursts push half the work to Stockholm.

Predicted saving against cloud-only: (141 − 61)/141 ≈ 57% in the heavy case and (141 − 40)/141 ≈ 72% in the quiet case. Both are above the 30% target.

### Slide 18: Sensitivity to network energy *(graph, analytical skills)*
Network energy per GB is the most uncertain input. Published values vary a lot, and some researchers argue the *extra* energy for one more request is close to zero. The chart varies it from 0 to 4 Wh/GB:
- The Pi is a flat line (it sends nothing over the WAN).
- The cloud lines rise.
- **Crossover at ≈1.0 Wh/GB:** below it Stockholm beats the Pi, and above it the Pi wins.

The point to make: *this is why the scheduler computes carbon from parameters instead of hard-coding "prefer the edge". Whichever assumption is true, it routes correctly.* This slide is strong evidence of analytical skill.

### Slide 19: Break-even, when the Pi pays for idle power *(graph, analytical skills)*
The marginal view ignores the Pi's idle draw (2.7 W, all day). Counting it:
- Idle cost = 2.7 W × 630 g/kWh ≈ **472 µg every second** (≈1.7 g/hour).
- Each request served on the Pi instead of us-east-1 saves 141 − 40 ≈ 101 µg.
- Break-even = 472 / 101 ≈ **4.7 requests/s**. Against Stockholm: 472 / 41 ≈ **11 requests/s**.
- The Pi can serve ~16 requests/s, so break-even is reachable, but only on a busy Pi.

Takeaway: edge inference makes sense for busy deployments, and idle edge nodes should sleep. That is future work, and saying it shows maturity.

### Slide 20: Test cases *(table)*
Ten planned unit tests for the decision function, each with an expected result taken from the model. Group them when you talk:
- **Normal and load:** TC1 (idle, so the Pi), TC2 (edge busy, so Stockholm), TC3 (tight limit, so us-east-1 is filtered out).
- **Edge cases:** TC4 (nothing feasible, so fall back to the fastest), TC5 (unhealthy node skipped), TC6 (all down, so an error and no silent loss).
- **Robustness:** TC7 (carbon API down, so last known value, then default), TC8 (hysteresis stops flapping).
- **Sensitivity:** TC9 (network energy 0, so Stockholm), TC10 (heavy model on the Pi, so cloud).

### Slide 21: What is original *(Originality)*
1. Per-task carbon that **includes network transfer**. Most carbon-aware schedulers rank by grid intensity alone.
2. **Latency as a hard constraint** (ε-constraint), with no arbitrary weights.
3. **Fastest ≠ greenest:** the nearest region is the dirtiest choice.
4. **Idle break-even analysis:** when edge hardware actually reduces total emissions.
5. A **near-zero-cost, reproducible testbed**.

### Slide 22: Analysis and limitations *(Analytical skills)*
The left column covers what you discovered, and the right covers where you could be wrong. Being open about limitations scores well. The key limitations: all numbers are estimates, the model uses average rather than marginal intensity, network energy is uncertain, cloud nodes are emulated, embodied carbon is excluded, and there is one model and one task type.

### Slide 23: Time plan
See workflow 2.7. Design is done and hardware is starting now. Each week ends with a concrete milestone.

### Slide 24: Conclusion
Three points: the insight (per-task carbon), the prediction (≈57–72% saving, above the target) and the next steps (meter the Pi, build, test, evaluate). Then take questions.

### Slide 25: References
Leave it up during questions.

---

## 4. Working out every number by hand

Inputs:
- Pi 4: idle 2.7 W, loaded 6.4 W, ~62 ms per inference (MobileNetV2 INT8 plus preprocessing).
- Cloud VM: 2 vCPUs. Cloud Carbon Footprint coefficients are 0.74 W/vCPU minimum and 3.5 W/vCPU maximum, so idle is 1.48 W and loaded is 7.0 W. ~28 ms per inference, PUE 1.135.
- Request: ~120 KB (image plus response) = 1.2 × 10⁻⁴ GB. Network energy 0.002 kWh/GB.
- Grids (g/kWh): South India 630, Mumbai 660, us-east-1 390, Stockholm 35.

**Energy**
- Pi compute: (6.4 − 2.7) × 0.062 = **0.229 J**
- Cloud compute: (7.0 − 1.48) × 0.028 × 1.135 = **0.175 J**
- Network: 1.2 × 10⁻⁴ GB × 0.002 kWh/GB = 2.4 × 10⁻⁷ kWh = **0.864 J**

**Carbon** (J × g/kWh ÷ 3.6 × 10⁶ = g; × 10⁶ = µg)
- Pi: 0.229 × 630 / 3.6 = **40.1 µg**
- Stockholm: 0.175 × 35 / 3.6 = 1.7 compute, plus 0.864 × (35 + 630)/2 / 3.6 = 79.8 network, for **81.5 µg**
- us-east-1: 0.175 × 390 / 3.6 = 19.0, plus 0.864 × 510 / 3.6 = 122.4, for **141.4 µg**
- Mumbai: 0.175 × 660 / 3.6 = 32.2, plus 0.864 × 645 / 3.6 = 154.8, for **187.0 µg**

(Dividing by 3.6 rather than 3.6 × 10⁶ gives µg directly, because the 10⁶ cancels.)

**Latency** = round trip (incl. upload) + service: Pi 10 + 62 = 72 ms; Mumbai 30 + 28 = 58; Stockholm 190 + 28 = 218; us-east-1 270 + 28 = 298.

**Reduction against cloud-only:** 1 − 40.1/141.4 = **72%**.

**Network crossover:** Stockholm = 1.7 + 39.9 × c µg, where c is in Wh/GB. Set this equal to 40.1 and c ≈ **0.96 Wh/GB**.

**Pi capacity:** 1 / 0.062 s ≈ **16 requests/s**.

**Idle break-even:** 2.7 W × 630 / 3.6 = 472.5 µg/s; 472.5 / (141.4 − 40.1) = **4.7 req/s**; 472.5 / (81.5 − 40.1) = **11.4 req/s**.

---

## 5. Likely questions and answers

**Q: Did you measure any of this?**
Not yet. The numbers come from an analytical model with published inputs. Week 1 replaces them with measurements from the Pi. The model is useful now because it showed the original design couldn't reach its goal, and it tells us exactly what to measure.

**Q: Why not just always use the edge?**
Two reasons. Under load, the Pi's queue breaks latency limits (it peaks at ~16 req/s). And if network energy is low (below ~1 Wh/GB) or the model is heavy, a clean cloud really is greener. The scheduler handles both automatically.

**Q: Why not a weighted score like the PRD?**
Adding g/kWh to ms has no physical meaning, and the weights change with units. A constraint is clearer: meet the limit, then be as green as possible.

**Q: Why average and not marginal carbon intensity?**
Average is what the free API gives and is the usual accounting standard (it is what SCI uses). Marginal (WattTime MOER) is arguably better for decisions, so it is listed as a limitation and as future work.

**Q: Isn't 0.002 kWh/GB uncertain?**
Yes. That is why slide 18 sweeps it and shows the crossover. The design doesn't depend on the exact value.

**Q: What about embodied carbon of the Pi?**
It is not included yet. It is the M term in SCI, and adding it would make the edge case slightly weaker. It is listed as a limitation.

**Q: How is this different from Clover or CarbonScaler?**
They work inside the cloud, on batch or elastic work, at the level of a data centre or a cluster. This project routes individual interactive requests across edge *and* multiple cloud regions, and it counts network energy.

**Q: Why emulate the cloud?**
Budget: the only purchase is one Pi 4. Emulating with Docker and `tc netem` is standard in research, and one real free-tier cloud node will validate it in Week 3.

**Q: What happens if the carbon API goes down?**
The fallback chain: cached value, then last known value, then a static default. Routing never stops, and every decision logs how fresh its data was (TC7).

**Q: How fast is the scheduler itself?**
The decision is a loop over a handful of nodes, so it takes microseconds, far below the PRD's 500 ms overhead budget. This will be measured in Week 2.

**Q: Why MobileNetV2 INT8?**
It is small, accurate enough, and runs fast on a Pi 4 (tens of milliseconds with quantised PyTorch). It is the standard edge benchmark model.

**Q: What would you do with more time?**
Temporal shifting for tasks that can wait, carbon-aware model selection (bigger or smaller model per request), sleeping idle edge nodes, marginal carbon signals, and embodied carbon accounting.
