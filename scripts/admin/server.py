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
import review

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
        if self.store.mode in ("real", "live"):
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
            result = copy.deepcopy(result)
            for club in result["pilot"]["clubs"]:
                overrides.assign_official_entries(club, overrides.effective_official_entries(club))
            return result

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
            elif route == "/api/review":
                item = next((row for row in state["review"] if row.get("id") == data.get("id") and row.get("jobId") == data.get("jobId")), None)
                if not item or item.get("resolution"):
                    raise ValueError("Review item is unavailable or already resolved")
                job = self.job(state, {"id": item["jobId"]})
                if job["baseRevision"] != state["manifest"]["revision"]:
                    raise ValueError("Approved data changed after this review was captured")
                resolution = review.decide(item, data, evidence_dir=self.store.path / "private" / "review-evidence")
                item["status"] = resolution["status"]
                item["resolution"] = {k: v for k, v in resolution.items() if k != "candidates"}
                changes = resolution.get("candidates", [])
                if item["facts"]["kind"] == "training" and changes:
                    changes = self.locate_training(state, job, item, changes)
                if changes:
                    if item["facts"]["kind"] == "official_entry":
                        changes = [self.merge_reviewed_link(state, job, change) for change in changes]
                    self.save_candidates(state, job, changes, strict=True)
                if job.get("result"):
                    job["result"]["needsReview"] = [row for row in job["result"]["needsReview"]
                                                       if row.get("id") != item["id"]]
                if item["facts"]["kind"] == "semantic_transfer" and resolution["status"] == "confirmed":
                    self.commit(state)
                    self.analyze_review(state, job, item, resolution)
            elif route == "/api/retry-semantic":
                from scripts.v2 import semantic_api

                item = next((row for row in state["review"] if row.get("id") == data.get("id")
                             and row.get("jobId") == data.get("jobId")), None)
                if (not item or item.get("facts", {}).get("kind") != "semantic_transfer"
                    or item.get("semanticResult", {}).get("status") != "truncated"
                    or item.get("retryUsed")):
                    raise ValueError("This analysis has no available truncation retry")
                resolution = item.get("resolution", {})
                if (resolution.get("decision") != "confirmed"
                    or resolution.get("evidenceHash") != semantic_api.fingerprint(item["facts"])
                    or item.get("evidenceHash") != resolution.get("evidenceHash")):
                    raise ValueError("The previously authorized input no longer matches")
                job = self.job(state, {"id": item["jobId"]})
                item["retryUsed"] = True
                self.commit(state)
                self.analyze_review(state, job, item, resolution, thinking=False)
                job["baseRevision"] = state["manifest"]["revision"]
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

    @staticmethod
    def review_record(row):
        return {key: row[key] for key in ("id", "name", "reason", "sourceUrl") if key in row}

    @staticmethod
    def outcomes(job):
        return job.setdefault("result", {key: [] for key in
                              ("accepted", "unchanged", "needsReview", "failed", "conflicts")})

    def save_candidates(self, state, job, changes, *, strict=False):
        """Validate independent components and publish one atomic local state."""
        outcomes = self.outcomes(job)
        batches = {}
        for change in changes:
            group = change["group"]
            value = change.get("value") or {}
            key = (group, change["id"])
            if group in {"venues", "evidence", "clubVenues"}:
                venue = value.get("venueId") or (change["id"] if group == "venues" else None)
                if venue:
                    key = ("training", venue)
            batches.setdefault(key, []).append(change)
        priority = {"associations": 0, "clubs": 1}
        changed = False
        saved = set(job.get("approved", []))
        for key in sorted(batches, key=lambda key: priority.get(key[0], 2)):
            batch = batches[key]
            # A gate-admitted ordinary junior training pair also resolves the
            # default unknown-eligibility label created by live discovery.
            # Keep all other notes (including school restrictions), and apply
            # Owner overrides as usual when producing the projection.
            if key[0] == "training":
                evidence = {row["id"]: row["value"] for row in batch
                            if row["group"] == "evidence" and row["action"] == "upsert"}
                verified_clubs = set()
                for change in batch:
                    relation = change["value"] if change["group"] == "clubVenues" and change["action"] == "upsert" else {}
                    proof = evidence.get(relation.get("evidenceId"), {})
                    if (relation.get("evidenceStatus") == "confirmed_regular"
                            and relation.get("activityType") == "regular_team_training"
                            and proof.get("status") == "confirmed_regular"
                            and proof.get("clubId") == relation.get("clubId")
                            and proof.get("venueId") == relation.get("venueId")):
                        verified_clubs.add(relation["clubId"])
                for club in state["baseline"]["clubs"]:
                    if club["id"] in verified_clubs and club.get("eligibilityNote") == "Junior eligibility has not been verified":
                        batch.append({"group": "clubs", "id": club["id"], "action": "upsert",
                                      "value": {**club, "eligibilityNote": None}})
            try:
                baseline = overrides.apply_candidates(state["baseline"], batch)
                pilot, conflicts = overrides.merge(baseline, state["overrides"])
                outputs = overrides.project(pilot)
            except (ValueError, KeyError, TypeError) as error:
                if strict:
                    raise
                item = {"jobId": job["id"], "reason": str(error), "status": "blocked",
                        "name": key[1]}
                state["review"].append(item)
                outcomes["needsReview"].append(self.review_record(item))
                continue
            before = state["baseline"]
            for index, candidate in enumerate(job["candidates"]):
                if candidate in batch:
                    saved.add(index)
            for change in batch:
                group, id_ = change["group"], change["id"]
                old = next((row for row in before.get(group, []) if row["id"] == id_), None)
                new = next((row for row in baseline.get(group, []) if row["id"] == id_), None)
                value = new or old or {}
                name = value.get("name")
                if not name and value.get("clubId"):
                    name = next((club["name"] for club in baseline["clubs"]
                                 if club["id"] == value["clubId"]), None)
                record = {"group": group, "id": id_, "name": name or id_,
                          "action": "delete" if new is None else "update" if old else "add"}
                outcomes["unchanged" if old == new else "accepted"].append(record)
            if baseline != before:
                changed = True
                state["baseline"], state["outputs"], state["conflicts"] = baseline, outputs, conflicts
                outcomes["conflicts"] = conflicts
        if changed:
            state["manifest"] = self.manifest(state["outputs"], "automation:" + job["id"])
        job["baseRevision"] = state["manifest"]["revision"]
        job["approved"] = sorted(saved)
        job["preview"] = {"summary": state["outputs"]["summary.json"], "conflicts": state["conflicts"]}

    def analyze_facts(self, result, request, job_id):
        from output_paths import local_path
        from scripts.v2 import semantic_api, semantic_shadow

        packets = result.get("semanticFacts", [])
        if not packets or not request.get("authorizeNetwork") or not request["budget"] or self.store.mode == "test":
            return
        ledger_key = "live-validation" if self.store.mode == "live" else job_id
        ledger = local_path(ROOT, self.store.path / "private" / "semantic-api" / "authorized" / ledger_key)
        settings = automation.AdminSemanticSettings(ledger, request["budget"], self.cancelled.is_set, thinking=False)
        for packet in packets:
            context = {"target": packet["club"]["name"], "evaluationDate": packet["source"]["checkedAt"][:10],
                       "sources": [{"id": "facts", "url": packet["source"]["url"], "text": semantic_api.encode([
                           {key: value for key, value in fact.items() if key != "localProofHash"}
                           for fact in packet["facts"]
                       ]).decode()}], "links": []}
            audit = {"basis": "public organizational facts only", "source": packet["source"],
                     "directory": packet["directory"], "contextHash": semantic_api.fingerprint(context),
                     "input": context, "caseId": packet["caseId"]}
            with self.guard:
                checkpoint = copy.deepcopy(self.state)
                self.job(checkpoint, {"id": job_id}).setdefault("semanticProcessing", []).append(audit)
                self.commit(checkpoint)
            analysis, answer = semantic_api.analyze(
                context, {"facts": packet["source"]["sha256"], "directory": packet["directory"]["sha256"]},
                settings, live=True, transfer_ok=True, binding_hash=packet["caseId"],
            )
            attempts = analysis.get("attempts", [])
            record = {**audit, "status": analysis["status"], "attempts": attempts}
            if answer is not None:
                status, claims, invalid = semantic_shadow.valid_claims(answer)
                record.update(responseStatus=status, proposedClaims=len(claims), invalidClaims=len(invalid))
                if status == "invalid_envelope" or invalid:
                    result.setdefault("semanticFailures", []).append({"name": packet["club"]["name"],
                                                                      "reason": "Unusable model response"})
            result.setdefault("semanticProcessing", []).append(record)
            result["semanticRequests"] += len(attempts)
            result["estimatedCostUsd"] += sum(row.get("usage", {}).get("estimatedUSD") or 0 for row in attempts)
            if analysis["status"] not in {"live_ok", "cache_hit"}:
                result.setdefault("semanticFailures", []).append({"name": packet["club"]["name"],
                                                                  "reason": analysis["status"]})
            if analysis["status"] in {"budget_limit", "credential_unavailable", "cancelled"}:
                break

    def locate_training(self, state, job, item, changes):
        import location
        from live_collect import LiveCollector

        source = next(row for row in item["facts"]["evidence"] if row["kind"] == "training")
        collector = LiveCollector() if job["request"].get("collectPublic") and self.store.mode != "test" else None
        for change in changes:
            if change["group"] == "venues":
                change["value"] = location.resolve(change["value"], state["baseline"], evidence=source, collector=collector)
        return changes

    def analyze_review(self, state, job, item, resolution, *, thinking=True):
        from datetime import date
        from output_paths import local_path
        from scripts.v2 import semantic_shadow

        facts = item["facts"]
        budget = job["request"]["budget"]
        if not job["request"]["authorizeNetwork"] or budget <= 0 or self.store.mode == "test":
            raise ValueError("This run did not authorize an excerpt transfer budget")
        ledger_key = "live-validation" if self.store.mode == "live" else job["id"]
        ledger = local_path(ROOT, self.store.path / "private" / "semantic-api" / "authorized" / ledger_key)
        settings = automation.AdminSemanticSettings(ledger, budget, lambda: False, thinking=thinking)
        approval = {"basis": "approved_excerpt", "review": resolution["note"],
                    "contextHash": facts["contextHash"]}
        try:
            result = semantic_shadow.evaluate(facts["case"], {}, date.fromisoformat(facts["evaluationDate"]),
                                              {"schemaVersion": 1, "evidence": []}, None, settings,
                                              live=True, approval=approval)
            analysis = result["analysis"]
            attempts = analysis.get("attempts", [])
            item["semanticResult"] = {"status": analysis["status"], "attemptCount": len(attempts),
                                      "training": result["training"], "eligibility": result["junior"]}
            job["semanticRequests"] = job.get("semanticRequests", 0) + len(attempts)
            job["estimatedCostUsd"] = job.get("estimatedCostUsd", 0) + sum(
                event.get("usage", {}).get("estimatedUSD") or 0 for event in attempts
            )
        except (ValueError, TypeError, KeyError, OSError):
            item["semanticResult"] = {"status": "analysis_failed"}
        else:
            try:
                pending = automation.semantic_training_reviews(item, result, state["baseline"],
                                                               self.store.path / "private")
            except (ValueError, TypeError, KeyError, OSError):
                pending = []
                item["semanticResult"]["reviewStatus"] = "source_binding_failed"
            existing = {row.get("id") for row in state["review"] if row.get("jobId") == job["id"]}
            for candidate in pending:
                if candidate["id"] not in existing:
                    state["review"].append({**candidate, "jobId": job["id"]})
                    job["review"].append(candidate)
            item["semanticResult"]["actionableTrainingCount"] = len(pending)
        job["logs"].append("Reviewed excerpt analysis: " + item["semanticResult"]["status"])

    def merge_reviewed_link(self, state, job, change):
        if not any(row["id"] == change["id"] for row in state["baseline"]["clubs"]) and not any(
            row["group"] == "clubs" and row["id"] == change["id"] and "associationId" in row["value"]
            for row in job["candidates"]
        ):
            raise ValueError("Confirm the Club affiliation first")
        return {**change, "appendOfficialEntries": True}

    def new_job(self, data):
        operation = data.get("operation")
        target = data.get("target", "")
        scope = data.get("scope")
        focus = data.get("focusClub", "")
        if not isinstance(focus, str) or len(focus) > 120:
            raise ValueError("Enter an optional Club name of up to 120 characters")
        budget = data.get("budget", 1)
        if operation not in ("new", "update", "batch") or scope not in ("full", "clubs", "venues"):
            raise ValueError("Select an operation and scope")
        if not isinstance(target, str) or len(target) > 500 or (not target.strip() and operation != "batch"):
            raise ValueError("Enter an Association name or official URL")
        if type(budget) not in (int, float) or not math.isfinite(budget) or not 0 <= budget <= 100:
            raise ValueError("Enter an estimated budget between USD 0 and 100")
        if self.store.mode != "test" and type(data.get("authorize")) is not bool:
            raise ValueError("Choose whether to authorize the paid Semantic API")
        scenario = data.get("scenario", "success")
        if self.store.mode != "test" or scenario not in ("success", "partial", "failed", "budget", "alternate"):
            scenario = "success"
        if self.store.mode == "live" and (operation == "batch" or budget > 1):
            raise ValueError("Live validation allows single-Association runs with up to USD 1 estimated budget")
        request = {"target": target.strip(), "scope": scope, "operation": operation,
                   "batch": operation == "batch", "budget": budget, "mode": self.store.mode,
                   "authorizeNetwork": data.get("authorize") is True,
                   "collectPublic": self.store.mode != "test" and data.get("collectPublic") is True,
                   "scenario": scenario, "focusClub": focus.strip()}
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
                request["examination"] = copy.deepcopy(self.state.get("examination", {}))
                request["targetAssociations"] = copy.deepcopy(self.state["outputs"]["pilot.json"]["associations"])
            private_fd = self.store.open_private()
            try:
                result = automation.run(
                    request, baseline, self.cancelled.is_set, progress,
                    private_dir=self.store.path / "private", private_fd=private_fd,
                )
            finally:
                os.close(private_fd)
            try:
                self.analyze_facts(result, request, job_id)
            except (ValueError, KeyError, TypeError, OSError):
                result.setdefault("semanticFailures", []).append({"reason": "Semantic analysis could not complete"})
        except Exception as error:
            print("Automation failed:", type(error).__name__, file=sys.stderr)
            result = {"status": "failed", "candidates": [], "review": [
                {"reason": "The automation runner failed. Approved data was preserved."}
            ]}
        with self.guard:
            state = copy.deepcopy(self.state)
            job = self.job(state, {"id": job_id})
            for key in ("status", "candidates", "review", "estimatedCostUsd", "requestedBudgetUsd", "semanticRequests", "simulatedRequests", "semanticSettings", "usage", "sources", "semanticProcessing"):
                if key in result:
                    job[key] = result[key]
            if self.cancelled.is_set():
                job.update(status="cancelled", candidates=[])
            if job["status"] not in ("completed", "partial"):
                job["candidates"] = []
            if "examination" in result and job["status"] != "cancelled":
                state["examination"] = result["examination"]
            job["finishedAt"] = timestamp()
            outcomes = self.outcomes(job)
            outcomes["unchanged"].extend(result.get("unchanged", []))
            for item in job["review"]:
                if item.get("facts") and item.get("status") == "pending_review":
                    state["review"].append({**item, "jobId": job_id})
                    outcomes["needsReview"].append(self.review_record(item))
                elif item.get("reason", "").startswith(("http_", "network_", "domain_", "robots_", "dns_", "blocked")) or job["status"] == "failed":
                    outcomes["failed"].append(self.review_record(item))
                else:
                    outcomes["needsReview"].append(self.review_record(item))
            outcomes["failed"].extend(result.get("semanticFailures", []))
            if job["status"] in {"failed", "budget_exhausted", "cancelled"} and not outcomes["failed"]:
                outcomes["failed"].append({"reason": job["status"]})
            if job["candidates"]:
                self.save_candidates(state, job, job["candidates"])
            if outcomes["failed"] and job["status"] == "completed":
                job["status"] = "partial" if outcomes["accepted"] or outcomes["unchanged"] else "failed"
            self.commit(state)

    def preview(self, state, job):
        if not job["candidates"]:
            return
        try:
            baseline = overrides.apply_candidates(state["baseline"], [change for index, change in enumerate(job["candidates"])
                                                                  if index not in job["approved"]])
            pilot, conflicts = overrides.merge(baseline, state["overrides"])
            outputs = overrides.project(pilot)
            job["preview"] = {"summary": outputs["summary.json"], "conflicts": conflicts}
        except (ValueError, KeyError, TypeError) as error:
            job["preview"] = {"error": str(error)}
            state["review"].append({"jobId": job["id"], "reason": str(error)})

    def approve(self, state, data):
        job = self.job(state, data)
        if "result" in job or job["status"] not in ("completed", "partial"):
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
        if self.path not in {"/api/manual", "/api/override", "/api/run", "/api/cancel", "/api/approve", "/api/reset", "/api/review", "/api/retry-semantic"}:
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
    parser.add_argument("mode", choices=["test", "real", "live"])
    parser.add_argument("--port", type=int)
    parser.add_argument("--test-slot")
    maintenance = parser.add_mutually_exclusive_group()
    maintenance.add_argument("--recover-previous", action="store_true")
    maintenance.add_argument("--backup", action="store_true")
    maintenance.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    port = args.port if args.port is not None else {"real": 8765, "test": 8766, "live": 8767}[args.mode]
    if not 0 <= port <= 65535:
        parser.error("Invalid port")
    store = Store(args.mode, args.test_slot)
    try:
        for selected, operation in ((args.recover_previous, store.recover_previous),
                                    (args.backup, store.backup), (args.restore, store.restore)):
            if selected:
                print("Admin snapshot revision", operation())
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
