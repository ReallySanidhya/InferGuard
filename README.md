# InferGuard

**When a queue grows, should a controller change the server configuration?**

InferGuard is a local incident lab for inference serving. Three simulated workers process requests while a controller compares observed capacity with the declared configuration. It can restore a single changed limit or explain why it withheld a write.

## Run the demo

Download the repository via **Code → Download ZIP**, extract it, then open **index.html** in a modern browser. Keep engine.js beside it. No server, cloud account, GPU or API key is needed.

Choose a scenario, click **Inject fault**, then inspect the timeline and queue chart. Export JSON before resetting to compare runs. The simulation pauses on recovery or review.

| Scenario | Injected conditions | Expected decision |
| --- | --- | --- |
| Configuration drift | Worker 3 drops from 16 to 2 requests/s at 24 incoming requests/s | Restore the limit and verify recovery |
| Traffic surge | Demand rises to 60 requests/s against 48 total | Escalate without changing configuration |
| Drift under load | Same drift at 42 incoming requests/s | Block the write because the other workers can handle only 32 requests/s |

## How the experiment works

Each tick distributes arrivals round-robin into three FIFO queues, then serves up to each worker's limit. The chart shows pending requests. P95 is the nearest-rank wait in whole simulated seconds among completions in that tick. It excludes outstanding work and model execution time, so the controller also checks queue depth.

The simulator signals the start of an observation window. The controller receives no scenario label. After three backlogged windows it checks for a single changed worker with a queue. Before writing, it rechecks the configuration and peer capacity. Verification requires three consecutive windows with matching limits, zero backlog and zero P95 queue wait. A 15-tick timeout escalates for review. JSON includes the event log and up to 90 recent samples.

## Tests

Run `node --test test.js` with Node.js 22 or newer. No packages are required. Tests cover conservation of requests, concurrent configuration changes, insufficient capacity, failed verification and recovery.

## Scope

This first version models request queues. It does not run a model, drain traffic, alter infrastructure or measure production performance. A simulated second is one step of the model. Real browsers may throttle background tabs.

Next experiment: collect queue depth and throughput from independent local workers, then compare the same policy with a manual runbook under identical traffic. GPU-specific claims require separate vLLM measurements.
