"""The live page in a real browser, with no window: it loads, draws the first case, the two
buttons change the verdict and change it back, the path of one owner is drawn, and the quoted
sentence with its button is on the first screen of a laptop and of a phone.

Playwright is not a dependency of this project. Without it, or without its browsers, these
tests are skipped and say so. To run them, with everything kept outside this folder:

    python3 -m venv /tmp/pw && /tmp/pw/bin/pip install playwright pytest relate-db==1.3.0 PyYAML openpyxl
    export PLAYWRIGHT_BROWSERS_PATH=/tmp/pw-browsers
    /tmp/pw/bin/playwright install chromium webkit firefox
    /tmp/pw/bin/python -m pytest tests/test_web_page.py

    /tmp/pw/bin/python -m tests.test_web_page --pictures docs/pictures     writes the four pictures again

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
# The screens the page must fit: two common laptop widths and a phone.
LAPTOP = {"width": 1280, "height": 720}
SCREENS = (("1280 px", LAPTOP), ("1366 px", {"width": 1366, "height": 768}), ("a phone", {"width": 390, "height": 844}))

# Where the first quoted sentence and its button are, and whether anything is wider than the screen.
FIRST_SCREEN = """() => {
  const box = (selector) => {
    const found = document.querySelector(selector).getBoundingClientRect();
    return { top: found.top, bottom: found.bottom, left: found.left, right: found.right };
  };
  return { width: window.innerWidth, height: window.innerHeight, page: document.scrollingElement.scrollWidth,
           path: document.querySelector('#path').scrollWidth - document.querySelector('#path').clientWidth,
           quote: box('.sentence q'), button: box('.sentence .remove') };
}"""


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

    def __init__(self, browser, address: str, screen=None) -> None:
        self.page = browser.new_page(viewport=screen or LAPTOP)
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


def launch(playwright, name: str):
    try:
        return getattr(playwright, name).launch()
    except Exception as error:
        pytest.skip("%s is not installed for Playwright (%s)" % (name, str(error).splitlines()[0]))


@pytest.mark.parametrize("name", BROWSERS)
def test_the_page_loads_draws_the_first_case_and_the_buttons_change_the_verdict(playwright, address, name):
    browser = launch(playwright, name)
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
        assert "Named by the award record on USAspending.gov" in page.inner_text("#headline")
        # Every finding rule is listed, also the two that are not about a runway.
        assert page.locator("#rules button").count() == 12
        assert page.get_attribute("#rules button[data-rule=R11]", "data-about") == "Airport"
        assert page.get_attribute("#rules button[data-rule=R12]", "data-about") == "Sponsor"
        # The page says how large the full graph is and what part of it the rules read.
        foot = page.inner_text("#foot")
        assert "private-use airfields" in foot and "The working set is the public-use part" in foot
        before = (visit.rules(), visit.links())

        visit.remove_first_sentence()
        assert "R1" not in visit.rules().split() and "R3" in visit.rules().split()
        assert "MAY_FUND" in visit.links()
        assert "rules ran again" in page.inner_text("#change")
        assert "CREATE (i)-[:RULED_OUT" in page.inner_text("#cypher")
        # The rule that ties a sentence to its work item ran again too, in the browser.
        page.click("#steps button:has-text('V1')")
        assert "CREATE (i)-[:EVIDENCED_BY" in page.inner_text("#cypher")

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


@pytest.mark.parametrize("name", BROWSERS)
def test_the_path_of_one_owner_is_one_click_away(playwright, address, name):
    """Rule R12 walks from a runway with nothing funded, up to its owner, and down to runway money
    at another airport of the same owner. The page draws that walk."""
    browser = launch(playwright, name)
    try:
        visit = Visit(browser, address)
        page = visit.page
        visit.open_case("owner")
        assert page.get_attribute("body", "data-view") == "owner"
        assert "R12" in visit.rules().split()
        assert page.locator("[data-owner]").count() == 1
        assert page.locator(".band[data-side=here]").count() >= 1 and page.locator(".band[data-side=there]").count() >= 1
        # No money link reaches the runway with nothing funded; certain links reach the others.
        assert visit.links() and set(visit.links().split()) == {"FUNDS"}
        assert page.locator("#wires path[data-link=OWNS]").count() >= 2
        assert page.locator("#wires path[data-link=FUNDS]").count() >= 1
        assert page.locator(".band[data-side=here] [data-item]").count() == 0
        # The walk itself is shown as Cypher, one path pattern.
        assert "MATCH p = (w1)<-[:HAS_RUNWAY]-(a1)<-[:OWNS]-(o)-[:OWNS]->(a2:Airport)" in page.inner_text("#cypher")
        # The rule lists it, and the list opens it again.
        page.click("#rules button[data-rule=R12]")
        page.wait_for_selector("#list button[data-open=owner]")
        visit.open_case("start")
        assert page.get_attribute("body", "data-view") == "runway"
        page.click("#list button[data-open=owner] >> nth=0")
        page.wait_for_selector("body[data-view=owner]")
        assert visit.complaints == []
    finally:
        browser.close()


@pytest.mark.parametrize("name", ("chromium", "webkit"))
@pytest.mark.parametrize("label, screen", SCREENS, ids=[label for label, _ in SCREENS])
def test_the_sentence_and_its_button_are_on_the_first_screen(playwright, address, name, label, screen):
    browser = launch(playwright, name)
    try:
        seen = Visit(browser, address, screen).page.evaluate(FIRST_SCREEN)
        assert (seen["width"], seen["height"]) == (screen["width"], screen["height"])
        # Nothing scrolls sideways: not the page, and not the panel that holds the path.
        assert seen["page"] <= seen["width"] and seen["path"] <= 0
        for part in ("quote", "button"):
            box = seen[part]
            assert 0 <= box["left"] and box["right"] <= seen["width"], "%s is cut off at the side on %s" % (part, label)
            assert 0 <= box["top"] and box["bottom"] <= seen["height"], "%s is below the first screen on %s" % (part, label)
    finally:
        browser.close()


def test_the_link_to_the_repository_leads_somewhere_here_and_once_published(playwright, address):
    browser = launch(playwright, "chromium")
    try:
        page = Visit(browser, address).page
        # Served from this folder there is no public address yet, so the link stays on the page.
        target = page.get_attribute("#repo", "href")
        assert target == "#foot" and page.locator(target).count() == 1
        assert "repository" in page.inner_text(target)
        # Published as a project page, the same script works out the address of the repository.
        worked_out = page.evaluate(
            "async (place) => (await import('./repo.js')).repositoryAddress(place)",
            {"hostname": "someone.github.io", "pathname": "/runway-ledger/demo/"})
        assert worked_out == "https://github.com/someone/runway-ledger"
        assert page.evaluate("async (place) => (await import('./repo.js')).repositoryAddress(place)",
                             {"hostname": "127.0.0.1", "pathname": "/"}) is None
    finally:
        browser.close()


def pictures(folder: Path) -> None:
    """Write the four pictures, 1280 pixels wide, and print what was measured on the way."""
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
                seen = page.evaluate(FIRST_SCREEN)
                print("         at %d x %d the first sentence ends at %d px down and its button at %d px" % (
                    seen["width"], seen["height"], seen["quote"]["bottom"], seen["button"]["bottom"]))
                page.screenshot(path=str(folder / "live-page-1-first-screen.png"))
                visit.remove_first_sentence()
                page.screenshot(path=str(folder / "live-page-2-sentence-removed.png"), full_page=True)
                visit.put_it_back()
                visit.open_case("compare")
                page.screenshot(path=str(folder / "live-page-3-certain-link.png"))
                visit.open_case("owner")
                # The path of one owner runs past the first screen, so this picture is taller: 1280 by 1100.
                page.set_viewport_size({"width": LAPTOP["width"], "height": 1100})
                page.wait_for_timeout(300)
                page.screenshot(path=str(folder / "live-page-4-one-owner-two-airports.png"))
            if visit.complaints:
                print("         the browser complained: %s" % visit.complaints)
            browser.close()
    server.shutdown()


if __name__ == "__main__":
    pictures(Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == "--pictures" else DEMO.parent / "pictures")
