"""Direct bounded DeepSeek JSON client, adapted from the P2A/P2A.2 pilots."""
from __future__ import annotations

import datetime as dt
import fcntl
import getpass
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .claim_gate import ClaimGateError, loads_json_no_duplicates

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "output/p2b/private"
PROMPT = Path(__file__).with_name("semantic_prompt.md")
SCHEMA = Path(__file__).with_name("semantic_contract.json")
PROMPT_VERSION = "p3b-1"
SCHEMA_VERSION = "v2"
MODELS = {
    "deepseek-flash": ("DeepSeek-V4.1-Flash-1017", (0.006, 0.30, 1.20)),
    "deepseek-v4-pro": ("DeepSeek-V4-Pro-0813", (0.044, 1.32, 3.96)),
}
ENDPOINT = "https://api.deepseek.com/chat/completions"
MAX_INPUT_BYTES = 16_000
MAX_RESPONSE_BYTES = 512_000
REQUEST_LIMIT = 60
USD_LIMIT = 0.50


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(value):
    return digest(encode(value))


@dataclass(frozen=True)
class Settings:
    model: str = "deepseek-flash"
    thinking: bool = True
    effort: str = "high"
    max_tokens: int = 4096
    timeout: float = 35
    retries: int = 1
    provider_revision: str | None = None
    profile: str = "p2b"
    retry_truncated: bool = False

    def __post_init__(self):
        if (
            self.model not in MODELS or self.effort not in {"low", "high", "max"}
            or self.profile not in {"p2b", "p3"}
            or not 1024 <= self.max_tokens <= 8192
            or not 1 <= self.timeout <= (90 if self.profile == "p3" else 60)
            or not 0 <= self.retries <= 1
        ):
            raise ValueError("api_settings_invalid")

    def budget(self):
        if self.profile == "p3":
            return ROOT / "output/p3/private/api", 100, 1.00
        return PRIVATE, REQUEST_LIMIT, USD_LIMIT

    def cache_root(self, ledger):
        return ledger

    def cancelled(self):
        return False


def request_payload(context, source_hashes, settings, binding_hash=None):
    schema = SCHEMA.read_bytes()
    prompt = PROMPT.read_bytes()
    payload = {
        "model": settings.model, "thinking": {"type": "enabled" if settings.thinking else "disabled"},
        "max_tokens": settings.max_tokens, "stream": False, "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt.decode() + "\nResponse schema:\n" + schema.decode()},
            {"role": "user", "content": encode(context).decode()},
        ],
    }
    if settings.thinking:
        payload["reasoning_effort"] = settings.effort
    key = {
        "sources": source_hashes, "context": fingerprint(context), "localBindingHash": binding_hash,
        "promptVersion": PROMPT_VERSION, "promptHash": digest(prompt),
        "schemaVersion": SCHEMA_VERSION, "schemaHash": digest(schema),
        "model": settings.model, "documentedModelVersion": MODELS[settings.model][0],
        "expectedProviderRevision": settings.provider_revision,
        "requestHash": fingerprint(payload),
    }
    if settings.retry_truncated:
        key["truncationFallback"] = "non_thinking"
    return payload, key


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def invoke(payload, credential, timeout):
    started = time.monotonic()
    request = urllib.request.Request(ENDPOINT, encode(payload), method="POST", headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + credential,
    })
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    status, error, raw = None, None, None
    try:
        with opener.open(request, timeout=timeout) as response:
            status = response.status
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            error = "response_too_large"
        else:
            raw = body.decode().replace(credential, "[REDACTED]")
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        error = "rate_limit" if status == 429 else "http_error"
    except (TimeoutError, urllib.error.URLError) as exc:
        error = "timeout" if isinstance(getattr(exc, "reason", exc), TimeoutError) else "connection_error"
    except (OSError, UnicodeError):
        error = "connection_error"
    return status, error, round(time.monotonic() - started, 4), raw


