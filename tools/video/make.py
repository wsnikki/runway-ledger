"""Build the demo video from the live page, the two commands and the two READMEs.

One command, from the repository folder:

    <python with playwright and markdown> tools/video/make.py

It needs Playwright with its Chromium build and the package `markdown`, kept outside this
folder (neither is a dependency of the project), and `ffmpeg` on the PATH:

    python3 -m venv /tmp/pw
    /tmp/pw/bin/pip install playwright markdown
    /tmp/pw/bin/playwright install chromium

What it does: serves the repository on a free local port, opens docs/demo/ in headless
Chromium at 1280 by 620 (drawn at 1.5 times, so 1920 by 930), and records each shot from the
browser's own screen frames. The two commands are run for real with .venv/bin/ledger and their
output is shown on a plain terminal-style page. The captions are drawn in a band of 150 pixels
under the picture. No voice, no music.

Writes, in video/ (not committed): runway-ledger-demo.mp4 (H.264, 1920 by 1080),
captions.srt, contact-sheet.jpg. The frames and pages it works with go to video/build/.
"""

import asyncio
import base64
import functools
import html
import http.server
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import markdown
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "video"
WORK = OUT / "build"
FRAMES = WORK / "frames"
LEDGER = ROOT / ".venv" / "bin" / "ledger"

VIEW = {"width": 1280, "height": 620}
SCALE = 1.5
WIDTH, PICTURE, BAND = 1920, 930, 150
FPS = 30

# A pointer drawn on the page, since a headless browser draws none. It follows the real mouse
# events Playwright sends and shows a ring on each press. It changes nothing else.
POINTER = """
window.addEventListener('DOMContentLoaded', () => {
  const pointer = document.createElement('div');
  pointer.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;opacity:0;' +
    'width:24px;height:24px;transition:opacity .2s';
  pointer.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24"><path d="M3 2 L3 19 L7.5 14.8 L10.6 21.5 ' +
    'L13.4 20.3 L10.4 13.7 L16.5 13.5 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  document.documentElement.appendChild(pointer);
  document.addEventListener('mousemove', (event) => {
    pointer.style.opacity = '1';
    pointer.style.transform = 'translate(' + (event.clientX - 3) + 'px,' + (event.clientY - 2) + 'px)';
  }, true);
  document.addEventListener('mousedown', (event) => {
    const ring = document.createElement('div');
    ring.style.cssText = 'position:fixed;z-index:2147483646;pointer-events:none;border:3px solid #1f4e8c;' +
      'border-radius:50%;width:12px;height:12px;left:' + (event.clientX - 6) + 'px;top:' + (event.clientY - 6) + 'px;' +
      'transition:all .45s ease-out;opacity:.9';
    document.documentElement.appendChild(ring);
    requestAnimationFrame(() => requestAnimationFrame(() => {
      ring.style.cssText += ';width:44px;height:44px;left:' + (event.clientX - 22) + 'px;top:' +
        (event.clientY - 22) + 'px;opacity:0';
    }));
    setTimeout(() => ring.remove(), 600);
  }, true);
});
"""

PAGE_STYLE = """
body { margin: 0; background: #fff; color: #1f2328;
       font: 16px/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }
article { max-width: 980px; margin: 0 auto; padding: 32px 40px 400px; }
h1, h2 { border-bottom: 1px solid #d1d9e0; padding-bottom: .3em; }
h1 { font-size: 2em; margin: 0 0 16px; } h2 { font-size: 1.5em; margin: 24px 0 16px; }
h3 { font-size: 1.25em; margin: 24px 0 16px; }
a { color: #0969da; text-decoration: none; }
code { font: 85% ui-monospace, SFMono-Regular, Menlo, monospace; background: #eff1f3; padding: .2em .4em; border-radius: 6px; }
pre { background: #f6f8fa; padding: 16px; border-radius: 6px; overflow: auto; line-height: 1.45; }
pre code { background: none; padding: 0; font-size: 85%; }
table { border-collapse: collapse; margin: 0 0 16px; display: block; overflow: auto; }
th, td { border: 1px solid #d1d9e0; padding: 6px 13px; text-align: left; vertical-align: top; }
th { font-weight: 600; } tr:nth-child(2n) td { background: #f6f8fa; }
img { max-width: 100%; border: 1px solid #d1d9e0; }
"""

