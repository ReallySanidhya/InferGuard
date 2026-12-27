# InferGuard benchmark

Started 2026-12-27T19:32:15.798456+00:00 · Darwin arm64 · Python 3.9.6 · Seed 42

## Local subprocess experiment

10 randomized blocks, 30 trials, 8,100 validated completions. Each trial sends 270 requests at 45 requests/s to three workers.

| Restart policy | Crashes | Detection (ms) | Verified recovery (ms) |
| --- | ---: | ---: | ---: |
| Immediate | 10 | 1.78 / 2.44 | 245.21 / 312.10 |
| One-second delay | 10 | 2.27 / 3.98 | 3309.75 / 3378.64 |

Times show median / nearest-rank P95 across trials. At ten trials P95 is the maximum.

Median paired difference (delayed minus immediate) was **2,999.93 ms**. Unnecessary restarts occurred in **0/10** healthy trials.

Both clocks start when the parent injects the crash. Detection ends when the parent confirms child exit. Recovery ends after three consecutive completions under 100 ms with an empty worker queue. Each pair uses the same request and worker. The delayed policy deliberately sleeps one second before spawning. The workload uses compression and a 40 ms sleep. These timings cannot establish production or human response times.

## Diagnosis rule checks

- Correct labels: 39/39
- Exact plan matches, including withheld actions: 39/39
- Incorrect repair proposals when no action was allowed: 0/33

These are hand-labeled synthetic snapshots of 13 conditions across three worker positions. They exercise investigate.decide with supplied container states. They measure rule behavior only. The model, Prometheus, Docker and Kubernetes are outside this benchmark.

## Paired recovery times

| Round | Fault request | Worker | Immediate (ms) | Delayed (ms) | Difference (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 76 | 2 | 245.21 | 3178.39 | 2933.18 |
| 2 | 83 | 3 | 241.96 | 3314.00 | 3072.04 |
| 3 | 50 | 3 | 311.16 | 3378.64 | 3067.48 |
| 4 | 79 | 2 | 245.21 | 3243.64 | 2998.43 |
| 5 | 73 | 2 | 245.77 | 3244.98 | 2999.21 |
| 6 | 37 | 2 | 312.10 | 3312.74 | 3000.64 |
| 7 | 50 | 3 | 244.29 | 3314.95 | 3070.66 |
| 8 | 71 | 3 | 311.92 | 3308.09 | 2996.17 |
| 9 | 50 | 3 | 244.10 | 3311.41 | 3067.31 |
| 10 | 87 | 1 | 243.84 | 3178.56 | 2934.72 |

[Raw trial events and diagnosis decisions](results.json)
