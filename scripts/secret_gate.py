"""Pre-commit gate for this PUBLIC repo: every pushed commit is published at once.

Blocks a commit (or, with `--range A...B`, a branch) that
  * ADDS a line that looks like a secret (vendor key shapes, or a secret-named
    key assigned a long non-placeholder value), or
  * adds/changes a binary file under tests/data/ or user-files/ that is not
    listed in scripts/secret_gate_binaries.txt.

Binary-looking blobs are never skipped silently: UTF-16 text is decoded and
scanned like text; other binaries are scanned as raw bytes for the vendor
key shapes. The gate fails CLOSED: any error exits non-zero.

`secret-gate: allow` on a line silences only the generic assigned-secret
rule for that line. Real vendor key shapes are always blocked.
Install: see README, "Secret gate".
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

GUARDED_DIRS = ("tests/data/", "user-files/")  # compared case-insensitively
ALLOWLIST_FILE = Path(__file__).with_name("secret_gate_binaries.txt")
ALLOW_MARKER = "secret-gate: allow"
MAX_LINE = 8192  # longer lines get no generic scan, only vendor patterns + a review flag

# Vendor shapes: linear patterns (literal prefix, then one greedy class).
VENDOR_PATTERNS = [
    ("anthropic-key", r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    ("openai-key", r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}"),
    ("github-token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("aws-access-key", r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("slack-token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("google-api-key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("private-key-block", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,200}+\.eyJ[A-Za-z0-9_\-]{10,8192}+\.[A-Za-z0-9_\-]{10,1024}+"),  # possessive + bounded: linear
]
VENDOR_TEXT = [(n, re.compile(p)) for n, p in VENDOR_PATTERNS]
VENDOR_BYTES = [(n, re.compile(p.encode())) for n, p in VENDOR_PATTERNS]

KEYWORD = re.compile(r"(?i)token|secret|passw|api[_-]?key|auth(?!or(?!iz))")  # linear; `author` is not a credential
NAME_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-")
VALUE_STOP = frozenset(" \t\r\n\"'`,;")
PLACEHOLDER_MARKS = ("xxx", "changeme", "example")
MAX_KEYWORDS_PER_LINE = 50
MAX_SCAN_BYTES = 8 * 1024 * 1024  # per blob; the rest of a bigger file is not scanned
BEARER = re.compile(r"\b(?:Bearer|Basic)[ \t]+([^\s\"'`,;]{20,})")
URL_CREDENTIALS = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]{1,20}://[^\s/:@\"']{1,64}:([^\s/@\"']{8,512})@")
WEAK_PASSWORDS = ("password", "passwd", "changeme", "example", "xxx")
MAX_NAME, MAX_VALUE = 128, 512  # bound every scan step, long lines included
CODE_CHARS = frozenset("()[]{}")  # `_token(authorization)` is code, not a credential


def _git(*args: str) -> bytes:
    done = subprocess.run(["git", *args], capture_output=True, check=True, timeout=60)
    return done.stdout


def _identifier_like(value: str) -> bool:
    """`sb-abc-auth-token`, `AUTH_TOKEN_KEY`, `self.cfg.api_key`: a NAME, not a secret.

    Two or more purely alphabetic segments split on - _ . ; a random token
    mixes digits into its segments or has no separators.
    """
    segments = [seg for seg in re.split(r"[-_.]", value) if seg]
    return len(segments) >= 2 and all(seg.isalpha() for seg in segments)


def _placeholder(value: str) -> bool:
    low = value.lower()
    return (not value or value[0] in "<%$" or value.startswith(("${", "$(", "{{"))
            or any(mark in low for mark in PLACEHOLDER_MARKS))


def generic_hits(line: str) -> list[str]:
    """Secret-named key followed by `:` or `=` and a long, non-placeholder value.

    Hand-rolled linear scan (no nested quantifiers): each keyword hit expands
    to the key's end, then reads one value. Handles `"KEY": "v"`, `KEY=v`,
    `key: v`.
    """
    for match in BEARER.finditer(line):
        if not _placeholder(match.group(1)) and not _identifier_like(match.group(1)):
            return ["assigned-secret (Bearer/Basic credential)"]
    for match in URL_CREDENTIALS.finditer(line):  # runs before, and regardless of, the `://` skip below
        password = match.group(1)
        if not _placeholder(password) and password.lower() not in WEAK_PASSWORDS:
            return ["url-with-credentials"]
    for count, match in enumerate(KEYWORD.finditer(line)):
        if count >= MAX_KEYWORDS_PER_LINE:
            break
        i = match.end()
        stop = min(len(line), i + MAX_NAME)
        while i < stop and line[i] in NAME_CHARS:
            i += 1
        if i < len(line) and line[i] in "\"'":
            i += 1
        while i < len(line) and line[i] in " \t":
            i += 1
        if i >= len(line) or line[i] not in ":=" or line[i + 1:i + 2] == "=":
            continue
        i += 1
        while i < len(line) and line[i] in " \t":
            i += 1
        if i < len(line) and line[i] in "\"'`":
            i += 1
        j, stop = i, min(len(line), i + MAX_VALUE)
        while j < stop and line[j] not in VALUE_STOP:
            j += 1
        value = line[i:j]
        if (len(value) >= 20 and not _placeholder(value) and not _identifier_like(value)
                and "://" not in value and not CODE_CHARS.intersection(value)):
            return ["assigned-secret"]
    return []


def scan_line(line: str) -> list[str]:
    names = [n for n, p in VENDOR_TEXT if p.search(line)]  # never silenced
    if ALLOW_MARKER in line:
        return names
    hits = generic_hits(line)  # bounded per keyword, so safe on long lines too
    if not hits and len(line) > MAX_LINE:
        many = sum(1 for _ in zip(KEYWORD.finditer(line), range(MAX_KEYWORDS_PER_LINE + 1)))
        if many > MAX_KEYWORDS_PER_LINE:
            hits = ["overlong-line-with-many-key-words, review by hand"]
    return names + hits


def scan_text(path: str, lines) -> list[str]:
    found, budget = [], MAX_SCAN_BYTES
    for line in lines:
        budget -= len(line) + 1
        if budget < 0:
            break
        found += [f"{path}: looks like a secret ({name})" for name in scan_line(line)]
    return found


def added_lines(diff: str) -> list[str]:
    """Added lines of ONE file's `-U0` diff. State machine: nothing before the
    first `@@` is content, so a content line like `++ x` (shown as `+++ x`)
    can never be mistaken for a file header."""
    out, in_hunk = [], False
    for line in diff.split("\n"):
        if line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            out.append(line[1:].rstrip("\r"))
    return out


def utf16_text(blob: bytes) -> str | None:
    """Decode UTF-16 (BOM, or NUL-interleaved ASCII-ish text); else None."""
    if blob[:2] == b"\xff\xfe":
        return blob[2:].decode("utf-16-le", "replace")
    if blob[:2] == b"\xfe\xff":
        return blob[2:].decode("utf-16-be", "replace")
    head = blob[:4096]
    half = len(head) // 2
    if half < 8:
        return None
    odd_nuls = head[1::2].count(0)
    even_nuls = head[0::2].count(0)
    if odd_nuls > 0.3 * half and even_nuls < 0.05 * half:
        return blob.decode("utf-16-le", "replace")
    if even_nuls > 0.3 * half and odd_nuls < 0.05 * half:
        return blob.decode("utf-16-be", "replace")
    return None


def load_allowlist() -> set[str]:
    text = ALLOWLIST_FILE.read_text(encoding="utf-8")
    return {ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")}


def scan_blob(path: str, blob: bytes, diff_args: list[str], allowlist: set[str]) -> list[str]:
    guarded = path.lower().startswith(GUARDED_DIRS)
    if b"\0" not in blob[:8000]:  # text: scan ADDED lines only
        diff = _git("diff", *diff_args, "--no-color", "--no-renames", "--text", "-U0", "--", path)
        return scan_text(path, added_lines(diff.decode("utf-8", "replace")))
    decoded = utf16_text(blob)
    if decoded is not None:  # UTF-16 text that git calls binary: scan all of it
        return scan_text(path, decoded.splitlines())
    if guarded and path not in allowlist:
        return [f"{path}: binary file in a guarded directory is not in secret_gate_binaries.txt"]
    # the allowlist only lifts the block above; allowlisted binaries still get the key-shape scan
    return [f"{path}: looks like a secret ({n}, in binary data)"
            for n, p in VENDOR_BYTES if p.search(blob[:MAX_SCAN_BYTES])]


def check(diff_args: list[str]) -> list[str]:
    raw = _git("diff", *diff_args, "--no-renames", "--diff-filter=AM", "--raw", "--no-abbrev", "-z")
    parts = raw.decode("utf-8", "surrogateescape").split("\0")
    allowlist = load_allowlist()
    findings: list[str] = []
    for meta, path in zip(parts[0::2], parts[1::2]):
        new_sha = meta.lstrip(":").split()[3]
        findings += scan_blob(path, _git("cat-file", "blob", new_sha), diff_args, allowlist)
    return findings


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 1:
            diff_args = ["--cached"]
        elif len(argv) == 3 and argv[1] == "--range" and argv[2].strip() and not argv[2].startswith("-"):
            diff_args = [argv[2]]
        else:
            print("usage: secret_gate.py [--range A...B]", file=sys.stderr)
            return 2
        findings = check(diff_args)
    except Exception as exc:  # noqa: BLE001 - fail closed on ANY error
        print(f"secret-gate: ERROR, commit blocked ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    if findings:
        print("secret-gate: commit blocked:", file=sys.stderr)
        for finding in findings:
            print(f"  - {finding}", file=sys.stderr)
        print("Remove it. A deliberate fake non-vendor line may carry `secret-gate: allow`.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