TERMINAL = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body { margin: 0; background: #16191d; }
pre { margin: 0; padding: 22px 28px 640px; color: #e6e9ee; white-space: pre-wrap; overflow-wrap: anywhere;
      font: 13.5px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace; }
.prompt { color: #7ee0a1; } .cursor { background: #e6e9ee; color: #16191d; }
</style></head><body><pre id="screen"><span class="prompt">$ </span><span class="cursor"> </span></pre><script>
const screen = document.getElementById('screen');
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
window.term = {
  async type(text, each) {
    const cursor = screen.querySelector('.cursor');
    for (const letter of text) { cursor.before(letter); await sleep(each); }
  },
  print(text) {
    screen.querySelector('.cursor').remove();
    screen.append('\\n');
    for (const line of text.split('\\n')) {
      const row = document.createElement('span'); row.className = 'line'; row.textContent = line + '\\n';
      screen.append(row);
    }
    const prompt = document.createElement('span'); prompt.className = 'prompt'; prompt.textContent = '$ ';
    const cursor = document.createElement('span'); cursor.className = 'cursor'; cursor.textContent = ' ';
    screen.append(prompt, cursor);
  },
  top(test) {
    const row = [...screen.querySelectorAll('.line')].find((one) => test(one.textContent));
    return row.getBoundingClientRect().top + window.scrollY;
  },
  cursorTop() { return screen.querySelector('.cursor').getBoundingClientRect().top + window.scrollY; },
};
</script></body></html>"""

CAPTION = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body { margin: 0; width: %dpx; height: %dpx; background: #000; overflow: hidden; }
div { box-sizing: border-box; height: 100%%; display: flex; align-items: center; justify-content: center;
      padding: 0 70px; text-align: center; color: #fff; font: 600 37px/1.3 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }
</style></head><body><div>%s</div></body></html>"""


def number(value):
    return "{:,}".format(value)


def run_ledger(*args):
    """Run one ledger command for real, in the repository folder, and return what it printed."""
    done = subprocess.run([str(LEDGER)] + list(args), cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        sys.exit("ledger %s failed:\n%s" % (" ".join(args), done.stderr))
    text = done.stdout.rstrip("\n")
    for private in (str(Path.home()), "/Users/"):
        if private in text:
            sys.exit("ledger %s printed a private path; it would be on screen" % " ".join(args))
    return text


def render_markdown(source, target):
    body = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
    base = "/" + source.parent.relative_to(ROOT).as_posix() + "/" if source.parent != ROOT else "/"
    target.write_text('<!doctype html><html><head><meta charset="utf-8"><base href="%s"><style>%s</style></head>'
                      "<body><article>%s</article></body></html>" % (base, PAGE_STYLE, body), encoding="utf-8")


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d/" % server.server_port


class Recorder:
    """The browser's own screen frames, each kept with the second it arrived, and the captions."""

    def __init__(self):
        self.frames = []      # (seconds on the film, path)
        self.captions = []    # (seconds on the film, text or None)
        self.offset = 0.0     # where the current shot starts on the film
        self.started = None
        self.session = None
        self.shots = []       # the length of each shot, in seconds

    def now(self):
        return self.offset + time.monotonic() - self.started

    async def start(self, page):
        self.session = await page.context.new_cdp_session(page)
        self.session.on("Page.screencastFrame", self._frame)
        self.started = time.monotonic()
        await self.session.send("Page.startScreencast", {
            "format": "jpeg", "quality": 92, "maxWidth": WIDTH, "maxHeight": PICTURE, "everyNthFrame": 1})

    def _frame(self, event):
        if self.started is None:
            return
        path = FRAMES / ("%06d.jpg" % len(self.frames))
        path.write_bytes(base64.b64decode(event["data"]))
        self.frames.append((self.now(), path))
        asyncio.ensure_future(self.session.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]}))

    async def stop(self):
        await self.session.send("Page.stopScreencast")
        end = self.now()
        self.started = None
        await self.session.detach()
        self.shots.append(end - self.offset)
        print("shot %d: %.1f s" % (len(self.shots), self.shots[-1]))
        self.offset = end

    def say(self, text):
        self.captions.append((self.now(), text))


