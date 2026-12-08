"""Local-only HTTP interface for Admin and its approved snapshots."""
import argparse
import copy
import hmac
import json
import math
import os
import secrets
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from store import ROOT, SEED, Store, encode, timestamp

sys.path[:0] = [str(ROOT), str(ROOT / "scripts/v2")]
import automation
import overrides

STATIC = Path(__file__).resolve().parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
EXPORTS = {"/api/export/" + name: name for name in ("pilot.json", "summary.json", "review.json", "venues.geojson")}
ACTIVE = {"queued", "running"}
MAX_BODY = 256 * 1024


class Busy(ValueError):
    pass


class Admin:
    def __init__(self, store):
        self.store = store
        self.guard = threading.RLock()
        self.cancelled = threading.Event()
        self.worker = None
        self.token = secrets.token_urlsafe(32)
        self.state = store.load()
        if self.state is None:
            self.state = self.initial()
        elif any(job["status"] in ACTIVE for job in self.state["jobs"]):
            recovered = copy.deepcopy(self.state)
            for job in recovered["jobs"]:
                if job["status"] in ACTIVE:
                    job.update(status="failed", finishedAt=timestamp())
                    job["logs"].append("Interrupted by server shutdown. No candidates were approved.")
            self.commit(recovered)

    def initial(self):
        if self.store.mode == "real":
            base = json.loads(SEED.read_text())
        else:
            base = {group: [] for group in (
                "associations", "clubs", "venues", "clubVenues", "evidence",
                "directoryEntries", "reviewItems"
            )}
            base["summary"] = {"checkedAt": "2026-01-01"}
        outputs = overrides.project(base)
        return {
            "version": 1, "environment": self.store.mode, "baseline": base,
            "overrides": [], "jobs": [], "review": [], "conflicts": [],
            "outputs": outputs, "manifest": self.manifest(outputs, "seed"),
        }

    def manifest(self, outputs, reason):
        return {"revision": uuid.uuid4().hex, "createdAt": timestamp(),
                "reason": reason, "files": self.store.manifest(outputs)}

    def commit(self, state):
        self.store.save(state)
        self.state = state

    def projection(self, state, reason):
        pilot, state["conflicts"] = overrides.merge(state["baseline"], state["overrides"])
        state["outputs"] = overrides.project(pilot)
        state["manifest"] = self.manifest(state["outputs"], reason)

    def view(self):
        with self.guard:
            result = {key: self.state[key] for key in (
                "overrides", "jobs", "review", "conflicts", "manifest"
            )}
            result.update(mode=self.store.mode, csrf=self.token,
                          pilot=self.state["outputs"]["pilot.json"],
                          running=bool(self.worker and self.worker.is_alive()))
            return copy.deepcopy(result)

    def job(self, state, data):
        for job in state["jobs"]:
            if job["id"] == data.get("id"):
                return job
        raise ValueError("Unknown automation run")

    def mutate(self, route, data):
        with self.guard:
            if route == "/api/cancel":
                job = self.job(self.state, data)
                if job["status"] not in ACTIVE:
                    raise ValueError("Run has already finished")
                self.cancelled.set()
                return {"id": job["id"]}
            if self.worker and self.worker.is_alive():
                raise Busy("An automation run currently holds the data writer")
            state = copy.deepcopy(self.state)
            result = {}
            if route == "/api/manual":
                if not data.get("id") and data.get("action") == "upsert":
                    data["id"] = "owner-" + uuid.uuid4().hex
                operation = overrides.change(state["baseline"], state["overrides"], data)
                state["overrides"].append(operation)
                self.projection(state, "manual")
                result = {"id": data["id"]}
            elif route == "/api/override":
                state["overrides"] = overrides.revise(state["overrides"], data)
                self.projection(state, "override")
            elif route == "/api/approve":
                self.approve(state, data)
            elif route == "/api/reset":
                if self.store.mode != "test":
                    raise ValueError("Reset is available only in Test Data")
                self.store.reset_private()
                state = self.initial()
            elif route == "/api/run":
                job = self.new_job(data)
                state["jobs"].insert(0, job)
                self.commit(state)
                self.cancelled.clear()
                self.worker = threading.Thread(target=self.run_job, args=(job["id"],), daemon=True)
                self.worker.start()
                return {"id": job["id"]}
            self.commit(state)
            return result

    def new_job(self, data):
        operation = data.get("operation")
        target = data.get("target", "")
        scope = data.get("scope")
        budget = data.get("budget", 1)
        if operation not in ("new", "update", "batch") or scope not in ("full", "clubs", "venues"):
            raise ValueError("Select an operation and scope")
        if not isinstance(target, str) or len(target) > 500 or (not target.strip() and operation != "batch"):
            raise ValueError("Enter an Association name or official URL")
        if type(budget) not in (int, float) or not math.isfinite(budget) or not 0 <= budget <= 100:
            raise ValueError("Enter an estimated budget between USD 0 and 100")
        if self.store.mode == "real" and type(data.get("authorize")) is not bool:
            raise ValueError("Choose whether to authorize the paid Semantic API")
        scenario = data.get("scenario", "success")
        if self.store.mode == "real" or scenario not in ("success", "partial", "failed", "budget", "alternate"):
            scenario = "success"
        request = {"target": target.strip(), "scope": scope, "operation": operation,
                   "batch": operation == "batch", "budget": budget, "mode": self.store.mode,
                   "authorizeNetwork": data.get("authorize") is True, "scenario": scenario}
        return {"id": uuid.uuid4().hex, "request": request, "status": "queued",
                "logs": [], "candidates": [], "approved": [], "review": [],
                "createdAt": timestamp(), "baseRevision": self.state["manifest"]["revision"]}

    def run_job(self, job_id):
        def progress(message):
            with self.guard:
                state = copy.deepcopy(self.state)
                job = self.job(state, {"id": job_id})
                job["status"] = "running"
                job["logs"].append(str(message)[:500])
                self.commit(state)

        try:
            progress("Automation started")
            with self.guard:
                job = self.job(self.state, {"id": job_id})
                request = copy.deepcopy(job["request"])
                baseline = copy.deepcopy(self.state["baseline"])
                request["targetAssociations"] = copy.deepcopy(self.state["outputs"]["pilot.json"]["associations"])
            private_fd = self.store.open_private()
            try:
                result = automation.run(
                    request, baseline, self.cancelled.is_set, progress,
                    private_dir=self.store.path / "private", private_fd=private_fd,
                )
            finally:
                os.close(private_fd)
        except Exception as error:
            print("Automation failed:", type(error).__name__, file=sys.stderr)
            result = {"status": "failed", "candidates": [], "review": [
                {"reason": "The automation runner failed. Approved data was preserved."}
            ]}
        with self.guard:
            state = copy.deepcopy(self.state)
            job = self.job(state, {"id": job_id})
            for key in ("status", "candidates", "review", "estimatedCostUsd", "requestedBudgetUsd", "semanticRequests", "simulatedRequests", "semanticSettings", "usage"):
                if key in result:
                    job[key] = result[key]
            if self.cancelled.is_set():
                job.update(status="cancelled", candidates=[])
            if job["status"] not in ("completed", "partial"):
                job["candidates"] = []
            job["finishedAt"] = timestamp()
            state["review"].extend({**item, "jobId": job_id} for item in job["review"])
            self.preview(state, job)
            self.commit(state)

    def preview(self, state, job):
        if not job["candidates"]:
            return
        try:
            baseline = overrides.apply_candidates(state["baseline"], job["candidates"])
            pilot, conflicts = overrides.merge(baseline, state["overrides"])
            outputs = overrides.project(pilot)
            job["preview"] = {"summary": outputs["summary.json"], "conflicts": conflicts}
        except (ValueError, KeyError, TypeError) as error:
            job["preview"] = {"error": str(error)}
            state["review"].append({"jobId": job["id"], "reason": str(error)})

    def approve(self, state, data):
        job = self.job(state, data)
        if job["status"] not in ("completed", "partial"):
            raise ValueError("This run has no approvable candidates")
        if job["baseRevision"] != state["manifest"]["revision"]:
            raise ValueError("Approved data changed after this preview. Run the investigation again.")
        indexes = data.get("candidates", [i for i in range(len(job["candidates"])) if i not in job["approved"]])
        if not isinstance(indexes, list) or not indexes or any(
            type(i) is not int or not 0 <= i < len(job["candidates"]) or i in job["approved"] for i in indexes
        ) or len(set(indexes)) != len(indexes):
            raise ValueError("Select unapproved candidates")
        changes = [job["candidates"][i] for i in sorted(indexes)]
        state["baseline"] = overrides.apply_candidates(state["baseline"], changes)
        self.projection(state, "automation:" + job["id"])
        job["approved"].extend(sorted(indexes))
        job["baseRevision"] = state["manifest"]["revision"]
        job["approvedAt"] = timestamp()


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, *_):
        pass

    def send(self, status, content, media="application/json; charset=utf-8"):
        if not isinstance(content, bytes):
            content = encode(content)
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(content)

    def accepted_host(self):
        return self.headers.get("Host") in self.server.hosts

    def do_GET(self):
        if not self.accepted_host() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send(403, {"error": "Local origin required"})
        elif self.path in FILES:
            name, media = FILES[self.path]
            self.send(200, (STATIC / name).read_bytes(), media)
        elif self.path == "/api/state":
            self.send(200, self.server.admin.view())
        elif self.path == "/api/map" or self.path in EXPORTS:
            filename = EXPORTS.get(self.path, "venues.geojson")
            with self.server.admin.guard:
                payload = self.server.admin.state["outputs"][filename]
            self.send(200, payload)
        else:
            self.send(404, {"error": "Route not found"})

    def do_POST(self):
        admin = self.server.admin
        origin = self.headers.get("Origin")
        token = self.headers.get("X-Admin-Token", "")
        if not self.accepted_host() or origin != "http://" + self.headers["Host"] or not hmac.compare_digest(
            token.encode("utf-8"), admin.token.encode("utf-8")
        ):
            self.send(403, {"error": "Local origin and Admin token required"})
            return
        if self.path not in {"/api/manual", "/api/override", "/api/run", "/api/cancel", "/api/approve", "/api/reset"}:
            self.send(404, {"error": "Route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= MAX_BODY:
                raise ValueError("Send a bounded JSON request")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            self.send(200, admin.mutate(self.path, data))
        except Busy as error:
            self.send(409, {"error": str(error)})
        except (ValueError, KeyError, TypeError) as error:
            self.send(400, {"error": str(error)})
        except OSError:
            self.send(500, {"error": "Local storage operation failed"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["test", "real"])
    parser.add_argument("--port", type=int)
    parser.add_argument("--test-slot")
    parser.add_argument("--recover-previous", action="store_true")
    args = parser.parse_args()
    port = args.port if args.port is not None else (8766 if args.mode == "test" else 8765)
    if not 0 <= port <= 65535:
        parser.error("Invalid port")
    store = Store(args.mode, args.test_slot)
    try:
        if args.recover_previous:
            print("Restored approved revision", store.recover_previous())
            return
        with LocalServer(("127.0.0.1", port), Handler) as server:
            actual_port = server.server_port
            server.hosts = {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"}
            server.admin = Admin(store)
            print(f"Local Admin ({args.mode}) http://127.0.0.1:{actual_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.admin.cancelled.set()
                if server.admin.worker:
                    server.admin.worker.join()
    finally:
        store.close()


if __name__ == "__main__":
    main()
