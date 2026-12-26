"""Generate steady traffic. A stopped worker does not stall its peers."""
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from urllib.request import urlopen
from urllib.error import URLError
from worker import process


def send(worker):
    job = 0
    while True:
        try:
            with urlopen(f"http://worker{worker}:8080/jobs", str(job).encode(), timeout=2) as r:
                if int(r.read()) != process(job):
                    raise ValueError("Incorrect worker result")
        except (URLError, OSError):
            sleep(0.5)
        job += 1
        sleep(0.02)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(send, [1, 2, 3] * 2))
