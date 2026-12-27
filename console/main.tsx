import * as React from "react";
import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ReactFlow,
  Handle,
  Position,
  Background,
  BackgroundVariant,
  type NodeProps,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Activity,
  ArrowUpRight,
  Check,
  ChevronRight,
  Clock3,
  Database,
  FileUp,
  FlaskConical,
  History,
  Layers,
  Network,
  Pause,
  Play,
  Radio,
  Server,
  ShieldCheck,
  TriangleAlert,
  X,
  Zap,
  Search,
  ChartNoAxesCombined,
  Download,
} from "lucide-react";
import {
  demo,
  faults,
  normalize,
  report,
  type Sample,
  type Fault,
  type EventReport,
} from "./data";
import "./style.css";
import { Benchmarks } from "./benchmarks";
import { ChartColumn } from "lucide-react";

const fmt = (n: number | null | undefined) => (n == null ? "—" : n.toFixed(1));
const hasBridge = ["http://127.0.0.1:8765", "http://localhost:8765"].includes(
  location.origin,
);
const hosted = !hasBridge && location.protocol !== "file:";
const source = "https://github.com/ReallySanidhya/InferGuard";
const time = (t: number) => new Date(t * 1000).toLocaleTimeString("en-GB");
const now = () => Math.floor(Date.now() / 1000);
const empty = () =>
  Array.from({ length: 61 }, (_, i) => demo(now() - 120 + 2 * i));
const label = (s: string) =>
  s in faults && Object.hasOwn(faults, s)
    ? faults[s as Fault][0]
    : s.charAt(0).toUpperCase() + s.slice(1);

function Chart({
  samples,
  field,
}: {
  samples: (Sample | null)[];
  field: "rate" | "latency";
}) {
  const [at, setAt] = useState<number | null>(null);
  const el = useRef<HTMLDivElement>(null);
  const color = field === "rate" ? "#008876" : "#7055d5";
  const values = samples.map((v) => v?.[field]);
  const step = Math.max(
    field === "rate" ? 20 : 25,
    Math.ceil(Math.max(...values.map((n) => n ?? 0)) / 40) * 10,
  );
  const x = (i: number) => (i * 480) / (samples.length - 1);
  const y = (v: number) => 116 - (v * 116) / (4 * step);
  let path = "",
    area = "";
  values.forEach((v, i) => {
    if (v == null) return;
    const start = values[i - 1] == null,
      pt = x(i) + "," + y(v);
    path += (start ? "M" : "L") + pt;
    area +=
      (start ? "M" + x(i) + ",116L" : "L") +
      pt +
      (values[i + 1] == null ? "L" + x(i) + ",116Z" : "");
  });
  return (
    <section className="chart">
      <div className="line">
        <h3>
          <i style={{ background: color }} />
          {field === "rate" ? "Throughput" : "Mean latency"}
        </h3>
        <small>{field === "rate" ? "jobs / sec" : "milliseconds"}</small>
      </div>
      <div
        className="plot"
        ref={el}
        onMouseMove={(e) => {
          const b = el.current!.getBoundingClientRect();
          setAt(
            Math.min(
              samples.length - 1,
              Math.max(
                0,
                Math.round(
                  ((e.clientX - b.left) / b.width) * (samples.length - 1),
                ),
              ),
            ),
          );
        }}
        onMouseLeave={() => setAt(null)}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} style={{ bottom: i * 25 + "%" }}>
            {i * step}
          </span>
        ))}
        <svg
          viewBox="0 0 480 116"
          preserveAspectRatio="none"
          role="img"
          aria-label={field + " trend over two minutes"}
        >
          <defs>
            <linearGradient id={field} x1="0" y1="0" x2="0" y2="1">
              <stop stopColor={color} stopOpacity=".19" />
              <stop offset="1" stopColor={color} stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d={area} fill={"url(#" + field + ")"} />
          <path
            d={path}
            stroke={color}
            strokeWidth="2.3"
            fill="none"
            vectorEffect="non-scaling-stroke"
          />
          {at != null && (
            <line
              x1={x(at)}
              x2={x(at)}
              y2="116"
              stroke="#6a7790"
              strokeDasharray="3 3"
            />
          )}
        </svg>
        {at != null && (
          <b
            className="tip"
            style={{
              left: Math.min(75, (at / (samples.length - 1)) * 100) + "%",
            }}
          >
            {samples[at]
              ? time(samples[at]!.time) + "  " + fmt(values[at])
              : "No sample"}
          </b>
        )}
        <div className="axis">
          <small>−2 min</small>
          <small>−90 s</small>
          <small>−60 s</small>
          <small>−30 s</small>
          <small>Now</small>
        </div>
      </div>
    </section>
  );
}
type Box = Node<
  {
    name: string;
    sub: string;
    status: string;
    icon: "worker" | "input" | "metrics";
  },
  "box"
