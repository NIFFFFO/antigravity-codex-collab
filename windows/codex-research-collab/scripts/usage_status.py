"""Minimal one-shot status client. Only initialize and read catalog or quota metadata, never a turn."""
import json
import os
import queue
import runpy
from pathlib import Path
import subprocess
import threading
import time

def read_usage(cli):
    return _request(cli, False)

def read_catalog(cli):
    return _request(cli, True)

def _request(cli, models):
    runpy.run_path(str(Path(__file__).with_name("collab_switch.py")))["require_enabled"]()
    proc=subprocess.Popen([str(cli),"app-server","--stdio"],stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
        cwd=os.environ["SystemRoot"])
    responses=queue.Queue()
    def reader():
        for line in proc.stdout:
            try:
                msg=json.loads(line)
            except ValueError:
                continue
            if isinstance(msg,dict) and type(msg.get("id")) is int and "method" not in msg:
                responses.put(msg)
    def send(message):
        proc.stdin.write(json.dumps(message).encode()+b"\n")
        proc.stdin.flush()
    deadline=time.monotonic()+30
    def receive(idx):
        try:
            r=responses.get(timeout=max(0,min(15,deadline-time.monotonic())))
        except queue.Empty:
            raise ValueError("usage_read_timeout") from None
        if r.get("id")!=idx or not isinstance(r.get("result"),dict):
            raise ValueError("usage_read_failed")
        return r["result"]
    threading.Thread(target=reader,daemon=True).start()
    try:
        send({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"name":"collab_usage_check","title":"Local quota check","version":"1.0.0"}}})
        receive(1)
        send({"jsonrpc":"2.0","method":"initialized"})
        if models:
            params={"limit":100,"includeHidden":False,"modelProvider":"openai"}
            rows=[]
            seen=set()
            for idx in range(2,10):
                send({"jsonrpc":"2.0","id":idx,"method":"model/list","params":params})
                page=receive(idx)
                if not isinstance(page.get("data"),list):
                    raise ValueError("Invalid model catalog")
                rows.extend(page["data"])
                cursor=page.get("nextCursor")
                if cursor is None:
                    return rows
                if not isinstance(cursor,str) or not cursor or cursor in seen:
                    break
                seen.add(cursor)
                params["cursor"]=cursor
            raise ValueError("Incomplete model catalog")
        send({"jsonrpc":"2.0","id":2,"method":"account/rateLimits/read","params":None})
        raw=receive(2)
        def limited(b):
            if not isinstance(b,dict):
                return {}
            row={k:b[k] for k in ("limitId","rateLimitReachedType","spendControlReached","planType","individualLimits") if k in b}
            for name in ("primary","secondary"):
                if name in b:
                    w=b[name]
                    row[name]={k:w[k] for k in ("usedPercent","resetsAt") if k in w} if isinstance(w,dict) else w
            return row
        result={"read_at":int(time.time()),"rateLimits":limited(raw.get("rateLimits"))}
        by_id=raw.get("rateLimitsByLimitId")
        if by_id is not None:
            if not isinstance(by_id,dict):
                raise ValueError("invalid_limit_map")
            result["rateLimitsByLimitId"]={k:limited(v) for k,v in by_id.items()}
        return result
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)

MAX_AGE_SECONDS = 120
UNKNOWN = ("usage_unknown", None, None)


def _decision(snapshot, now, model):
    """Return state, next reliable reset, and exclusive expiry of an available balance."""
    if not isinstance(snapshot, dict):
        return UNKNOWN
    stamp = snapshot.get("read_at")
    if type(stamp) is not int or not 0 <= now - stamp < MAX_AGE_SECONDS:
        return UNKNOWN
    by_id = snapshot.get("rateLimitsByLimitId")
    if by_id is not None and not isinstance(by_id, dict):
        return UNKNOWN
    bucket = by_id.get("codex") if by_id else snapshot.get("rateLimits")
    if not isinstance(bucket, dict) or bucket.get("limitId") != "codex":
        return UNKNOWN
    if bucket.get("spendControlReached") or bucket.get("individualLimits"):
        return "billing_risk", None, None
    if bucket.get("planType") not in ("plus", "pro", "prolite", "pro_lite"):
        return "plan_unverified", None, None
    if by_id and any(not isinstance(k, str) or
                     (k != "codex" and (k.lower().startswith("codex") or model in k.lower())) for k in by_id):
        return "ambiguous_buckets", None, None
    if not isinstance(bucket.get("primary"), dict) or "secondary" not in bucket:
        return UNKNOWN
    windows = [bucket[k] for k in ("primary", "secondary") if bucket[k] is not None]
    if any(not isinstance(w, dict) or type(w.get("usedPercent")) not in (int, float)
           or not 0 <= w["usedPercent"] <= 100 for w in windows):
        return UNKNOWN

    def valid(reset):
        return type(reset) is int and now < reset < now + 366 * 86400

    full = [w.get("resetsAt") for w in windows if w["usedPercent"] >= 100]
    if full:
        return "quota_exhausted", max(full) if all(map(valid, full)) else None, None
    if bucket.get("rateLimitReachedType") or any(not valid(w.get("resetsAt")) for w in windows):
        return UNKNOWN
    # Recheck BEFORE launch if any included window resets or the snapshot becomes stale.
    expires_at = min(stamp + MAX_AGE_SECONDS, *(w["resetsAt"] for w in windows))
    return "included_available", None, expires_at


def classify(snapshot, now, model="gpt-"):
    """Offline compatibility. Treat any GPT bucket as ambiguous without a concrete ID."""
    return _decision(snapshot, now, model)[:2]


def check_with_expiry(cli, model):
    """One read-only check. Only an available plan returns a usable expiry time."""
    try:
        return _decision(read_usage(cli), int(time.time()), model)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError,
            RuntimeError, subprocess.SubprocessError):
        return UNKNOWN


def check_now(cli, model):
    return check_with_expiry(cli, model)[:2]
