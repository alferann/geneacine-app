"""Claude and Codex: how each is started, with nothing but its own tools, and how it
ended.

Both run under the account of the user, and could do all that the user can. What holds
them is their options, tried for real with these versions: Claude Code 2.1.358 has the
web and the tools of desk.py, no terminal and no file, or no tool at all when it reads
an image; Codex 0.180.0 answers without any tool, because the part that runs all of them
is off.

What they leave behind them is stopped too. This is for a command that does one thing,
never for the web server: everything that starts meanwhile is taken for theirs.
"""

import base64
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from .confine import libc
from .desk import NAME, TOOLS

# In seconds, for one call.
LONGEST = 45 * 60
# How often to look whether somebody wants it to stop.
TICK = 0.5
# Of all that it says, and of one message: Claude repeats there the images it was shown.
MOST_SAID, LONGEST_LINE = 400 * 2**20, 32 * 2**20
# Of what it complains about, the end.
LAST_WORDS = 4000
SET_CHILD_SUBREAPER = 36
WEB = ("WebSearch", "WebFetch")
# Claude goes to the pages from this machine: not to what only this machine can reach.
CLOSED = ("localhost", "127.0.0.1", "*.localhost", "*.ts.net")
# With `code_mode_host` off, Codex refuses to run any tool. The others are the same
# doors, closed once more for a version that would run them another way.
OFF = (
    "code_mode_host shell_tool unified_exec view_image multi_agent apps plugins hooks"
    " goals image_generation browser_use computer_use sleep_tool"
).split()
# What it is told of this machine, and of the files that the user wrote for it.
UNSAID = (
    "include_environment_context=false",
    "include_permissions_instructions=false",
    "skills.include_instructions=false",
    "project_doc_max_bytes=0",
    "approval_policy=never",
)


class End(StrEnum):
    DONE = "done"
    QUOTA = "quota"  # nothing more before `until`, when the model says it
    ABSENT = "absent"  # not installed, or not signed in
    LATE = "late"
    STOPPED = "stopped"  # as it was asked to
    UNREADABLE = "unreadable"  # it answered, and not what was asked for
    FAILED = "failed"  # anything else: the network, the service, an unknown option
    WITHDRAWN = "withdrawn"  # what was asked must not leave any more


@dataclass(frozen=True)
class Ended:
    how: End
    said: object = None
    until: datetime | None = None


def never() -> bool:
    return False


# Starting them


def ask_claude(
    rules: str, asked: str, folder: Path, desk: dict, stop: Callable[[], bool] = never
) -> Ended:
    """Its last words. What it found was handed in at the desk."""
    tools = (*WEB, *(f"mcp__{NAME}__{tool}" for tool in TOOLS))
    options = [
        *("--tools", ",".join(WEB)),
        *("--allowedTools", *tools),
        *("--disallowedTools", *(f"WebFetch(domain:{one})" for one in CLOSED)),
    ]
    servers = {NAME: desk | {"alwaysLoad": True}}
    found = _start_claude(rules, asked, folder, servers, options, stop)
    return found if isinstance(found, Ended) else _end_claude(*found)


def show_claude(
    rules: str,
    shown: Path | str,
    shape: dict,
    folder: Path,
    stop: Callable[[], bool] = never,
) -> Ended:
    """What it says of an image or of a text, in this shape (a JSON Schema). It has no
    tool, no server and no file: the image is in what it is told."""
    if isinstance(shown, str):
        content = {"type": "text", "text": shown}
    else:
        data = base64.b64encode(shown.read_bytes()).decode()
        source = {"type": "base64", "media_type": "image/jpeg", "data": data}
        content = {"type": "image", "source": source}
    message = {"role": "user", "content": [content]}
    options = [
        *("--input-format", "stream-json", "--tools", ""),
        *("--json-schema", json.dumps(shape)),
    ]
    asked = json.dumps({"type": "user", "message": message}) + "\n"
    found = _start_claude(rules, asked, folder, {}, options, stop)
    if isinstance(found, Ended):
        return found
    ended = _end_claude(*found, "structured_output")
    # It answered, and not in this shape.
    if ended.how == End.DONE and ended.said is None:
        return Ended(End.UNREADABLE)
    return ended


