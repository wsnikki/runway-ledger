"""The live page in a real browser, with no window: it loads, draws the first case, and the
two buttons change the verdict and change it back.

Playwright is not a dependency of this project. Without it, or without its browsers, these
tests are skipped and say so. To run them, outside this folder:

    python -m venv /tmp/pw && /tmp/pw/bin/pip install playwright pytest relate-db==1.3.0 PyYAML openpyxl
    /tmp/pw/bin/playwright install chromium webkit firefox
    /tmp/pw/bin/python -m pytest tests/test_web_page.py

    python -m tests.test_web_page --pictures docs/pictures     writes the four pictures of the README

The page is served from docs/demo by Python's own static server, as the README tells a reader to.
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import sys
import threading
import time
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent / "docs" / "demo"
BROWSERS = ("chromium", "webkit", "firefox")
WIDE = {"width": 1600, "height": 1000}


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


def serve(folder: Path):
    """A static server on a free local port. Returns (server, address)."""
    server = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d/" % server.server_address[1]


class Visit:
    """One page load, with everything the browser complained about and everything it fetched."""

    def __init__(self, browser, address: str) -> None:
        self.page = browser.new_page(viewport=WIDE)
        self.complaints = []
        self.fetched = {}
        self.page.on("console", lambda message: self.complaints.append(message.text)
                     if message.type in ("error", "warning") else None)
        self.page.on("pageerror", lambda error: self.complaints.append(str(error)))
        self.page.on("requestfailed", lambda request: self.complaints.append("failed: " + request.url))
        self.page.on("response", self._keep)
        started = time.time()
        self.page.goto(address)
        self.page.wait_for_selector("body[data-ready-ms]", timeout=90000)
        self.seconds = time.time() - started

    def _keep(self, response) -> None:
        try:
            self.fetched[response.url.rsplit("/", 1)[-1] or "index.html"] = len(response.body())
        except Exception:  # a body the browser no longer holds
            pass

    def rules(self) -> str:
        return self.page.get_attribute("#verdict", "data-rules")

    def links(self) -> str:
        return self.page.get_attribute("#path", "data-links")

    def remove_first_sentence(self) -> None:
        self.page.click(".remove >> nth=0")
        self.page.wait_for_selector(".restore:not([disabled])", timeout=60000)

    def put_it_back(self) -> None:
        self.page.click(".restore")
        self.page.wait_for_function(
            "document.querySelectorAll('.restore').length === 0 && document.querySelector('.remove:not([disabled])')",
            timeout=60000)

    def open_case(self, role: str) -> None:
        name = self.page.inner_text("[data-case=%s] small" % role)
        self.page.click("[data-case=%s]" % role)
        self.page.wait_for_function("document.querySelector('#verdict h2').textContent.startsWith(%r)" % name)
        self.page.wait_for_timeout(200)


@pytest.fixture(scope="module")
def address():
    if not (DEMO / "data.json").exists():
        pytest.skip("docs/demo/data.json is not here; run `ledger export-web` first")
    server, where = serve(DEMO)
    yield where
    server.shutdown()


@pytest.fixture(scope="module")
def playwright():
    sync_api = pytest.importorskip(
        "playwright.sync_api", reason="Playwright is not installed; the page test needs it (see the top of this file)")
    with sync_api.sync_playwright() as started:
        yield started


@pytest.mark.parametrize("name", BROWSERS)
def test_the_page_loads_draws_the_first_case_and_the_buttons_change_the_verdict(playwright, address, name):
    try:
        browser = getattr(playwright, name).launch()
    except Exception as error:
        pytest.skip("%s is not installed for Playwright (%s)" % (name, str(error).splitlines()[0]))
    try:
        visit = Visit(browser, address)
        page = visit.page
        # The first case is drawn with no click: a finding, its sentence, and two kinds of link.
        assert "R1" in visit.rules().split()
        assert "RULED_OUT" in visit.links() and "FUNDS" in visit.links() and "MAY_FUND" not in visit.links()
        assert page.locator(".sentence q").count() >= 1
        assert page.locator("#wires path[data-link=RULED_OUT]").count() >= 1
        assert "same as the file" in page.inner_text("#status")
        assert "Named by the FAA grant file: 0" in page.inner_text("#headline")
        before = (visit.rules(), visit.links())

        visit.remove_first_sentence()
        assert "R1" not in visit.rules().split() and "R3" in visit.rules().split()
        assert "MAY_FUND" in visit.links()
        assert "rules ran again" in page.inner_text("#change")
        assert "CREATE (i)-[:RULED_OUT" in page.inner_text("#cypher")

        visit.put_it_back()
        assert (visit.rules(), visit.links()) == before

        page.select_option("#rule-pick", "R1")
        page.click("#run")
        page.wait_for_function("document.querySelector('#run-result').textContent.startsWith('R1')")
        assert " rows in " in page.inner_text("#run-result")

        visit.open_case("compare")
        assert "FUNDS" in visit.links() and "RULED_OUT" not in visit.links()
        assert visit.complaints == []
    finally:
        browser.close()


def pictures(folder: Path) -> None:
    """Write the four pictures, 1600 pixels wide, and print what was measured on the way."""
    from playwright.sync_api import sync_playwright

    server, where = serve(DEMO)
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as started:
        for name in BROWSERS:
            try:
                browser = getattr(started, name).launch()
            except Exception as error:
                print("%-8s not installed (%s)" % (name, str(error).splitlines()[0]))
                continue
            visit = Visit(browser, where)
            page = visit.page
            print("%-8s ready in %.1f s. %s" % (name, visit.seconds, page.inner_text("#status").replace("\n", " · ")))
            if name == "chromium":
                total = sum(visit.fetched.values())
                print("         fetched %d files, %.2f MB as served by this plain server (nothing is compressed): %s" % (
                    len(visit.fetched), total / 1e6,
                    ", ".join("%s %.2f MB" % (file, size / 1e6) for file, size in sorted(visit.fetched.items(), key=lambda kv: -kv[1])[:3])))
                page.screenshot(path=str(folder / "live-page-1-first-screen.png"))
                visit.remove_first_sentence()
                page.screenshot(path=str(folder / "live-page-2-sentence-removed.png"), full_page=True)
                visit.put_it_back()
                visit.open_case("compare")
                page.screenshot(path=str(folder / "live-page-3-certain-link.png"))
                visit.open_case("example")
                page.click("[data-rule=R3]")
                page.select_option("#rule-pick", "R3")
                page.click("#run")
                page.wait_for_function("document.querySelector('#run-result').textContent.startsWith('R3')")
                page.screenshot(path=str(folder / "live-page-4-rule-run-again.png"), full_page=True)
            if visit.complaints:
                print("         the browser complained: %s" % visit.complaints)
            browser.close()
    server.shutdown()


if __name__ == "__main__":
    pictures(Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == "--pictures" else DEMO.parent / "pictures")
