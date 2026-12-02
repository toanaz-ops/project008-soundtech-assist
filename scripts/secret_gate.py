"""Pre-commit gate for this PUBLIC repo: every pushed commit is published at once.

Blocks a commit when the staged diff
  * ADDS a line that looks like a secret (API key / token / private key), or
  * ADDS a binary file under tests/data/ or user-files/ (customer documents,
    vendor binaries).

Fails CLOSED: any error inside the gate (git missing, bad output, bug) exits
non-zero and the commit is blocked. Install: see README, "Secret gate".

A line that is a deliberate fake (a test fixture) carries the marker
`secret-gate: allow` on the same line.
"""

from __future__ import annotations

import re
import subprocess
import sys

BINARY_GUARDED_DIRS = ("tests/data/", "user-files/")
ALLOW_MARKER = "secret-gate: allow"

SECRET_PATTERNS = [
    ("anthropic-key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("private-key-block", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("assigned-secret", re.compile(
        r"""(?ix)\b[\w.-]*(?:api[_-]?key|secret|token|passw(?:or)?d)[\w.-]*\s*[:=]\s*
            ["'][A-Za-z0-9+/_\-=.]{24,}["']""")),
]


def _git(*args: str) -> bytes:
    done = subprocess.run(["git", *args], capture_output=True, check=True, timeout=60)
    return done.stdout


def scan_diff(diff: str) -> list[str]:
    """Findings for the ADDED lines of a unified diff (`-U0`)."""
    findings: list[str] = []
    path = "?"
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[4:].removeprefix("b/")
        elif line.startswith("+") and ALLOW_MARKER not in line:
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(f"{path}: looks like a secret ({name})")
    return findings


def guarded_binaries(numstat_z: bytes) -> list[str]:
    """Added binary files under a guarded dir, from `diff --numstat -z`."""
    findings: list[str] = []
    for record in numstat_z.decode("utf-8", "replace").split("\0"):
        if not record:
            continue
        added, _, rest = record.partition("\t")
        deleted, _, path = rest.partition("\t")
        if added == "-" and deleted == "-" and path.startswith(BINARY_GUARDED_DIRS):
            findings.append(f"{path}: new binary file in a guarded directory")
    return findings


def check(diff_args: list[str]) -> list[str]:
    base = ["diff", *diff_args, "--no-color", "--no-renames", "--diff-filter=AM"]
    diff = _git(*base, "-U0").decode("utf-8", "replace")
    added = _git("diff", *diff_args, "--no-renames", "--diff-filter=A", "--numstat", "-z")
    return scan_diff(diff) + guarded_binaries(added)


def main(argv: list[str]) -> int:
    try:
        # default: the staged diff; `--range A...B` scans a PR range instead
        diff_args = [argv[2]] if len(argv) == 3 and argv[1] == "--range" else ["--cached"]
        findings = check(diff_args)
    except Exception as exc:  # noqa: BLE001 - fail closed on ANY error
        print(f"secret-gate: ERROR, commit blocked ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    if findings:
        print("secret-gate: commit blocked:", file=sys.stderr)
        for finding in findings:
            print(f"  - {finding}", file=sys.stderr)
        print("Remove it, or mark a deliberate fake line with `secret-gate: allow`.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
