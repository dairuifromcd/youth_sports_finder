"""Atomic storage for private shadow Claim Gate decisions.

The ledger path is private operator data. Callers must not expose ledger contents
or validation failures when integrating this module into public outputs.
"""

from __future__ import annotations

from datetime import date
import errno
import fcntl
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LEDGER_PATH = PROJECT_ROOT / "data/v2/private/claim-gate/decisions.json"
LEDGER_SCHEMA_VERSION = 1

_DECISION_KEYS = {
    "decisionKey",
    "result",
    "reason",
    "mode",
    "ruleVersion",
    "evidenceVersion",
    "associationId",
    "clubId",
    "venueId",
    "reopenOn",
}
_REOPEN_KEYS = {"on", "ruleVersion", "evaluationDate"}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REASON_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RESULTS = {"would_accept", "review", "reject"}


class LedgerError(Exception):
    """A deliberately detail-free ledger error."""


class _DuplicateKeyError(ValueError):
    pass


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError()
        result[key] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError()


def _loads_strict(raw: bytes) -> Any:
    try:
        text = raw.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_strict_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, _DuplicateKeyError, ValueError):
        raise LedgerError("ledger_corrupt") from None


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _normalise_project_path(path: str | os.PathLike[str]) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    candidate = Path(os.path.normpath(os.fspath(candidate)))
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError:
        raise LedgerError("ledger_path_invalid") from None
    return candidate


def _check_existing_components(path: Path, *, include_leaf: bool) -> None:
    relative = path.relative_to(PROJECT_ROOT)
    current = PROJECT_ROOT
    parts = relative.parts if include_leaf else relative.parts[:-1]
    for part in parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise LedgerError("ledger_path_invalid") from None
        if stat.S_ISLNK(info.st_mode):
            raise LedgerError("ledger_path_invalid")


def _ensure_private_parent(target: Path) -> None:
    _check_existing_components(target, include_leaf=False)
    relative_parent = target.parent.relative_to(PROJECT_ROOT)
    current = PROJECT_ROOT
    for part in relative_parent.parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            try:
                current.mkdir(mode=0o700)
            except OSError:
                raise LedgerError("ledger_write_failed") from None
            try:
                info = current.lstat()
            except OSError:
                raise LedgerError("ledger_write_failed") from None
        except OSError:
            raise LedgerError("ledger_path_invalid") from None
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise LedgerError("ledger_path_invalid")


def _check_regular_target(target: Path) -> None:
    _check_existing_components(target, include_leaf=True)
    try:
        info = target.lstat()
    except FileNotFoundError:
        return
    except OSError:
        raise LedgerError("ledger_path_invalid") from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise LedgerError("ledger_path_invalid")


def _lock_path(target: Path) -> Path:
    return target.with_name(f".{target.name}.lock")


@contextmanager
def _exclusive_lock(lock_path: Path) -> Iterator[None]:
    _check_regular_target(lock_path)
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError:
        raise LedgerError("ledger_lock_failed") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise LedgerError("ledger_path_invalid")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        except OSError:
            raise LedgerError("ledger_lock_failed") from None
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(descriptor)


def _read_regular_file(path: Path) -> bytes:
    _check_regular_target(path)
    flags = os.O_RDONLY | os.O_NONBLOCK
    if hasattr(os, "O_CLOEXEC"):
        flags |= os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        raise
    except OSError:
        raise LedgerError("ledger_read_failed") from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise LedgerError("ledger_path_invalid")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError:
        raise LedgerError("ledger_read_failed") from None
    finally:
        os.close(descriptor)


def _normalise_decision(decision: Any) -> dict[str, Any]:
    if not isinstance(decision, dict) or set(decision) != _DECISION_KEYS:
        raise LedgerError("ledger_decision_invalid")
    if not isinstance(decision["decisionKey"], str) or not _SHA256_RE.fullmatch(
        decision["decisionKey"]
    ):
        raise LedgerError("ledger_decision_invalid")
    if not isinstance(decision["result"], str) or decision["result"] not in _RESULTS:
        raise LedgerError("ledger_decision_invalid")
    if decision["mode"] != "shadow":
        raise LedgerError("ledger_decision_invalid")
    if not isinstance(decision["reason"], str) or not _REASON_RE.fullmatch(
        decision["reason"]
    ):
        raise LedgerError("ledger_decision_invalid")
    for key in ("ruleVersion",):
        if not isinstance(decision[key], str) or not _VERSION_RE.fullmatch(decision[key]):
            raise LedgerError("ledger_decision_invalid")
    if not isinstance(decision["evidenceVersion"], str) or not _SHA256_RE.fullmatch(
        decision["evidenceVersion"]
    ):
        raise LedgerError("ledger_decision_invalid")
    identifiers = [decision["associationId"], decision["clubId"], decision["venueId"]]
    if any(value is None for value in identifiers):
        if not all(value is None for value in identifiers):
            raise LedgerError("ledger_decision_invalid")
    elif any(
        not isinstance(value, str) or not _VERSION_RE.fullmatch(value)
        for value in identifiers
    ):
        raise LedgerError("ledger_decision_invalid")
    reopen = decision["reopenOn"]
    if not isinstance(reopen, dict) or set(reopen) != _REOPEN_KEYS:
        raise LedgerError("ledger_decision_invalid")
    if reopen["on"] != "decision_relevant_evidence_verification":
        raise LedgerError("ledger_decision_invalid")
    if (
        not isinstance(reopen["ruleVersion"], str)
        or reopen["ruleVersion"] != decision["ruleVersion"]
    ):
        raise LedgerError("ledger_decision_invalid")
    if not isinstance(reopen["evaluationDate"], str) or not _DATE_RE.fullmatch(
        reopen["evaluationDate"]
    ):
        raise LedgerError("ledger_decision_invalid")
    try:
        date.fromisoformat(reopen["evaluationDate"])
    except ValueError:
        raise LedgerError("ledger_decision_invalid") from None
    return dict(decision)


