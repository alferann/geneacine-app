"""How Claude and Codex are started, with what, and how each end is told.

What the two programs say in these tests is what the real ones said, when they were
given a service that refuses: Claude Code 2.1.358 and Codex 0.180.0.
"""

import base64
import json
import os
import select
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from geneacine import agents
from geneacine.agents import End, ask_claude, ask_codex, desk_of, show_claude

SHAPE = {"type": "object"}
LIMIT = "You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to"
LIMIT += " purchase more credits or try again at {}."


@pytest.fixture(autouse=True)
def beside(fakes):
    """Never the real ones."""


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def claude(work, data, **more):
    return ask_claude("Les règles", "La question", work, desk_of(data, 7), **more)


def codex(work, *images):
    return ask_codex("La question", images, SHAPE, work)


def shown(work, **more):
    image = work / "1.jpg"
    image.write_bytes(b"an image")
    return show_claude("Les règles", image, SHAPE, work, **more)


def told(home, name="claude"):
    return json.loads((home / f"{name}.log").read_text())


def is_alive(pid):
    try:
        said = Path("/proc", str(pid), "stat").read_text()
    except OSError:
        return False
    return said.rpartition(")")[2].split()[0] != "Z"


# What they are given


def test_claude_has_the_web_and_the_desk_and_nothing_else(home, plan, work, data):
    assert claude(work, data).how == End.DONE
    log = told(home)
    given = log["options"]
    assert given["--tools"] == "WebSearch,WebFetch"
    assert set(given["--allowedTools"]) == {
        "WebSearch",
        "WebFetch",
        *(
            f"mcp__geneacine__{name}"
            for name in (
                "chercher lire lieux journal piece ouvrir agir garder proposer"
            ).split()
        ),
    }
    assert "WebFetch(domain:127.0.0.1)" in given["--disallowedTools"]
    assert given["--permission-mode"] == "dontAsk"
    # Neither the settings, the servers, the skills nor the sessions of the user.
    for option in (
        "--restricted",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
    ):
        assert given[option], option
    assert given["--system-prompt"] == "Les règles" and log["asked"] == "La question"
    assert (log["cwd"], given["--model"]) == (str(work), "opus")


def test_claude_has_no_tool_to_read_an_image(home, plan, work):
    plan(read={"answer": {"a": 1}})
    ended = shown(work)
    assert (ended.how, ended.said) == (End.DONE, {"a": 1})
    log = told(home)
    given = log["options"]
    assert given["--tools"] == "" and json.loads(given["--json-schema"]) == SHAPE
    assert [json.loads(one) for one in given["--mcp-config"]] == [{"mcpServers": {}}]
    assert "--allowedTools" not in given
    for option in ("--restricted", "--strict-mcp-config", "--no-session-persistence"):
        assert given[option], option
    # The rules are not beside what the image says, and nothing else is told.
    assert given["--system-prompt"] == "Les règles" and log["cwd"] == str(work)
    asked = json.loads(log["asked"])["message"]
    (image,) = asked["content"]
    assert (asked["role"], image["type"]) == ("user", "image")
    assert base64.b64decode(image["source"]["data"]) == b"an image"


def test_what_claude_says_of_an_image_has_its_shape_or_is_nothing(plan, work):
    plan(read={})
    assert shown(work).how == End.UNREADABLE
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}
    refused = {"type": "result", "is_error": True, "api_error_status": 429}
    plan(read={"says": [limit, refused], "code": 1})
    assert shown(work).how == End.QUOTA
    plan(read={"sleeps": 60})
    began = time.monotonic()
    assert shown(work, stop=lambda: True).how == End.STOPPED
    assert time.monotonic() - began < 30


