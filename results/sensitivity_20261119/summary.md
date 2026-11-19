# Sensitivity sweeps

From `config.toml` at commit `5085a8b`, 2026-11-19T19:49:38. Grid intensity: static defaults from config.toml.

## Key numbers

| Question | Answer |
|---|---|
| Network energy at which Stockholm becomes cleaner than the phone (mobilenetv2) | **0.88 Wh/GB** (config: 2.0) |
| Same for yolov8n_640 | **2.10 Wh/GB** |
| Wall-plug factor k at which the phone stops being cleaner than Stockholm (mobilenetv2) | **2.83** (config: 1.25) |
| Wall-plug factor k at which the phone stops being cleaner than Stockholm (yolov8n_640) | **1.19** (config: 1.25) |
| Phone idle cost at 0.5 W | 109.4 µg/s |
| Requests/s for the phone to pay back its idle power, us_east_1 | **1.21 req/s** (capacity 16.7) |
| Requests/s for the phone to pay back its idle power, stockholm | **2.45 req/s** (capacity 16.7) |
| Edge capacity in the fluid load model (phone + Edge 2) | 33.3 req/s, then spill to stockholm (80.1 µg) |

## Network energy (mobilenetv2, µg per inference)

| Wh/GB | edge1 | mumbai | us_east_1 | stockholm | carbon_aware picks |
|---|---|---|---|---|---|
| 0.0 | 35.4 | 6.1 | 3.6 | 0.3 | stockholm |
| 0.5 | 35.4 | 44.8 | 34.2 | 20.3 | stockholm |
| 1.0 | 35.4 | 83.5 | 64.8 | 40.2 | edge1 |
| 1.5 | 35.4 | 122.2 | 95.4 | 60.2 | edge1 |
| 2.0 | 35.4 | 160.9 | 126.0 | 80.1 | edge1 |
| 2.5 | 35.4 | 199.6 | 156.6 | 100.1 | edge1 |
| 3.0 | 35.4 | 238.3 | 187.2 | 120.0 | edge1 |
| 3.5 | 35.4 | 277.0 | 217.8 | 140.0 | edge1 |
| 4.0 | 35.4 | 315.7 | 248.4 | 159.9 | edge1 |

## Latency limit (mobilenetv2): chosen node and µg

| limit ms | idle: node | µg | feasible | edges busy: node | µg | feasible |
|---|---|---|---|---|---|---|
| 50 | edge1 | 35.4 | False | mumbai | 160.9 | False |
| 75 | edge1 | 35.4 | False | mumbai | 160.9 | False |
| 100 | edge1 | 35.4 | False | mumbai | 160.9 | False |
| 150 | edge1 | 35.4 | True | mumbai | 160.9 | False |
| 200 | edge1 | 35.4 | True | mumbai | 160.9 | False |
| 250 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 300 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 400 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 500 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 700 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 900 | edge1 | 35.4 | True | mumbai | 160.9 | True |
| 1000 | edge1 | 35.4 | True | stockholm | 80.1 | True |
| 1200 | edge1 | 35.4 | True | stockholm | 80.1 | True |
| 1500 | edge1 | 35.4 | True | stockholm | 80.1 | True |
| 2000 | edge1 | 35.4 | True | stockholm | 80.1 | True |
| 2500 | edge1 | 35.4 | True | edge1 | 35.4 | True |
| 3000 | edge1 | 35.4 | True | edge1 | 35.4 | True |

Limit from which each node is fast enough (predicted latency / 0.9), ms:

| node | edges idle | edges busy |
|---|---|---|
| edge1 | 108 | 2308 |
| edge2 | 129 | 2340 |
| mumbai | 210 | 210 |
| us_east_1 | 1003 | 1003 |
| stockholm | 931 | 931 |

## Load, fluid model (mobilenetv2, 1000 ms)

| req/s | mean µg (ours) | edge share |
|---|---|---|
| 1.00 | 35.5 | 100% |
| 3.00 | 35.5 | 100% |
| 5.00 | 35.5 | 100% |
| 7.00 | 35.5 | 100% |
| 9.00 | 35.5 | 100% |
| 11.00 | 35.5 | 100% |
| 13.00 | 35.5 | 100% |
| 15.00 | 35.5 | 100% |
| 17.00 | 35.5 | 100% |
| 19.00 | 35.5 | 100% |
| 21.00 | 35.5 | 100% |
| 23.00 | 35.5 | 100% |
| 25.00 | 35.5 | 100% |
| 27.00 | 35.5 | 100% |
| 29.00 | 35.5 | 100% |
| 31.00 | 35.5 | 100% |
| 33.00 | 35.5 | 100% |
| 35.00 | 37.8 | 95% |
| 37.00 | 40.0 | 90% |
| 39.00 | 42.1 | 85% |

cloud-only 126.0 µg, greenest grid 80.1 µg (flat).

## Idle power break-even (mobilenetv2)

| idle W | vs us_east_1 req/s | vs stockholm req/s |
|---|---|---|
| 0.1 | 0.24 | 0.49 |
| 0.4 | 0.97 | 1.96 |
| 0.7 | 1.69 | 3.43 |
| 1.0 | 2.42 | 4.90 |
| 1.3 | 3.14 | 6.36 |
| 1.6 | 3.86 | 7.83 |
| 1.9 | 4.59 | 9.30 |
| 2.2 | 5.31 | 10.77 |
| 2.5 | 6.04 | 12.24 |
| 2.8 | 6.76 | 13.71 |

Caveats: model predictions at config baselines (no queueing except where stated); the load sweep is a fluid approximation that ignores the shared Wi-Fi link; Edge 2 counts as a second phone.
