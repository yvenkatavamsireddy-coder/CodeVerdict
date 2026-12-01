"""Poll the CodeVerdict demo queue and run jobs in local Docker containers."""
import json
import logging
import os
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from judge.runner import JudgeUnavailable, run_code

SERVICE = "https://codeverdict-lq89.onrender.com/demo-worker"


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def run_worker():
    key = os.environ.pop("CODEVERDICT_WORKER_KEY")
    client = build_opener(RejectRedirect())

    def post(path, data):
        request = Request(SERVICE + path, data=json.dumps(data).encode(),
                          headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with client.open(request, timeout=75) as response:
            return json.load(response)

    stop_file = os.getenv("CODEVERDICT_WORKER_STOP_FILE")
    pending_result = None
    while True:
        try:
            if pending_result:
                path, body = pending_result
                post(path, body)
                pending_result = None
            if stop_file and Path(stop_file).exists():
                return
            job = post("/claim", {})
            if not job:
                time.sleep(10)
                continue
            started = time.monotonic()
            verdict = "AC"
            for stdin, expected in job["cases"]:
                result = run_code(job["code"], stdin, max(1, min(30, job["timeout"])))
                if result["verdict"] != "ran":
                    verdict = result["verdict"]
                    break
                if result["output"] != expected.strip():
                    verdict = "WA"
                    break
            pending_result = (f"/{job['id']}/result", {
                "lease": job["lease"], "verdict": verdict,
                "runtime": int(1000 * (time.monotonic() - started))})
        except HTTPError as error:
            if error.code == 409:
                pending_result = None
            logging.warning("Worker request returned HTTP %d", error.code)
            time.sleep(20)
        except (OSError, ValueError, JudgeUnavailable) as error:
            logging.warning("Worker retry after %s", type(error).__name__)
            time.sleep(20)


if __name__ == "__main__":
    run_worker()
