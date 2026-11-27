"""`ledger picture`: one static SVG of the evidence path of one runway. No extra packages.

The picture keeps the three states of a money link apart:
  FUNDS      a solid green line, to the runway the quoted sentence names
  MAY_FUND   a dashed orange line: a candidate, nothing settles it
  RULED_OUT  a grey line with a cross: the sentence names another runway
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from ledger import graph, paths
from ledger.why import NotFound, evidence, find

BOX_W, BOX_H = 224, 46
# owner and grants | airport and work items | runways and findings | readings and rules
COLUMNS = (24, 328, 632, 936)
ROW = 62
QUOTE_ROW = 20
MAX_GRANTS = 5
MAX_ITEMS = 4

GRADE_FILL = {
    "EXCELLENT": "#C8E6C9", "GOOD": "#DCEDC8", "FAIR": "#FFF9C4", "POOR": "#FFCC80", "FAILED": "#EF9A9A",
}
STYLE = {
    "Sponsor": ("#EDE7F6", "#7E57C2", "#1A1A1A"),
    "Airport": ("#E3F2FD", "#1E88E5", "#1A1A1A"),
    "Runway": ("#263238", "#263238", "#FFFFFF"),
    "Sibling": ("#ECEFF1", "#263238", "#1A1A1A"),
    "Reading": ("#ECEFF1", "#8D6E63", "#1A1A1A"),
    "Grant": ("#E8F5E9", "#43A047", "#1A1A1A"),
    "WorkItem": ("#FFFFFF", "#43A047", "#1A1A1A"),
    "WorkItemOff": ("#FAFAFA", "#B0BEC5", "#78909C"),
    "Finding": ("#FFEBEE", "#E53935", "#1A1A1A"),
    "Rule": ("#FFF8E1", "#F9A825", "#1A1A1A"),
}
GREEN, ORANGE, GREY, RED, PLAIN = "#2E7D32", "#EF6C00", "#8A8A8A", "#E53935", "#607D8B"
# colour, width, dash
EDGE = {
    "FUNDS": (GREEN, "2.4", ""),
    "MAY_FUND": (ORANGE, "2.4", "7 5"),
    "RULED_OUT": (GREY, "1.8", "2 4"),
    "ABOUT": (RED, "1.6", ""),
    "FROM_RULE": (RED, "1.6", ""),
}
PLAIN_EDGE = (PLAIN, "1.3", "")
TAG = "#B71C1C"
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def _short(text: str, limit: int = 30) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def snippet(quote: str, designators: List[str], limit: int = 92) -> str:
    """The part of a sentence around the runway it names, short enough for one line."""
    quote = " ".join(quote.split())
    if len(quote) <= limit:
        return quote
    spot = -1
    for written in designators:
        found = re.search(r"RUNWAYS?\s+%s" % re.escape(written), quote)
        if found:
            spot = found.start()
            break
    if spot < 0:
        return quote[: limit - 3].rstrip() + "..."
    start = max(0, spot - (limit - 40))
    cut = quote[start:start + limit - 6].strip()
    return ("..." if start else "") + cut + ("..." if start + limit - 6 < len(quote) else "")


class _Canvas:
    def __init__(self) -> None:
        self.boxes: Dict[str, Dict[str, object]] = {}
        self.edges: List[Dict[str, object]] = []
        self.texts: List[Dict[str, object]] = []

    def box(self, key: str, column: int, y: float, kind: str, title: str, name: str, fill: Optional[str] = None) -> str:
        colours = STYLE[kind]
        self.boxes[key] = {
            "x": COLUMNS[column], "y": y, "w": BOX_W, "h": BOX_H, "title": title, "name": name,
            "fill": fill or colours[0], "stroke": colours[1], "ink": colours[2], "tags": [],
        }
        return key

    def edge(self, source: str, target: str, kind: str, label: Optional[str] = "", route: str = "straight") -> None:
        self.edges.append({"from": source, "to": target, "kind": kind,
                           "label": kind if label == "" else label, "route": route})

    def text(self, x: float, y: float, words: str, colour: str = "#37474F") -> None:
        self.texts.append({"x": x, "y": y, "words": words, "colour": colour})

    def tag(self, key: str, text: str) -> None:
        """Mark a box as evidence of a finding (the BECAUSE_OF link)."""
        if key in self.boxes and text not in self.boxes[key]["tags"]:
            self.boxes[key]["tags"].append(text)

    def bottom(self) -> float:
        lowest = max(box["y"] + box["h"] for box in self.boxes.values())
        return max([lowest] + [text["y"] + 4 for text in self.texts])


def _clip(box: Dict[str, object], toward: Tuple[float, float]) -> Tuple[float, float]:
    """The point where the line from the centre of a box to `toward` leaves the box."""
    cx, cy = box["x"] + box["w"] / 2.0, box["y"] + box["h"] / 2.0
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    scale = min(
        (box["w"] / 2.0) / abs(dx) if dx else float("inf"),
        (box["h"] / 2.0) / abs(dy) if dy else float("inf"),
    )
    return cx + dx * scale, cy + dy * scale


def _order(item: Dict[str, object]) -> Tuple[int, int]:
    return ({"RULED_OUT": 0, "FUNDS": 1, "MAY_FUND": 2}.get(item["state"], 3), item["position"])


def layout(found: Dict[str, object]) -> Tuple[_Canvas, List[str]]:
    canvas = _Canvas()
    notes: List[str] = []
    airport, runway = found["airport"], found["runway"]
    grades = {sibling["rwy_id"]: sibling["grade"] for sibling in found["siblings"]}
    top = 112

    role = (runway.get("role") or runway["kind"]).replace(" (the longest)", "")
    canvas.box("runway", 2, top, "Runway", "RUNWAY, %s" % role.upper(), runway["name"])
    canvas.box("airport", 1, top, "Airport", "AIRPORT", _short(airport["name"]))
    canvas.edge("airport", "runway", "HAS_RUNWAY")
    if found["owners"]:
        canvas.box("owner", 0, top, "Sponsor", "OWNER ON THE FAA RECORD", _short(found["owners"][0]["name"]))
        canvas.edge("owner", "airport", "OWNS")

    previous = None
    for index, reading in enumerate(found["readings"]):
        key = "ConditionReading:%s@%s" % (runway["key"], reading["cycle"])
        grade = reading["grade"] or "NOT REPORTED"
        canvas.box(key, 3, top + index * ROW, "Reading", "LAST REPORTED, CYCLE %s" % reading["cycle"], grade,
                   fill=GRADE_FILL.get(grade))
        # The history is drawn as it is stored: one link to the first reading, then NEXT.
        if previous is None:
            canvas.edge("runway", key, "HAS_READING")
        else:
            canvas.edge(previous, key, "NEXT", label=None)
        previous = key

    # Grants that touch this runway first, then the others.
    grants = sorted(found["grants"], key=lambda grant: (
        min([_order(item)[0] for item in grant["items"]] or [3]), grant["grant"]))
    if len(grants) > MAX_GRANTS:
        notes.append("%d more grants for this airport are not drawn." % (len(grants) - MAX_GRANTS))
    y = top + ROW + 34
    for grant in grants[:MAX_GRANTS]:
        items = sorted(grant["items"], key=_order)
        shown = items[:MAX_ITEMS]
        if len(items) > MAX_ITEMS:
            notes.append("Grant %s has %d more work items that are not drawn." % (grant["grant"], len(items) - MAX_ITEMS))
        grant_key = "Grant:%s" % grant["grant"]
        first_y = y
        for item in shown:
            item_key = "WorkItem:%s" % item["key"]
            linked = item["state"] != "NONE"
            canvas.box(item_key, 1, y, "WorkItem" if linked else "WorkItemOff", "WORK ITEM", _short(item["text"]))
            canvas.edge(grant_key, item_key, "HAS_ITEM", label=None)
            if linked:
                canvas.edge(item_key, "runway", item["state"], route="lane")
            # Where the sentence says the money went, when it is not this runway.
            others = sorted(name for name in item["funds"] if name != runway["rwy_id"]) if linked else []
            if others:
                sibling_key = "Sibling:%s" % item["key"]
                grade = grades.get(others[0]) or "NOT REPORTED"
                canvas.box(sibling_key, 2, y, "Sibling", "RUNWAY, LAST REPORTED %s" % grade,
                           "%s %s" % (airport["arpt_id"], ", ".join(others)), fill=GRADE_FILL.get(grade))
                canvas.edge(item_key, sibling_key, "FUNDS", route="high")
            step = ROW
            if linked and item["quotes"]:
                quote = item["quotes"][0]
                canvas.text(COLUMNS[1] + 4, y + BOX_H + 15, '"%s"' % snippet(quote["quote"], quote["designators"]))
                step += QUOTE_ROW
            y += step
        canvas.box(grant_key, 0, first_y, "Grant",
                   "GRANT FY%s, $%s" % (grant["year"], format(grant["usd"] or 0, ",d")), grant["grant"])
        y += 10

    y = max(canvas.bottom() + 40, top + 2 * ROW)
    rules_drawn = set()
    for finding in found["findings"]:
        if finding["about"] != "Runway":
            continue
        key = "Finding:%s" % finding["key"]
        canvas.box(key, 2, y, "Finding", "FINDING, AT %s" % finding["at"], _short("%s %s" % (finding["rule"], finding["slug"]), 31))
        canvas.edge(key, "runway", "ABOUT", label="ABOUT" if not rules_drawn else None, route="side")
        rule_key = "Rule:%s" % finding["rule"]
        if finding["rule"] not in rules_drawn:
            canvas.box(rule_key, 3, y, "Rule", "RULE", _short("%s %s" % (finding["rule"], finding["slug"]), 31))
            rules_drawn.add(finding["rule"])
        canvas.edge(key, rule_key, "FROM_RULE")
        for piece in finding["evidence"]:
            canvas.tag("%s:%s" % (piece["label"], piece["key"]), finding["rule"])
        y += ROW
    return canvas, notes


def _cross(x: float, y: float) -> str:
    return ('<path d="M%.1f,%.1f L%.1f,%.1f M%.1f,%.1f L%.1f,%.1f" stroke="%s" stroke-width="2" fill="none"/>' % (
        x - 5, y - 5, x + 5, y + 5, x - 5, y + 5, x + 5, y - 5, GREY))


def render(found: Dict[str, object]) -> str:
    canvas, notes = layout(found)
    airport, runway = found["airport"], found["runway"]
    width = COLUMNS[-1] + BOX_W + 24
    legend_y = canvas.bottom() + 46
    height = legend_y + 142 + 16 * len(notes)
    # One arrowhead per line colour: not every SVG viewer can colour a shared marker.
    colours = sorted({style[0] for style in list(EDGE.values()) + [PLAIN_EDGE]})
    markers = "".join(
        '<marker id="arrow-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        '<path d="M0,0 L10,5 L0,10 z" fill="%s"/></marker>' % (colour.lstrip("#"), colour)
        for colour in colours
    )
    last = found["readings"][-1] if found["readings"] else {}
    remark = ' Inspector\'s remark: "%s"' % _short(last["remark"], 90) if last.get("remark") else ""
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s">' % (width, height, width, height, FONT),
        "<title>Runway Ledger: the evidence path of runway %s</title>" % escape(runway["name"]),
        "<defs>%s</defs>" % markers,
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        '<text x="24" y="38" font-size="22" font-weight="700" fill="#1A1A1A">Why is runway %s flagged?</text>' % escape(runway["name"]),
        '<text x="24" y="62" font-size="13" fill="#546E7A">%s, %s %s. The FAA grant file names the airport and the work, never the runway. '
        'The quoted sentence is from the award record on USAspending.gov.</text>' % (
            escape(airport["name"]), escape(airport["city"]), escape(airport["state"] or "")),
        '<text x="24" y="82" font-size="12" fill="#546E7A">Last reported %s.%s</text>' % (
            escape(str(last.get("grade") or "with no grade")), escape(remark)),
    ]
    labels = []
    label_style = ('font-size="10" font-weight="600" text-anchor="middle" stroke="#FFFFFF" stroke-width="4" '
                   'paint-order="stroke"')
    lanes = [edge for edge in canvas.edges if edge["route"] == "lane"]
    sides = [edge for edge in canvas.edges if edge["route"] == "side"]
    gap_left = COLUMNS[1] + BOX_W
    step = min(9.0, (COLUMNS[2] - gap_left - 16.0) / max(len(lanes), 1))
    for edge in canvas.edges:
        source, target = canvas.boxes[edge["from"]], canvas.boxes[edge["to"]]
        colour, stroke, dash = EDGE.get(edge["kind"], PLAIN_EDGE)
        dashes = ' stroke-dasharray="%s"' % dash if dash else ""
        arrow = "url(#arrow-%s)" % colour.lstrip("#")
        if edge["route"] == "lane":
            # A money link to this runway leaves the work item low on its right side, runs up a lane
            # of its own in the gap between the columns, and enters the runway from the left.
            index = lanes.index(edge)
            lane = COLUMNS[2] - 10 - index * step
            y = source["y"] + source["h"] - 11
            enter = target["y"] + target["h"] - 6 - min(index, 6) * 4
            out.append('<polyline points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="none" stroke="%s" stroke-width="%s"%s '
                       'marker-end="%s"/>' % (gap_left, y, lane, y, lane, enter, COLUMNS[2], enter, colour, stroke, dashes, arrow))
            if edge["kind"] == "RULED_OUT":
                out.append(_cross(lane, (y + enter) / 2.0))
            labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>%s</text>' % (
                gap_left + 36, y + 13, colour, label_style, edge["kind"]))
            continue
        if edge["route"] == "high":
            # The sentence names another runway: a short solid line to it, high on the work item.
            y = source["y"] + 14
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"%s marker-end="%s"/>' % (
                gap_left, y, target["x"], y, colour, stroke, dashes, arrow))
            labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>FUNDS</text>' % (gap_left + 36, y - 5, colour, label_style))
            continue
        if edge["route"] == "side":
            # A finding points at its runway up a lane of its own, right of the runway column.
            index = sides.index(edge)
            lane = source["x"] + source["w"] + 14 + min(index, 6) * 7
            y = source["y"] + 12
            enter = target["y"] + target["h"] - 8 - min(index, 6) * 4
            out.append('<polyline points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="none" stroke="%s" stroke-width="%s"%s '
                       'marker-end="%s"/>' % (source["x"] + source["w"], y, lane, y, lane, enter,
                                              target["x"] + target["w"], enter, colour, stroke, dashes, arrow))
            if edge["label"]:
                labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>%s</text>' % (lane + 22, y - 30, colour, label_style, edge["label"]))
            continue
        source_centre = (source["x"] + source["w"] / 2.0, source["y"] + source["h"] / 2.0)
        target_centre = (target["x"] + target["w"] / 2.0, target["y"] + target["h"] / 2.0)
        x1, y1 = _clip(source, target_centre)
        x2, y2 = _clip(target, source_centre)
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"%s marker-end="%s"/>' % (
            x1, y1, x2, y2, colour, stroke, dashes, arrow))
        if edge["label"]:
            labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>%s</text>' % (
                x1 + (x2 - x1) * 0.5, y1 + (y2 - y1) * 0.5 - 5, colour, label_style, edge["label"]))
    for box in canvas.boxes.values():
        out.append('<rect x="%d" y="%.1f" width="%d" height="%d" rx="8" fill="%s" stroke="%s" stroke-width="1.5"/>' % (
            box["x"], box["y"], box["w"], box["h"], box["fill"], box["stroke"]))
        out.append('<text x="%d" y="%.1f" font-size="9" letter-spacing="0.6" fill="%s" opacity="0.75">%s</text>' % (
            box["x"] + 10, box["y"] + 17, box["ink"], escape(str(box["title"]))))
        out.append('<text x="%d" y="%.1f" font-size="13" font-weight="600" fill="%s">%s</text>' % (
            box["x"] + 10, box["y"] + 35, box["ink"], escape(str(box["name"]))))
        for index, tag in enumerate(box["tags"]):
            tag_x = box["x"] + box["w"] - 34 - index * 34
            out.append('<rect x="%d" y="%.1f" width="28" height="15" rx="7.5" fill="%s"/>' % (tag_x, box["y"] - 8, TAG))
            out.append('<text x="%d" y="%.1f" font-size="9" font-weight="700" fill="#FFFFFF" text-anchor="middle">%s</text>' % (
                tag_x + 14, box["y"] + 3, escape(tag)))
    for text in canvas.texts:
        out.append('<text x="%.1f" y="%.1f" font-size="10.5" font-style="italic" fill="%s" stroke="#FFFFFF" '
                   'stroke-width="3.5" paint-order="stroke">%s</text>' % (
                       text["x"], text["y"], text["colour"], escape(text["words"])))
    out.extend(labels)
    line = '<line x1="24" y1="%d" x2="74" y2="%d" stroke="%s" stroke-width="%s"%s/>'
    words = '<text x="86" y="%d" font-size="12" fill="#1A1A1A">%s</text>'
    out.append(line % (legend_y, legend_y, GREEN, "2.4", ""))
    out.append(words % (legend_y + 4, "FUNDS: certain. A sentence of the award record names the runway, or it is the only runway of the airport."))
    out.append(line % (legend_y + 22, legend_y + 22, ORANGE, "2.4", ' stroke-dasharray="7 5"'))
    out.append(words % (legend_y + 26, "MAY_FUND: a candidate. The airport has several runways and no sentence settles which."))
    out.append(line % (legend_y + 44, legend_y + 44, GREY, "1.8", ' stroke-dasharray="2 4"'))
    out.append(_cross(49, legend_y + 44))
    out.append(words % (legend_y + 48, "RULED_OUT: the sentence names another runway. This money did not go to the runway asked about."))
    out.append('<rect x="35" y="%d" width="28" height="15" rx="7.5" fill="%s"/>' % (legend_y + 58, TAG))
    out.append('<text x="49" y="%d" font-size="9" font-weight="700" fill="#FFFFFF" text-anchor="middle">R1</text>' % (legend_y + 69))
    out.append(words % (legend_y + 70, "BECAUSE_OF: this box is evidence of the finding of that rule."))
    out.append('<text x="24" y="%d" font-size="11" fill="#546E7A">Condition is the grade last reported in the FAA file of each cycle, not a checked truth. '
               'A finding is a reason to look, not a verdict.</text>' % (legend_y + 98))
    out.append('<text x="24" y="%d" font-size="11" fill="#546E7A">Sources: FAA NASR airport data, FAA airport grant histories, '
               'and USAspending.gov award records.</text>' % (legend_y + 114))
    for index, note in enumerate(notes):
        out.append('<text x="24" y="%d" font-size="11" fill="#546E7A">%s</text>' % (legend_y + 132 + 16 * index, escape(note)))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def picture(store: Path, airport_code: str, runway_id: str, output: Optional[Path] = None, say: Callable[[str], None] = print) -> int:
    db = graph.open_store(store, read_only=True)
    try:
        try:
            airport, runway = find(db, airport_code, runway_id)
        except NotFound as error:
            say("ledger: %s" % error)
            return 1
        found = evidence(db, airport, runway, with_paths=False)
    finally:
        db.close()
    if output is None:
        name = "%s-%s.svg" % (found["airport"]["arpt_id"], found["runway"]["rwy_id"].replace("/", "-"))
        output = paths.PICTURES / name
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(found), encoding="utf-8")
    say("Wrote %s" % paths.show(output))
    return 0