def credential():
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key and Path("/usr/bin/security").exists():
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-a", getpass.getuser(),
             "-s", "codex-deepseek-worker", "-w"], capture_output=True, timeout=15,
        )
        key = result.stdout.decode().strip() if result.returncode == 0 else None
    if not key or not re.fullmatch(r"[A-Za-z0-9_-]{12,}", key):
        raise ValueError("credential_unavailable")
    return key


def _safe_dir(path, create=False, *, private=None):
    path = Path(path)
    relative = path.relative_to(PRIVATE if private is None else private)
    if ".." in relative.parts:
        raise ValueError("state_path_invalid")
    current = ROOT
    for part in path.relative_to(ROOT).parts:
        current /= part
        if create:
            current.mkdir(mode=0o700, exist_ok=True)
        try:
            info = current.lstat()
        except FileNotFoundError:
            return False
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("state_path_invalid")
    return True


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 2_000_000:
            raise ValueError("state_file_invalid")
        return loads_json_no_duplicates(stream.read(2_000_001))


def _write(path, event):
    descriptor, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encode(event))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


@contextmanager
def _budget_lock(private):
    _safe_dir(private, create=True, private=private)
    fd = os.open(private / "api.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDWR, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("budget_lock_invalid")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def _usage(raw, model):
    result = {}
    usage = raw.get("usage")
    if not isinstance(usage, dict):
        return result
    for public, field in (("inputTokens", "prompt_tokens"), ("cachedInputTokens", "prompt_cache_hit_tokens"),
                          ("missInputTokens", "prompt_cache_miss_tokens"), ("outputTokens", "completion_tokens")):
        value = usage.get(field)
        result[public] = value if type(value) is int and value >= 0 else None
    details = usage.get("completion_tokens_details")
    reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
    result["reasoningTokens"] = reasoning if type(reasoning) is int and reasoning >= 0 else None
    tokens = [result[k] for k in ("cachedInputTokens", "missInputTokens", "outputTokens")]
    try:
        utc = dt.datetime.fromtimestamp(raw["created"], dt.timezone.utc)
        peak = utc.weekday() < 5 and utc.hour in {1, 2, 3, 6, 7, 8, 9}
    except (KeyError, OverflowError, OSError, TypeError, ValueError):
        peak = True
    if all(value is not None for value in tokens):
        result["estimatedUSD"] = round(sum(a * b for a, b in zip(tokens, MODELS[model][1])) / (1e6 if peak else 2e6), 10)
    return result


def _parse(event, raw, settings):
    event["raw"] = raw
    try:
        response = loads_json_no_duplicates(raw)
        if not isinstance(response, dict):
            raise ValueError
        event["usage"] = _usage(response, settings.model)
        revision = response.get("system_fingerprint")
        model = response.get("model")
        event["providerRevision"] = revision if isinstance(revision, str) else None
        event["responseModel"] = model if isinstance(model, str) else None
        if model not in (settings.model, MODELS[settings.model][0]) or (
            settings.provider_revision is not None and revision != settings.provider_revision
        ):
            event["status"] = "model_revision_mismatch"
            return
        choice, = response["choices"]
        event["finishReason"] = choice.get("finish_reason")
        if event["finishReason"] != "stop":
            event["status"] = "truncated" if choice.get("finish_reason") == "length" else "incomplete"
            return
        content = choice["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            event["status"] = "empty_json"
            return
        event.update(status="ok", answer=loads_json_no_duplicates(content))
    except (ClaimGateError, KeyError, ValueError, TypeError, AttributeError):
        event["status"] = "invalid_json"


def _attempts(private):
    names = sorted(private.glob("attempt-*.json"))
    attempts = [_read(path) for path in names]
    if any(not isinstance(item, dict) or type(item.get("reserveNanoUSD")) is not int
           or item["reserveNanoUSD"] <= 0 for item in attempts):
        raise ValueError("budget_state_invalid")
    return attempts


def analyze(context, source_hashes, settings=Settings(), *, live=False, transfer_ok=False, binding_hash=None):
    payload, key = request_payload(context, source_hashes, settings, binding_hash)
    private, request_limit, usd_limit = settings.budget()
    cache_root = settings.cache_root(private)
    cache = cache_root / "cache"
    stamp = fingerprint(key)
    path = cache / (stamp + ".json")
    metadata = {"cacheKey": stamp, "contextHash": key["context"], "model": settings.model,
                "documentedModelVersion": MODELS[settings.model][0], "thinking": settings.thinking}
    if settings.cancelled():
        return {**metadata, "status": "cancelled"}, None
    cached = _read(path) if _safe_dir(cache, private=cache_root) else None
    if cached is not None:
        if not isinstance(cached, dict) or cached.get("key") != key or "answer" not in cached:
            return {**metadata, "status": "cache_invalid"}, None
        return {**metadata, "status": "cache_hit", "providerRevision": cached.get("providerRevision")}, cached["answer"]
    if not live:
        return {**metadata, "status": "cache_miss"}, None
    if not transfer_ok:
        return {**metadata, "status": "transfer_not_approved"}, None
    size = len(encode(payload))
    if size > MAX_INPUT_BYTES:
        return {**metadata, "status": "input_limit"}, None
    _, input_rate, output_rate = MODELS[settings.model][1]
    reserve = int(((size + 256) * input_rate + settings.max_tokens * output_rate) * 1000) + 1
    with _budget_lock(private):
        _safe_dir(cache, create=True, private=cache_root)
        cached = _read(path)
        if cached is not None:
            if not isinstance(cached, dict) or cached.get("key") != key or "answer" not in cached:
                return {**metadata, "status": "cache_invalid"}, None
            return {**metadata, "status": "cache_hit", "providerRevision": cached.get("providerRevision")}, cached["answer"]
        attempts = _attempts(private)
        try:
            secret = credential()
        except (ValueError, OSError, subprocess.SubprocessError):
            return {**metadata, "status": "credential_unavailable"}, None
        events = []
        for index in range(settings.retries + 1):
            if settings.cancelled():
                return {**metadata, "status": "cancelled", "attempts": events}, None
            if len(attempts) >= request_limit or sum(row["reserveNanoUSD"] for row in attempts) + reserve > usd_limit * 1e9:
                return {**metadata, "status": "budget_limit", "attempts": events}, None
            event = {"key": {**key, "requestHash": fingerprint(payload)}, "status": "started",
                     "reserveNanoUSD": reserve, "thinking": payload["thinking"]["type"] == "enabled"}
            slot = private / f"attempt-{len(attempts) + 1:03}.json"
            if os.path.lexists(slot):
                raise ValueError("budget_state_invalid")
            _write(slot, event)
            code, error, elapsed, raw = invoke(payload, secret, settings.timeout)
            event.update(status=error or "invalid_json", httpStatus=code, seconds=elapsed)
            if error is None:
                _parse(event, raw, settings)
            _write(slot, event)
            attempts.append(event)
            events.append({k: v for k, v in event.items() if k not in {"key", "raw", "answer"}})
            if event["status"] == "ok":
                _write(path, {**{k: event[k] for k in ("answer", "providerRevision", "responseModel")}, "key": key})
                return {**metadata, "status": "live_ok", "attempts": events}, event["answer"]
            if (event["status"] == "truncated" and settings.retry_truncated and event["thinking"]
                    and index < settings.retries):
                payload = {**payload, "thinking": {"type": "disabled"}}
                payload.pop("reasoning_effort", None)
                continue
            retry = code in {408, 429, 500, 502, 503, 504} or event["status"] in {"timeout", "empty_json"}
            if not retry or index == settings.retries:
                return {**metadata, "status": event["status"], "attempts": events}, None
            time.sleep(1)
    raise AssertionError("unreachable")
