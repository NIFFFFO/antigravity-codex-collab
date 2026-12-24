"""Filter local-only fields and high-confidence sensitive strings from dispatcher output.

This is a last-line filter for structured reports. It does not certify that a
free-form response has been anonymized. Only dispatch pre-reviewed inputs.
"""
from pathlib import Path
import re

MASK = "[本机已隐藏敏感内容]"
# Normalize snake_case, kebab-case, and camelCase to the same key.
_PRIVATE_KEYS = {
    "cli", "clipath", "project", "projectpath", "root", "worktree", "cwd", "home", "homedir",
    "user", "username", "account", "accountid", "email", "fullname", "conversationid",
    "ticket", "ticketpath", "ticketfile", "task", "taskfile", "prompt", "goal", "context",
    "checks", "messages", "body", "payload", "stdin", "stdout", "stderr", "raw", "rawreply",
    "checkpointpath", "resumecheckpoint", "auth", "credentials", "credential", "cookie",
    "password", "passwd", "apikey", "openaiapikey", "codexapikey", "authorization", "token",
    "secret", "clientsecret", "accesstoken", "refreshtoken", "idtoken", "privatekey", "sessionid",
    "ratelimits", "ratelimitsbylimitid", "credits",
}
_SENSITIVE = re.compile(
    r"(?i)(?:"
    r"[a-z]:[\\/]|(?:^|[^\w.])/(?!/)[^\s/]|\\\\[^\\\s]+\\|file:(?:\\|/)|"
    r"(?:^|[^\w.])(?:~|%userprofile%|\$env:userprofile|\$home|users|home)[\\/]|"
    r"\b(?:[a-z0-9-]+://)[^\s/@]+:[^\s/@]+@|"
    r"\b(?:[\w.+-]+@[\w.-]+\.[a-z]{2,})\b|"
    r"(?:\+?86[- ]?)?(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dx](?!\d)|"
    r"-----BEGIN [^\r\n]*PRIVATE KEY-----|"
    r"\b(?:sk-[\w-]{12,}|gh[pousr]_\w{12,}|github_pat_[\w-]{12,}|AKIA[A-Z0-9]{16})|"
    r"\beyJ[\w-]+\.[\w-]+\.[\w-]+|\b(?:bearer|basic)\s+[a-z0-9+._/=-]{6,}|"
    r"(?:api[_-]?key|password|passwd|secret|token|authorization|cookie|username|private[_-]?key)"
    r"""[\s"'\\]*[:=]\s*\S|"""
    r"""["'](?:goal|context|checks|prompt|credentials|messages)["']\s*:"""
    r")"
)
_LOCAL_NAME = Path.home().name
_LOCAL_USER = (re.compile(r"(?<![\w])" + re.escape(_LOCAL_NAME) + r"(?![\w])", re.IGNORECASE)
               if len(_LOCAL_NAME) > 2 else None)
_DIGEST = re.compile(r"[a-fA-F0-9]{7,128}")


def _safe_text(value):
    # Preserve technical hashes and commit IDs even with long numeric substrings.
    if _DIGEST.fullmatch(value) and len(value) in (7, 8, 12, 32, 40, 64, 128):
        return value
    if _SENSITIVE.search(value) or (_LOCAL_USER and _LOCAL_USER.search(value)):
        return MASK
    return value


def public(report):
    """Return a new JSON-compatible object, filtering nested keys and values."""
    if isinstance(report, dict):
        clean = {}
        for key, value in report.items():
            if not isinstance(key, str) or _safe_text(key) == MASK:
                continue
            normalized = re.sub("[^a-z0-9]", "", key.casefold())
            if normalized in _PRIVATE_KEYS or normalized.endswith(
                    ("apikey", "password", "passwd", "secret", "token", "credential", "credentials", "privatekey")):
                continue
            clean[key] = public(value)
        return clean
    if isinstance(report, (list, tuple)):
        return [public(item) for item in report]
    if isinstance(report, str):
        return _safe_text(report)
    if report is None or type(report) in (bool, int, float):
        return report
    return MASK