def _start_claude(
    rules: str,
    asked: str,
    folder: Path,
    servers: dict,
    options: list[str],
    stop: Callable[[], bool],
) -> Ended | tuple[int, list[dict], str]:
    command = [
        *("claude", "--print", "--restricted", "--no-session-persistence"),
        *("--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": servers})),
        *("--permission-mode", "dontAsk", "--permission-prompts", "none"),
        *("--disable-slash-commands", "--no-chrome"),
        *("--model", os.environ.get("GENEACINE_CLAUDE") or "opus"),
        *("--output-format", "stream-json", "--verbose"),
        *("--system-prompt", rules, *options),
    ]
    more = {
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "DISABLE_AUTOUPDATER": "1",
        "MAX_MCP_OUTPUT_TOKENS": "200000",
    }
    return _run(command, asked, folder, more, ("result", "rate_limit_event"), stop)


def _end_claude(code: int, said: list[dict], _: str, answer: str = "result") -> Ended:
    result = next((one for one in said if one["type"] == "result"), None)
    if result is None:
        return Ended(End.FAILED)
    if code == 0 and not result.get("is_error"):
        return Ended(End.DONE, result.get(answer))
    limits = [one.get("rate_limit_info") or {} for one in said]
    refused = [one for one in limits if one.get("status") == "rejected"]
    if refused or result.get("api_error_status") == 429:
        until = refused[-1].get("resetsAt") if refused else None
        return Ended(End.QUOTA, until=until and datetime.fromtimestamp(until, UTC))
    out = result.get("api_error_status") in (401, 403)
    if out or "Not logged in" in str(result.get("result")):
        return Ended(End.ABSENT)
    return Ended(End.FAILED)


def ask_codex(
    asked: str,
    images: Sequence[Path],
    shape: dict,
    folder: Path,
    stop: Callable[[], bool] = never,
) -> Ended:
    """Its answer, in this shape (a JSON Schema)."""
    wanted = folder / "shape.json"
    wanted.write_text(json.dumps(shape))
    command = [
        *("codex", "exec", "--sandbox", "read-only", "--ephemeral"),
        *("--ignore-user-config", "--ignore-rules", "--strict-config"),
        *("--skip-git-repo-check", "--web-search", "disabled"),
        *("--no-subagents", "--no-read-memories"),
        *(part for one in OFF for part in ("--disable", one)),
        *(part for one in UNSAID for part in ("--config", one)),
        *("--model", os.environ.get("GENEACINE_CODEX") or "gpt-6.3-astra"),
        *("--effort", "medium", "--output-schema", str(wanted), "--json"),
        *(f"--image={image}" for image in images),
        "-",
    ]
    kinds = ("item.completed", "error", "turn.completed", "turn.failed")
    found = _run(command, asked, folder, {}, kinds, stop)
    return found if isinstance(found, Ended) else _end_codex(*found)


def _end_codex(code: int, said: list[dict], complaint: str) -> Ended:
    if code == 0 and said and said[-1]["type"] == "turn.completed":
        items = [one["item"] for one in said if one["type"] == "item.completed"]
        words = [one["text"] for one in items if one["type"] == "agent_message"]
        try:
            return Ended(End.DONE, json.loads(words[-1]))
        except (IndexError, ValueError):
            return Ended(End.UNREADABLE)
    wrong = [str(one.get("message") or one.get("error")) for one in said]
    wrong = " ".join([*wrong, complaint])
    if "hit your usage limit" in wrong:
        return Ended(End.QUOTA, until=_read_hour(wrong, datetime.now(UTC)))
    if re.search(r"Not logged in|401 Unauthorized|sign in again", wrong):
        return Ended(End.ABSENT)
    return Ended(End.FAILED)


def _read_hour(said: str, today: datetime) -> datetime | None:
    """ "try again at 11:34 PM", or "at Dec 30th, 2026 6:54 AM" when it is not today:
    in the time zone that it was started with."""
    found = re.search(
        r"try again at (?:(\w{3} \d+)\w\w, (\d{4}) )?(\d+:\d\d [AP]M)", said
    )
    if found is None:
        return None
    day, year, hour = found.groups()
    day = f"{day} {year}" if day else f"{today:%b %d %Y}"
    try:
        return datetime.strptime(f"{day} {hour} +0000", "%b %d %Y %I:%M %p %z")
    except ValueError:
        return None


# Running them