async def glide(page, start, end, seconds):
    """Move the pointer from start to end in the given time, easing in and out."""
    began = time.monotonic()
    while True:
        share = min(1.0, (time.monotonic() - began) / seconds)
        ease = share * share * (3 - 2 * share)
        await page.mouse.move(start[0] + (end[0] - start[0]) * ease, start[1] + (end[1] - start[1]) * ease)
        if share >= 1.0:
            return end
        await asyncio.sleep(1 / 60)


async def middle(page, selector):
    box = await page.locator(selector).first.bounding_box()
    if not box:
        sys.exit("not on the page: " + selector)
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


async def wire_point(page, kind, share=0.5):
    """A point on the first drawn link of one kind, in the coordinates of the screen."""
    point = await page.evaluate("""([kind, share]) => {
        const line = document.querySelector('#wires path[data-link=' + kind + ']');
        const at = line.getPointAtLength(line.getTotalLength() * share);
        const box = document.getElementById('wires').getBoundingClientRect();
        return [box.left + at.x, box.top + at.y];
    }""", [kind, share])
    return tuple(point)


async def scroll_to(page, top, seconds=1.0):
    await page.evaluate("(top) => window.scrollTo({top, behavior: 'smooth'})", top)
    await asyncio.sleep(seconds)


async def expect_text(page, selector, *needles):
    """Stop the build if the page does not say what a caption is about to say."""
    text = await page.inner_text(selector)
    for needle in needles:
        if needle not in text:
            sys.exit("%s does not say %r; the captions would not be true. It says:\n%s" % (selector, needle, text))
    return text