>;
function Card({ data: d }: NodeProps<Box>) {
  const Icon =
    d.icon === "worker" ? Server : d.icon === "input" ? Layers : Activity;
  return (
    <div className={"machine " + d.status}>
      <Handle type="target" position={Position.Left} />
      <Icon size={20} />
      <div>
        <b>{d.name}</b>
        <small>{d.sub}</small>
      </div>
      <i />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
const nodeTypes = { box: Card };
function Fleet({ sample, paused }: { sample: Sample; paused: boolean }) {
  const [selected, set] = useState(0);
  const container = useRef<HTMLDivElement>(null);
  const [width, resize] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      resize(Math.round(entry.contentRect.width)),
    );
    observer.observe(container.current!);
    return () => observer.disconnect();
  }, []);
  const w = sample.workers[selected];
  const nodes: Box[] = [];
  const box = (
    id: string,
    x: number,
    y: number,
    name: string,
    sub: string,
    status: string,
    icon: Box["data"]["icon"],
  ) =>
    nodes.push({
      id,
      type: "box",
      position: { x, y },
      data: { name, sub, status, icon },
    });
  box("source", 0, 79, "Traffic generator", "HTTP requests", "normal", "input");
  box("monitor", 596, 79, "Prometheus", "2 s scrape", "normal", "metrics");
  const edges = sample.workers.flatMap((v, i) => {
    const id = String(i),
      status = !v.up ? "down" : v.reject || v.delay !== 40 ? "warn" : "normal";
    box(
      id,
      298,
      i * 79,
      "Worker 0" + (i + 1),
      !v.up ? "Unavailable" : fmt(v.rate) + " jobs/s",
      status,
      "worker",
    );
    return ["source", "monitor"].map((source) => ({
      id: source + id,
      source: source === "source" ? source : id,
      target: source === "source" ? id : source,
      animated: !!v.up && !paused,
      type: "smoothstep",
      style: {
        stroke:
          status === "normal"
            ? source === "source"
              ? "#3aa897"
              : "#9c8add"
            : "#d98642",
        strokeWidth: 1.8,
      },
    }));
  });
  return (
    <section className="fleet">
      <div className="line">
        <h3>Service topology</h3>
        <small>3 workers</small>
      </div>
      <div ref={container} className={width < 620 ? "compact" : "flow"}>
        {width < 620 ? (
          <>
            <small>Traffic generator → Workers → Prometheus</small>
            {nodes
              .filter((n) => n.data.icon === "worker")
              .map((n) => (
                <button
                  key={n.id}
                  className={n.data.status}
                  aria-pressed={selected === Number(n.id)}
                  onClick={() => set(Number(n.id))}
                >
                  <Server size={16} />
                  {n.data.name}
                  <span>{n.data.sub}</span>
                </button>
              ))}
          </>
        ) : (
          <ReactFlow
            key={width}
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            nodesDraggable={false}
            nodesConnectable={false}
            elementsSelectable={false}
            zoomOnScroll={false}
            zoomOnDoubleClick={false}
            zoomOnPinch={false}
            panOnDrag={false}
            preventScrolling={false}
            fitView
            minZoom={0.25}
            maxZoom={1.3}
            fitViewOptions={{ padding: 0.08 }}
            onNodeClick={(_, node) => {
              if (node.data.icon === "worker") set(Number(node.id));
            }}
          >
            <Background
              variant={BackgroundVariant.Dots}
              gap={16}
              color="#bfcada"
            />
          </ReactFlow>
        )}
      </div>
      <div className="detail">
        <select
          aria-label="Inspect worker"
          value={selected}
          onChange={(e) => set(Number(e.target.value))}
        >
          {[0, 1, 2].map((i) => (
            <option key={i} value={i}>
              Worker 0{i + 1}
            </option>
          ))}
        </select>
        <span>
          Delay <b>{w.delay == null ? "—" : w.delay + " ms"}</b>
        </span>
        <span>
          Queued <b>{w.up ? w.queue : "—"}</b>
        </span>
        <span>
          Rejected <b>{w.up ? fmt(w.reject) + "/s" : "—"}</b>
        </span>
      </div>
    </section>
  );
}
function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="sheet">
        <div className="line">
          <h2>{title}</h2>
          <button aria-label="Close" onClick={close}>
            <X size={17} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