def _load_ledger(path: Path) -> list[dict[str, Any]]:
    try:
        raw = _read_regular_file(path)
    except FileNotFoundError:
        return []
    document = _loads_strict(raw)
    if (
        not isinstance(document, dict)
        or set(document) != {"schemaVersion", "decisions"}
        or type(document["schemaVersion"]) is not int
        or document["schemaVersion"] != LEDGER_SCHEMA_VERSION
        or not isinstance(document["decisions"], list)
    ):
        raise LedgerError("ledger_corrupt")
    decisions = [_normalise_decision(item) for item in document["decisions"]]
    keys: set[str] = set()
    for decision in decisions:
        key = decision["decisionKey"]
        if key in keys:
            raise LedgerError("ledger_corrupt")
        keys.add(key)
    return decisions


def _write_all(descriptor: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        try:
            written = os.write(descriptor, view)
        except OSError:
            raise LedgerError("ledger_write_failed") from None
        if written <= 0:
            raise LedgerError("ledger_write_failed")
        view = view[written:]


def _atomic_replace(target: Path, payload: bytes) -> None:
    descriptor = -1
    temporary: str | None = None
    try:
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
        )
        os.fchmod(descriptor, 0o600)
        _write_all(descriptor, payload)
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        _check_regular_target(target)
        os.replace(temporary, target)
        temporary = None
    except LedgerError:
        raise
    except OSError:
        raise LedgerError("ledger_write_failed") from None
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _incoming_by_key(decisions: Iterable[Any]) -> dict[str, dict[str, Any]]:
    incoming: dict[str, dict[str, Any]] = {}
    for item in decisions:
        decision = _normalise_decision(item)
        key = decision["decisionKey"]
        previous = incoming.get(key)
        if previous is not None and previous != decision:
            raise LedgerError("ledger_decision_invalid")
        incoming[key] = decision
    return incoming


def record_decisions(path: str | os.PathLike[str], decisions: Iterable[Any]) -> dict[str, int]:
    """Atomically merge unique decisions and return unique-key added/reused counts."""

    target = _normalise_project_path(path)
    incoming = _incoming_by_key(decisions)
    _ensure_private_parent(target)
    _check_regular_target(target)
    with _exclusive_lock(_lock_path(target)):
        _check_regular_target(target)
        existing = _load_ledger(target)
        existing_by_key = {item["decisionKey"]: item for item in existing}
        added = 0
        reused = 0
        for key, decision in incoming.items():
            if key in existing_by_key:
                if existing_by_key[key] != decision:
                    raise LedgerError("ledger_decision_invalid")
                reused += 1
            else:
                existing_by_key[key] = decision
                added += 1
        if added:
            original_keys = {item["decisionKey"] for item in existing}
            merged = list(existing)
            merged.extend(
                decision
                for key, decision in sorted(incoming.items())
                if key not in original_keys
            )
            document = {
                "schemaVersion": LEDGER_SCHEMA_VERSION,
                "decisions": merged,
            }
            payload = _canonical_bytes(document) + b"\n"
            _atomic_replace(target, payload)
        return {"added": added, "reused": reused}


def read_ledger(path: str | os.PathLike[str] = LEDGER_PATH) -> list[dict[str, Any]]:
    """Read and validate the private ledger without modifying it."""

    target = _normalise_project_path(path)
    try:
        return _load_ledger(target)
    except FileNotFoundError:
        return []


def inspect_reuse(
    path: str | os.PathLike[str], decisions: Iterable[Any]
) -> dict[str, int]:
    """Report how many unique decisions already exist, without creating paths."""

    target = _normalise_project_path(path)
    incoming = _incoming_by_key(decisions)
    existing = read_ledger(target)
    existing_by_key = {item["decisionKey"]: item for item in existing}
    reused = 0
    pending = 0
    for key, decision in incoming.items():
        current = existing_by_key.get(key)
        if current is None:
            pending += 1
        elif current == decision:
            reused += 1
        else:
            raise LedgerError("ledger_decision_invalid")
    return {"reused": reused, "pending": pending}
