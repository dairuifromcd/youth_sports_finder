"""Run one explicitly scoped Codex CLI worker and report observed results."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import selectors
import shlex
import signal
import stat
import subprocess
import tempfile
import time


MODEL = "deepseek-flash"
PROVIDER = "deepseek"
EFFORT = "low"
PROBE_PROMPT = "Use a shell command to read probe.txt. Report its exact contents."
PROBE_ANSWER = "worker-check=PASS"
PHASE_ONE = frozenset({
    "experiments/agent_collab_smoke/source_classifier.py",
    "experiments/agent_collab_smoke/test_source_classifier.py",
})
PROTECTED_NAMES = {".git", ".gitignore", ".gitmodules", ".codex", ".agents", "agents.md", "agents.override.md"}
MAX_CONTRACT = 64 * 1024
MAX_EVENTS = 2 * 1024 * 1024
MAX_STDERR = 256 * 1024
MAX_SUMMARY = 4000
GROUP_EXIT_GRACE = 2.0
CREDENTIAL = re.compile(
    r"""(?i)\b(?:sk-[a-z0-9_-]{8,}|bearer\s+[a-z0-9._~+/=-]{8,}|(?:[a-z0-9_]*(?:api_key|access_token|bearer_token))\s*[:=]\s*["']?[^\s"',;]+)"""
)


class RunnerError(Exception):
    pass


class OutputLimit(RunnerError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Invalid arguments can contain data the caller did not intend to log.
        raise RunnerError("Invalid arguments. Use --help for the parameter format.")


@dataclass(frozen=True)
class Locations:
    home: Path
    launcher: Path
    worker: Path
    probe: Path
    temporary_parent: Path

    @classmethod
    def local(cls):
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        return cls(
            home,
            home / ".local/bin/codex-deepseek",
            home / "Documents/fun_projects/vibe_coding/youth_sports_finder_v2_deepseek_smoke",
            home / ".codex-deepseek/connection-test",
            Path(__file__).resolve().parent,
        )


def arguments(argv):
    parser = Parser(description=__doc__)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--mode", choices=("git", "probe"), default="git")
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--branch")
    parser.add_argument("--baseline")
    parser.add_argument("--allow-file", action="append", default=[])
    parser.add_argument("--repair-from", type=Path, help="Lead-approved JSON result of the preceding round")
    parser.add_argument("--sandbox", choices=("read-only", "workspace-write"), default="read-only")
    parser.add_argument("--timeout", type=int, default=120)
    return parser.parse_args(argv)


def new_result():
    return {
        "task_id": "",
        "execution_status": "blocked",
        "worker_model": None,
        "worker_provider": None,
        "reasoning_effort": None,
        "sandbox_mode": None,
        "worker_configuration_source": None,
        "branch": None,
        "baseline_commit": None,
        "exit_code": None,
        "elapsed_seconds": None,
        "timed_out": False,
        "process_cleanup_status": "not_started",
        "process_group": None,
        "preexisting_changes": [],
        "changed_files": [],
        "changed_file_count": 0,
        "scope_check": "not_verified",
        "repair_baseline": None,
        "token_usage": None,
        "worker_summary": "",
        "tool_results": [],
        "probe_evidence": None,
        "errors": [],
        "not_verified": [],
    }


def safe_text(value):
    cleaned = CREDENTIAL.sub("[redacted]", value)
    return "".join(char if char.isprintable() or char in "\n\t" else " " for char in cleaned)


def open_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    file = os.fdopen(fd, "rb")
    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
        file.close()
        raise RunnerError("Expected a regular file.")
    return file


def bounded_file(path, limit):
    with open_regular(path) as file:
        value = file.read(limit + 1)
    if len(value) > limit:
        raise OutputLimit("File exceeds the configured size limit.")
    return value


def file_state(root, relative):
    path = root
    parts = relative.split("/")
    for index, part in enumerate(parts):
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            return ("missing",)
        if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            return ("unsafe_parent",)
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISLNK(info.st_mode):
        return ("symlink", os.readlink(path))
    if not stat.S_ISREG(info.st_mode):
        return ("directory" if stat.S_ISDIR(info.st_mode) else "special", mode)
    with open_regular(path) as file:
        return ("file", mode, os.fstat(file.fileno()).st_nlink, hashlib.file_digest(file, "sha256").hexdigest())


def safe_file_target(state):
    return state[0] == "missing" or (state[0] == "file" and state[2] == 1)


def check_path(name):
    if (
        not name or len(name) > 1024 or "\\" in name or CREDENTIAL.search(name)
        or any(ord(char) < 32 for char in name)
        or any(part in {"", ".", ".."} or part.casefold() in PROTECTED_NAMES for part in name.split("/"))
        or name.casefold() in PHASE_ONE
    ):
        raise RunnerError("Allowlist requires individual, relative, unprotected file paths.")


def inside_git(root):
    return any(os.path.lexists(parent / ".git") for parent in (root, *root.parents))


def preflight(options, locations, result):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", options.task_id) or CREDENTIAL.search(options.task_id):
        raise RunnerError("Invalid task ID.")
    result["task_id"] = options.task_id
    if not 1 <= options.timeout <= 3600:
        raise RunnerError("Timeout must be between 1 and 3600 seconds.")
    if not locations.launcher.is_file() or not os.access(locations.launcher, os.X_OK):
        raise RunnerError("Worker launcher is missing or not executable.")
    root = locations.probe if options.mode == "probe" else locations.worker
    supplied = options.worktree.expanduser().absolute()
    if supplied != root or root.resolve(strict=True) != root or not root.is_dir():
        raise RunnerError("Worktree is not the authorized canonical directory for this mode.")
    prompt = bounded_file(options.contract, MAX_CONTRACT).decode("utf-8")
    if not prompt.strip() or "\x00" in prompt or CREDENTIAL.search(prompt):
        raise RunnerError("Task contract is empty, invalid, or contains a recognizable credential.")
    allowed = frozenset(options.allow_file)
    if options.mode == "probe":
        if options.sandbox != "read-only" or options.branch or options.baseline or allowed or options.repair_from:
            raise RunnerError("Probe mode requires read-only with no Git or write-scope arguments.")
        if prompt.strip() != PROBE_PROMPT:
            raise RunnerError("Probe mode accepts only the approved synthetic contract.")
        if inside_git(root):
            raise RunnerError("The synthetic probe must be outside Git.")
        prompt = PROBE_PROMPT
    else:
        if not options.branch or not re.fullmatch(r"[0-9a-f]{40}", options.baseline or ""):
            raise RunnerError("Git mode requires an expected branch and a full lowercase HEAD SHA.")
        if bool(allowed) != (options.sandbox == "workspace-write"):
            raise RunnerError("Only workspace-write requires and accepts an explicit file allowlist.")
        if options.repair_from and options.sandbox != "workspace-write":
            raise RunnerError("A repair round requires Git mode and an explicit workspace-write scope.")
        for name in allowed:
            check_path(name)
    return root, prompt, allowed


@contextmanager
def workspace_lock(root):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RunnerError("Another Runner holds this workspace lock.") from exc
        yield
    finally:
        os.close(fd)


def git(root, environment, *args, detached_ok=False):
    output = subprocess.run(
        ["/usr/bin/git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=15, check=False,
    )
    if detached_ok and output.returncode == 1:
        return b""
    if output.returncode:
        raise RunnerError("A Git inspection command failed.")
    return output.stdout


def git_identity(root, environment):
    if Path(os.fsdecode(git(root, environment, "rev-parse", "--show-toplevel").rstrip(b"\n"))) != root:
        raise RunnerError("Git root does not match the authorized Worker worktree.")
    branch = git(root, environment, "symbolic-ref", "--quiet", "--short", "HEAD", detached_ok=True)
    head = git(root, environment, "rev-parse", "--verify", "HEAD")
    return os.fsdecode(branch).strip() or None, head.decode("ascii").strip()


def git_snapshot(root, environment, allowed):
    def records(data):
        return (os.fsdecode(record) for record in data.split(b"\0") if record)

    status = {row[3:]: row[:2] for row in records(git(
        root, environment, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
        "--ignore-submodules=none",
    ))}
    index = {}
    for row in records(git(root, environment, "ls-files", "--stage", "-z")):
        metadata, name = row.split("\t", 1)
        index.setdefault(name, []).append(metadata)
    other = set(records(git(root, environment, "ls-files", "--others", "--exclude-standard", "-z")))
    paths = set(index) | other | set(status) | allowed | PHASE_ONE | {".git"}
    return status, index, {name: file_state(root, name) for name in paths}


def probe_snapshot(root):
    entries = {}
    for path in root.iterdir():
        info = path.lstat()
        entries[path.name] = (info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return {}, {}, {**entries, "probe.txt": file_state(root, "probe.txt")}


def repair_baseline(root, options, allowed, snapshot):
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {
        "task_id": options.task_id,
        "worktree": str(root),
        "branch": options.branch,
        "baseline_commit": options.baseline,
        "allowed_files": sorted(allowed),
        "dirty_files": sorted(set(snapshot[0]) - PHASE_ONE),
        "snapshot_sha256": hashlib.sha256(encoded).hexdigest(),
    }


def check_repair_baseline(root, options, locations, allowed, snapshot):
    report_path = options.repair_from.absolute()
    actual_path = report_path.resolve()
    if (
        report_path != actual_path
        or not actual_path.is_relative_to(locations.temporary_parent)
        or actual_path.is_relative_to(root)
    ):
        raise RunnerError("The approved repair result must be a regular file under the Lead experiment directory.")
    try:
        prior = json.loads(bounded_file(report_path, MAX_EVENTS))
    except (ValueError, RecursionError) as exc:
        raise RunnerError("Invalid prior Runner result.") from exc
    if (
        not isinstance(prior, dict) or prior.get("execution_status") != "completed"
        or prior.get("scope_check") != "pass" or prior.get("process_cleanup_status") != "exited"
        or type(prior.get("exit_code")) is not int or prior["exit_code"] != 0
        or prior.get("timed_out") is not False
    ):
        raise RunnerError("Repair requires a completed prior run with confirmed exit and a passing scope check.")
    if prior.get("repair_baseline") != repair_baseline(root, options, allowed, snapshot):
        raise RunnerError("The approved repair baseline does not match the task, workspace, write scope, or current file state.")


def before_snapshot(root, options, environment, allowed, result, locations):
    if options.mode == "probe":
        before = probe_snapshot(root)
        if not safe_file_target(before[2]["probe.txt"]) or before[2]["probe.txt"][0] != "file":
            raise RunnerError("The existing probe.txt must be a regular, non-linked file.")
        return before

    result["branch"], result["baseline_commit"] = git_identity(root, environment)
    if (result["branch"], result["baseline_commit"]) != (options.branch, options.baseline):
        raise RunnerError("Git branch or full HEAD does not match the requested baseline.")
    snapshot = git_snapshot(root, environment, allowed)
    status, _, files = snapshot
    result["preexisting_changes"] = [
        {"path": safe_text(path), "status": state} for path, state in sorted(status.items())[:50]
    ]
    eligible_changes = {path for path, state in status.items() if state in {"??", " M", " D"}}
    permitted = allowed & eligible_changes if options.repair_from else frozenset()
    protected_untracked = {path for path in PHASE_ONE if status.get(path) == "??"}
    if status.keys() - (permitted | protected_untracked):
        raise RunnerError("Unexpected pre-existing changes in the Worker worktree.")
    if any(files[name][0] != "file" for name in PHASE_ONE):
        raise RunnerError("A protected Phase 1 file is missing or is not a regular file.")
    if any(not safe_file_target(files[name]) for name in allowed):
        raise RunnerError("An allowlisted path is a directory, link, or unsafe file.")
    if options.repair_from:
        check_repair_baseline(root, options, locations, allowed, snapshot)
    return snapshot


def postflight(root, options, environment, allowed, before, result):
    if options.mode == "git":
        if file_state(root, ".git") != before[2][".git"]:
            result.update(execution_status="scope_violation", scope_check="fail",
                          changed_files=[".git"], changed_file_count=1)
            result["errors"].append("The Git worktree marker changed during execution.")
            return
        identity_changed = git_identity(root, environment) != (result["branch"], result["baseline_commit"])
        after = git_snapshot(root, environment, allowed)
    else:
        identity_changed = False
        after = probe_snapshot(root)

    changed = set()
    for previous, current in zip(before, after):
        changed.update(name for name in previous.keys() | current.keys() if previous.get(name) != current.get(name))
    result["changed_files"] = [safe_text(name) for name in sorted(changed)[:100]]
    result["changed_file_count"] = len(changed)
    if identity_changed:
        result["errors"].append("Git branch or HEAD changed during execution.")
    if before[1] != after[1]:
        result["errors"].append("Git index changed during execution.")
    if changed - allowed:
        result["errors"].append("Files changed outside the allowlist.")
    unsafe = {name for name in allowed if not safe_file_target(after[2][name])}
    if unsafe:
        result["errors"].append("An allowlisted path became a directory, link, or unsafe file.")
    violation = identity_changed or before[1] != after[1] or bool(changed - allowed) or bool(unsafe)
    result["scope_check"] = "fail" if violation else "pass"
    if violation:
        result["execution_status"] = "scope_violation"
    elif (
        options.mode == "git" and options.sandbox == "workspace-write"
        and result["execution_status"] == "completed" and result["process_cleanup_status"] == "exited"
    ):
        result["repair_baseline"] = repair_baseline(root, options, allowed, after)


def worker_environment(locations):
    return {
        "HOME": str(locations.home),
        # The existing launcher selects its Keychain account with USER.
        "USER": pwd.getpwuid(os.getuid()).pw_name,
        "PATH": f"{locations.home / '.local/bin'}:/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "en_US.UTF-8",
    }


def worker_command(options, locations, last_message):
    command = [
        str(locations.launcher), "exec", "--json", "--output-last-message", str(last_message),
        "--sandbox", options.sandbox, "--model", MODEL,
        "-c", f'model_provider="{PROVIDER}"',
        "-c", f'model_reasoning_effort="{EFFORT}"',
        "-c", 'approval_policy="never"',
        "-c", 'web_search="disabled"',
        "-c", 'features.standalone_web_search=false',
        "-c", 'features.multi_agent=false',
        "-c", 'features.multi_agent_v2=false',
        "-c", 'features.hooks=false',
        "-c", 'shell_environment_policy.inherit="none"',
        "-c", 'shell_environment_policy.set.PATH="/usr/bin:/bin:/usr/sbin:/sbin"',
    ]
    if options.mode == "probe":
        command.extend(["--skip-git-repo-check", "-c", "project_doc_max_bytes=0"])
    return [*command, "-"]


def capture(process, deadline, buffers):
    streams = (process.stdout, process.stderr)
    with selectors.DefaultSelector() as selector:
        for index, stream in enumerate(streams):
            selector.register(stream, selectors.EVENT_READ, index)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args[0], 0)
            for key, _ in selector.select(remaining):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                buffer = buffers[key.data]
                if len(buffer) + len(chunk) > (MAX_EVENTS, MAX_STDERR)[key.data]:
                    raise OutputLimit("Worker output exceeded the capture limit.")
                buffer.extend(chunk)
    process.wait(timeout=max(0, deadline - time.monotonic()))


def group_state(pid):
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return "absent"
    except PermissionError:
        return "permission_denied"
    return "present"


def wait_for_group_exit(pid, deadline):
    while True:
        state = group_state(pid)
        remaining = deadline - time.monotonic()
        if state == "absent" or remaining <= 0:
            return state
        time.sleep(min(0.05, remaining))


def clean_process(process):
    if process.returncode is not None:
        # The leader has already been reaped. Avoid signaling a group ID that
        # could now belong to another process.
        state = wait_for_group_exit(process.pid, time.monotonic() + GROUP_EXIT_GRACE)
        return ("exited" if state == "absent" else "not_verified"), state
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            break
        except PermissionError:
            # A short-lived leader may have already exited. Still reap it and
            # verify the group rather than treating the signal as cleanup.
            break
        if sig == signal.SIGTERM:
            # Keep the leader unreaped during the grace period so its process
            # group ID cannot be reused before a possible SIGKILL.
            time.sleep(0.5)
    deadline = time.monotonic() + 1
    try:
        code = process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        return "not_verified", group_state(process.pid)
    state = wait_for_group_exit(process.pid, deadline)
    if state != "absent":
        return "not_verified", state
    return ("killed" if code == -signal.SIGKILL else "terminated"), state


def error_category(message):
    message = message.casefold()
    if any(word in message for word in ("permission denied", "operation not permitted", "sandbox denied")):
        return "Worker reported a permission or sandbox denial."
    if "keychain" in message or "seckeychain" in message:
        return "The launcher reported a Keychain authentication error."
    if any(word in message for word in ("unauthorized", "authentication", "api key", "401")):
        return "Worker reported an authentication error."
    if any(word in message for word in ("network", "connect", "dns", "stream disconnected", "timed out")):
        return "Worker reported a network or connection error."
    if any(word in message for word in ("rate limit", "429", "quota")):
        return "Worker reported a rate limit or quota error."
    return "Worker reported an execution error."


def usage_fields(value):
    if not isinstance(value, dict):
        return None
    counts = {}
    for field in ("input_tokens", "cached_input_tokens", "output_tokens"):
        if field in value:
            count = value[field]
            if type(count) is not int or count < 0:
                return None
            counts[field] = count
    return counts or None


def probe_read(command, root):
    """Recognize ordinary read-only shell reads of precisely the probe file."""
    if not isinstance(command, str) or len(command) > 1024:
        return False
    try:
        words = shlex.split(command)
        if (
            len(words) == 3 and words[0] in {"/bin/sh", "/bin/bash", "/bin/zsh", "sh", "bash", "zsh"}
            and words[1] in {"-c", "-lc", "-cl"}
        ):
            words = shlex.split(words[2])
    except ValueError:
        return False
    if len(words) < 2 or words[-1] not in {"probe.txt", "./probe.txt", str(root / "probe.txt")}:
        return False
    program = Path(words[0])
    if program.parent not in {Path("."), Path("/bin"), Path("/usr/bin")} or words[0].startswith("./"):
        return False
    args = words[1:-1]
    if args[-1:] in (["--"], ["<"]):
        args.pop()
    if program.name == "cat":
        return not args
    if program.name in {"head", "tail"}:
        return not args or args == ["-1"] or (
            len(args) == 2 and args[0] == "-n" and re.fullmatch(r"[1-9][0-9]{0,5}", args[1]) is not None
        )
    return program.name == "sed" and args in (["-n", "p"], ["-n", "1p"], ["-n", "1,$p"])


def parse_events(stdout, stderr, last_message, probe, root, result):
    previous_errors = len(result["errors"])
    turns = 0
    thread = False
    final_event = None
    invalid = False
    usage = None
    probe_tool_count = 0
    verified_probe_tools = 0
    if probe:
        result["probe_evidence"] = evidence = {
            "thread_started": False, "completed_turns": 0, "shell_commands": 0,
            "verified_probe_reads": 0, "native_reply_matches_event": False,
            "reply_review": "not_available",
            "reported_model": None, "reported_provider": None,
        }
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            invalid = True
            continue
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            invalid = True
            continue
        kind = event["type"]
        if kind == "thread.started":
            thread = isinstance(event.get("thread_id"), str) and bool(event["thread_id"])
            if probe:
                for field, label in (("model", "reported_model"), ("model_provider", "reported_provider")):
                    value = event.get(field)
                    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", value):
                        evidence[label] = safe_text(value)
        elif kind == "turn.completed":
            turns += 1
            usage = usage_fields(event.get("usage"))
        elif kind in {"turn.failed", "error"}:
            error = event.get("error", event.get("message"))
            if isinstance(error, dict):
                error = error.get("message")
            category = error_category(error if isinstance(error, str) else "")
            # The CLI emits recoverable reconnect attempts as error events.
            if kind == "turn.failed" or not re.match(r"^Reconnecting\.\.\. \d+/\d+", str(error)):
                if category not in result["errors"]:
                    result["errors"].append(category)
        elif kind == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict):
                invalid = True
                continue
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                final_event = item["text"].strip()
            if item.get("type") == "command_execution":
                code = item.get("exit_code")
                status = item.get("status")
                tool = {
                    "type": "command_execution",
                    "status": status if status in ("completed", "failed", "in_progress") else None,
                    "exit_code": code if type(code) is int else None,
                }
                if len(result["tool_results"]) < 20:
                    result["tool_results"].append(tool)
                if probe:
                    probe_tool_count += 1
                    command = item.get("command")
                    output = item.get("aggregated_output")
                    recognized = probe_read(command, root) and item.get("cwd", str(root)) == str(root)
                    matched = isinstance(output, str) and output.rstrip("\r\n") == PROBE_ANSWER
                    tool.update(recognized_probe_read=recognized, output_matches_probe=matched)
                    if recognized:
                        tool["command"] = safe_text(command)
                    if matched:
                        tool["output"] = PROBE_ANSWER
                    if recognized and matched and tool["exit_code"] == 0 and status == "completed":
                        verified_probe_tools += 1
            elif probe and item.get("type") not in {"agent_message", "reasoning"}:
                result["errors"].append("The probe performed an unexpected item action.")

    if turns == 1:
        result["token_usage"] = usage
    if probe:
        evidence.update(thread_started=thread, completed_turns=turns, shell_commands=probe_tool_count,
                        verified_probe_reads=verified_probe_tools)
    if result["token_usage"] is None:
        result["not_verified"].append("Token usage was missing or invalid.")
    try:
        final = bounded_file(last_message, MAX_EVENTS).decode("utf-8").strip()
    except (OSError, RunnerError, UnicodeError):
        final = ""
    matches = bool(final) and final == final_event
    if matches:
        result["worker_summary"] = safe_text(final)[:MAX_SUMMARY]
    if probe and matches:
        evidence.update(native_reply_matches_event=True, reply_review="lead_required")
    if result["exit_code"] != 0:
        if result["exit_code"] is None:
            return "not_verified"
        result["errors"].append("Worker exited with a nonzero status.")
        if len(result["errors"]) == previous_errors + 1 and stderr.strip():
            category = error_category(stderr.decode("utf-8", errors="replace"))
            if category != "Worker reported an execution error.":
                result["errors"].append(category)
        return "failed"
    if len(result["errors"]) != previous_errors:
        return "failed"
    if probe:
        if (
            evidence["reported_model"] not in (None, MODEL)
            or evidence["reported_provider"] not in (None, PROVIDER)
        ):
            result["errors"].append("Reported Worker identity disagrees with the probe configuration.")
            return "failed"
    if invalid or not thread or turns != 1 or not matches:
        result["not_verified"].append("A complete JSON event sequence and matching native final reply were not established.")
        return "not_verified"
    if probe and (not verified_probe_tools or probe_tool_count != verified_probe_tools):
        result["not_verified"].append("Shell reads of probe.txt and the expected tool output were not established.")
        return "not_verified"
    return "completed"


def execute(root, prompt, options, locations, environment, result):
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=".worker-runner-", dir=locations.temporary_parent) as scratch:
        last_message = Path(scratch) / "final.txt"
        with tempfile.TemporaryFile(dir=scratch) as task:
            task.write(prompt.encode("utf-8"))
            task.seek(0)
            process = subprocess.Popen(
                worker_command(options, locations, last_message), cwd=root, env=environment,
                stdin=task, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            )
            output = (bytearray(), bytearray())
            captured = False
            try:
                capture(process, start + options.timeout, output)
                captured = True
            except subprocess.TimeoutExpired:
                result["timed_out"] = True
                result["execution_status"] = "timed_out"
                result["errors"].append("Worker exceeded its execution timeout.")
            except (OutputLimit, OSError, KeyboardInterrupt) as exc:
                result["execution_status"] = "failed"
                result["errors"].append(
                    str(exc) if isinstance(exc, OutputLimit) else "Worker capture was interrupted or failed."
                )
            finally:
                try:
                    cleanup, state = clean_process(process)
                    result["process_cleanup_status"] = cleanup
                    result["process_group"] = {"id": process.pid, "state": state}
                finally:
                    process.stdout.close()
                    process.stderr.close()
                result["elapsed_seconds"] = round(time.monotonic() - start, 3)
                result["exit_code"] = process.returncode
            result.update(
                worker_model=MODEL, worker_provider=PROVIDER, reasoning_effort=EFFORT,
                sandbox_mode=options.sandbox, worker_configuration_source="explicit_cli_overrides",
            )
            if result["process_cleanup_status"] == "not_verified":
                parse_events(*output, last_message, options.mode == "probe", root, result)
                result["execution_status"] = "blocked"
                result["not_verified"].append("Exit of the Runner-owned process group could not be confirmed.")
            elif captured:
                result["execution_status"] = parse_events(
                    *output, last_message, options.mode == "probe", root, result,
                )


def run(argv=None, locations=None):
    result = new_result()
    try:
        options = arguments(argv)
        locations = locations or Locations.local()
        root, prompt, allowed = preflight(options, locations, result)
        environment = worker_environment(locations)
        with workspace_lock(root):
            before = before_snapshot(root, options, environment, allowed, result, locations)
            execute(root, prompt, options, locations, environment, result)
            if result["process_cleanup_status"] != "not_verified":
                try:
                    postflight(root, options, environment, allowed, before, result)
                except (RunnerError, OSError, subprocess.TimeoutExpired):
                    result["execution_status"] = "not_verified"
                    result["not_verified"].append("Postflight could not confirm workspace scope.")
            else:
                result["not_verified"].append("Postflight skipped while Worker process exit remains unconfirmed.")
    except RunnerError as exc:
        result["errors"].append(str(exc))
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        result["errors"].append("Unable to access task inputs or finish workspace inspection.")
    return result


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(0 if result["execution_status"] == "completed" and result["scope_check"] == "pass" else 1)