function RecordView({ r }: { r: EventReport }) {
  const metrics = [
    ...Object.entries(r.metrics ?? {})
      .filter(([name]) => name !== "stamp")
      .map(([tool, values]) => ({ tool, values })),
    ...r.trace,
  ];
  return (
    <>
      <p>
        {r.simulated && "Simulated incident · "}
        {new Date(r.utc).toLocaleString()}
      </p>
      <p className="reason">{r.reason}</p>
      <b>{r.plan ?? "Withhold changes"}</b> · {r.outcome}
      {r.before != null && (
        <div className="compare">
          {[r.before, r.during, r.after].map((v, i) => (
            <div key={i}>
              <small>{["Before", "During", "After"][i]}</small>
              <h2>{fmt(v)}</h2>jobs/s
            </div>
          ))}
        </div>
      )}
      <table>
        <thead>
          <tr>
            <th>Evidence</th>
            <th>W1</th>
            <th>W2</th>
            <th>W3</th>
          </tr>
        </thead>
        <tbody>
          {metrics.map((m, i) => (
            <tr key={i}>
              <td>{m.tool}</td>
              {[1, 2, 3].map((j) => {
                const v = m.values?.["worker" + j];
                return <td key={j}>{typeof v === "number" ? fmt(v) : "—"}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {r.controller && <pre>{r.controller}</pre>}
      <a
        className="btn"
        href={
          "data:application/json;charset=utf-8," +
          encodeURIComponent(JSON.stringify(r, null, 2))
        }
        download="incident.json"
      >
        <Download size={16} />
        Export JSON
      </a>
    </>
  );
}
type Mode = "Demo" | "Live" | "Imported";
type Scenario = { fault: Fault; tick: number; before: Sample; during: Sample };
const steps = [
  "Detect anomaly",
  "Inspect evidence",
  "Select response",
  "Verify recovery",
];
function App() {
  const [mode, modeSet] = useState<Mode>(hasBridge ? "Live" : "Demo");
  const [bench, setBench] = useState(hosted && location.hash === "#benchmarks");
  const [history, showHistory] = useState(
      hosted && location.hash === "#incidents",
    ),
    [search, filter] = useState("");
  const [samples, setSamples] = useState<(Sample | null)[]>(
    hasBridge ? () => [] : empty,
  );
  const [records, save] = useState<Record<Mode, EventReport[]>>({
    Demo: [],
    Live: [],
    Imported: [],
  });
  const [active, run] = useState<Scenario | null>(null),
    [paused, pause] = useState(false);
  const [modal, open] = useState<"fault" | "help" | EventReport | null>(
    hosted && location.hash === "#drill" ? "fault" : null,
  );
  const [error, err] = useState(""),
    [warning, warn] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const sample = samples.at(-1);
  const live = mode === "Live";
  const incidents = records[mode];
  const displayed = incidents.filter((r) =>
    [r.status, label(r.status), r.reason, r.outcome, r.plan, r.utc]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  const phase = active ? Math.floor(active.tick / 3) : -1;
  useEffect(() => {
    if (!hosted) return;
    function followLink() {
      setBench(location.hash === "#benchmarks");
      showHistory(location.hash === "#incidents");
      if (location.hash !== "#incidents" && mode === "Imported")
        switchMode("Demo");
      open(location.hash === "#drill" && !active ? "fault" : null);
    }
    window.addEventListener("hashchange", followLink);
    return () => window.removeEventListener("hashchange", followLink);
  }, [mode, active]);
  useEffect(() => {
    if (!hosted) return;
    const hash = bench
      ? "#benchmarks"
      : history
        ? "#incidents"
        : modal === "fault"
          ? "#drill"
          : "";
    // Keep shared links in sync without creating an entry for every dialog.
    if (location.hash !== hash)
      window.history.replaceState(
        null,
        "",
        location.pathname + location.search + hash,
      );
  }, [bench, history, modal]);
  function switchMode(m: Mode) {
    if (m !== mode) {
      modeSet(m);
      setSamples(m === "Demo" ? empty() : []);
      pause(false);
      run(null);
      filter("");
      err("");
      warn("");
    }
    showHistory(m === "Imported");
  }
  useEffect(() => {
    if (!live || !hasBridge) return;
    let done = false,
      timer: number;
    async function refresh() {
      const read = async (endpoint: string) => {
        const res = await fetch("/api/" + endpoint, {
          signal: AbortSignal.timeout(6000),
        });
        if (!res.ok) throw Error();
        return res.json();
      };
      await Promise.all([
        read("fleet")
          .then((rows) => {
            if (!Array.isArray(rows) || rows.at(-1)?.workers?.length !== 3)
              throw Error();
            if (!done) {
              setSamples(rows);
              err("");
            }
          })
          .catch(() => {
            if (!done) {
              setSamples([]);
              err(
                "Prometheus is unavailable or warming up. Retrying every two seconds.",
              );
            }
          }),
        read("reports")
          .then((rows) => {
            const items = normalize(rows);
            if (!done) {
              save((prev) => ({ ...prev, Live: items }));
              warn("");
            }
          })
          .catch(() => {
            if (!done) warn("Could not refresh saved reports.");
          }),
      ]);
      if (!done) timer = window.setTimeout(refresh, 2000);
    }
    refresh();
    return () => {
      done = true;
      clearTimeout(timer);
    };
  }, [live]);
  useEffect(() => {
    if (mode !== "Demo" || paused || !sample) return;
    const id = setTimeout(
      () => {
        const tick = (active?.tick ?? -1) + 1;
        const next = demo(
          sample.time + 2,
          tick < 9 ? active?.fault : undefined,
        );
        setSamples((s) => [...s.slice(1), next]);
        if (active) {
          if (tick === 12) {
            const result = report(
              active.fault,
              active.before,
              active.during,
              next,
            );
            save((prev) => ({
              ...prev,
              Demo: [result, ...prev.Demo].slice(0, 100),
            }));
            run(null);
          } else run({ ...active, tick });
        }
      },
      active ? 1000 : 2000,
    );
    return () => clearTimeout(id);
  }, [mode, active, paused, sample]);
  const fault = active?.fault;
  const healthy = sample?.workers.filter((w) => w.up).length ?? 0;
  const affected = sample?.workers.some(
    (w) => !w.up || w.delay !== 40 || w.reject > 0,
  );
  const latest = incidents[0];
  const verdict =
    phase === 0
      ? "Measuring worker throughput and queue depth."
      : phase === 1
        ? fault === "drift"
          ? "Worker 02 has a 160 ms delay. Its peers are at 40 ms."
          : fault === "outage"
            ? "Worker 03 is unavailable. Both peers are processing jobs."
            : "All workers are rejecting jobs. Their configured delays match."
        : phase === 2
          ? fault === "drift"
            ? "Restore the declared 40 ms delay in place."
            : fault === "outage"
              ? "Start the exited worker. Keep both peers running."
              : "Withhold changes and wait for demand to fall."
          : "Checking three fresh samples before closing the incident.";
  return (
    <>
      <header>
        <div className="wrap bar">
          <div className="logo">
            <ShieldCheck size={30} strokeWidth={2.3} />
            InferGuard
          </div>
          <nav>
            <button
              className={!bench && !history ? "tab on" : "tab"}
              onClick={() => {
                setBench(false);
                if (mode === "Imported") switchMode("Demo");
                showHistory(false);
              }}
            >
              <Network size={16} />
              Overview
            </button>
            <button
              className={!bench && history ? "tab on" : "tab"}
              onClick={() => {
                setBench(false);
                showHistory(true);
              }}
            >
              <History size={16} />
              Incidents {incidents.length > 0 && <em>{incidents.length}</em>}
            </button>
            <button
              className={bench ? "tab on" : "tab"}
              onClick={() => setBench(true)}
            >
              <ChartColumn size={16} /> Benchmarks
            </button>
          </nav>
          {hosted && (bench || !records.Imported.length) ? (
            <a
              className="btn repo-link"
              href={source}
              target="_blank"
              rel="noopener noreferrer"
            >
              GitHub <ArrowUpRight size={15} />
            </a>
          ) : (
            !bench && (
              <div className="modes">
                {(["Demo", "Live", "Imported"] as Mode[]).map(
                  (m) =>
                    (m !== "Live" || !hosted) &&
                    (m !== "Imported" || records.Imported.length > 0) && (
                      <button
                        key={m}
                        aria-pressed={m === mode}
                        onClick={() =>
                          m === "Live" && !hasBridge
                            ? open("help")
                            : switchMode(m)
                        }
                      >
                        {m === "Demo" ? (
                          <FlaskConical size={14} />
                        ) : m === "Live" ? (
                          <Radio size={14} />
                        ) : null}
                        {m}
                      </button>
                    ),
                )}
              </div>
            )
          )}
        </div>
      </header>
      {bench ? (
        <Benchmarks />
      ) : (
        <main className="wrap">
          <div className="title line">
            <div>
              <h1>{history ? "Incident history" : "Fleet overview"}</h1>
              <p>
                {mode === "Demo"
                  ? "Simulated traffic · No infrastructure changes"
                  : mode === "Imported"
                    ? "Imported reports · Read only"
                    : "Docker Compose · Read-only Prometheus feed"}
                {!history && sample
                  ? " · " +
                    (paused
                      ? "Paused"
                      : live
                        ? "Updated " + time(sample.time)
                        : active
                          ? "2× playback"
                          : "2 s samples")
                  : ""}
              </p>
            </div>
            <div className="actions">
              {history ? (
                <button onClick={() => file.current?.click()}>
                  <FileUp size={16} />
                  Import reports
                </button>
              ) : live ? (
                <button onClick={() => open("help")}>
                  <Database size={16} />
                  Connection
                </button>
              ) : (
                <>
                  <button
                    aria-label={paused ? "Resume" : "Pause"}
                    onClick={() => pause(!paused)}
                  >
                    {paused ? <Play size={16} /> : <Pause size={16} />}
                  </button>
                  <button
                    className="primary"
                    disabled={!!active}
                    onClick={() => open("fault")}
                  >
                    <Zap size={17} />
                    {active ? "Drill running" : "Inject fault"}
                  </button>
                </>
              )}
            </div>
          </div>
          <input
            hidden
            multiple
            type="file"
            accept=".json"
            ref={file}
            onChange={async (e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (!files.length) return;
              try {
                if (files.length > 100 || files.some((f) => f.size > 500000))
                  throw Error();
                const items = normalize(
                  await Promise.all(
                    files.map(async (f) => JSON.parse(await f.text())),
                  ),
                );
                save((prev) => ({
                  ...prev,
                  Imported: items.sort(
                    (a, b) => Date.parse(b.utc) - Date.parse(a.utc),
                  ),
                }));
                switchMode("Imported");
                filter("");
                warn("");
              } catch {
                warn(
                  "Choose up to 100 investigator JSON reports under 500 KB each.",
                );
              }
            }}
          />
          {warning && <p role="alert">{warning}</p>}
          {history ? (
            <section className="history">
              <div className="line">
                <h3>{mode} reports</h3>
                <label>
                  <Search size={16} />
                  <input
                    type="search"
                    placeholder="Search incidents"
                    value={search}
                    onChange={(e) => filter(e.target.value)}
                  />
                </label>
              </div>
              {!displayed.length && (
                <div className="blank">
                  <History />
                  <h3>{search ? "No matches" : "No incidents yet"}</h3>
                  <p>
                    {search
                      ? "Try a different worker or status."
                      : live
                        ? "Run python3 investigate.py to save a report."
                        : "Run a demo fault or import investigator JSON reports."}
                  </p>
                </div>
              )}
              {displayed.map((r, i) => (
                <button className="row" key={i} onClick={() => open(r)}>
                  <Clock3 size={17} />
                  <b>
                    {r.status === "saturation" && !r.simulated
                      ? "Queue saturation"
                      : label(r.status)}
                  </b>
                  <span>{new Date(r.utc).toLocaleString()}</span>
                  <span>{r.outcome}</span>
                  <ChevronRight size={16} />
                </button>
              ))}
            </section>
          ) : !sample ? (
            <section className="blank">
              <Radio />
              <h2>
                {error ? "Waiting for live data" : "Connecting to Prometheus"}
              </h2>
              <p>{error}</p>
              <button onClick={() => switchMode("Demo")}>Explore demo</button>
            </section>
          ) : (
            <>
              <div className="stats">
                {[
                  ["Workers up", healthy, "/ 3", Server],
                  [
                    "Throughput",
                    fmt(sample.rate),
                    "jobs/s",
                    ChartNoAxesCombined,
                  ],
                  ["Mean latency", fmt(sample.latency), "ms", Clock3],
                  ["Queue depth", sample.queue, "jobs", Layers],
                ].map(([name, value, unit, Icon]) => (
                  <section className="stat" key={String(name)}>
                    <div className="line">
                      {String(name)}
                      {React.createElement(Icon as typeof Server, { size: 18 })}
                    </div>
                    <strong>{String(value)}</strong> {String(unit)}
                  </section>
                ))}
              </div>
              <div className="middle">
                <Fleet sample={sample} paused={paused} />
                <section className="invest">
                  <div className="line">
                    <h3>{live ? "Investigator" : "Recovery drill"}</h3>
                    <small className={affected ? "pill attention" : "pill"}>
                      {affected
                        ? "Attention"
                        : active
                          ? "Verifying"
                          : "Monitoring"}
                    </small>
                  </div>
                  <div className="body">
                    {active ? (
                      <>
                        <h2>{label(active.fault)}</h2>
                        <p aria-live="polite">{verdict}</p>
                        <ol>
                          {steps.map((s, i) => (
                            <li
                              key={s}
                              className={
                                i === phase ? "doing" : i < phase ? "done" : ""
                              }
                            >
                              <i>{i < phase ? <Check size={12} /> : i + 1}</i>
                              {s}
                            </li>
                          ))}
                        </ol>
                      </>
                    ) : latest ? (
                      <>
                        <small>
                          {live
                            ? "LATEST SAVED REPORT"
                            : "LAST SIMULATED INCIDENT"}
                        </small>
                        <h2>
                          {latest.status === "saturation" && !latest.simulated
                            ? "Queue saturation"
                            : label(latest.status)}
                        </h2>
                        <p>{latest.reason}</p>
                        <strong>{latest.outcome}</strong>
                        <button className="view" onClick={() => open(latest)}>
                          View report <ArrowUpRight size={16} />
                        </button>
                      </>
                    ) : (
                      <div className="ready">
                        {affected ? (
                          <TriangleAlert size={30} />
                        ) : (
                          <ShieldCheck size={34} />
                        )}
                        <h2>
                          {live ? "No saved reports" : "Ready for a drill"}
                        </h2>
                        <p>
                          {live
                            ? "Run python3 investigate.py to capture evidence from this fleet."
                            : "Inject a simulated fault to follow detection, diagnosis and recovery."}
                        </p>
                        {!live && (
                          <button onClick={() => open("fault")}>
                            Choose scenario <ChevronRight size={15} />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </section>
              </div>
              <div className="charts">
                <Chart samples={samples} field="rate" />
                <Chart samples={samples} field="latency" />
              </div>
              <footer>
                {live
                  ? "Mean latency includes queue time. Gaps indicate incomplete samples."
                  : "Demo mode uses generated measurements and scripted decisions. History lasts until you reload."}
              </footer>
            </>
          )}
        </main>
      )}
      {modal && (
        <Dialog
          title={
            modal === "fault"
              ? "Inject a simulated fault"
              : modal === "help"
                ? "Connect to your fleet"
                : modal.status === "saturation" && !modal.simulated
                  ? "Queue saturation"
                  : label(modal.status)
          }
          close={() => open(null)}
        >
          {modal === "fault" ? (
            <>
              <p>Each drill takes 12 seconds. Docker is unaffected.</p>
              {(Object.keys(faults) as Fault[]).map((f) => (
                <button
                  className="option"
                  key={f}
                  onClick={() => {
                    if (!sample) return;
                    const during = demo(sample.time + 2, f);
                    setSamples((s) => [...s.slice(1), during]);
                    run({ fault: f, tick: 0, before: sample, during });
                    pause(false);
                    open(null);
                  }}
                >
                  <span>
                    <b>{faults[f][0]}</b>
                    <p>{faults[f][1]}</p>
                  </span>
                  <ChevronRight size={19} />
                </button>
              ))}
            </>
          ) : modal === "help" ? (
            <>
              <p>
                Run these commands in the InferGuard repository, then open the
                local console. Allow 15 seconds for samples.
              </p>
              <pre>{"docker compose up -d --build\npython3 dashboard.py"}</pre>
              <a className="btn" href="http://127.0.0.1:8765/">
                Open local console <ArrowUpRight size={16} />
              </a>
              <p>
                Live mode reads Prometheus and local investigator reports. Fault
                injection is only available in Demo.
              </p>
            </>
          ) : (
            <RecordView r={modal} />
          )}
        </Dialog>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
