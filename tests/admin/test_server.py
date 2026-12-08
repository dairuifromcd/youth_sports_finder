import contextlib
import http.client
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import unittest
from unittest.mock import patch
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/admin"))
import server
from store import Store


@contextlib.contextmanager
def test_store():
    slot = uuid.uuid4().hex
    store = Store("test", slot)
    try:
        yield store, slot
    finally:
        store.close()
        shutil.rmtree(store.path)


def run_request(**extra):
    return dict(target="Brisbane Example Association", operation="new", scope="full", budget=1, **extra)


class AdminTests(unittest.TestCase):
    def test_fixture_approval_restart_and_isolation(self):
        with test_store() as (store, _):
            admin = server.Admin(store)
            self.assertEqual(admin.view()["pilot"]["clubs"], [])
            job_id = admin.mutate("/api/run", run_request())["id"]
            admin.worker.join(10)
            self.assertFalse(admin.worker.is_alive())
            job = admin.view()["jobs"][0]
            self.assertEqual(job["status"], "completed", job)
            self.assertEqual(job["semanticRequests"], 0)
            self.assertNotIn("error", job["preview"])
            self.assertEqual(admin.view()["pilot"]["clubs"], [])
            with self.assertRaises((ValueError, KeyError)):
                admin.mutate("/api/approve", {"id": job_id, "candidates": [
                    next(i for i, candidate in enumerate(job["candidates"]) if candidate["group"] == "clubVenues")
                ]})
            self.assertEqual(admin.view()["pilot"]["clubs"], [])
            admin.mutate("/api/approve", {"id": job_id})
            self.assertEqual(len(admin.state["outputs"]["venues.geojson"]["features"]), 1)
            checksum = admin.view()["manifest"]["files"]
            self.assertEqual(server.Admin(store).view()["manifest"]["files"], checksum)
            self.assertEqual(store.read("approved-previous.json")["outputs"]["pilot.json"]["clubs"], [])
            admin.mutate("/api/reset", {})
            self.assertEqual(admin.view()["jobs"], [])
            self.assertEqual(admin.view()["pilot"]["clubs"], [])

    def test_writer_lock_and_symlink_paths(self):
        with test_store() as (store, slot):
            with self.assertRaises(BlockingIOError):
                Store("test", slot)
            with self.assertRaises(ValueError):
                Store("test", "../admin-real")
            with self.assertRaises(ValueError):
                Store("real", slot)
            with self.assertRaises(ValueError):
                Store("other")
            link = store.path.with_name(store.path.name + "alias")
            link.symlink_to(store.path, target_is_directory=True)
            try:
                with self.assertRaises(OSError):
                    Store("test", slot + "alias")
            finally:
                link.unlink()
            state = store.path / "state.json"
            state.symlink_to(ROOT / "public/data/v2/combined/pilot.json")
            try:
                with self.assertRaises(OSError):
                    server.Admin(store)
            finally:
                state.unlink()
            private = store.path / "private"
            private.symlink_to(ROOT / "data/v2", target_is_directory=True)
            try:
                with self.assertRaises(OSError):
                    store.private_directory()
            finally:
                private.unlink()

    def test_running_blocks_other_writes_and_cancels(self):
        with test_store() as (store, _):
            started = threading.Event()
            wake = threading.Event()

            def paused(request, baseline, cancelled, progress, **kwargs):
                started.set()
                wake.wait(5)
                return {"status": "cancelled" if cancelled() else "failed"}

            admin = server.Admin(store)
            with patch.object(server.automation, "run", paused):
                job_id = admin.mutate("/api/run", run_request())["id"]
                try:
                    self.assertTrue(started.wait(5))
                    with self.assertRaises(server.Busy):
                        admin.mutate("/api/reset", {})
                    with self.assertRaises(server.Busy):
                        admin.mutate("/api/run", run_request())
                    admin.mutate("/api/cancel", {"id": job_id})
                finally:
                    wake.set()
                    admin.worker.join(10)
            self.assertEqual(admin.view()["jobs"][0]["status"], "cancelled")
            self.assertEqual(admin.view()["pilot"]["clubs"], [])

    def test_http_csrf_and_fixed_routes(self):
        with test_store() as (store, _), server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd:
            httpd.admin = server.Admin(store)
            port = httpd.server_port
            host = f"127.0.0.1:{port}"
            httpd.hosts = {host}
            serving = threading.Thread(target=httpd.serve_forever)
            serving.start()
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)

            def status(method, route, **headers):
                conn.request(method, route, b"{}" if method == "POST" else None, headers)
                reply = conn.getresponse()
                reply.read()
                return reply.status

            valid = {"Origin": "http://" + host, "X-Admin-Token": httpd.admin.token,
                     "Content-Type": "application/json"}
            try:
                self.assertEqual(status("GET", "/api/state", Host="other.example"), 403)
                self.assertEqual(status("GET", "/api/state", **{"Sec-Fetch-Site": "cross-site"}), 403)
                self.assertEqual(status("GET", "/../../data/v2/inputs/associations-v2.json"), 404)
                self.assertEqual(status("POST", "/api/reset"), 403)
                self.assertEqual(status("POST", "/api/reset", **{**valid, "Origin": "https://other.example"}), 403)
                self.assertEqual(status("POST", "/api/reset", **valid), 200)
                self.assertEqual(status("GET", "/api/map"), 200)
            finally:
                conn.close()
                httpd.shutdown()
                serving.join(5)


if __name__ == "__main__":
    unittest.main()