def test_codex_has_no_tool(home, plan, work):
    plan(answer={"a": 1})
    image = work / "1.jpg"
    image.write_bytes(b"an image")
    ended = codex(work, image)
    assert (ended.how, ended.said) == (End.DONE, {"a": 1})
    log = told(home, "codex")
    given = log["options"]
    assert (log["command"], given["--sandbox"]) == ("exec", ["read-only"])
    assert given["--web-search"] == ["disabled"] and given["--no-subagents"]
    # The one that runs all the others comes first.
    for tool in (
        "code_mode_host",
        "shell_tool",
        "unified_exec",
        "view_image",
        "multi_agent",
        "apps",
        "plugins",
        "hooks",
    ):
        assert tool in given["--disable"], tool
    assert given["--ignore-user-config"] and given["--ephemeral"]
    assert "project_doc_max_bytes=0" in given["--config"]
    assert log["shape"] == SHAPE and len(log["images"]) == 1
    assert (log["asked"], given["--model"]) == ("La question", ["gpt-6.3-astra"])


def test_they_are_told_nothing_of_what_we_know(home, plan, work, data, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("GENEACINE_HOSTS", "secret")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "secret")
    plan(answer={})
    claude(work, data)
    codex(work)
    for name in ("claude", "codex"):
        env = told(home, name)["env"]
        assert "secret" not in env.values()
        ours = {"HOME", "PATH", "LANG", "TZ", "LC_CTYPE", "MAX_MCP_OUTPUT_TOKENS"}
        ours |= {"CLAUDE_CODE_DISABLE_CLAUDE_MDS", "DISABLE_AUTOUPDATER"}
        assert env.keys() <= ours | {"XDG_CACHE_HOME"}, name
        # Claude Code writes there what our tools refused, names included.
        assert Path(env["XDG_CACHE_HOME"]).is_relative_to(work)


def test_the_models_are_settings_of_the_server(home, plan, work, data, monkeypatch):
    monkeypatch.setenv("GENEACINE_CLAUDE", "sonnet")
    monkeypatch.setenv("GENEACINE_CODEX", "gpt-7")
    plan(answer={})
    claude(work, data)
    codex(work)
    assert told(home)["options"]["--model"] == "sonnet"
    assert told(home, "codex")["options"]["--model"] == ["gpt-7"]


# How it ended


def test_a_program_that_is_not_there_is_absent(work, data, monkeypatch):
    monkeypatch.setenv("PATH", "/nowhere")
    assert claude(work, data).how == End.ABSENT
    assert codex(work).how == End.ABSENT


REFUSED = {"type": "result", "is_error": True}
RESETS = 1798419600


@pytest.mark.parametrize(
    ("says", "code", "how", "until"),
    [
        (
            [
                {
                    "type": "rate_limit_event",
                    "rate_limit_info": {"status": "rejected", "resetsAt": RESETS},
                },
                REFUSED | {"api_error_status": 429, "result": "You've hit your limit"},
            ],
            1,
            End.QUOTA,
            datetime.fromtimestamp(RESETS, UTC),
        ),
        ([REFUSED | {"api_error_status": 429}], 1, End.QUOTA, None),
        (
            [REFUSED | {"result": "Not logged in · Please run /login"}],
            1,
            End.ABSENT,
            None,
        ),
        ([REFUSED | {"api_error_status": 401}], 1, End.ABSENT, None),
        ([REFUSED | {"api_error_status": 529}], 1, End.FAILED, None),
        ([], 1, End.FAILED, None),
        ([], 0, End.FAILED, None),
    ],
)
def test_the_end_of_claude_has_a_name(plan, work, data, says, code, how, until):
    plan(says=says, code=code)
    ended = claude(work, data)
    assert (ended.how, ended.until) == (how, until)


def test_a_limit_that_only_comes_near_is_not_reached(plan, work, data):
    limit = {"status": "allowed_warning", "resetsAt": RESETS}
    done = {"type": "result", "is_error": False, "result": "ok"}
    plan(says=[{"type": "rate_limit_event", "rate_limit_info": limit}, done])
    assert claude(work, data).how == End.DONE


def failed(message):
    wrong = {"type": "error", "message": message}
    return [
        {"type": "turn.started"},
        wrong,
        {"type": "turn.failed", "error": {"message": message}},
    ]


