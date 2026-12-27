import { useState } from "react";
import {
  Download,
  FileSpreadsheet,
  Timer,
  CheckCheck,
  ShieldCheck,
  Layers,
} from "lucide-react";
import data from "../benchmarks/results.json";
import "./benchmarks.css";

const metrics = {
  recovery_ms: "Verified recovery",
  detection_ms: "Crash detection",
  p95_ms: "Request latency (P95)",
};
type Metric = keyof typeof metrics;
const policies = ["immediate", "delayed"] as const;
const names = ["Immediate", "1 s delay"];
const groups = policies.map((policy) =>
  data.trials
    .filter((t) => t.policy === policy)
    .sort((a, b) => a.round - b.round),
);
const controls = data.trials.filter((t) => t.policy === "healthy");
const checks = data.checks;
const withheld = checks.filter((c) => c.expected_plan === null);
const total = data.trials.reduce((sum, t) => sum + t.completions, 0);
function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  return (
    (sorted[Math.floor((sorted.length - 1) / 2)] +
      sorted[Math.floor(sorted.length / 2)]) /
    2
  );
}
function ms(n: number) {
  return n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}
function download(csv: boolean) {
  const keys = [
    "round",
    "policy",
    "fault_request",
    "delay_s",
    "completions",
    "restarts",
    "detection_ms",
    "recovery_ms",
    "p95_ms",
  ] as const;
  const body = csv
    ? [
        keys.join(","),
        ...data.trials.map((t) => keys.map((k) => t[k]).join(",")),
      ].join("\r\n")
    : JSON.stringify(data, null, 2);
  const a = document.createElement("a");
  a.download = csv ? "inferguard-trials.csv" : "inferguard-results.json";
  a.href = URL.createObjectURL(
    new Blob([body], { type: csv ? "text/csv" : "application/json" }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

export function Benchmarks() {
  const [metric, setMetric] = useState<Metric>("recovery_ms");
  const [index, select] = useState(0);
  const [worker, inspect] = useState("worker1");
  const values = groups.map((group) => group.map((t) => t[metric]!));
  const max = Math.max(...values.flat());
  const unit = 10 ** Math.floor(Math.log10(max));
  const ceiling = Math.ceil(max / unit) * unit;
  const pair = groups.map((g) => g[index]);
  const fault = pair[0].fault_request!;
  const details = checks.filter((c) => c.worker === worker);
  const stats = [
    [
      "Validated requests",
      total.toLocaleString("en-US"),
      data.trials.length + " local trials",
      Layers,
    ],
    [
      "Median recovery",
      ms(median(valuesForRecovery(0))) + " ms",
      "Immediate restart",
      Timer,
    ],
    [
      "Median recovery",
      ms(median(valuesForRecovery(1))) + " ms",
      "One-second delay",
      Timer,
    ],
    [
      "Healthy runs",
      controls.filter((t) => !t.restarts).length + " / " + controls.length,
      "No unnecessary restart",
      ShieldCheck,
    ],
  ] as const;
  return (
    <main className="wrap bench">
      <div className="line title">
        <div>
          <h1>Restart benchmarks</h1>
          <p>
            Recorded subprocess trials · {data.utc.slice(0, 10)} UTC ·{" "}
            {data.platform} {data.arch} · Python {data.python} · Seed{" "}
            {data.seed}
          </p>
        </div>
        <div className="actions">
          <button onClick={() => download(true)}>
            <FileSpreadsheet size={16} />
            Trials CSV
          </button>
          <button className="primary" onClick={() => download(false)}>
            <Download size={16} />
            Full JSON
          </button>
        </div>
      </div>
      <div className="stats">
        {stats.map(([label, value, note, Icon]) => (
          <section key={note} className="stat">
            <div className="line">
              {label}
              <Icon size={17} />
            </div>
            <strong>{value}</strong>
            <p>{note}</p>
          </section>
        ))}
      </div>
      <div className="middle">
        <section className="panel">
          <div className="line">
            <h2>Paired trials</h2>
            <select
              aria-label="Chart metric"
              value={metric}
              onChange={(e) => setMetric(e.target.value as Metric)}
            >
              {Object.entries(metrics).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div className="legend">
            {names.map((name, i) => (
              <span key={name}>
                <i className={"key tone" + i} />
                {name}
              </span>
            ))}
            <small>Milliseconds</small>
          </div>
          <div className="plot">
            {[0, 1, 2, 3, 4].map((i) => (
              <div
                key={i}
                className="gridline"
                style={{ bottom: i * 25 + "%" }}
              >
                <small>{Number(((ceiling * i) / 4).toFixed(3))}</small>
              </div>
            ))}
            {groups[0].map((t, j) => (
              <button
                key={t.round}
                aria-pressed={j === index}
                aria-label={
                  "Round " +
                  t.round +
                  ", immediate " +
                  ms(values[0][j]) +
                  " ms, delayed " +
                  ms(values[1][j]) +
                  " ms"
                }
                onClick={() => select(j)}
              >
                {values.map((v, k) => (
                  <i
                    key={k}
                    className={"tone" + k}
                    style={{ height: (100 * v[j]) / ceiling + "%" }}
                  />
                ))}
                <span>{t.round}</span>
              </button>
            ))}
          </div>
          <small>
            Select a round to inspect both runs. Each pair crashes the same
            worker on the same request.
          </small>
        </section>
        <section className="panel pair" aria-live="polite">
          <h2>Round {pair[0].round}</h2>
          <p>
            Worker {(fault % 3) + 1} · Request {fault}
          </p>
          <table>
            <thead>
              <tr>
                <th>Time (ms)</th>
                {names.map((n, k) => (
                  <th key={n}>
                    <i className={"key tone" + k} />
                    {n}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(["detection_ms", "recovery_ms", "p95_ms"] as const).map(
                (m, i) => (
                  <tr key={m} className={metric === m ? "chosen" : ""}>
                    <th>{["Detection", "Recovery", "P95 latency"][i]}</th>
                    {pair.map((t) => (
                      <td key={t.policy}>{ms(t[m]!)}</td>
                    ))}
                  </tr>
                ),
              )}
            </tbody>
          </table>
          <strong>{ms(pair[1][metric]! - pair[0][metric]!)} ms</strong>
          <p>{metrics[metric]} · Delayed minus immediate</p>
        </section>
      </div>
      <section className="panel dist">
        <h2>Distribution across rounds</h2>
        <p>
          {metrics[metric]} in milliseconds · {data.rounds} observations per
          policy
        </p>
        <table>
          <thead>
            <tr>
              <th>Policy</th>
              <th>Min</th>
              <th>Median</th>
              <th>P95</th>
              <th>Max</th>
            </tr>
          </thead>
          <tbody>
            {values.map((v, i) => {
              const sorted = [...v].sort((a, b) => a - b);
              return (
                <tr key={i}>
                  <th>
                    <i className={"key tone" + i} />
                    {names[i]}
                  </th>
                  {[
                    sorted[0],
                    median(v),
                    sorted[Math.ceil(v.length * 0.95) - 1],
                    sorted.at(-1)!,
                  ].map((n, k) => (
                    <td key={k}>{ms(n)}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
        <small>
          With ten rounds, nearest-rank P95 equals the maximum. Request latency
          uses the P95 of {data.requests_per_trial} requests within each trial.
        </small>
      </section>
      <section className="panel audit">
        <div className="line">
          <h2>Diagnosis rules</h2>
          <select
            aria-label="Diagnosis worker"
            value={worker}
            onChange={(e) => inspect(e.target.value)}
          >
            {Array.from(new Set(checks.map((c) => c.worker))).map((w) => (
              <option key={w} value={w}>
                Worker {w.slice(-1)}
              </option>
            ))}
          </select>
        </div>
        <p>
          Hand-labeled synthetic inputs across three workers. These checks
          exercise the decision rules independently of the model.
        </p>
        <div className="legend">
          <CheckCheck size={18} />
          <b>
            {checks.filter((c) => c.actual === c.expected).length}/
            {checks.length} labels correct
          </b>
          <b>
            {checks.filter((c) => c.plan === c.expected_plan).length}/
            {checks.length} plans correct
          </b>
          <b>
            {withheld.filter((c) => c.plan !== null).length}/{withheld.length}{" "}
            unwanted repairs proposed
          </b>
        </div>
        {details.map((c) => (
          <details key={worker + c.case}>
            <summary>
              {c.case}
              <span>
                {c.actual} · {c.plan ?? "withhold"}
              </span>
            </summary>
            <p>{c.reason}</p>
            <p>
              Expected {c.expected} · {c.expected_plan ?? "withhold"}
            </p>
          </details>
        ))}
      </section>
      <footer>
        Local compression workload with a 40 ms service delay at{" "}
        {data.requests_per_second} requests/s. Detection ends when the parent
        confirms process exit. Recovery requires three consecutive completions
        under 100 ms with an empty worker queue. The delayed policy deliberately
        waits one second before restarting. These results describe the local lab
        only.
      </footer>
    </main>
  );
}
function valuesForRecovery(i: number) {
  return groups[i].map((t) => t.recovery_ms!);
}
