"""Opt-in persisted Go metadata cache and cross-process request-rate gate."""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from pathlib import Path

from filelock import FileLock

from literature_evidence_mcp.native import go_probe_sources


async def go_cached_papers(query: str, limit: int = 5, ttl_seconds: int = 3600) -> dict:
    """Gather limited, unverified provider metadata; return explicit rate-limit status.

    Cache is a local performance optimization, NOT authoritative evidence.
    """
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 500:
        raise ValueError("query must be 2-500 characters")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit must be 1-20")
    if type(ttl_seconds) is not int or not 0 <= ttl_seconds <= 86400:
        raise ValueError("TTL must be 0-86400 seconds")
    root = Path(os.environ.get("LITERATURE_EVIDENCE_CACHE_DIR", str(
        Path.home() / ".cache" / "literature-evidence-mcp")))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = hashlib.sha256(json.dumps([query, limit], ensure_ascii=False).encode()).hexdigest()
    cached = root / (key + ".json")
    lock = FileLock(str(root / "api-rate.lock"), timeout=5)
    with lock:
        if cached.exists():
            try:
                data = json.loads(cached.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeDecodeError, RecursionError):
                data = {}
            stamp = data.get("timestamp") if isinstance(data, dict) else None
            fresh = False
            if (isinstance(data, dict) and isinstance(data.get("payload"), dict)
                    and not isinstance(stamp, bool)
                    and isinstance(stamp, (int, float))):
                try:
                    stamp_f = float(stamp)
                except OverflowError:
                    stamp_f = None
                fresh = (stamp_f is not None and math.isfinite(stamp_f)
                         and 0 <= time.time() - stamp_f < ttl_seconds)
            if fresh:
                return {**data["payload"], "cache_status": "LOCAL_UNVERIFIED_CACHE"}
        gate_file = root / "last-request.txt"
        try:
            last = float(gate_file.read_text()) if gate_file.exists() else 0.0
        except (OSError, ValueError):
            last = 0.0
        if not math.isfinite(last):
            # A poisoned gate timestamp ("inf"/"nan") must not pin the
            # rate limiter forever; treat it as no recent request.
            last = 0.0
        now = time.time()
        if now - last < 5:
            return {"status": "LOCAL_RATE_LIMITED", "retry_after_seconds": round(5 - (now - last), 3)}
        gate_file.write_text(str(now), encoding="ascii")
    # Running outside the lock avoids starving other process calls.
    result = await go_probe_sources(query, limit, mode="records")
    if result.get("status") == "PROVIDER_RECORDS_ONLY_UNVERIFIED" and ttl_seconds > 0:
        record = json.dumps({"timestamp": time.time(), "payload": result},
                            ensure_ascii=False)
        if len(record) <= 500_000:
            with FileLock(str(root / "api-rate.lock"), timeout=5):
                # Random temp name: a fixed "<key>.tmp" planted as a
                # symlink would otherwise redirect the cache write.
                fd, tmp_name = tempfile.mkstemp(
                    dir=root, prefix=key[:12] + ".", suffix=".tmp"
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(record)
                    os.replace(tmp_name, cached)
                except BaseException:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
    return {**result, "cache_status": "FRESH_UNVERIFIED_DATA"}
