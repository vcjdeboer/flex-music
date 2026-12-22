"""Two robot-server calls PyLabRobot does not wrap: the run's command log, and dismissing the run."""

import csv
import json
import time
import urllib.error
import urllib.request


def save_robot_timing(host, run_id, path):
    req = urllib.request.Request(f"http://{host}:31950/runs/{run_id}/commands?pageLength=500",
                                 headers={"opentrons-version": "*"})
    with urllib.request.urlopen(req, timeout=10) as r:
        cmds = json.load(r)["data"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "commandType", "status", "startedAt", "completedAt", "params"])
        for c in cmds:
            w.writerow([c.get("id"), c.get("commandType"), c.get("status"), c.get("startedAt"),
                        c.get("completedAt"), json.dumps(c.get("params", {}))])


def dismiss_run(host, run_id, timeout=20.0):
    """Clear the finished run from the robot's own touchscreen."""
    url = f"http://{host}:31950/runs/{run_id}"
    headers = {"opentrons-version": "*", "Content-Type": "application/json"}
    deadline = time.monotonic() + timeout
    while True:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5) as r:
                status = json.load(r)["data"]["status"]
            if status in {"stopped", "succeeded", "failed"}:
                req = urllib.request.Request(url, data=json.dumps({"data": {"current": False}}).encode(),
                                             method="PATCH", headers=headers)
                with urllib.request.urlopen(req, timeout=15) as r:
                    r.read()
                return
        except urllib.error.HTTPError as e:
            if e.code != 409:
                raise
        if time.monotonic() >= deadline:
            raise TimeoutError(f"run {run_id} not dismissable")
        time.sleep(0.25)
