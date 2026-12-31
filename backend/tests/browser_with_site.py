"""The browser of the searches, with invented sites: no test goes on the Internet.

    python -I browser_with_site.py PORT FINGERPRINT NAMES

Each name in `.invalid` is the site that listens on this port of this machine, with the
certificate of this fingerprint. All the others are refused. Each one that the relay
lets through to here is written in the file NAMES. The sites that ask for no delay are
not made to wait: test_browser.py looks at that one apart.
"""

import asyncio
import resource
import sys
from pathlib import Path

from geneacine import browser, chrome, relay
from geneacine.tree import data_folder


def lead_to(port, names):
    async def find(site):
        with Path(names).open("a") as file:
            print(site, file=file)
        if not site.endswith(".invalid"):
            raise relay.Closed
        return "127.0.0.1", port

    return find


if __name__ == "__main__":
    # Chrome reserves far more memory than it uses: conftest.py bounds the tests.
    most = resource.getrlimit(resource.RLIMIT_AS)[1]
    resource.setrlimit(resource.RLIMIT_AS, (most, most))
    relay.find = lead_to(int(sys.argv[1]), sys.argv[3])
    chrome.SHORTEST_DELAY = 0.05
    known = f"--ignore-certificate-errors-spki-list={sys.argv[2]}"
    browser.OPTIONS = (*browser.OPTIONS, known)
    asyncio.run(browser.Service(data_folder()).run())