async def record(address, numbers, why, check):
    rec = Recorder()
    head = numbers["headline"]
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        context = await browser.new_context(viewport=VIEW, device_scale_factor=SCALE)
        await context.add_init_script(POINTER)
        page = await context.new_page()
        await page.goto("about:blank")

        # Shot 1: the live page as it opens, and the top line.
        await rec.start(page)
        rec.say("Runway Ledger. Why is this runway flagged? The Relate graph engine runs inside this page.")
        await page.goto(address + "docs/demo/")
        await page.wait_for_selector("body[data-ready-ms]", timeout=90000)
        await expect_text(page, "#headline", number(head["work_items_for_runway_work"]),
                          number(head["named_by_the_award_record"]), head["share_named_by_the_award_record"])
        await asyncio.sleep(2.5)
        rec.say("%s federal grant lines pay for runway work, fiscal years 2024 to 2026. Counted on the full file."
                % number(head["work_items_for_runway_work"]))
        await asyncio.sleep(4.0)
        rec.say("The FAA grant file names the runway in %d of them. The award record on USAspending.gov names it in %s (%s)."
                % (head["named_by_the_faa_grant_file"], number(head["named_by_the_award_record"]),
                   head["share_named_by_the_award_record"]))
        await asyncio.sleep(5.0)
        await rec.stop()

        # Shot 2: one path, and the three kinds of link.
        await rec.start(page)
        await expect_text(page, ".node.this", "Runway 01/19", "FAIR", "POOR", "WDSPR CRACKING")
        await expect_text(page, "#columns", "Runway 09/27", "GOOD", "the main runway")
        await expect_text(page, ".sentence", "RUNWAY 09/27")
        await scroll_to(page, 255, 0.8)
        here = (640, 120)
        await page.mouse.move(*here)
        rec.say("Florence runway 01/19: last reported FAIR, FAIR, POOR, POOR on the FAA record. A grade, not a measurement.")
        here = await glide(page, here, await middle(page, ".node.this .readings"), 1.4)
        await asyncio.sleep(2.0)
        here = await glide(page, here, await middle(page, ".node.this .remark"), 0.8)
        await asyncio.sleep(1.0)
        rec.say("Three FAA grants here list the work \u201cRehabilitate Runway\u201d. The grant file never says which runway.")
        here = await glide(page, here, await middle(page, ".grant >> nth=0"), 1.2)
        await asyncio.sleep(2.8)
        rec.say("The award record of the same grant does: this sentence names RUNWAY 09/27, the main runway, last reported GOOD.")
        here = await glide(page, here, await middle(page, ".sentence mark"), 1.0)
        await asyncio.sleep(3.6)
        rec.say("Green: FUNDS. Certain, because a sentence names the runway. A rule in the graph made this link.")
        here = await glide(page, here, await wire_point(page, "FUNDS", 0.45), 1.5)
        await asyncio.sleep(2.6)
        rec.say("Crossed: RULED_OUT. The same sentence names another runway, so 01/19 is ruled out for this work item.")
        here = await glide(page, here, await wire_point(page, "RULED_OUT", 0.5), 1.5)
        await asyncio.sleep(3.0)
        await rec.stop()

        # Shot 3: remove one sentence; the verdict changes.
        await rec.start(page)
        rec.say("Now remove this one sentence from the graph. Only this one: the other two grants keep theirs.")
        here = await glide(page, here, await middle(page, ".remove >> nth=0"), 1.5)
        await asyncio.sleep(0.8)
        await page.mouse.down()
        await page.mouse.up()
        await page.wait_for_selector(".restore:not([disabled])", timeout=60000)
        change = await expect_text(page, "#change", "18 rules ran again", "became R3", "R1 6 to 5", "R3 7 to 8")
        rec.say("All 18 rules ran again in this browser. R1, money went to another runway, became R3: still unknown.")
        await scroll_to(page, 140, 0.7)
        here = await glide(page, here, await middle(page, "#change"), 1.0)
        await asyncio.sleep(3.6)
        rec.say("Two links are dashed now: candidates again. The file is not touched; the page works on a copy in memory.")
        await scroll_to(page, 255, 0.8)
        here = await glide(page, here, await wire_point(page, "MAY_FUND", 0.5), 1.4)
        await asyncio.sleep(2.6)
        await rec.stop()

        # Shot 4: the Cypher that ran, V1, put it back, one owner with two airports.
        await rec.start(page)
        ran = await page.evaluate("document.getElementById('ran').getBoundingClientRect().top + window.scrollY")
        await scroll_to(page, ran - 20, 1.0)
        await expect_text(page, "#cypher", "V5", "read from its Rule node in the graph")
        rec.say("What just ran: the Cypher of rule V5, read from its Rule node in the graph, and the time of each rule.")
        here = await glide(page, here, await middle(page, "#cypher"), 0.8)
        await asyncio.sleep(2.2)
        here = await glide(page, here, await middle(page, "#steps button:has-text('V1')"), 0.8)
        await page.mouse.down()
        await page.mouse.up()
        await expect_text(page, "#cypher", "V1", "read from its Rule node in the graph")
        rec.say("V1 ties a sentence to its work item. The deciding steps are Cypher kept in the graph: 18 rules.")
        await asyncio.sleep(3.0)
        await scroll_to(page, 255, 0.8)
        here = await glide(page, here, await middle(page, ".restore"), 0.8)
        rec.say("Put it back: the rules run again, and R1 returns.")
        await page.mouse.down()
        await page.mouse.up()
        await page.wait_for_function(
            "document.querySelectorAll('.restore').length === 0 && document.querySelector('.remove:not([disabled])')",
            timeout=60000)
        await expect_text(page, "#verdict", "R1 money went to another runway")
        await asyncio.sleep(1.2)
        await scroll_to(page, 0, 0.6)
        here = await glide(page, here, await middle(page, "[data-case=owner]"), 0.8)
        await page.mouse.down()
        await page.mouse.up()
        await page.wait_for_selector("body[data-view=owner]", timeout=60000)
        await expect_text(page, "#verdict", "STATE OF VERMONT", "CDA 02/20", "FSO 18/36", "MVL 01/19", "RUT", "VSF",
                          "12 walk(s) of 7 links")
        wires = json.loads(await page.get_attribute("#path", "data-wires"))
        inferred = sorted({runway for _, runway, _, basis in wires if basis == "only runway"})
        airports = await page.evaluate("""(keys) => keys.map((key) => {
            const node = [...document.querySelectorAll('[data-runway]')].find((one) => one.dataset.runway === key);
            return node.closest('.band').querySelector('.a').innerText;
        })""", inferred)
        if len(airports) != 2 or "FSO" not in airports[0] + airports[1] or "MVL" not in airports[0] + airports[1]:
            sys.exit("the links on the basis 'only runway' are not at FSO and MVL: %s" % airports)
        rec.say("One owner, two airports: State of Vermont. CDA 02/20 is last reported POOR, with no runway work funded.")
        await asyncio.sleep(0.8)
        await scroll_to(page, 230, 0.8)
        here = await glide(page, here, await middle(page, ".band[data-side=here] .node.this"), 1.0)
        await asyncio.sleep(1.4)
        rec.say("Runway money went to four of its other airports; at FSO and MVL that rests on \u201conly runway\u201d, "
                "an inference. The rule walked 12 paths of 7 links.")
        here = await glide(page, here, await middle(page, ".band[data-side=there] >> nth=0"), 1.2)
        await asyncio.sleep(3.6)
        await rec.stop()

        # Shot 5: the same answer from the file, in a terminal.
        terminal = WORK / "terminal.html"
        terminal.write_text(TERMINAL, encoding="utf-8")
        await page.goto(address + "video/build/terminal.html")
        await rec.start(page)
        rec.say("The same answer from the file runway-ledger.rl, on disk. One command, no server, no key.")
        await asyncio.sleep(0.6)
        await page.evaluate("([text, each]) => term.type(text, each)", ["ledger why FLO 01/19", 70])
        await asyncio.sleep(0.4)
        await page.evaluate("(text) => term.print(text)", why)
        await asyncio.sleep(4.6)
        rec.say("ledger check opens the store read-only, runs every rule again and compares with the store.")
        await scroll_to(page, await page.evaluate("term.cursorTop()") - 90, 0.9)
        await page.evaluate("([text, each]) => term.type(text, each)", ["ledger check", 70])
        await asyncio.sleep(0.6)
        await page.evaluate("(text) => term.print(text)", check)
        await asyncio.sleep(1.4)
        passed = await page.evaluate("term.top((line) => line.startsWith('Check passed.'))")
        await scroll_to(page, passed + 30 - VIEW["height"], 1.2)
        rec.say("Each of the twelve finding rules: the same as the store. Check passed.")
        await asyncio.sleep(5.0)
        await rec.stop()

        # Shot 6: what was measured with an agent, and what is not claimed.
        render_markdown(ROOT / "docs" / "agent" / "README.md", WORK / "agent.html")
        await page.goto(address + "video/build/agent.html")
        await rec.start(page)
        await expect_text(page, "article", "Two small measures", "20 of 21", "21 of 21", "23 of 30", "30 of 30",
                          "Neither gap is enough to claim the graph makes an agent more accurate")
        rec.say("For agents: ledger mcp, three read-only tools. Two small measures with one small model, "
                "claude-haiku-5-5, three runs each way.")
        top = await page.evaluate("""() => [...document.querySelectorAll('p')].find((p) =>
            p.textContent.startsWith('Two small measures')).getBoundingClientRect().top + window.scrollY""")
        await asyncio.sleep(1.0)
        await scroll_to(page, top - 330, 1.4)
        await asyncio.sleep(2.6)
        rec.say("Right: raw files 20 of 21 and 23 of 30 (one run stopped early), the tools 21 of 21 and 30 of 30. "
                "Too small a gap to claim accuracy.")
        await asyncio.sleep(4.6)
        rec.say("What is clear: with the tools the agent made under half the tool calls, in under half the time.")
        await asyncio.sleep(4.0)
        await rec.stop()

        # Shot 7: the README, where a judge goes next.
        render_markdown(ROOT / "README.md", WORK / "readme.html")
        await page.goto(address + "video/build/readme.html")
        await page.wait_for_load_state("load")
        await rec.start(page)
        rec.say("The repository README: what it does, the numbers, and how a judge runs it.")
        await asyncio.sleep(2.6)
        judges = await page.evaluate("""() => [...document.querySelectorAll('h2')].find((h) =>
            h.textContent === 'For judges').getBoundingClientRect().top + window.scrollY""")
        await scroll_to(page, judges - 20, 1.4)
        await asyncio.sleep(1.8)
        rec.say("Try it in 60 seconds: no key, no account, no Docker. The graph is in the repository.")
        trial = await page.evaluate("""() => [...document.querySelectorAll('h2')].find((h) =>
            h.textContent === 'Try it in 60 seconds').getBoundingClientRect().top + window.scrollY""")
        await scroll_to(page, trial - 20, 1.4)
        await asyncio.sleep(3.2)
        rec.say(None)
        await asyncio.sleep(0.5)
        await rec.stop()

        # The caption pictures, drawn by the same browser.
        band = await browser.new_page(viewport={"width": WIDTH, "height": BAND})
        texts = sorted({text for _, text in rec.captions if text})
        pictures = {None: WORK / "caption-none.png"}
        await band.set_content(CAPTION % (WIDTH, BAND, ""))
        await band.screenshot(path=str(pictures[None]))
        for index, text in enumerate(texts):
            pictures[text] = WORK / ("caption-%02d.png" % index)
            await band.set_content(CAPTION % (WIDTH, BAND, html.escape(text)))
            await band.screenshot(path=str(pictures[text]))
        await browser.close()
    return rec, pictures


