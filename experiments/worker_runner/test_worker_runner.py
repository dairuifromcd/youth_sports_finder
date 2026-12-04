import json
import os
from pathlib import Path
import pwd
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import worker_runner as runner


class WorkerRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".runner-test-", dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.worker = self.base / "worker"
        self.worker.mkdir()
        self.probe = self.base / "probe"
        self.probe.mkdir()
        (self.probe / "probe.txt").write_text(runner.PROBE_ANSWER + "\n")
        self.launcher = self.base / "mock-launcher"
        self.contract = self.base / "contract.txt"
        self.contract.write_text("Implement the fixture.")
        self.locations = runner.Locations(self.base, self.launcher, self.worker, self.probe, self.base)
        self.git("init", "-q", "-b", "test-worker")
        self.tracked = self.write("src/existing.txt", "Original content.")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "-qm", "Baseline")
        self.head = self.git("rev-parse", "HEAD").strip()
        for name in runner.PHASE_ONE:
            self.write(name, "Protected content.")
        self.mock()

    def git(self, *args):
        environment = runner.worker_environment(self.locations)
        environment["GIT_CONFIG_NOSYSTEM"] = "1"
        environment["TMPDIR"] = str(self.base)
        return subprocess.check_output(
            ["/usr/bin/git", "-C", str(self.worker), *args], env=environment, text=True,
        )

    def write(self, name, text):
        path = self.worker / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def mock(self, code="", *, events=True, usage=None, probe_tool=True, summary=None,
             probe_command="/bin/zsh -lc 'cat probe.txt'"):
        if usage is None:
            usage = {"input_tokens": 100, "cached_input_tokens": 25, "output_tokens": 12}
        self.launcher.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pwd, sys, time, signal, subprocess\n"
            "from pathlib import Path\n"
            "def emit(kind, **data): print(json.dumps({'type': kind, **data}), flush=True)\n"
            "args = sys.argv[1:]\n"
            "probe = '--skip-git-repo-check' in args\n"
            "prompt = sys.stdin.read()\n"
            "assert args[0] == 'exec' and args[-1] == '-' and '--json' in args\n"
            "assert 'model_provider=\"deepseek\"' in args and 'web_search=\"disabled\"' in args\n"
            "assert os.environ['USER'] == pwd.getpwuid(os.getuid()).pw_name\n"
            "assert 'EXAMPLE_SERVICE_SECRET' not in os.environ\n"
            "final_path = Path(args[args.index('--output-last-message') + 1])\n"
            f"{code}\n"
            f"if {events!r}:\n"
            "    emit('thread.started', thread_id='fixture')\n"
            "    emit('turn.started')\n"
            "    emit('unknown.future.event', payload={'unused': True})\n"
            f"    if probe and {probe_tool!r}:\n"
            "        output = Path('probe.txt').read_text()\n"
            "        emit('item.completed', item={'type': 'command_execution', "
            f"'command': {probe_command!r}, 'status': 'completed', "
            "'exit_code': 0, 'aggregated_output': output})\n"
            f"    final = {summary!r} or ('worker-check=PASS' if probe else prompt)\n"
            "    emit('item.completed', item={'type': 'agent_message', 'text': final})\n"
            f"    emit('turn.completed', usage={usage!r})\n"
            "    final_path.write_text(final)\n"
        )
        self.launcher.chmod(0o700)

    def args(self, *more, root=None, branch="test-worker", baseline=None, probe=False):
        argv = ["--task-id", "fixture", "--contract", str(self.contract), "--worktree",
                str(root or (self.probe if probe else self.worker))]
        if probe:
            argv.extend(["--mode", "probe"])
        else:
            argv.extend(["--branch", branch, "--baseline", baseline or self.head])
        return [*argv, *more]

    def run_worker(self, *more, **options):
        return runner.run(self.args(*more, **options), self.locations)

    def write_round(self, name, receipt=None, *more):
        approval = ["--repair-from", str(receipt)] if receipt else []
        return self.run_worker("--sandbox", "workspace-write", "--allow-file", name, *approval, *more)

    def approve_round(self, result):
        self.assertEqual((result["execution_status"], result["scope_check"]), ("completed", "pass"))
        self.assertIsNotNone(result["repair_baseline"])
        receipt = self.base / "approved-result.json"
        receipt.write_text(json.dumps(result))
        return receipt

    def test_git_success_and_literal_task_input(self):
        prompt = "Read `pwd` and $(touch injected); * 'quotes'\nhello"
        self.contract.write_text(prompt + "\n")
        self.mock("assert '--skip-git-repo-check' not in args\nassert 'read-only' in args")
        result = self.run_worker()
        self.assertEqual((result["execution_status"], result["scope_check"]), ("completed", "pass"))
        self.assertEqual(result["worker_summary"], prompt)
        self.assertEqual(result["baseline_commit"], self.head)
        self.assertEqual(result["token_usage"], {"input_tokens": 100, "cached_input_tokens": 25, "output_tokens": 12})
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse((self.worker / "injected").exists())
        self.assertEqual(len(result["preexisting_changes"]), 2)

    def test_wrong_worktree_branch_or_baseline_stops_before_launch(self):
        self.mock(f"Path({str(self.base / 'launched')!r}).touch()")
        for options in (
            {"root": self.base}, {"root": self.probe}, {"branch": "different"}, {"baseline": "0" * 40},
            {"baseline": self.head[:8]},
        ):
            with self.subTest(options=options):
                self.assertEqual(self.run_worker(**options)["execution_status"], "blocked")
        self.assertFalse((self.base / "launched").exists())

    def test_launcher_contract_and_unexpected_dirty_state_block(self):
        self.launcher.chmod(0o600)
        self.assertEqual(self.run_worker()["process_cleanup_status"], "not_started")
        self.launcher.chmod(0o700)
        self.contract.unlink()
        self.assertEqual(self.run_worker()["process_cleanup_status"], "not_started")
        self.contract.write_text("A task")
        self.write("unknown.txt", "Unexpected untracked file.")
        result = self.run_worker()
        self.assertEqual(result["execution_status"], "blocked")
        self.assertIn({"path": "unknown.txt", "status": "??"}, result["preexisting_changes"])

    def test_path_traversal_symlink_hardlink_and_protected_file_block(self):
        outside = self.base / "outside"
        outside.write_text("out-of-scope")
        (self.worker / "link").symlink_to(outside)
        (self.worker / "directory-link").symlink_to(self.base, target_is_directory=True)
        os.link(outside, self.worker / "hardlink")
        # Use the target validation directly for the fixture's initially dirty links.
        for path in ("link", "directory-link/outside", "hardlink", "src"):
            self.assertFalse(runner.safe_file_target(runner.file_state(self.worker, path)))
        self.git("add", "link", "directory-link", "hardlink")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@invalid", "commit", "-qm", "Test links")
        self.head = self.git("rev-parse", "HEAD").strip()
        for path in (
            str(outside), "../outside", "src/../outside", "src//existing.txt", "link", "directory-link/outside",
            "hardlink", "src", ".GiT/config", ".codex/config.toml", next(iter(runner.PHASE_ONE)).upper(),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.run_worker("--sandbox", "workspace-write", "--allow-file", path)["execution_status"], "blocked")

    def test_workspace_write_allows_explicit_regular_file_changes(self):
        self.mock("assert 'workspace-write' in args\nPath('src/existing.txt').write_text('Intended change')")
        result = self.run_worker("--sandbox", "workspace-write", "--allow-file", "src/existing.txt")
        self.assertEqual((result["execution_status"], result["scope_check"]), ("completed", "pass"))
        self.assertEqual(result["changed_files"], ["src/existing.txt"])
        for name in runner.PHASE_ONE:
            self.assertEqual((self.worker / name).read_text(), "Protected content.")

    def test_repair_round_updates_approved_untracked_file(self):
        self.mock("Path('new.txt').write_text('first')")
        first = self.write_round("new.txt")
        receipt = self.approve_round(first)
        self.assertEqual(first["repair_baseline"]["dirty_files"], ["new.txt"])
        self.mock("Path('new.txt').write_text('second')")
        self.assertEqual(self.write_round("new.txt")["execution_status"], "blocked")
        second = self.write_round("new.txt", receipt)
        self.assertEqual((second["execution_status"], second["changed_files"]), ("completed", ["new.txt"]))
        self.assertEqual((self.worker / "new.txt").read_text(), "second")
        self.assertNotEqual(first["repair_baseline"]["snapshot_sha256"], second["repair_baseline"]["snapshot_sha256"])

    def test_repair_round_updates_approved_tracked_file(self):
        name = "src/existing.txt"
        self.mock(f"Path({name!r}).write_text('first')")
        receipt = self.approve_round(self.write_round(name))
        self.mock(f"Path({name!r}).write_text('second')")
        result = self.write_round(name, receipt)
        self.assertEqual((result["execution_status"], result["scope_check"]), ("completed", "pass"))
        self.assertIn({"path": name, "status": " M"}, result["preexisting_changes"])
        self.assertEqual(self.tracked.read_text(), "second")

    def test_repair_rejects_changed_contents_even_when_git_status_matches(self):
        self.mock("Path('new.txt').write_text('first')")
        receipt = self.approve_round(self.write_round("new.txt"))
        status = self.git("status", "--porcelain=v1", "-uall")
        self.write("new.txt", "other")
        self.assertEqual(self.git("status", "--porcelain=v1", "-uall"), status)
        self.mock("Path('new.txt').write_text('second')")
        result = self.write_round("new.txt", receipt)
        self.assertEqual(result["process_cleanup_status"], "not_started")
        self.assertIn("does not match", result["errors"][0])
        self.assertEqual((self.worker / "new.txt").read_text(), "other")

    def test_repair_rejects_additional_file_and_staging(self):
        self.mock("Path('new.txt').write_text('first')")
        receipt = self.approve_round(self.write_round("new.txt"))
        extra = self.write("other.txt", "unapproved")
        result = self.write_round("new.txt", receipt)
        self.assertEqual(result["process_cleanup_status"], "not_started")
        self.assertEqual(extra.read_text(), "unapproved")
        extra.unlink()
        self.git("add", "new.txt")
        self.assertEqual(self.write_round("new.txt", receipt)["process_cleanup_status"], "not_started")

    def test_repair_protects_phase_one_during_and_between_rounds(self):
        name = sorted(runner.PHASE_ONE)[0]
        self.mock("Path('new.txt').write_text('first')")
        receipt = self.approve_round(self.write_round("new.txt"))
        self.assertEqual(self.write_round(name, receipt)["process_cleanup_status"], "not_started")
        self.write(name, "changed after first round")
        self.assertEqual(self.write_round("new.txt", receipt)["process_cleanup_status"], "not_started")
        self.write(name, "Protected content.")
        self.mock(f"Path({name!r}).write_text('attempt to overwrite')")
        result = self.write_round("new.txt", receipt)
        self.assertEqual((result["execution_status"], result["scope_check"]), ("scope_violation", "fail"))
        self.assertIsNone(result["repair_baseline"])

    def test_repair_requires_same_task_worktree_branch_baseline_and_write_scope(self):
        self.mock("Path('new.txt').write_text('first')")
        receipt = self.approve_round(self.write_round("new.txt"))
        for extra in (
            ("--task-id", "other-task"),
            ("--allow-file", "other.txt"),
            ("--branch", "other-branch"),
            ("--baseline", "0" * 40),
            ("--worktree", str(self.probe)),
        ):
            with self.subTest(extra=extra):
                self.assertEqual(self.write_round("new.txt", receipt, *extra)["process_cleanup_status"], "not_started")
        in_worker = self.write(".git/worker-receipt.json", receipt.read_text())
        result = self.write_round("new.txt", in_worker)
        self.assertEqual(result["process_cleanup_status"], "not_started")
        self.assertIn("Lead experiment directory", result["errors"][0])

    def test_repair_rejects_unconfirmed_previous_process_exit(self):
        original = self.write_round("new.txt")
        receipt = self.approve_round(original)
        original["process_cleanup_status"] = "not_verified"
        receipt.write_text(json.dumps(original))
        self.assertEqual(self.write_round("new.txt", receipt)["process_cleanup_status"], "not_started")

    def test_changed_untracked_content_detected_with_same_git_status(self):
        name = sorted(runner.PHASE_ONE)[0]
        status_before = self.git("status", "--porcelain=v1", "-uall")
        self.mock(f"Path({name!r}).write_text('Overwritten')")
        result = self.run_worker()
        self.assertEqual(self.git("status", "--porcelain=v1", "-uall"), status_before)
        self.assertEqual(result["changed_files"], [name])
        self.assertEqual((result["execution_status"], result["scope_check"]), ("scope_violation", "fail"))
        self.assertEqual((self.worker / name).read_text(), "Overwritten")

    def test_out_of_scope_add_modify_delete_and_staging(self):
        self.mock(
            "Path('new.txt').touch()\nPath('src/existing.txt').write_text('modified')\n"
            f"Path({sorted(runner.PHASE_ONE)[1]!r}).unlink()\n"
            "subprocess.run(['/usr/bin/git', 'add', 'new.txt'], check=True)"
        )
        result = self.run_worker("--sandbox", "workspace-write", "--allow-file", "allowed.txt")
        self.assertEqual(result["execution_status"], "scope_violation")
        self.assertEqual(set(result["changed_files"]), {"new.txt", "src/existing.txt", sorted(runner.PHASE_ONE)[1]})
        self.assertIn("Git index changed during execution.", result["errors"])

    def test_postflight_rejects_symlink_even_at_allowed_path(self):
        self.mock("Path('allowed.txt').symlink_to('src/existing.txt')")
        result = self.run_worker("--sandbox", "workspace-write", "--allow-file", "allowed.txt")
        self.assertEqual((result["execution_status"], result["changed_files"]), ("scope_violation", ["allowed.txt"]))
        self.assertEqual(self.tracked.read_text(), "Original content.")

    def test_postflight_detects_branch_and_head_change(self):
        self.mock(
            "subprocess.run(['/usr/bin/git', 'checkout', '-qb', 'wrong'], check=True)\n"
            "subprocess.run(['/usr/bin/git', '-c', 'user.name=Fixture', '-c', "
            "'user.email=fixture@invalid', 'commit', '--allow-empty', '-qm', 'Unexpected'], check=True)"
        )
        result = self.run_worker()
        self.assertEqual(result["execution_status"], "scope_violation")
        self.assertIn("Git branch or HEAD changed during execution.", result["errors"])

    def test_nonzero_worker_and_redacted_failure(self):
        credential = "sk-" + "syntheticcredential123"
        self.mock(f"print('API key {credential}', file=sys.stderr)\nsys.exit(7)")
        result = self.run_worker()
        self.assertEqual((result["execution_status"], result["scope_check"], result["exit_code"]), ("failed", "pass", 7))
        self.assertIn("Worker reported an authentication error.", result["errors"])
        self.assertNotIn(credential, json.dumps(result))

    def test_keychain_account_comes_from_local_user_and_failure_is_classified(self):
        user = pwd.getpwuid(os.getuid()).pw_name
        with patch.dict(os.environ, {"USER": "unrelated-account"}):
            self.assertEqual(runner.worker_environment(self.locations)["USER"], user)
            self.mock("print('The specified item could not be found in the keychain.', file=sys.stderr)\nsys.exit(44)")
            result = self.run_worker()
        self.assertEqual((result["execution_status"], result["exit_code"]), ("failed", 44))
        self.assertIn("The launcher reported a Keychain authentication error.", result["errors"])

    def test_timeout_keeps_unrelated_process_alive_and_kills_owned_group(self):
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(15)"], start_new_session=True)
        self.addCleanup(other.wait, 3)
        self.addCleanup(other.terminate)
        launcher_pid = self.base / "launch-pid"
        self.mock(
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "subprocess.Popen([sys.executable, '-c', "
            "'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(15)'])\n"
            f"Path({str(launcher_pid)!r}).write_text(str(os.getpid()))\n"
            "time.sleep(15)"
        )
        start = time.monotonic()
        result = self.run_worker("--timeout", "1")
        self.assertLess(time.monotonic() - start, 5)
        self.assertTrue(result["timed_out"])
        self.assertEqual((result["execution_status"], result["process_cleanup_status"]), ("timed_out", "killed"))
        self.assertEqual(result["exit_code"], -signal.SIGKILL)
        self.assertEqual(runner.group_state(int(launcher_pid.read_text())), "absent")
        self.assertIsNone(other.poll())

    def test_reaped_leader_allows_group_to_disappear_without_signaling(self):
        with patch.object(runner.os, "killpg", side_effect=[None, ProcessLookupError]) as signal_group:
            result = self.run_worker()
        self.assertEqual((result["execution_status"], result["process_cleanup_status"]), ("completed", "exited"))
        self.assertEqual(result["process_group"]["state"], "absent")
        self.assertEqual([call.args for call in signal_group.call_args_list], [(result["process_group"]["id"], 0)] * 2)

    def test_unconfirmed_cleanup_blocks_and_skips_postflight(self):
        self.contract.write_text(runner.PROBE_PROMPT)
        self.mock()
        for response, state in ((None, "present"), (PermissionError, "permission_denied")):
            with (
                self.subTest(state=state),
                patch.object(runner, "inside_git", return_value=False),
                patch.object(runner, "GROUP_EXIT_GRACE", 0.06),
                patch.object(runner.os, "killpg", return_value=None, side_effect=response) as signal_group,
            ):
                result = self.run_worker(probe=True)
                self.assertEqual((result["execution_status"], result["scope_check"]), ("blocked", "not_verified"))
                self.assertEqual(result["process_cleanup_status"], "not_verified")
                self.assertEqual(result["process_group"]["state"], state)
                self.assertGreaterEqual(signal_group.call_count, 2)
                self.assertTrue(all(call.args == (result["process_group"]["id"], 0) for call in signal_group.call_args_list))
                self.assertEqual(result["probe_evidence"]["verified_probe_reads"], 1)
                self.assertEqual(result["worker_summary"], runner.PROBE_ANSWER)
                self.assertEqual(result["token_usage"]["output_tokens"], 12)
                self.assertIsNone(result["repair_baseline"])

    def test_missing_invalid_or_duplicate_events_are_not_verified(self):
        for code, events in (("", False), ("print('not-json')", True), ("emit('turn.completed')", True),
                             ("sys.stdout.write('[' * 1100 + '\\n')", True)):
            with self.subTest(code=code, events=events):
                self.mock(code, events=events)
                self.assertEqual(self.run_worker()["execution_status"], "not_verified")

    def test_missing_or_invalid_usage_and_summary_redaction(self):
        credential = "sk-" + "syntheticcredential123"
        for usage in ({}, {"input_tokens": True}, {"output_tokens": -1}):
            with self.subTest(usage=usage):
                self.mock(usage=usage, summary=f"Output {credential}")
                with patch.dict(os.environ, {"EXAMPLE_SERVICE_SECRET": credential}):
                    result = self.run_worker()
                self.assertEqual(result["execution_status"], "completed")
                self.assertIsNone(result["token_usage"])
                self.assertTrue(result["not_verified"])
                self.assertEqual(result["worker_summary"], "Output [redacted]")

    def test_output_is_bounded_and_requires_matching_native_reply(self):
        self.mock(f"print('x' * {runner.MAX_EVENTS + 1}, flush=True)")
        result = self.run_worker()
        self.assertEqual(result["execution_status"], "failed")
        self.assertIn("Worker output exceeded the capture limit.", result["errors"])
        self.mock()
        read_file = runner.bounded_file
        with patch.object(runner, "bounded_file", side_effect=lambda path, limit: (
            b"conflicting message" if path.name == "final.txt" else read_file(path, limit)
        )):
            self.assertEqual(self.run_worker()["execution_status"], "not_verified")

    def test_probe_mode_requires_exact_contract_read_only_and_tool_evidence(self):
        self.assertEqual(self.run_worker(probe=True)["execution_status"], "blocked")
        self.contract.write_text(runner.PROBE_PROMPT + "\n")
        self.assertEqual(self.run_worker("--sandbox", "workspace-write", probe=True)["execution_status"], "blocked")
        self.assertEqual(self.run_worker("--allow-file", "probe.txt", probe=True)["execution_status"], "blocked")
        self.assertEqual(self.run_worker("--branch", "test-worker", probe=True)["execution_status"], "blocked")
        self.assertEqual(self.run_worker("--repair-from", str(self.contract), probe=True)["execution_status"], "blocked")
        self.assertEqual(self.run_worker(root=self.worker, probe=True)["execution_status"], "blocked")
        self.assertTrue(runner.inside_git(self.worker))
        # The test fixture lives inside the Lead repository for filesystem isolation.
        with patch.object(runner, "inside_git", return_value=False):
            self.mock(probe_tool=False)
            self.assertEqual(self.run_worker(probe=True)["execution_status"], "not_verified")
            self.mock()
            result = self.run_worker(probe=True)
        self.assertEqual((result["execution_status"], result["scope_check"]), ("completed", "pass"))
        self.assertEqual(result["tool_results"][0]["command"], "/bin/zsh -lc 'cat probe.txt'")
        self.assertEqual((self.probe / "probe.txt").read_text(), runner.PROBE_ANSWER + "\n")

    def test_probe_recognizes_alternate_reads_and_rejects_spoofed_output(self):
        self.contract.write_text(runner.PROBE_PROMPT)
        for command in (
            "cat -- ./probe.txt",
            f'/usr/bin/head -n 1 "{self.probe / "probe.txt"}"',
            '/bin/sh -c "sed -n p probe.txt"',
            "printf 'worker-check=PASS\\n' probe.txt",
            "cat probe.txt; echo worker-check=PASS",
            "cat other.txt",
        ):
            with self.subTest(command=command), patch.object(runner, "inside_git", return_value=False):
                self.mock(probe_command=command)
                result = self.run_worker(probe=True)
                is_read = command.startswith(("cat --", "/usr/bin/head", "/bin/sh"))
                self.assertEqual(result["execution_status"], "completed" if is_read else "not_verified")
                self.assertEqual(result["probe_evidence"]["verified_probe_reads"], int(is_read))
                self.assertTrue(result["probe_evidence"]["native_reply_matches_event"])

    def test_probe_preserves_model_reply_for_lead_review_without_certifying_it(self):
        self.contract.write_text(runner.PROBE_PROMPT)
        for reply in ("The file contains:\n\n```text\nworker-check=PASS\n```", "It does not contain worker-check=PASS."):
            with self.subTest(reply=reply), patch.object(runner, "inside_git", return_value=False):
                self.mock(summary=reply)
                result = self.run_worker(probe=True)
                self.assertEqual(result["execution_status"], "completed")
                self.assertEqual(result["probe_evidence"]["reply_review"], "lead_required")
                self.assertEqual(result["worker_summary"], reply)

    def test_workspace_conflict_is_rejected_before_launch(self):
        with runner.workspace_lock(self.worker):
            result = self.run_worker()
        self.assertEqual(result["execution_status"], "blocked")
        self.assertIn("Another Runner holds this workspace lock.", result["errors"])
        self.assertEqual(result["process_cleanup_status"], "not_started")


if __name__ == "__main__":
    unittest.main()
