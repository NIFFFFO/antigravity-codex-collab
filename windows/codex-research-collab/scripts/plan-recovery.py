"""Offline recovery advice. This module never books a timer, launches a job or reads the account."""
from collections import defaultdict, deque
import datetime
import json
from pathlib import Path
import re
import runpy
import sys
import time

usage = runpy.run_path(str(Path(__file__).with_name("usage_status.py")))
classify = usage["classify"]
MAX_AGE_SECONDS = usage["MAX_AGE_SECONDS"]
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,48}")
STOP_FLAGS = ("cancelled", "paused", "completed", "revoked")
CHECKS = ("authorized", "worker_stopped", "changes_and_tests_checked", "checkpoint_saved",
          "baseline_reconciled", "jobs_still_pending", "no_active_duplicate",
          "privacy_checked", "no_extra_cost")
UNKNOWN = ("usage_unknown", None)


def observation(state, now):
    """Newest evidence wins. Never let an old positive check mask a new failure."""
    readings = []
    for source in ("snapshot", "quota_check"):
        data = state.get(source, {})
        if data == {}:
            continue
        if not isinstance(data, dict):
            return UNKNOWN
        stamp = data.get("read_at")
        if type(stamp) is not int or not 0 <= stamp <= now:
            return UNKNOWN
        if now - stamp >= MAX_AGE_SECONDS:
            continue
        if source == "snapshot":
            result = classify(data, now)
        else:
            quota = data.get("state")
            if quota not in ("included_available", "quota_exhausted", "rate_limit",
                              "plan_unverified", "ambiguous_buckets", "billing_risk"):
                quota = "usage_unknown"
            expiry = data.get("valid_until", state.get("valid_until", stamp + MAX_AGE_SECONDS))
            if quota == "included_available" and (type(expiry) is not int or expiry <= now):
                quota = "usage_unknown"
            result = quota, data.get("reset_at")
        quota, reset = result
        if quota != "quota_exhausted" or type(reset) is not int or not now < reset < now + 366 * 86400:
            reset = None
        readings.append((stamp, (quota, reset)))
    if not readings:
        return UNKNOWN
    newest = max(stamp for stamp, _ in readings)
    choices = {result for stamp, result in readings if stamp == newest}
    return choices.pop() if len(choices) == 1 else UNKNOWN


def enabled(item):
    return (item.get("authorized", True) is True
            and all(item.get(k, False) is False for k in STOP_FLAGS))


def graph(jobs):
    """Only verified chains release dependants. Missing, blocked or cyclic edges stay closed."""
    if not isinstance(jobs, list):
        raise ValueError("Expected a job list")
    by_id, seen, edges = {}, set(), {}
    followers = defaultdict(list)
    for job in jobs:
        key = job["id"]
        if not isinstance(key, str) or not JOB_ID.fullmatch(key) or key.casefold() in seen:
            raise ValueError("Invalid or duplicate job id")
        seen.add(key.casefold())
        by_id[key] = job
        deps = job.get("depends")
        if not isinstance(deps, list) or any(not isinstance(x, str) or not JOB_ID.fullmatch(x) for x in deps):
            raise ValueError("Expected a dependency list of job IDs")
        edges[key] = set(deps)
        for dep in edges[key]:
            followers[dep].append(key)
    queue = deque(key for key in edges if not edges[key])
    while queue:
        key = queue.popleft()
        job = by_id[key]
        if job.get("status") == "verified" and enabled(job):
            for other in followers[key]:
                edges[other].discard(key)
                if not edges[other]:
                    queue.append(other)
    return by_id, edges


def new_window(state, job, when):
    # Only a confirmed end of a prior booking opens another window.
    record = job.get("timer", job)
    if job.get("notice") or not isinstance(record, dict):
        return False
    timer = record.get("timer_state", state.get("timer_state", "none"))
    last = record.get("last_reset_at", state.get("last_reset_at", 0))
    if type(last) is not int or not 0 <= last < when:
        return False
    return timer == "none" or (timer in ("fired", "cancelled") and last > 0)


def plan(state, now):
    jobs, edges = graph(state["jobs"])
    checks = state.get("checks", {})
    missing = [k for k in CHECKS if checks.get(k) is not True]
    # Unchecked authorization blocks actions, but a confirmed exhaustion still
    # needs a report in the current conversation. Revocation closes the task.
    active = enabled(state) and state.get("status", "pending") == "pending"
    pending, inactive = [], []
    for key, job in jobs.items():
        if active and enabled(job) and job.get("status") == "pending":
            pending.append(key)
        else:
            inactive.append(key)

    quota, when = observation(state, now)
    confirmed = state.get("exhaustion_confirmed") is True
    needs_notice = (pending and (confirmed or quota == "quota_exhausted")
                    and checks.get("notified_in_current_chat") is not True)
    if not pending:
        missing.append("inactive")
    elif needs_notice:
        missing.insert(0, "notify_current_chat_first")

    local, codex, dependencies = [], [], {}
    for key in pending:
        job = jobs[key]
        if edges[key]:
            dependencies[key] = sorted(edges[key])
        elif job.get("role") == "independent":
            if job.get("within_scope_no_extra_cost") is True:
                local.append(key)
        elif job.get("role") in ("core", "assigned", "crosscheck"):
            codex.append(key)

    # Independent local work needs its own explicit cost clearance, not Codex headroom.
    proceed = local if not missing else []
    hold = [key for key in pending if key not in proceed]
    # A job held before its first execution has yet to acquire a full baseline.
    # Only a timer or a read-only recheck is allowed here. Execution remains gated.
    blocked = [item for item in missing if item != "baseline_reconciled"]
    ready = [key for key in codex
             if checks.get("baseline_reconciled") is True or
             (jobs[key].get("first_pending") is True and not state.get("worktree_fingerprint"))]
    if not ready:
        blocked.append("baseline_reconciled" if codex else "nothing_ready_for_codex")
    if state.get("billing_safe", True) is not True:
        blocked.append("check_cost_scope")
    timers = []
    if (not blocked and confirmed and quota == "quota_exhausted" and when is not None
            and state.get("one_shot_available") is True):
        timers = [key for key in ready if new_window(state, jobs[key], when)]
    if quota != "included_available":
        blocked.append("fresh_quota_evidence")

    return dict(
        first_action="inactive" if not pending else (
            "notify_current_antigravity_chat" if needs_notice else "check_state"),
        candidate_independent=local, continue_now=proceed, paused=hold, inactive=inactive,
        dependency_blockers=dependencies, checks_missing=missing, quota_observation=quota,
        reset_hint=(datetime.datetime.fromtimestamp(when, datetime.timezone.utc).astimezone().isoformat()
                    if when is not None else "unknown"),
        suggested_recheck_seconds=when - now + 60 if timers else None,
        schedule_jobs=timers, scheduled=False, resume=False, eligible_for_recheck=not blocked,
        recheck_jobs=ready if not blocked else [], resume_blockers=blocked, model_request=False)


if __name__ == "__main__":
    try:
        data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
        print(json.dumps(plan(data, int(time.time())), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as exc:
        print(json.dumps({"resume": False, "status": "invalid_checkpoint", "error": "Check local schema and permissions"}))
        sys.exit(2)
