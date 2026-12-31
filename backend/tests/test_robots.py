"""What a site asks of programs, as its robots.txt says it."""

import time

import pytest

from geneacine import chrome
from geneacine.robots import read_rules


def test_what_is_said_to_all_is_followed():
    rules = read_rules(
        "User-agent: autre\nDisallow: /\n\n"
        "User-agent: *  # all\nDisallow: /prive\nAllow: /prive/ouvert\n"
        "Disallow: /*?imprimer\nDisallow: /*.zip$\nDisallow:\nCrawl-delay: 10\n"
    )
    assert rules.delay == 10
    for path in ("/", "/ouvert", "/prive/ouvert/1", "/a.zip?b", "/robots.txt"):
        assert rules.allow(path), path
    for path in ("/prive", "/prive/1", "/a/b?imprimer=1", "/a/b.zip"):
        assert not rules.allow(path), path


def test_what_is_said_to_its_own_name_comes_first():
    said = "User-agent: *\nDisallow: /\n\nUser-agent: HeadlessChrome\n"
    assert read_rules(f"{said}Allow: /").allow("/a")
    said = "User-agent: *\nAllow: /\n\nUser-agent: autre\nUser-agent: HeadlessChrome\n"
    assert not read_rules(f"{said}Disallow: /").allow("/a")


def test_what_closes_to_claude_closes_too():
    """Many archives close to the AI by their names, and to nobody else."""
    said = "User-agent: *\nDisallow: /prive\n\nUser-agent: Claude-User\n"
    closed = read_rules(f"{said}Disallow: /registres\nCrawl-delay: 30\n")
    assert closed.delay == 30 and closed.allow("/aide")
    assert not closed.allow("/registres/1") and not closed.allow("/prive")
    # It opens nothing that is closed to all, and the training of a model is not this.
    assert not read_rules(f"{said}Allow: /").allow("/prive")
    assert read_rules("User-agent: ClaudeBot\nDisallow: /").allow("/a")


@pytest.mark.parametrize(
    ("said", "path"),
    [
        ("/été", "/%C3%A9t%C3%A9/1"),
        ("/%c3%a9t%C3%A9", "/été"),
        ("/a%7Eb", "/a~b"),
        ("/a%24", "/a$"),
        ("/a%2Ab", "/a*b"),
    ],
)
def test_a_path_can_be_written_in_several_ways(said, path):
    assert not read_rules(f"User-agent: *\nDisallow: {said}").allow(path)


@pytest.mark.parametrize(
    ("allowed", "closed"),
    [
        ("/vue%2A", "/vue/1"),
        ("/vue%24", "/vue"),
        ("/vue%2F1", "/vue/1"),
        ("/vue%3F1", "/vue?1"),
        ("/vue%252f1", "/vue%2f1"),
    ],
)
def test_an_encoded_character_is_not_an_operator_or_a_separator(allowed, closed):
    rules = read_rules(f"User-agent: *\nDisallow: /\nAllow: {allowed}")
    assert rules.allow(allowed.lower())
    assert not rules.allow(closed)


def test_a_broken_line_does_not_end_the_group():
    rules = read_rules("User-agent: *\nDisallow: /a\nUser-agent\nDisallow: /b")
    assert not rules.allow("/b")


@pytest.mark.parametrize("said", ["", "<html>rien</html>", "Disallow: /", "\0" * 99])
def test_what_says_nothing_closes_nothing(said):
    assert read_rules(said).allow("/a") and read_rules(said).delay == 0


@pytest.mark.parametrize(
    ("said", "delay"), [("nan", 0), ("-3", 0), ("beaucoup", 0), ("2.5", 2.5)]
)
def test_a_delay_is_a_number(said, delay):
    assert read_rules(f"User-agent: *\nCrawl-delay: {said}").delay == delay


def test_the_delay_between_two_pages():
    assert (chrome.SHORTEST_DELAY, chrome.LONGEST_DELAY) == (5, 120)


def test_a_trapped_one_is_read_quickly():
    rules = read_rules(f"User-agent: *\nDisallow: /{'*a' * 2000}b")
    started = time.monotonic()
    assert rules.allow("/" + "a" * 5000)
    assert time.monotonic() - started < 1
