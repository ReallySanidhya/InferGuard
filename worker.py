"""Single-request worker. The parent owns the queue and retries."""
import json
import os
import sys
import time
import zlib


def process(request_id):
    payload = (f"request={request_id} input tokens ".encode() * 1024)
    return len(zlib.compress(payload))


if __name__ == "__main__":
    print("ready", flush=True)
    for line in sys.stdin:
        job = json.loads(line)
        if job["crash"]:
            os._exit(42)  # Only this disposable child process exits.
        size = process(job["id"])
        time.sleep(0.04)  # Controlled service time, not model inference.
        print(json.dumps([job["id"], size]), flush=True)
