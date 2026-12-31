"""scripts/deploy.sh, in a home of its own, with programs that stand for systemd, npm
and the others: nothing of this machine changes."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "deploy.sh"
NAME = "geneacine-essai"
# What each says, in bash. The service always runs, and its application answers, but for
# the versions that come after the one written in `only`. The browser starts, unless
# `stuck` is there, and what it misses is in `unseen`.
FAKES = {
    "systemctl": """echo "$*" >>"$HOME/systemctl.log"
[[ "$*" != *PID* ]] || echo 42
[[ "$*" != *" restart "*-navigateur.service || -f "$HOME/stuck" ]] ||
  touch "$GENEACINE_DATA/navigateur.json" """,
    "ss": "echo pid=42,",
    "sleep": "",
    "curl": """now="$(readlink "$HOME/.local/share/$NAME-app/current")"
[[ ! -f "$HOME/only" || "$(<"$HOME/only")" == "$now" ]] || exit 1
echo '{"password":true}'""",
    "loginctl": "echo yes",
    "journalctl": "",
    "tailscale": """echo '{"Self": {"DNSName": "essai.invalid."}}'""",
    "npm": 'mkdir -p "$2/node_modules"',
    "uv": """bin="${!#}/.venv/bin"
mkdir -p "$bin"
printf '#!/bin/sh\\ncat "$HOME/unseen" 2>/dev/null || true\\n' >"$bin/python"
chmod +x "$bin/python" """,
}


@pytest.fixture
def deploy(home, data, tmp_path, monkeypatch):
    """Put a new version in service; what is said, and the folders that are there."""
    root, fakes = tmp_path / "root", tmp_path / "fakes"
    fakes.mkdir()
    data.mkdir()
    for name, does in FAKES.items():
        (fakes / name).write_text(f"#!/usr/bin/env bash\n{does}\n")
        (fakes / name).chmod(0o755)
    for name in ("backend", "frontend", "demo/media", "scripts"):
        (root / name).mkdir(parents=True)
        (root / name / "kept").touch()
    shutil.copy(SCRIPT, root / "scripts")
    monkeypatch.setenv("PATH", f"{fakes}:/usr/bin:/bin")
    monkeypatch.setenv("NAME", NAME)
    # As when a hook of git runs the tests.
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Essai")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "essai@demo.invalid")

    def run(*command, code=0):
        done = subprocess.run(  # noqa: S603
            command, cwd=root, capture_output=True, text=True, timeout=60
        )
        assert done.returncode == code, done.stderr
        return done.stdout + done.stderr

    run("git", "init", "-q")

    def put(code=0):
        run("git", "add", ".")
        run("git", "commit", "-q", "--allow-empty", "-m", "Another version")
        said = run("scripts/deploy.sh", code=code)
        versions = home / ".local" / "share" / f"{NAME}-app"
        return said, versions

    return put


def test_a_timer_is_put_beside_the_application(deploy, home, tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("claude", "codex"):
        (tools / name).touch(0o755)
    monkeypatch.setenv("PATH", f"{os.environ['PATH']}:{tools}")
    said, versions = deploy()
    assert "claude" not in said and "codex" not in said
    units = home / ".config" / "systemd" / "user"
    service = (units / f"{NAME}-recherches.service").read_text().splitlines()
    (path,) = [line for line in service if line.startswith('Environment="PATH=')]
    assert f"{tools}:" in path
    current = versions / "current" / "backend"
    assert f"ExecStart={current}/.venv/bin/geneacine travailler" in service
    # An older version, that a failure brings back, is not asked what it cannot do.
    assert f"ConditionPathExists={current}/geneacine/working.py" in service
    assert (units / f"{NAME}-recherches.timer").exists()
    log = (home / "systemctl.log").read_text()
    assert f"enable -q --now {NAME}-recherches.timer" in log
    # Neither started nor stopped here: one that is running goes on.
    assert f"{NAME}-recherches.service" not in log


def test_a_model_that_is_not_installed_is_told(deploy):
    said, _ = deploy()
    assert "Il manque pour les recherches : claude codex" in said
    assert "En service" in said


def systemd(home, name):
    """What was asked about it, since the last time."""
    log = home / "systemctl.log"
    said = [line for line in log.read_text().splitlines() if name in line]
    log.write_text("")
    return [line.removeprefix("--user ") for line in said]


BROWSER = f"{NAME}-navigateur.service"
STARTED = [
    f"reset-failed {BROWSER}",
    f"enable -q {BROWSER}",
    f"restart {BROWSER}",
]


def test_the_browser_is_a_service_apart(deploy, home):
    said, versions = deploy()
    assert "navigateur" not in said
    assert systemd(home, BROWSER) == STARTED
    unit = home / ".config" / "systemd" / "user" / BROWSER
    lines = unit.read_text().splitlines()
    current = versions / "current" / "backend"
    python = f"{current}/.venv/bin/python -I"
    assert f"ExecStart={python} -m geneacine.browser" in lines
    assert f"ConditionPathExists={current}/geneacine/browser.py" in lines
    # Left there, the searches would be offered a browser that does not answer.
    forgets = "/usr/bin/rm -f ${GENEACINE_DATA}/navigateur.json"
    assert f"ExecStopPost={forgets}" in lines
    assert "RestrictAddressFamilies=AF_UNIX AF_INET AF_NETLINK" in lines
    assert "NoNewPrivileges=yes" in lines and "MemoryMax=1G" in lines
    # Its box is made of them.
    assert not any(line.startswith("RestrictNamespaces") for line in lines)


def test_without_chrome_the_rest_is_in_service(deploy, home):
    deploy()
    systemd(home, BROWSER)
    (home / "unseen").write_text("il manque Google Chrome")
    said, _ = deploy()
    assert "n'ont pas de navigateur : il manque Google Chrome." in said
    assert "En service" in said
    # The one that was there would start again and again.
    assert systemd(home, BROWSER) == [f"disable -q --now {BROWSER}"]


def test_a_browser_that_does_not_start_is_told(deploy, home):
    (home / "stuck").touch()
    said, _ = deploy()
    assert f"il ne démarre pas, voir « systemctl --user status {NAME}-nav" in said
    assert "En service" in said


def test_a_version_that_does_not_answer_leaves_the_browser_alone(deploy, home):
    _, versions = deploy()
    first = os.readlink(versions / "current")
    (home / "only").write_text(first)
    systemd(home, BROWSER)
    said, _ = deploy(code=1)
    assert f"retour à {first}, qui répond" in said
    assert os.readlink(versions / "current") == first
    assert systemd(home, BROWSER) == []


def test_the_version_that_searches_is_not_removed(deploy):
    _, versions = deploy()
    first = (versions / "current").resolve()
    python = f"{first}/backend/.venv/bin/python"
    search = subprocess.Popen([python, "300"], executable="/bin/sleep")  # noqa: S603
    with search:
        try:
            for _ in range(3):
                deploy()
            assert first.exists()
        finally:
            search.kill()
    deploy()
    assert not first.exists()
    assert len([one for one in versions.iterdir() if not one.is_symlink()]) == 3
