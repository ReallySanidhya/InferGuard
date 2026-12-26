"""Generate steady traffic. A stopped worker does not stall its peers."""
import signal
from concurrent.futures import ThreadPoolExecutor
from time import sleep, monotonic
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from worker import process


burst_until = 0.0


def set_load(signum, frame):
    global burst_until
    burst_until = monotonic() + 60 if signum == signal.SIGUSR1 else 0.0


def send(client):
    worker = client % 3 + 1
    job = 0
    while True:
        if client >= 6 and monotonic() >= burst_until:
            sleep(0.25)
            continue
        try:
            with urlopen(f"http://worker{worker}:8080/jobs", str(job).encode(), timeout=2) as r:
                if int(r.read()) != process(job):
                    raise ValueError("Incorrect worker result")
        except HTTPError as error:
            error.close()
            # Back off when the bounded queue refuses admission.
            sleep(0.10 if error.code == 429 else 0.5)
        except (URLError, OSError):
            sleep(0.5)
        job += 1
        sleep(0.02)


if __name__ == "__main__":
    signal.signal(signal.SIGUSR1, set_load)
    signal.signal(signal.SIGUSR2, set_load)
    with ThreadPoolExecutor(max_workers=36) as pool:
        list(pool.map(send, range(36)))
