# InferGuard

[**Open the interactive demo**](https://reallysanidhya.github.io/InferGuard/) · [Choose a fault](https://reallysanidhya.github.io/InferGuard/#drill) · [Explore benchmarks](https://reallysanidhya.github.io/InferGuard/#benchmarks)

A local reliability lab for inference infrastructure. Explore worker outages with Docker Compose, measure process restart policies with Python, or simulate configuration drift in a browser. Kind serves a small pretrained language model on CPU. The Compose and browser experiments use synthetic workloads. No GPU, cloud account or model API is required.

## Try a 12-second incident

Open [the scenario picker](https://reallysanidhya.github.io/InferGuard/#drill) and select **Configuration drift**. Watch Worker 02 slow down, follow the diagnosis and open **View report** to compare throughput before, during and after recovery. Try **Traffic burst** to see why the system sometimes withholds a restart.

The public demo runs in your browser with scripted decisions. Incident history resets on reload. The benchmark tab displays recorded local experiments. Live Prometheus monitoring requires the local Compose lab. The Pages workflow builds and tests the console, then publishes only the bundled HTML.

## Reproduce the benchmark. 

[Measured results and trial breakdown](benchmarks/README.md) · [Raw evidence](benchmarks/results.json)

Run `python3 benchmark.py` from the repository root with Python 3.9+ and no extra packages. The default run takes about three minutes. It creates a new `inferguard-benchmark/` folder containing a Markdown report and JSON event traces. Use a fresh output directory for each run.

```sh
python3 benchmark.py --rounds 10 --seed 42 --output inferguard-repeat
python3 -m unittest -v test_benchmark
```

Each round shuffles the order of a healthy control and two process crashes. The supervisor retries the same failed request under both restart policies. A one-second wait can add several seconds to recovery because requests accumulate while the worker is offline. The seed controls the fault positions and trial order. OS scheduling still affects timings.

The report separately scores the Compose investigator's decision rules on labeled synthetic inputs. A failed trial, missing recovery, unexpected restart or incorrect decision makes the command exit unsuccessfully. The [manual GitHub workflow](https://github.com/ReallySanidhya/InferGuard/actions/workflows/benchmark.yml) runs the experiment on Linux and saves the results as an artifact.

## Command center

[Download InferGuard.html](https://raw.githubusercontent.com/ReallySanidhya/InferGuard/main/InferGuard.html) or extract it from the repository ZIP. Open the saved file directly in a browser. All scripts and styles are bundled for offline use.

- **Benchmarks** compares ten pairs of recorded local crashes. Select a round and switch between detection, recovery and per-trial P95 request latency. Expand a diagnosis to inspect the rule and expected action. Export the 30 trials as CSV or download the full JSON including event traces and decision checks. The offline build embeds [the measured snapshot](benchmarks/results.json). Running a new experiment leaves the displayed snapshot unchanged.
- **Demo** runs a 12-second simulated outage, configuration change or traffic burst. Select a worker in the topology, use **Inject fault**, then open **View report** for before, during and after throughput. Generated samples are independent of the backend. Demo history lasts until reload.
- **Live** reads the Compose lab. Run the commands below and visit [the local dashboard](http://127.0.0.1:8765). The Python bridge only serves the console, seven fixed Prometheus queries and the latest 100 local investigator reports. It never controls containers. Missing samples appear as chart gaps. Mean latency is summed request duration divided by completions over ten seconds. These metrics describe the Compose workers, not Kubernetes model inference.
- **Incidents** supports search and export. Import JSON from the investigator to inspect evidence locally. Imported reports are kept separate from the demo and live feeds.

```sh
docker compose up -d --build
python3 dashboard.py
```

To rebuild the React, TypeScript and React Flow console, use Node 24 and run `cd console && npm ci && npm run build`. The build updates the standalone file in the repository root. Run `npm test` in the console directory with Chrome installed for offline browser tests. The Recovery drill workflow also checks the live dashboard after the Compose experiments.

## Investigate a Compose incident

The investigator uses SmolLM2 on CPU to choose two follow-up Prometheus queries. It can inspect recent queue depth, configuration changes, missed scrapes and counter resets. The second choice receives the first result. This is a bounded investigation with a rule-based diagnosis. The model cannot generate commands, authorize repairs or supply arbitrary queries.

From the repository root on Linux or macOS, start the lab with Docker Compose, Python 3.9+ and curl. The initial model build downloads the same weights as the Kind experiment. Allow 15 seconds for Prometheus to collect samples.

```sh
docker compose up -d --build
bash build-model.sh
python3 investigate.py
```

To try a repair, inject a delay and wait for WorkerDelayDrift to fire. Review the first report. The last command requires Go 1.22+ and explicitly arms a fresh investigation.

```sh
docker compose exec -T worker2 python -c 'import os,signal; os.kill(1,signal.SIGUSR1)'
# Wait about 12 seconds before inspecting the incident.
python3 investigate.py
python3 investigate.py --apply
```

**What happens during a run**

1. Python gathers seven mandatory metrics at one Prometheus timestamp. Missing peer metrics, old scrapes, paused containers and conflicting alerts block a plan.
2. For actionable incidents and saturation, the model runs in a read-only container without network access. It ranks only the remaining tool labels. Python executes the selected queries on the host. If a selected history check finds three or more resets or delay changes, the investigator escalates for review. History checks are supplementary and depend on which tools were selected.
3. The report records the evidence, follow-up queries, recommendation and outcome in **inferguard-reports/** as Markdown and JSON. Each invocation creates a new report. CI displays the Markdown reports in the **Recovery drill** run summary.
4. With `--apply`, Go must independently agree on both the proposed action and the worker. It checks Docker state and refreshes metrics before acting. A disagreement stops execution. A single invocation permits one known delay reset or one start of an exited worker. Avoid using this mode during maintenance.

To reset a delay manually, repeat the injection with SIGUSR2. Run `docker compose down` to stop the lab. The investigator operates on Compose telemetry. The Kubernetes model failover below uses a separate probe path.

## CPU inference and automatic failover

Run **bash kind-drill.sh** for the complete lab. It requires Docker, Kind, kubectl, curl, Python 3.9+ and Go 1.22+. Initial setup downloads container images, [SmolLM2-135M-Instruct ONNX](https://huggingface.co/onnx-community/SmolLM2-135M-Instruct-ONNX/tree/b8a5c0f183b78c55955a5364f610c36668b5e681) and its tokenizer. The script checks the 136 MB quantized model against its published SHA-256. No model API key is required.

After testing routing and rollback, the drill exercises an actual model endpoint on the promoted candidate.

1. **Measure inference.** A client in the cluster makes 100 sequential HTTP requests across four fixed short prompts. Each returns eight greedily decoded token IDs as newline-delimited JSON. Each worker warms up once before serving. The decoder reuses the key/value cache and uses one CPU thread for inference.
2. **Inject an outage.** The candidate returns a specific HTTP 503 error on generation while its health endpoint stays green. This is a controlled availability fault. It does not unload the weights.
3. **Choose a response.** The Go controller uses direct in-cluster probes in Kind mode. It requires two matching failures, an expected candidate route and an eight-token response from the stable model. An armed run rechecks this evidence and submits a fixed Argo workflow with kubectl. The drill confirms no workflow is submitted while healthy or in dry-run mode.
4. **Verify failover.** Argo rechecks the incident, conditionally switches the Service to stable, then validates job results and three token streams. An independent client confirms the final route and two more successful generations. A failed fallback check escalates through CI rather than returning traffic to a known failing candidate.

The **Kubernetes recovery** Actions summary reports client-observed time to first token and full response time at P50, P95 and P99 using nearest ranks. Throughput is total generated tokens divided by summed request durations, including prompt processing. The recovery timer starts at the armed Go invocation after injection and dry run. It includes Go startup, workflow scheduling, polling and verification. These measurements describe a small, single-node CPU workload. They do not establish GPU performance, output quality or capacity under concurrent traffic.

## Kubernetes routing and rollback with Argo Workflows

What happens if a candidate passes its health probe but returns incorrect results? Run the isolated drill with Docker, Kind, kubectl, curl and Python 3.9+. It downloads Argo Workflows v3.7.12 and builds a local Python worker image. Allow several minutes for image downloads.

```sh
python3 -m unittest -v test_kube
bash kind-drill.sh
```

The script creates a dedicated Kind cluster named **inferguard-ci** with a temporary kubeconfig. It refuses to reuse an existing cluster with that name and deletes its test cluster on exit. It does not need the Compose stack.

```mermaid
flowchart TD
  A[Check stable results] --> C[Switch live Service selector]
  B[Check candidate readiness] --> C
  C --> D[Verify revision and three job results]
  D -->|Correct| E[Keep candidate]
  D -->|Incorrect| F[Restore stable selector]
  F --> G[Verify stable results]
```

The Python planner in [kube_lab.py](kube_lab.py) validates dependencies and topologically sorts them into an Argo DAG. Argo schedules the first two checks independently. [kube_step.py](kube_step.py) changes the selector only if the previous selector and Kubernetes resource version still match. Workflow pods have permission to read and patch **ig-live** and submit Argo task results. Worker pods have no mounted API token.

1. **Rollback drill.** The broken revision returns HTTP 200 but produces an incorrect result for job 17. The workflow must fail at verification and its exit handler must restore stable routing. The harness checks the failure log, Service selector and fresh jobs.
2. **Promotion drill.** The healthy candidate must pass verification and remain selected. The harness sends three more jobs through the live Service to confirm it.

These initial routing checks use synthetic jobs in a disposable cluster. The model failover experiment follows them on the same Service. Compose still uses Prometheus independently.

## Live monitoring with Docker Compose

From the repository root, run the following with Docker and a recent Compose plugin. Initial startup downloads the Python, Prometheus and Grafana images.

```sh
docker compose up -d --build
docker compose ps
```

Open the [Grafana dashboard](http://127.0.0.1:3000/d/inferguard) and [Prometheus alerts](http://127.0.0.1:9090/alerts). Allow 20 seconds for the rate plots to populate. Only these two ports are published, both on loopback. Grafana allows anonymous local viewing. Keep the stack on a trusted development machine.

Three independent HTTP workers accept numeric job IDs. Each processes one request at a time with up to seven waiting. A traffic generator maintains two clients per worker. Each job compresses a small payload and waits 40 ms. Prometheus scrapes every two seconds. The dashboard shows reachability, completions, queue depth, mean latency, rejections, unavailable workers, configured delay and recent rejection counts.

### Two incidents, two different responses

The Go controller compares live configuration, throughput and queue rejections. The full drill below runs both experiments after the outage checks. It compares Docker container IDs and start times before and after both experiments.

| Experiment | Evidence | Decision |
| --- | --- | --- |
| Slow worker | A single worker changes from 40 to 160 ms, a drift alert fires and throughput drops below half the peer average | Restore 40 ms in place after rechecking evidence. Verify at least 12 jobs/s on two fresh scrapes. |
| Traffic burst | Two or more workers reject jobs during a 10-second window | Recommend a capacity review and leave the workers unchanged. The generator backs off after HTTP 429. |
| Local saturation | One worker rejects jobs | Inspect routing before scaling. |
| Conflicting evidence | Drift and queue pressure overlap, or multiple configurations change | Withhold automatic changes. |

For a live demo, wait for normal traffic and run one experiment at a time from the repository root. The signals below target the Python entrypoints in this lab's Linux containers only.

```sh
# Change worker 2's artificial service delay. Wait for WorkerDelayDrift.
docker compose exec -T worker2 python -c 'import os,signal; os.kill(1,signal.SIGUSR1)'
go run controller.go --apply

# After recovery, raise demand to 12 clients per worker for up to 60 seconds.
docker compose exec -T traffic python -c 'import os,signal; os.kill(1,signal.SIGUSR1)'
# Wait for rejection counters to increase across the fleet.
go run controller.go --apply
```

To end either experiment manually, repeat its Docker command with SIGUSR2. The delay change persists until reset or container restart. The controller only knows how to reset this specific lab parameter. Queue rejections indicate saturation but cannot establish why demand changed. The lab does not provision extra capacity.

### Guarded recovery with Go

Use Go 1.22+ and Python 3.9+ on a Linux or macOS host with Docker Compose. Run from the repository root. The controller uses the Docker CLI on the host. No container receives the Docker socket.

```sh
# Snapshot only. No container changes.
go run controller.go

# Full drill, including Go policy tests and a live outage.
python3 smoke.py
```

The drill builds the local model image, records incident reports and tests a mismatched plan. It deliberately pauses worker 3, checks that the controller refuses to start it, then unpauses it. Next it stops worker 3, verifies a read-only recommendation and launches the armed controller. The controller identifies the target from Prometheus and starts it. A Python fallback restores the stopped worker only on failure and fails the drill. The reported duration starts at controller launch after the alert is already firing. It excludes detection time.

| Evidence | Decision |
| --- | --- |
| Missing or stale worker scrapes, multiple outages, idle peers or mismatched alerts | Withhold action |
| One firing WorkerUnavailable alert with a paused or running container | Escalate for review |
| One unreachable worker, two peers completing jobs, and a matching exited container | Recheck telemetry, then start the affected worker once if armed |
| Two distinct healthy scrapes with positive throughput and the alert cleared | Report recovery |

To watch the controller independently, run `go run controller.go --apply` in one terminal after the stack is healthy. In another terminal run `docker compose stop worker3`. Watch the dashboard and controller log. Run `docker compose down` after the experiment.

**Scope.** An armed invocation watches for up to 90 seconds and can start one exited worker or reset one known delay change. Use a single controller and avoid planned maintenance during that window. An exited container may have been stopped intentionally. The controller cannot infer the underlying reason for an exit. The budget is per invocation and there is no distributed lock. Compose can independently retry failed process exits. The traffic generator drops failed jobs. The separate Python process experiment below tests retries.

### Checks

```sh
go test -v controller.go controller_test.go
docker compose config -q
python3 -m unittest discover -v
node --test test.js
```

The HTTP tests use socket pairs without opening a network port. The following two experiments run offline without Docker or external Python packages.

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
