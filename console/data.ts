export type Worker = {
  up: number;
  rate: number;
  delay: number | null;
  queue: number;
  reject: number;
};
export type Sample = {
  time: number;
  workers: Worker[];
  rate: number;
  latency: number | null;
  queue: number;
  reject: number;
};
export type EventReport = {
  simulated?: boolean;
  utc: string;
  status: string;
  reason: string;
  plan: string | null;
  outcome: string;
  trace: { tool: string; values: Record<string, number> }[];
  metrics?: Record<string, Record<string, number>>;
  controller?: string;
  before?: number;
  during?: number;
  after?: number;
};
export const faults = {
  drift: [
    "Configuration drift",
    "Worker 2 slows from 40 to 160 ms. Reset its delay after verification.",
  ],
  outage: [
    "Worker outage",
    "Worker 3 exits. Check the remaining workers before restarting it.",
  ],
  saturation: [
    "Traffic burst",
    "Three queues fill. Withhold restarts and wait for demand to fall.",
  ],
};
export type Fault = keyof typeof faults;
export function demo(time: number, fault?: Fault): Sample {
  const workers = [1, 2, 3].map((i) => {
    const down = fault === "outage" && i === 3,
      slow = fault === "drift" && i === 2,
      full = fault === "saturation";
    const noise =
      Math.sin(time * 0.38 + i) * 0.7 +
      Math.sin(time * 0.91 + i * 0.45) * 0.64 +
      Math.cos(time * 0.21 + i) * 0.8;
    return {
      up: down ? 0 : 1,
      rate: down ? 0 : slow ? 6.2 + noise * 0.12 : full ? 24.8 : 22.1 + noise,
      delay: down ? null : slow ? 160 : 40,
      queue: down ? 0 : full ? 7 : slow ? 4 : 1,
      reject: full ? 12 + noise : 0,
    };
  });
  const sum = (key: "rate" | "queue" | "reject") =>
    workers.reduce((n, w) => n + w[key], 0);
  return {
    workers,
    time,
    rate: sum("rate"),
    queue: sum("queue"),
    reject: sum("reject"),
    latency:
      (fault === "drift" ? 142 : fault === "saturation" ? 308 : 69) +
      5 * Math.sin(time * 0.34) +
      3 * Math.cos(time * 0.98),
  };
}
export function report(
  f: Fault,
  before: Sample,
  during: Sample,
  after: Sample,
): EventReport {
  const values = (k: keyof Worker) =>
    Object.fromEntries(
      during.workers.map((w, i) => ["worker" + (i + 1), Number(w[k])]),
    );
  return {
    simulated: true,
    utc: new Date().toISOString(),
    status: f,
    plan:
      f === "outage"
        ? "start:worker3"
        : f === "drift"
          ? "reset-delay:worker2"
          : null,
    reason: faults[f][1],
    trace: [
      { tool: "Queue depth at incident", values: values("queue") },
      { tool: "Jobs per second at incident", values: values("rate") },
    ],
    before: before.rate,
    during: during.rate,
    after: after.rate,
    outcome: f === "saturation" ? "Demand subsided" : "Recovery verified",
  };
}
export function normalize(items: unknown[]): EventReport[] {
  return items.map((value) => {
    if (!value || typeof value !== "object") throw Error();
    const r = value as EventReport;
    if (
      !Number.isFinite(Date.parse(r.utc)) ||
      ![r.status, r.reason, r.outcome].every((v) => typeof v === "string") ||
      (r.plan != null && typeof r.plan !== "string") ||
      !Array.isArray(r.trace) ||
      !r.trace.every(
        (t) =>
          typeof t.tool === "string" &&
          t.values &&
          typeof t.values === "object",
      )
    )
      throw Error();
    return {
      simulated: r.simulated === true,
      ...(r.simulated === true &&
      [r.before, r.during, r.after].every(Number.isFinite)
        ? { before: r.before, during: r.during, after: r.after }
        : {}),
      utc: r.utc,
      status: r.status,
      reason: r.reason,
      plan: r.plan,
      outcome: r.outcome,
      trace: r.trace,
      metrics: r.metrics,
      controller: typeof r.controller === "string" ? r.controller : undefined,
    };
  });
}