def _run(
    command: list[str],
    asked: str,
    folder: Path,
    more: dict[str, str],
    kinds: Collection[str],
    stop: Callable[[], bool],
) -> Ended | tuple[int, list[dict], str]:
    """Its exit code, its messages of these kinds, and the end of its complaints; or how
    it was ended."""
    program = shutil.which(command[0])
    if program is None:
        return Ended(End.ABSENT)
    # Nothing else of what we know: no token, no address of a session.
    ours = {name: os.environ[name] for name in ("HOME", "PATH") if name in os.environ}
    until = time.monotonic() + LONGEST
    with tempfile.TemporaryFile() as given, _alone():
        given.write(asked.encode(errors="replace"))
        given.seek(0)
        # A mark can have stopped the search while its documents were being drawn.
        if stop():
            return Ended(End.STOPPED)
        process = subprocess.Popen(  # noqa: S603
            [program, *command[1:]],
            stdin=given,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # What it notes of its tools goes with the folder.
            env=ours | {"LANG": "C.UTF-8", "TZ": "UTC"} | more | _cache(folder),
            cwd=folder,
            start_new_session=True,
        )
        with process.stdout as out, process.stderr as complaints:
            try:
                return _listen(process, out, complaints, kinds, until, stop)
            finally:
                process.kill()
                process.wait()


def _cache(folder: Path) -> dict[str, str]:
    return {"XDG_CACHE_HOME": str(folder / "cache")}


def _listen(process, out, complaints, kinds, until, stop) -> Ended | tuple:
    said, line, last, size = [], bytearray(), b"", 0
    pipes = [out.fileno(), complaints.fileno()]
    while pipes:
        if stop():
            return Ended(End.STOPPED)
        if time.monotonic() > until:
            return Ended(End.LATE)
        # Looked at first: its last words can come between the two.
        over = process.poll() is not None
        ready = select.select(pipes, [], [], TICK)[0]
        if not ready and over:
            # What it left behind it can hold them open for ever.
            break
        for pipe in ready:
            part = os.read(pipe, 2**16)
            size += len(part)
            if not part:
                pipes.remove(pipe)
            elif pipe != out.fileno():
                last = (last + part)[-LAST_WORDS:]
            else:
                *whole, rest = part.split(b"\n")
                for one in whole:
                    said += _hear(bytes(line + one), kinds)
                    line.clear()
                line += rest
        if size > MOST_SAID or len(line) > LONGEST_LINE:
            return Ended(End.UNREADABLE)
    said += _hear(bytes(line), kinds)
    while process.poll() is None:
        if stop():
            return Ended(End.STOPPED)
        if time.monotonic() > until:
            return Ended(End.LATE)
        time.sleep(TICK)
    return process.returncode, said, last.decode(errors="replace")


def _hear(line: bytes, kinds: Collection[str]) -> list[dict]:
    with suppress(ValueError, RecursionError):
        said = json.loads(line)
        if isinstance(said, dict) and said.get("type") in kinds:
            return [said]
    return []


@contextmanager
def _alone() -> Iterator[None]:
    """All that starts inside is over at the end, even what left its own parent: Linux
    then gives it to this process, and not to the first one of the machine."""
    before = {pid for pid, parent, _ in _processes() if parent == os.getpid()}
    libc.prctl(SET_CHILD_SUBREAPER, 1, 0, 0, 0)
    try:
        yield
    finally:
        while left := _left(before):
            for pid, state in left:
                with suppress(ProcessLookupError, ChildProcessError):
                    if state == "Z":
                        os.waitpid(pid, os.WNOHANG)
                    else:
                        os.kill(pid, signal.SIGKILL)
            time.sleep(0.01)
        libc.prctl(SET_CHILD_SUBREAPER, 0, 0, 0, 0)


def _left(before: set[int]) -> list[tuple[int, str]]:
    """What descends from this process, without those of `before`."""
    children: dict[int, list[tuple[int, str]]] = {}
    for pid, parent, state in _processes():
        children.setdefault(parent, []).append((pid, state))
    found, left = [], [os.getpid()]
    while left:
        for pid, state in children.get(left.pop(), ()):
            if pid not in before:
                found.append((pid, state))
                left.append(pid)
    return found


def _processes() -> Iterator[tuple[int, int, str]]:
    """Each with its parent and its state."""
    for name in os.listdir("/proc"):
        if name.isdigit():
            with suppress(OSError):
                # The name of a program can hold anything, even a parenthesis.
                said = Path("/proc", name, "stat").read_text(errors="replace")
                state, parent, *_ = said.rpartition(")")[2].split()
                yield int(name), int(parent), state


def desk_of(data: Path, line: int) -> dict:
    """How Claude starts the desk: with this tree, whatever it says itself."""
    kept = {"GENEACINE_DATA": str(data.resolve())}
    if media := os.environ.get("GENEACINE_MEDIA"):
        kept["GENEACINE_MEDIA"] = media
    command = {"command": sys.executable, "args": ["-I", "-m", "geneacine.desk"]}
    command["args"].append(str(line))
    return {"type": "stdio"} | command | {"env": kept}
