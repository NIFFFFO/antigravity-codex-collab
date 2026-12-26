"""Resolve a concrete model for one job. Never infer subscription balance from a model list."""
import json
import os
from pathlib import Path
import re
import subprocess

# Previous explicitly allowed models. New IDs require a visible, standard flagship
# reconfirmed by model/list at dispatch time. The local cache is preview evidence only.
KNOWN = frozenset(("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra",
                   "gpt-6.1-sol", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna"))
VERSION = re.compile(r"gpt-(\d{1,3}(?:\.\d{1,3}){0,2})(?:-([a-z][a-z0-9]*))?")
NON_FLAGSHIP = re.compile(r"\b(mini|nano|lite|lightweight|small|fast|flash|sol|luna|terra|"
                           r"preview|experimental|beta|alpha|realtime|specialized|legacy|pro|trial)\b", re.I)
EXTRA = re.compile(r"\b(paid|credits?|premium|surcharge|extra cost|additional cost|pay.as.you.go|api.only)\b", re.I)
TOP = re.compile(r"\b(most capable|most powerful|flagship|most advanced)\b", re.I)


def unsafe_env():
    return any(os.getenv(k) for k in ("OPENAI_BASE_URL", "CODEX_API_KEY", "OPENAI_API_KEY"))


def catalog(rows, live):
    result = {}
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or invalid model catalog")
    for row in rows:
        key = row["model" if live else "slug"]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Invalid or ambiguous model catalog")
        if live:
            visible = row.get("hidden") is False and row.get("id", key) == key
            levels = {item["reasoningEffort"] for item in row.get("supportedReasoningEfforts", [])}
            default = row.get("isDefault") is True
        else:
            visible = row.get("visibility") == "list"
            levels = {item["effort"] for item in row.get("supported_reasoning_levels", [])}
            default = row.get("priority") == 1
        text = " ".join(str(row.get(k) or "") for k in ("description", "displayName", "display_name"))
        tier = row.get("defaultServiceTier" if live else "default_service_tier")
        standard = (tier in (None, "default", "standard") and not EXTRA.search(text)
                    and not any(row.get(k) for k in ("requiresCredits", "requiresPayment", "paidOnly",
                                                     "requires_credits", "requires_payment", "paid_only"))
                    and row.get("includedInPlan", True) is True)
        result[key] = dict(visible=visible, standard=standard, levels=levels, default=default,
                           text=text, specialty=row.get("modelSpecialty" if live else "model_specialty"),
                           upgrade=row.get("upgrade"))
    return result


def rank(key, rows):
    row = rows[key]
    match = VERSION.fullmatch(key)
    if not (match and row["visible"] and row["standard"]) or row["specialty"]:
        return None
    if NON_FLAGSHIP.search(key + " " + row["text"]):
        return None
    version, family = match.groups()
    flagship = TOP.search(row["text"])
    upgrade = any(k.endswith("-astra") and v["upgrade"] == key for k, v in rows.items())
    if family != "astra" and not (flagship and (row["default"] or upgrade)):
        return None
    return tuple(map(int, version.split("."))) + (0,) * (2-version.count(".")) + (row["default"], bool(flagship))


def select(rows):
    choices = [(rank(k, rows), k) for k in rows]
    choices = sorted((r, k) for r, k in choices if r is not None)
    if not choices or (len(choices) > 1 and choices[-1][0] == choices[-2][0]):
        raise ValueError("No unambiguous standard flagship. No fallback.")
    return choices[-1][1]


def local_catalogs(cli):
    proc = subprocess.run([cli, "debug", "models", "--bundled"], capture_output=True, timeout=30)
    if proc.returncode:
        raise ValueError("CLI cannot verify bundled models")
    result = {"cli": catalog(json.loads(proc.stdout)["models"], False)}
    cache = Path(os.getenv("CODEX_HOME") or Path.home()/".codex")/"models_cache.json"
    if cache.is_file():
        result["account_cache"] = catalog(json.loads(cache.read_bytes())["models"], False)
    return result


def resolve(a, report, read_catalog):
    automatic = a.model == "auto"
    report.setdefault("model_source", "auto" if automatic else "user")
    a.verified_model = None
    live = ((automatic or report["model_source"] == "default") and (a.run or a.check_usage)
            and a.quota_state == "unknown" and not unsafe_env())
    sources = local_catalogs(a.cli)
    if live:
        sources["model/list"] = catalog(read_catalog(a.cli), True)
    basis = list(sources)[-1]
    rows = sources[basis]
    report["checked_catalogs"] = list(sources)
    if automatic:
        a.model = select(rows)
    report.update(model=a.model, model_basis=basis)
    if a.model not in rows or not rows[a.model]["visible"]:
        raise ValueError("Requested model unavailable in local CLI or account catalog. No fallback.")
    # A newly released model can appear in the current CLI's catalog before
    # its bundled snapshot. Do not let stale absence pin a live recommendation.
    levels = rows[a.model]["levels"].copy()
    for name, entries in sources.items():
        row = entries.get(a.model)
        if not row:
            if a.model in KNOWN and not live:
                raise ValueError("Requested model unavailable in local CLI or account catalog. No fallback.")
            continue
        if not row["standard"]:
            raise ValueError("Model billing restrictions. No fallback.")
        if not row["visible"]:
            raise ValueError("Requested model hidden. No fallback.")
        levels.intersection_update(row["levels"])
    if live:
        a.verified_model = a.model
    return levels


def verified(a, read_catalog):
    if getattr(a, "verified_model", None) == a.model or a.model in KNOWN:
        return True
    # A pinned future model (including recovery) also needs current verification.
    rows = catalog(read_catalog(a.cli), True)
    if a.model not in rows or rank(a.model, rows) is None:
        return False
    if a.resolved_effort not in rows[a.model]["levels"]:
        raise ValueError("Requested effort unsupported for this model/CLI. No fallback.")
    a.verified_model = a.model
    return True