@pytest.mark.parametrize(
    ("said", "how", "until"),
    [
        (
            {"events": failed(LIMIT.format("Dec 30th, 2099 6:54 AM"))},
            End.QUOTA,
            datetime(2099, 12, 30, 6, 54, tzinfo=UTC),
        ),
        ({"events": failed("You’ve hit your usage limit.")}, End.QUOTA, None),
        ({"events": failed("unexpected status 401 Unauthorized")}, End.ABSENT, None),
        ({"complains": "Error: Not logged in. Run `codex login`"}, End.ABSENT, None),
        ({"complains": "error: unknown feature flag"}, End.FAILED, None),
        ({"events": failed("stream disconnected")}, End.FAILED, None),
    ],
)
def test_the_end_of_codex_has_a_name(plan, work, said, how, until):
    plan(code=1, **said)
    ended = codex(work)
    assert (ended.how, ended.until) == (how, until)


def test_an_hour_alone_is_one_of_today():
    today = datetime(2026, 12, 27, 23, 24, tzinfo=UTC)
    read = agents._read_hour
    assert read(LIMIT.format("11:34 PM"), today) == today.replace(minute=34)
    assert read(LIMIT.format("Dec 1st, 2026 12:05 AM"), today) == datetime(
        2026, 12, 1, 0, 5, tzinfo=UTC
    )
    assert read(LIMIT.format("Foo 99th, 2026 12:05 AM"), today) is None


@pytest.mark.parametrize("words", ["not json", "", None])
def test_an_answer_that_is_not_one_is_unreadable(plan, work, words):
    message = {"type": "agent_message", "text": words}
    said = [{"type": "item.completed", "item": message}] if words is not None else []
    plan(events=[*said, {"type": "turn.completed"}])
    assert codex(work).how == End.UNREADABLE


# Stopping them


def test_what_it_says_just_before_it_ends_is_heard(plan, work, monkeypatch):
    """All of it said, and over, between the wait and the look at whether it is."""
    plan(answer={"a": 1})
    waits, wait = [], select.select

    def late(*given):
        if waits:
            return wait(*given)
        waits.append(given)
        os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOWAIT)
        return [], [], []

    monkeypatch.setattr(agents.select, "select", late)
    assert codex(work).how == End.DONE


def test_too_long_a_call_is_ended(plan, work, data, monkeypatch):
    monkeypatch.setattr(agents, "LONGEST", 1)
    plan(sleeps=60)
    began = time.monotonic()
    assert claude(work, data).how == End.LATE
    assert time.monotonic() - began < 10


def test_a_call_is_stopped_when_asked(plan, work, data):
    plan(sleeps=60)
    began = time.monotonic()
    stop = lambda: time.monotonic() - began > 0.5  # noqa: E731
    assert claude(work, data, stop=stop).how == End.STOPPED
    assert time.monotonic() - began < 10


def test_an_answer_without_end_is_given_up(plan, work, data, monkeypatch):
    plan(floods=True)
    monkeypatch.setattr(agents, "LONGEST_LINE", 2**20)
    assert claude(work, data).how == End.UNREADABLE
    monkeypatch.setattr(agents, "LONGEST_LINE", 2**30)
    monkeypatch.setattr(agents, "MOST_SAID", 2**20)
    assert claude(work, data).how == End.UNREADABLE


@pytest.mark.parametrize("sleeps", [0, 60])
def test_what_it_leaves_behind_is_ended_too(
    plan, work, data, tmp_path, monkeypatch, sleeps
):
    """Even out of its session, with the pipes of its answer still open."""
    monkeypatch.setattr(agents, "LONGEST", 3)
    left = tmp_path / "pid"
    plan(leaves=str(left), sleeps=sleeps)
    began = time.monotonic()
    assert claude(work, data).how == (End.LATE if sleeps else End.DONE)
    assert time.monotonic() - began < 10
    assert not is_alive(int(left.read_text()))


def test_what_was_there_before_is_left_alone(plan, work, data):
    import subprocess

    with subprocess.Popen(["/bin/sleep", "60"]) as other:
        try:
            assert claude(work, data).how == End.DONE
            assert other.poll() is None
        finally:
            other.kill()
