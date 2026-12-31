"""The way out of the browser: where it leads, and where it never does."""

import asyncio
import socket

import pytest

from geneacine import relay

PUBLIC = "93.184.216.34"


@pytest.fixture
def names(monkeypatch):
    """What each name answers. No test asks the real ones."""
    known = {}

    def answer(site, port, *_, **__):
        if site not in known:
            raise socket.gaierror
        kind = (socket.AF_INET, socket.SOCK_STREAM, 6, "")
        return [(*kind, (one, port)) for one in known[site]]

    monkeypatch.setattr(socket, "getaddrinfo", answer)
    return known


echoes = []


def ask(head, asked=("site.invalid",)):
    """What the relay answers to this, and what comes back through it."""

    async def one():
        async def echo(reader, writer):
            writer.write(await reader.readexactly(4))
            writer.close()

        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]
            async with relay.relaying(door, asked):
                there = await asyncio.start_server(echo, "127.0.0.1", 0)
                echoes.append(there.sockets[0].getsockname())
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                writer.write(head + b"\r\n\r\n" + b"ping")
                try:
                    said = await asyncio.wait_for(reader.read(), 5)
                except ConnectionResetError:
                    said = b""
                writer.close()
                there.close()
                return said

    echoes.clear()
    return asyncio.run(one())


def test_a_public_site_that_a_page_asked_for_is_reached(monkeypatch):
    async def find(site):
        assert site == "site.invalid"
        return echoes[0]

    monkeypatch.setattr(relay, "find", find)
    said = ask(b"CONNECT Site.invalid:443 HTTP/1.1\r\nHost: site.invalid:443")
    assert said == b"HTTP/1.1 200 OK\r\n\r\nping"


@pytest.mark.parametrize(
    "head",
    [
        b"GET http://site.invalid/ HTTP/1.1",
        b"POST https://site.invalid/ HTTP/1.1",
        b"CONNECT site.invalid:80 HTTP/1.1",
        b"CONNECT site.invalid:8443 HTTP/1.1",
        b"CONNECT site.invalid HTTP/1.1",
        b"CONNECT [::1]:443 HTTP/1.1",
        b"CONNECT 127.0.0.1:443 HTTP/1.1",
        b"CONNECT other.invalid:443 HTTP/1.1",
        # What Chrome asks for on its own.
        b"CONNECT clients2.google.com:443 HTTP/1.1",
        b"CONNECT accounts.google.com:443 HTTP/1.1",
        b"\0\xff",
        b"x" * 2**17,
    ],
)
def test_the_rest_is_not_even_looked_for(monkeypatch, head):
    async def find(site):
        looked.append(site)
        return echoes[0]

    looked = []
    monkeypatch.setattr(relay, "find", find)
    assert not ask(head).startswith(b"HTTP/1.1 200")
    assert not looked


CLOSED = {
    "this machine": "127.0.0.1",
    "this machine, said otherwise": "0.0.0.0",  # noqa: S104
    "the private network": "100.64.0.1",
    "the end of the private network": "100.127.255.254",
    "Docker": "172.17.0.1",
    "the end of Docker": "172.31.255.254",
    "what a host tells its machines": "169.254.169.254",
    "a house": "192.168.1.1",
    "a company": "10.0.0.1",
    "everybody at once": "224.0.0.1",
}


@pytest.mark.parametrize("address", CLOSED.values(), ids=CLOSED.keys())
def test_a_name_that_leads_here_is_refused(names, monkeypatch, address):
    monkeypatch.setattr(relay, "is_ours", lambda one: False)
    names["site.invalid"] = [address]
    with pytest.raises(relay.Closed):
        asyncio.run(relay.find("site.invalid"))
    names["site.invalid"] = [PUBLIC, address]
    with pytest.raises(relay.Closed):
        asyncio.run(relay.find("site.invalid"))
    said = ask(b"CONNECT site.invalid:443 HTTP/1.1")
    assert said == b"HTTP/1.1 403 Forbidden\r\n\r\n"


def test_the_address_that_was_looked_at_is_the_one_reached(names, monkeypatch):
    monkeypatch.setattr(relay, "is_ours", lambda one: False)
    names["site.invalid"] = [PUBLIC]
    assert asyncio.run(relay.find("site.invalid")) == (PUBLIC, 443)


def test_the_public_address_of_this_machine_is_refused(names, monkeypatch):
    names["site.invalid"] = ["127.0.0.1"]
    monkeypatch.setattr(relay, "is_public", lambda one: True)
    with pytest.raises(relay.Closed):
        asyncio.run(relay.find("site.invalid"))


def test_a_name_that_nobody_knows_is_refused(names):
    said = ask(b"CONNECT site.invalid:443 HTTP/1.1")
    assert said == b"HTTP/1.1 403 Forbidden\r\n\r\n"


def test_a_site_that_stops_reading_keeps_nothing_open(monkeypatch):
    """What was still to be sent to it goes away with the page."""

    async def one():
        over = asyncio.Event()

        async def deaf(reader, writer):
            await over.wait()
            writer.close()

        there = await asyncio.start_server(deaf, "127.0.0.1", 0, limit=1)
        address = there.sockets[0].getsockname()

        async def find(site):
            return address

        opened = []
        connect = asyncio.open_connection

        async def seen(*given, **more):
            reader, writer = await connect(*given, **more)
            opened.append(writer)
            return reader, writer

        monkeypatch.setattr(relay, "find", find)
        with socket.create_server(("127.0.0.1", 0)) as door:
            port = door.getsockname()[1]
            async with relay.relaying(door, ("site.invalid",)):
                reader, writer = await connect("127.0.0.1", port)
                monkeypatch.setattr(asyncio, "open_connection", seen)
                writer.write(b"CONNECT site.invalid:443 HTTP/1.1\r\n\r\n")
                await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
                writer.write(b"x" * 2**25)
                await asyncio.sleep(0.5)
                assert opened[0].transport.get_write_buffer_size()
                writer.transport.abort()
        try:
            async with asyncio.timeout(3):
                await opened[0].wait_closed()
        except ConnectionError:
            pass
        finally:
            over.set()
            there.close()
        assert not opened[0].transport.get_write_buffer_size()

    asyncio.run(one())
