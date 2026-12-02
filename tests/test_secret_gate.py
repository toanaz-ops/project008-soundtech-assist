"""scripts/secret_gate.py against FAKE secrets in a throwaway repo (never the real .git)."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parents[1] / "scripts" / "secret_gate.py"
IDENT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
RANDOM36 = "Zq8Lm2Vx9Rt4Bn7Kc1Hd5Wp3Yf6Jg0Ua8SeN"  # fake, 36 chars
assert len(RANDOM36) == 36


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


def blocked(repo):
    done = run_gate(repo)
    return done.returncode == 1, done.stderr


def test_clean_commit_passes(repo):
    stage(repo, "a.py", "x = 1\n")
    assert run_gate(repo).returncode == 0


@pytest.mark.parametrize("line", [
    "key = 'sk-ant-" + "A1b2C3d4E5f6G7h8I9j0K1l2'",
    "t = 'ghp_" + "a" * 36 + "'",
    "aws = AKIA" + "ABCDEFGHIJKLMNOP",
    "-----BEGIN RSA PRIVATE" + " KEY-----",
    f'  "ANTHROPIC_AUTH_TOKEN": "{RANDOM36}",',      # JSON, quote before colon
    f"PRJ012_TOKEN={RANDOM36}",                       # .env, unquoted
    f"api_key: {RANDOM36}",                           # YAML, unquoted
    f'password = "{RANDOM36}"',
])
def test_secret_shaped_line_blocks(repo, line):
    stage(repo, "a.txt", line + "\n")
    is_blocked, err = blocked(repo)
    assert is_blocked and "a.txt" in err


@pytest.mark.parametrize("line", [
    "api_key: <your key here>",
    "TOKEN=${PRJ012_TOKEN}",
    f"token: {'x' * 30}",
    "secret = changeme-changeme-changeme",
    "password: example-password-value-1",
    'TOKEN_KEY = "sb-abcdefghijklmnop-auth-token"',   # storage key NAME (this repo's shape)
    "token = _token(authorization_header_value)",
    '"author": "someone-with-a-long-name"',
    "token:",
])
def test_names_and_placeholders_do_not_block(repo, line):
    stage(repo, "a.py", line + "\n")
    assert run_gate(repo).returncode == 0


def test_allow_marker_silences_generic_but_never_vendor(repo):
    stage(repo, "a.txt", f"api_key: {RANDOM36}  # secret-gate: allow\n")
    assert run_gate(repo).returncode == 0
    stage(repo, "b.txt", "t = 'ghp_" + "a" * 36 + "'  # secret-gate: allow\n")
    is_blocked, err = blocked(repo)
    assert is_blocked and "b.txt" in err and "a.txt" not in err


def test_plus_plus_line_is_not_read_as_a_file_header(repo):
    stage(repo, "a.txt", "++ b/other\n++ t = 'ghp_" + "a" * 36 + "'\n")
    is_blocked, err = blocked(repo)
    assert is_blocked and "a.txt" in err


def test_utf16_file_is_decoded_and_scanned(repo):
    stage(repo, "a.txt", ("t = 'ghp_" + "a" * 36 + "'\n").encode("utf-16"))  # BOM
    assert blocked(repo)[0]
    stage(repo, "b.txt", f"PRJ012_TOKEN={RANDOM36}\n".encode("utf-16-le"))   # no BOM
    is_blocked, err = blocked(repo)
    assert is_blocked and "b.txt" in err


def test_other_binary_is_raw_scanned_for_vendor_shapes(repo):
    stage(repo, "blob.bin", b"\x00\x01\x02" * 50 + b"ghp_" + b"a" * 36 + b"\x00")
    is_blocked, err = blocked(repo)
    assert is_blocked and "blob.bin" in err
    git(repo, "rm", "-q", "--cached", "blob.bin")
    stage(repo, "ok.bin", b"\x00\x01\x02" * 50)
    assert run_gate(repo).returncode == 0


def test_guarded_binaries_blocked_case_insensitively_except_allowlist(repo):
    stage(repo, "docs/img.bin", b"\x00\x01\x02")
    assert run_gate(repo).returncode == 0
    for rel in ("tests/data/customer.xlsx", "Tests/Data/x.xlsx", "USER-FILES/y.pdf"):
        stage(repo, rel, b"PK\x00\x01\x02")
        is_blocked, err = blocked(repo)
        assert is_blocked and rel in err
        git(repo, "rm", "-q", "--cached", rel)


def test_allowlisted_binary_may_change_but_modified_other_is_blocked(repo):
    listed = [ln for ln in (GATE.with_name("secret_gate_binaries.txt")).read_text(encoding="utf-8").splitlines()
              if ln and not ln.startswith("#")]
    assert listed
    stage(repo, listed[0], b"PK\x00\x01")
    assert run_gate(repo).returncode == 0
    git(repo, "commit", "-q", "-m", "seed")
    stage(repo, listed[0], b"PK\x00\x02")
    assert run_gate(repo).returncode == 0
    stage(repo, "tests/data/other.xlsx", b"PK\x00\x01")
    git(repo, "commit", "-q", "-m", "seed2")
    stage(repo, "tests/data/other.xlsx", b"PK\x00\x02")
    assert blocked(repo)[0]


@pytest.mark.parametrize("unit", ["token-", "token=", "a" * 5 + " secret:", 'api_key:"'])
def test_pathological_100kb_line_is_fast(repo, unit):
    stage(repo, "a.txt", unit * (100_000 // len(unit)) + "\n")
    start = time.monotonic()
    run_gate(repo)
    assert time.monotonic() - start < 2.0


def test_fails_closed_when_git_errors(tmp_path):
    done = run_gate(tmp_path)  # not a git repo
    assert done.returncode == 2 and "commit blocked" in done.stderr


@pytest.mark.parametrize("line", [
    f'"Authorization": "Bearer {RANDOM36}"',
    f'curl -H "Authorization: Bearer {RANDOM36}" https://host.invalid/x',
    f'headers = {{"x": "Basic {RANDOM36}"}}',
    "DATABASE_URL=postgresql://postgres:" + RANDOM36[:16] + "@db.invalid:5432/postgres",
    "AUTH_URL=https://admin:" + RANDOM36[:12] + "@host.invalid/x",
])
def test_bearer_and_url_credentials_block(repo, line):
    stage(repo, "a.txt", line + "\n")
    assert blocked(repo)[0]


@pytest.mark.parametrize("line", [
    'curl -H "Authorization: Bearer <your-token-here>"',
    'curl -H "Authorization: Bearer $PRJ012_TOKEN_VALUE_HERE"',
    "DATABASE_URL=postgresql://user:<password>@db.invalid/postgres",
    "DATABASE_URL=postgresql://user:${DB_PASSWORD}@db.invalid/postgres",
    "DATABASE_URL=postgresql://user:password@localhost/db",
    "see https://example.com/some/very/long/path/that-is-fine for details",
])
def test_placeholder_bearer_and_urls_pass(repo, line):
    stage(repo, "a.txt", line + "\n")
    assert run_gate(repo).returncode == 0


def test_allowlisted_binary_still_gets_key_shape_scan(repo):
    listed = [ln for ln in GATE.with_name("secret_gate_binaries.txt").read_text(encoding="utf-8").splitlines()
              if ln and not ln.startswith("#")][0]
    stage(repo, listed, b"\x00\x02\x03" * 20 + b"ghp_" + b"a" * 36)
    is_blocked, err = blocked(repo)
    assert is_blocked and listed in err


def test_gitattributes_minus_diff_cannot_hide_hunks(repo):
    stage(repo, ".gitattributes", "*.txt -diff\n")
    stage(repo, "a.txt", "t = 'ghp_" + "a" * 36 + "'\n")
    assert blocked(repo)[0]


def test_one_megabyte_jwt_shaped_line_is_fast(repo):
    stage(repo, "a.txt", "eyJ-" * 262_144 + "\n")
    start = time.monotonic()
    run_gate(repo)
    assert time.monotonic() - start < 3.0


@pytest.mark.parametrize("args", [["--range"], ["--range", ""], ["--range", "a", "b"], ["--bogus"], ["x"]])
def test_bad_arguments_exit_2_not_cached_fallback(repo, args):
    stage(repo, "a.py", "x = 1\n")
    done = run_gate(repo, *args)
    assert done.returncode == 2 and "usage" in done.stderr


def test_jwt_shape_still_blocked(repo):
    stage(repo, "a.txt", "x = eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiJmYWtlLXVzZXIifQ" + ".c2lnbmF0dXJlLWZha2U\n")
    assert blocked(repo)[0]