def stamp(seconds):
    whole = int(seconds)
    return "%02d:%02d:%02d,%03d" % (whole // 3600, whole // 60 % 60, whole % 60, int(round((seconds - whole) * 1000)) % 1000)


def concat_list(path, items, end):
    """An ffmpeg concat list: each picture shown until the next one, the last until `end`."""
    lines = ["ffconcat version 1.0"]
    for index, (at, picture) in enumerate(items):
        until = items[index + 1][0] if index + 1 < len(items) else end
        lines += ["file '%s'" % picture.as_posix(), "duration %.4f" % max(until - at, 0.001)]
    lines.append("file '%s'" % items[-1][1].as_posix())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + list(args), check=True)


def assemble(rec, pictures):
    end = rec.offset
    frames = list(rec.frames)
    frames[0] = (0.0, frames[0][1])
    concat_list(WORK / "frames.txt", frames, end)
    captions = [(0.0, None)] + rec.captions
    concat_list(WORK / "captions.txt", [(at, pictures[text]) for at, text in captions], end)

    film = OUT / "runway-ledger-demo.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(WORK / "frames.txt"),
           "-f", "concat", "-safe", "0", "-i", str(WORK / "captions.txt"),
           "-filter_complex",
           "[0:v]fps=%d,scale=%d:%d:flags=lanczos,setsar=1[a];[1:v]fps=%d,scale=%d:%d,setsar=1[b];"
           "[a][b]vstack=inputs=2,format=yuv420p[v]" % (FPS, WIDTH, PICTURE, FPS, WIDTH, BAND),
           "-map", "[v]", "-t", "%.3f" % end, "-r", str(FPS),
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high", "-movflags", "+faststart",
           str(film))

    srt = []
    shown = [(at, text) for at, text in rec.captions]
    for index, (at, text) in enumerate(shown):
        if not text:
            continue
        until = shown[index + 1][0] if index + 1 < len(shown) else end
        srt.append("%d\n%s --> %s\n%s\n" % (len(srt) + 1, stamp(at), stamp(until), text))
    (OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")

    step = end / 16
    ffmpeg("-i", str(film), "-vf", "fps=1/%.4f,scale=480:-1,tile=4x4:padding=6:color=white" % step,
           "-frames:v", "1", "-q:v", "3", str(OUT / "contact-sheet.jpg"))
    return film, end


def main():
    if not LEDGER.exists():
        sys.exit("No .venv/bin/ledger here; install the project first (see the README).")
    if shutil.which("ffmpeg") is None:
        sys.exit("ffmpeg is not on the PATH.")
    shutil.rmtree(WORK, ignore_errors=True)
    FRAMES.mkdir(parents=True)
    numbers = json.loads((ROOT / "docs" / "demo" / "numbers.json").read_text(encoding="utf-8"))
    why = run_ledger("why", "FLO", "01/19")
    check = run_ledger("check")
    if not check.endswith("Check passed."):
        sys.exit("ledger check did not pass; the video would show it.")
    server, address = serve()
    try:
        rec, pictures = asyncio.run(record(address, numbers, why, check))
    finally:
        server.shutdown()
    film, seconds = assemble(rec, pictures)
    print("%s: %d:%02d, %d frames recorded" % (film.relative_to(ROOT), seconds // 60, math.floor(seconds % 60),
                                               len(rec.frames)))


if __name__ == "__main__":
    main()
