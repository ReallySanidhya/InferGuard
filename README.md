# InferGuard

A local reliability lab for inference infrastructure. Run a real worker crash and inspect how a restart policy affects queued requests, or explore configuration drift in the browser simulator. Both experiments run offline without a GPU, paid API or external packages.

## Experiment 1 — Process recovery

Download and extract the repository, open a terminal in its directory and run with Python 3.9 or newer.

```sh
python3 lab.py
```

Open the **index.html printed by the command**. It compares two runs on a shared latency scale. Drag the slider to inspect the same request in both runs. The adjacent results.json contains the per-request timings and incident events. Each invocation creates a new output directory.

| Step | What happens |
| --- | --- |
| Load | One Python supervisor dispatches 270 jobs at 45 jobs/s over pipes to three local Python processes using round-robin assignment. |
| Failure | Worker 3 exits with code 42 while handling job 47. Its queue stays with the supervisor. |
| Restart | The supervisor detects EOF, waits either one second or zero seconds, starts a replacement and checks readiness before retrying the interrupted job. |
| Verification | Three consecutive completions on the replacement must each take under 100 ms from scheduled arrival and leave its queue empty. A second exit exhausts the restart budget. |
| Validation | Each completed ID and compressed payload length is checked. The run fails on missing or duplicate completions and stops on timeout. |

**Reading the numbers.** Recovery time starts at fault dispatch and ends at the third qualifying completion. Fleet P95 is the nearest-rank 95th percentile of all 270 scheduled-arrival-to-completion latencies, including queuing and retry time. Each job compresses a small input and sleeps for 40 ms to constrain throughput. All durations use a monotonic clock.

The one-second delay is an artificial comparison policy. The paired runs always execute delayed first, so repeat before drawing conclusions. The experiment measures process recovery on one host, with no human baseline or LLM inference. Only retry idempotent work. Queues are in memory and cannot survive supervisor loss.

Run `python3 -m unittest -v test_lab.py` to check healthy traffic, recovery and restart limits. The Python supervisor handles child exits. It does not yet detect configuration drift or manage remote servers.

## Experiment 2 — Configuration drift simulator

**When a queue grows, should a controller change the server configuration?**

InferGuard is a local incident lab for inference serving. Three simulated workers process requests while a controller compares observed capacity with the declared configuration. It can restore a single changed limit or explain why it withheld a write.

### Run the demo

Download the repository via **Code → Download ZIP**, extract it, then open **index.html** in a modern browser. Keep engine.js beside it. No server, cloud account, GPU or API key is needed.

Choose a scenario, click **Inject fault**, then inspect the timeline and queue chart. Export JSON before resetting to compare runs. The simulation pauses on recovery or review.

| Scenario | Injected conditions | Expected decision |
| --- | --- | --- |
| Configuration drift | Worker 3 drops from 16 to 2 requests/s at 24 incoming requests/s | Restore the limit and verify recovery |
| Traffic surge | Demand rises to 60 requests/s against 48 total | Escalate without changing configuration |
| Drift under load | Same drift at 42 incoming requests/s | Block the write because the other workers can handle only 32 requests/s |

### How the experiment works

Each tick distributes arrivals round-robin into three FIFO queues, then serves up to each worker's limit. The chart shows pending requests. P95 is the nearest-rank wait in whole simulated seconds among completions in that tick. It excludes outstanding work and model execution time, so the controller also checks queue depth.

The simulator signals the start of an observation window. The controller receives no scenario label. After three backlogged windows it checks for a single changed worker with a queue. Before writing, it rechecks the configuration and peer capacity. Verification requires three consecutive windows with matching limits, zero backlog and zero P95 queue wait. A 15-tick timeout escalates for review. JSON includes the event log and up to 90 recent samples.

### Tests

Run `node --test test.js` with Node.js 22 or newer. No packages are required. Tests cover conservation of requests, concurrent configuration changes, insufficient capacity, failed verification and recovery.

### Scope

The browser simulator models request queues. It does not run a model, drain traffic, alter infrastructure or measure production performance. A simulated second is one step of the model. Real browsers may throttle background tabs.
