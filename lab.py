"""Run paired worker-crash experiments using only local subprocess pipes."""
import asyncio
import json
import math
import sys
import tempfile
import time
from pathlib import Path

from worker import process

ROOT = Path(__file__).resolve().parent
RATE = 45
COUNT = 270
FAULT_ID = 47
VERIFY = 3


class Trial:
    def __init__(self, delay=0, faults=(FAULT_ID,)):
        self.delay = delay
        self.faults = set(faults)
        self.events = []
        self.results = {}
        self.queues = [asyncio.Queue() for _ in range(3)]
        self.children = []
        self.start = None
        self.fault_time = self.detection = self.recovery = None
        self.restarts = 0

    def ms(self):
        return round((time.monotonic() - self.start) * 1000, 2)

    def record(self, text):
        self.events.append(dict(ms=self.ms(), text=text))
        print(f"{self.ms():8.1f} ms   {text}", flush=True)

    async def spawn(self):
        child = await asyncio.create_subprocess_exec(
            sys.executable, str(ROOT / "worker.py"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        self.children.append(child)
        if await asyncio.wait_for(child.stdout.readline(), 3) != b"ready\n":
            raise RuntimeError("Worker failed its startup check")
        return child

    async def serve(self, index, child):
        queue = self.queues[index]
        clean = None
        for _ in range(index, COUNT, len(self.queues)):
            request_id, scheduled = await queue.get()
            crash = request_id in self.faults
            if crash:
                self.fault_time = self.ms()
                self.record(f"Inject crash on worker {index+1}, request {request_id}")
            while True:
                message = json.dumps({"id": request_id, "crash": crash})
                child.stdin.write((message + "\n").encode())
                await child.stdin.drain()
                line = await asyncio.wait_for(child.stdout.readline(), 3)
                if line:
                    break
                code = await asyncio.wait_for(child.wait(), 2)
                if self.fault_time is not None:
                    self.detection = round(self.ms() - self.fault_time, 2)
                self.record(f"Worker {index+1} exited with code {code}")
                if self.restarts >= 1:
                    raise RuntimeError("Restart budget exhausted. Operator review required.")
                self.restarts += 1
                await asyncio.sleep(self.delay)
                child = await self.spawn()
                self.record(f"Replacement ready. Retrying request {request_id}")
                clean = 0
                crash = False
            if json.loads(line) != [request_id, process(request_id)] or request_id in self.results:
                raise RuntimeError("Invalid or duplicate completion")
            end = self.ms()
            latency = round(end-scheduled, 2)
            self.results[request_id] = dict(id=request_id, worker=index+1, due_ms=scheduled,
                                            end_ms=end, latency_ms=latency)
            if clean is not None and self.recovery is None:
                clean = clean+1 if queue.empty() and latency < 100 else 0
                if clean >= VERIFY and self.fault_time is not None:
                    self.recovery = round(end-self.fault_time, 2)
                    self.record("Verified recovery after three on-time completions")

    async def produce(self):
        for i in range(COUNT):
            due = i / RATE
            await asyncio.sleep(max(0, self.start+due-time.monotonic()))
            self.queues[i % 3].put_nowait((i, round(due*1000, 2)))

    async def run(self):
        tasks = []
        try:
            workers = [await self.spawn() for _ in self.queues]
            self.start = time.monotonic()
            self.record(f"3 workers online · restart delay {self.delay:g} s")
            tasks = [asyncio.create_task(self.serve(i, p)) for i,p in enumerate(workers)]
            tasks.append(asyncio.create_task(self.produce()))
            await asyncio.wait_for(asyncio.gather(*tasks), 15)
            if set(self.results) != set(range(COUNT)):
                raise RuntimeError("Missing completions")
            rows = [self.results[i] for i in range(COUNT)]
            times = sorted(row["latency_ms"] for row in rows)
            return dict(delay_s=self.delay, events=self.events, requests=rows,
                        detection_ms=self.detection, recovery_ms=self.recovery, restarts=self.restarts,
                        p95_ms=times[math.ceil(.95*COUNT)-1])
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for child in self.children:
                if child.returncode is None:
                    try:
                        child.kill()
                    except ProcessLookupError:
                        pass
                await child.wait()


async def main():
    trials = [await Trial(delay).run() for delay in (1, 0)]
    report = (ROOT / "report.html").read_text(encoding="utf8")
    folder = Path(tempfile.mkdtemp(prefix="inferguard-", dir=".")).resolve()
    data = json.dumps(trials, indent=2)
    (folder / "results.json").write_text(data, encoding="utf8")
    (folder / "index.html").write_text(report.replace("/*TRIALS*/[]", data), encoding="utf8")
    print("Open", folder / "index.html")
    if any(t["recovery_ms"] is None for t in trials):
        raise SystemExit("Recovery unverified. Inspect the trace.")


if __name__ == "__main__":
    asyncio.run(main())
