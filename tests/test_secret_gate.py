"""scripts/secret_gate.py against FAKE secrets in a throwaway repo (never the real .git)."""

import subprocess
import sys
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parents[1] / "scripts" / "secret_gate.py"
IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def git(repo, *args):
    subprocess.run(["git", *IDENT, *args], cwd=repo, check=True, capture_output=True, timeout=60)


def run_gate(repo, *extra):
    return subprocess.run([sys.executable, str(GATE), *extra], cwd=repo, capture_output=True,
                          text=True, timeout=60)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    return tmp_path


def stage(repo, rel, data):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    git(repo, "add", rel)


def test_clean_commit_passes(repo):
    stage(repo, "a.py", "x = 1\n")
    assert run_gate(repo).returncode == 0


@pytest.mark.parametrize("line", [
    "key = 'sk-ant-" + "A1b2C3d4E5f6G7h8I9j0K1l2'",
    "t = 'ghp_" + "a" * 36 + "'",
    "aws = AKIA" + "ABCDEFGHIJKLMNOP",
    "api_key = \"" + "Zy9x" * 8 + "\"",
    "-----BEGIN RSA PRIVATE" + " KEY-----",
])
def test_secret_shaped_line_blocks(repo, line):
    stage(repo, "a.py", line + "\n")
    done = run_gate(repo)
    assert done.returncode == 1 and "a.py" in done.stderr


def test_allow_marker_lets_a_fake_through(repo):
    stage(repo, "a.py", "t = 'ghp_" + "a" * 36 + "'  # secret-gate: allow\n")
    assert run_gate(repo).returncode == 0


def test_new_binary_in_guarded_dir_blocks_but_elsewhere_passes(repo):
    stage(repo, "docs/img.bin", b"\x00\x01\x02")
    assert run_gate(repo).returncode == 0
    stage(repo, "tests/data/customer.xlsx", b"PK\x00\x01\x02")
    done = run_gate(repo)
    assert done.returncode == 1 and "tests/data/customer.xlsx" in done.stderr


def test_existing_binary_modified_is_not_blocked(repo):
    stage(repo, "tests/data/old.bin", b"\x00\x01")
    git(repo, "commit", "-q", "-m", "seed")
    stage(repo, "tests/data/old.bin", b"\x00\x02")
    assert run_gate(repo).returncode == 0


def test_fails_closed_when_git_errors(tmp_path):
    done = run_gate(tmp_path)  # not a git repo
    assert done.returncode == 2 and "commit blocked" in done.stderr
