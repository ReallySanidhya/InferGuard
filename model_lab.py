"""CPU inference server extension and bounded, in-cluster streaming probes."""
import json
import math
import os
import signal
import sys
import time
from threading import Lock
from urllib.error import HTTPError
from urllib.request import urlopen

PROMPTS = ("The sky is blue because", "A computer network connects",
           "The capital of France is", "A reliable server should")
TOKENS = 8


class Decoder:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np = np
        self.tokenizer = Tokenizer.from_file("/model/tokenizer.json")
        config = ort.SessionOptions()
        config.intra_op_num_threads = 1
        config.inter_op_num_threads = 1
        self.session = ort.InferenceSession("/model/model.onnx", config, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.names = [o.name for o in self.session.get_outputs()]
        self.lock = Lock()
        self.available = True

    def tokens(self, prompt, choices=None):
        np = self.np
        ids = self.tokenizer.encode(prompt).ids
        offset = 0
        cache = {name: np.empty((1, 3, 0, 64), dtype=np.float32)
                 for name in self.inputs if name.startswith("past_key_values.")}
        for _ in range(TOKENS):
            end = offset + len(ids)
            feed = dict(cache, input_ids=np.array([ids], dtype=np.int64),
                        attention_mask=np.ones((1, end), dtype=np.int64))
            if "position_ids" in self.inputs:
                feed["position_ids"] = np.arange(offset, end, dtype=np.int64)[None, :]
            outputs = dict(zip(self.names, self.session.run(None, feed)))
            logits = outputs["logits"][0, -1]
            if not np.isfinite(logits).all():
                raise RuntimeError("Non-finite token logits")
            if choices is not None:
                # Constrained next-token selection. Only expose a tool index.
                options = [self.tokenizer.encode(label, add_special_tokens=False).ids
                           for label in choices]
                if not options or any(len(option) != 1 for option in options):
                    raise ValueError("Each choice must map to a single token")
                yield int(logits[[option[0] for option in options]].argmax())
                return
            token = int(logits.argmax())
            yield token
            ids = [token]
            offset = end
            cache = {name: outputs[name.replace("past_key_values.", "present.")] for name in cache}


def attach(handler):
    model = Decoder()
    list(model.tokens(PROMPTS[0]))
    original = handler.do_POST

    def post(self):
        if self.path != "/generate":
            return original(self)
        if not model.available:
            return self.reply(503, "model unavailable\n")
        if self.headers.get("Content-Length") != "1":
            return self.reply(400, "expected one prompt index")
        key = self.rfile.read(1)
        if key not in (b"0", b"1", b"2", b"3"):
            return self.reply(400, "unknown prompt index")
        with model.lock:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("X-Revision", os.environ["REVISION"])
            self.send_header("Connection", "close")
            self.end_headers()
            for token in model.tokens(PROMPTS[int(key)]):
                self.wfile.write((json.dumps({"token": token}) + "\n").encode())
                self.wfile.flush()
    handler.do_POST = post
    # A fault in model availability leaves the HTTP health endpoint intact.
    signal.signal(signal.SIGUSR1, lambda *_: setattr(model, "available", False))


def sample(name, index=0):
    begin = time.perf_counter()
    first = None
    tokens = []
    with urlopen(f"http://ig-{name}:8080/generate", str(index).encode(), timeout=12) as response:
        revision = response.headers["X-Revision"]
        for line in response:
            if first is None:
                first = time.perf_counter()
            token = json.loads(line)["token"]
            if type(token) is not int or not 0 <= token < 49152:
                raise ValueError("Invalid token ID")
            tokens.append(token)
    end = time.perf_counter()
    if len(tokens) != TOKENS:
        raise ValueError("Truncated generation")
    return dict(revision=revision, tokens=tokens, ttft_ms=(first-begin)*1000, total_ms=(end-begin)*1000)


def probe():
    with urlopen("http://ig-live:8080/health", timeout=3) as response:
        if response.read().strip() != b"ok":
            raise ValueError("HTTP health check failed")
    with urlopen("http://ig-live:8080/revision", timeout=3) as response:
        live = response.read().decode().strip()
    fallback = sample("stable")
    failures = 0
    for _ in range(2):
        try:
            result = sample("live")
            if result["revision"] != live:
                raise ValueError("Route changed during probe")
        except HTTPError as err:
            if err.code != 503 or err.read().strip() != b"model unavailable":
                raise
            failures += 1
    return dict(live=live, failures=failures, fallback=fallback["revision"], tokens=len(fallback["tokens"]))


def stats(rows):
    result = {"requests": len(rows), "tokens": sum(len(r["tokens"]) for r in rows)}
    for field in ("ttft_ms", "total_ms"):
        values = sorted(r[field] for r in rows)
        for p in (50, 95, 99):
            result[f"{field}_p{p}"] = round(values[math.ceil(len(rows)*p/100)-1], 2)
    result["tokens_per_second"] = round(1000*result["tokens"]/sum(r["total_ms"] for r in rows), 2)
    return result


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        print(json.dumps(probe()))
    elif sys.argv[1] == "benchmark":
        rows = [sample("live", i % len(PROMPTS)) for i in range(100)]
        if any(r["revision"] != "candidate" for r in rows):
            raise RuntimeError("Benchmark route changed")
        print(json.dumps(dict(summary=stats(rows), rows=rows)))
