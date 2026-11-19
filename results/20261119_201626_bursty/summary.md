| policy | µg CO2 / inference | saving vs cloud-only | over limit | p50 ms | p95 ms | routing split | decide µs |
|---|---|---|---|---|---|---|---|
| carbon_aware | 41.6 ± 2.2 | 65% | 13% ± 7 | 182 | 1631 ± 1069 | edge2 72%, edge1 23%, mumbai 5% | 70 |
| cloud_only | 118.4 ± 0.1 | 0% | 49% ± 4 | 800 | 1435 ± 15 | us_east_1 100% | 62 |
| edge_only | 36.5 ± 3.0 | 69% | 16% ± 20 | 225 | 10123 ± 16935 | edge2 68%, edge1 32% | 64 |
| round_robin | 84.0 ± 1.0 | 29% | 30% ± 8 | 614 | 1909 ± 883 | edge1 20%, edge2 20%, mumbai 20%, stockholm 20%, us_east_1 20% | 64 |
| latency_only | 57.6 ± 10.2 | 51% | 5% ± 2 | 167 | 408 ± 34 | edge2 53%, edge1 28%, mumbai 19% | 57 |
| greenest_grid | 74.8 ± 0.6 | 37% | 26% ± 2 | 649 | 1044 ± 19 | stockholm 100% | 70 |
| prd_score | 74.8 ± 0.3 | 37% | 30% ± 3 | 740 | 1046 ± 12 | stockholm 99%, edge2 1% | 62 |

Over-limit share by latency limit:

| policy | 250 ms | 1000 ms | 3000 ms |
|---|---|---|---|
| carbon_aware | 34% | 7% | 8% |
| cloud_only | 100% | 47% | 0% |
| edge_only | 34% | 13% | 5% |
| round_robin | 67% | 26% | 1% |
| latency_only | 19% | 2% | 0% |
| greenest_grid | 89% | 12% | 0% |
| prd_score | 95% | 16% | 0% |
