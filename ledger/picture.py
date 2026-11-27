"""`ledger picture`: one static SVG of the evidence path of one runway. No extra packages."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from ledger import graph, paths
from ledger.why import NotFound, evidence, find

BOX_W, BOX_H = 224, 46
# owner and grants | airport and work items | runway and findings | readings and rules
COLUMNS = (24, 328, 632, 936)
ROW = 62
MAX_GRANTS = 5
MAX_ITEMS = 4

GRADE_FILL = {
    "EXCELLENT": "#C8E6C9", "GOOD": "#DCEDC8", "FAIR": "#FFF9C4", "POOR": "#FFCC80", "FAILED": "#EF9A9A",
}
STYLE = {
    "Sponsor": ("#EDE7F6", "#7E57C2", "#1A1A1A"),
    "Airport": ("#E3F2FD", "#1E88E5", "#1A1A1A"),
    "Runway": ("#263238", "#263238", "#FFFFFF"),
    "Reading": ("#ECEFF1", "#8D6E63", "#1A1A1A"),
    "Grant": ("#E8F5E9", "#43A047", "#1A1A1A"),
    "WorkItem": ("#FFFFFF", "#43A047", "#1A1A1A"),
    "WorkItemOff": ("#FAFAFA", "#B0BEC5", "#78909C"),
    "Finding": ("#FFEBEE", "#E53935", "#1A1A1A"),
    "Rule": ("#FFF8E1", "#F9A825", "#1A1A1A"),
}
# colour, width, dash, and how far along the line the label sits
EDGE = {
    "FUNDS": ("#2E7D32", "2.4", "", 0.5),
    "MAY_FUND": ("#EF6C00", "2.4", "7 5", 0.5),
    "ABOUT": ("#E53935", "1.6", "", 0.5),
    "BREAKS": ("#E53935", "1.6", "", 0.5),
}
PLAIN_EDGE = ("#607D8B", "1.3", "", 0.5)
TAG = "#B71C1C"


def _short(text: str, limit: int = 30) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


class _Canvas:
    def __init__(self) -> None:
        self.boxes: Dict[str, Dict[str, object]] = {}
        self.edges: List[Dict[str, object]] = []

    def box(self, key: str, column: int, y: float, kind: str, title: str, name: str, fill: Optional[str] = None) -> str:
        colours = STYLE[kind]
        self.boxes[key] = {
            "x": COLUMNS[column], "y": y, "w": BOX_W, "h": BOX_H, "title": title, "name": name,
            "fill": fill or colours[0], "stroke": colours[1], "ink": colours[2], "tags": [],
        }
        return key

    def edge(self, source: str, target: str, kind: str, label: bool = True) -> None:
        self.edges.append({"from": source, "to": target, "kind": kind, "label": label})

    def tag(self, key: str, text: str) -> None:
        """Mark a box as evidence of a finding (the BECAUSE_OF link)."""
        if key in self.boxes and text not in self.boxes[key]["tags"]:
            self.boxes[key]["tags"].append(text)

    def bottom(self) -> float:
        return max(box["y"] + box["h"] for box in self.boxes.values())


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


def layout(found: Dict[str, object]) -> Tuple[_Canvas, List[str]]:
    canvas = _Canvas()
    notes: List[str] = []
    airport, runway = found["airport"], found["runway"]
    top = 96

    canvas.box("runway", 2, top, "Runway", "RUNWAY", runway["name"])
    canvas.box("airport", 1, top, "Airport", "AIRPORT", _short(airport["name"]))
    canvas.edge("airport", "runway", "HAS_RUNWAY")
    if found["owners"]:
        canvas.box("owner", 0, top, "Sponsor", "OWNER ON THE FAA RECORD", _short(found["owners"][0]))
        canvas.edge("owner", "airport", "OWNS")

    previous = None
    for index, reading in enumerate(found["readings"]):
        key = "ConditionReading:%s@%s" % (runway["key"], reading["cycle"])
        grade = reading["grade"] or "NOT REPORTED"
        canvas.box(key, 3, top + index * ROW, "Reading", "LAST REPORTED, CYCLE %s" % reading["cycle"], grade,
                   fill=GRADE_FILL.get(grade))
        canvas.edge("runway", key, "HAS_READING", label=index == 0)
        if previous:
            canvas.edge(previous, key, "NEXT", label=False)
        previous = key

    # Grants that touch this runway first, then the others.
    grants = sorted(found["grants"], key=lambda grant: (not any(item["link"] for item in grant["items"]), grant["grant"]))
    if len(grants) > MAX_GRANTS:
        notes.append("%d more grants for this airport are not drawn." % (len(grants) - MAX_GRANTS))
    y = top + ROW + 30
    for grant in grants[:MAX_GRANTS]:
        items = sorted(grant["items"], key=lambda item: (item["link"] is None, item["position"]))
        shown = items[:MAX_ITEMS]
        if len(items) > MAX_ITEMS:
            notes.append("Grant %s has %d more work items that are not drawn." % (grant["grant"], len(items) - MAX_ITEMS))
        grant_key = "Grant:%s" % grant["grant"]
        middle = y + (len(shown) - 1) * ROW / 2.0
        canvas.box(grant_key, 0, middle, "Grant", "GRANT FY%s, $%s" % (grant["year"], format(grant["usd"] or 0, ",d")), grant["grant"])
        for item in shown:
            item_key = "WorkItem:%s#%s" % (grant["grant"], item["position"])
            canvas.box(item_key, 1, y, "WorkItem" if item["link"] else "WorkItemOff", "WORK ITEM", _short(item["text"]))
            canvas.edge(grant_key, item_key, "HAS_ITEM", label=False)
            if item["link"]:
                canvas.edge(item_key, "runway", item["link"])
            y += ROW
        y += 10

    y = max(canvas.bottom() + 56, top + 2 * ROW)
    rules_drawn = set()
    for finding in found["findings"]:
        key = "Finding:%s" % finding["key"]
        canvas.box(key, 2, y, "Finding", "FINDING, AT %s" % finding["at"], "%s %s" % (finding["rule"], finding["slug"]))
        canvas.edge(key, "runway", "ABOUT", label=not rules_drawn)
        rule_key = "Rule:%s" % finding["rule"]
        if finding["rule"] not in rules_drawn:
            canvas.box(rule_key, 3, y, "Rule", "RULE", "%s %s" % (finding["rule"], finding["slug"]))
            rules_drawn.add(finding["rule"])
        canvas.edge(key, rule_key, "BREAKS")
        for piece in finding["evidence"]:
            canvas.tag("%s:%s" % (piece["label"], piece["key"]), finding["rule"])
        y += ROW
    return canvas, notes


def render(found: Dict[str, object]) -> str:
    canvas, notes = layout(found)
    airport, runway = found["airport"], found["runway"]
    width = COLUMNS[-1] + BOX_W + 24
    legend_y = canvas.bottom() + 46
    height = legend_y + 96 + 16 * len(notes)
    font = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
    # One arrowhead per line colour: not every SVG viewer can colour a shared marker.
    colours = sorted({style[0] for style in list(EDGE.values()) + [PLAIN_EDGE]})
    markers = "".join(
        '<marker id="arrow-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        '<path d="M0,0 L10,5 L0,10 z" fill="%s"/></marker>' % (colour.lstrip("#"), colour)
        for colour in colours
    )
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s">' % (width, height, width, height, font),
        "<title>Runway Ledger: the evidence path of runway %s</title>" % escape(runway["name"]),
        "<defs>%s</defs>" % markers,
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        '<text x="24" y="38" font-size="22" font-weight="700" fill="#1A1A1A">Why is runway %s flagged?</text>' % escape(runway["name"]),
        '<text x="24" y="62" font-size="13" fill="#546E7A">%s, %s %s. A grant names the airport and the work, never the runway.</text>' % (
            escape(airport["name"]), escape(airport["city"]), escape(airport["state"] or "")),
    ]
    labels = []
    label_style = ('font-size="10" font-weight="600" text-anchor="middle" stroke="#FFFFFF" stroke-width="4" '
                   'paint-order="stroke"')
    funding = [edge for edge in canvas.edges if edge["kind"] in ("FUNDS", "MAY_FUND")]
    step = min(18.0, 76.0 / max(len(funding) - 1, 1))
    for edge in canvas.edges:
        source, target = canvas.boxes[edge["from"]], canvas.boxes[edge["to"]]
        colour, stroke, dash, along = EDGE.get(edge["kind"], PLAIN_EDGE)
        dashes = ' stroke-dasharray="%s"' % dash if dash else ""
        arrow = "url(#arrow-%s)" % colour.lstrip("#")
        if edge in funding:
            # Money links run right from the work item, then straight up into the runway,
            # each on its own lane, so they never cross another box.
            lane = target["x"] + 22 + funding.index(edge) * step
            y = source["y"] + source["h"] / 2.0
            out.append('<polyline points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="none" stroke="%s" stroke-width="%s"%s '
                       'marker-end="%s"/>' % (source["x"] + source["w"], y, lane, y, lane, target["y"] + target["h"],
                                              colour, stroke, dashes, arrow))
            labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>%s</text>' % (
                source["x"] + source["w"] + 40, y - 6, colour, label_style, edge["kind"]))
            continue
        source_centre = (source["x"] + source["w"] / 2.0, source["y"] + source["h"] / 2.0)
        target_centre = (target["x"] + target["w"] / 2.0, target["y"] + target["h"] / 2.0)
        x1, y1 = _clip(source, target_centre)
        x2, y2 = _clip(target, source_centre)
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"%s marker-end="%s"/>' % (
            x1, y1, x2, y2, colour, stroke, dashes, arrow))
        if edge["label"]:
            labels.append('<text x="%.1f" y="%.1f" fill="%s" %s>%s</text>' % (
                x1 + (x2 - x1) * along, y1 + (y2 - y1) * along - 5, colour, label_style, edge["kind"]))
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
    out.extend(labels)
    out.append('<line x1="24" y1="%d" x2="74" y2="%d" stroke="#2E7D32" stroke-width="2.4"/>' % (legend_y, legend_y))
    out.append('<text x="86" y="%d" font-size="12" fill="#1A1A1A">FUNDS: certain. The airport has exactly one runway.</text>' % (legend_y + 4))
    out.append('<line x1="24" y1="%d" x2="74" y2="%d" stroke="#EF6C00" stroke-width="2.4" stroke-dasharray="7 5"/>' % (legend_y + 22, legend_y + 22))
    out.append('<text x="86" y="%d" font-size="12" fill="#1A1A1A">MAY_FUND: a candidate. The airport has several runways and the grant names none.</text>' % (legend_y + 26))
    out.append('<rect x="35" y="%d" width="28" height="15" rx="7.5" fill="%s"/>' % (legend_y + 36, TAG))
    out.append('<text x="49" y="%d" font-size="9" font-weight="700" fill="#FFFFFF" text-anchor="middle">R1</text>' % (legend_y + 47))
    out.append('<text x="86" y="%d" font-size="12" fill="#1A1A1A">BECAUSE_OF: this box is evidence of the finding of that rule.</text>' % (legend_y + 48))
    out.append('<text x="24" y="%d" font-size="11" fill="#546E7A">Condition is the grade last reported in the FAA file of each cycle, not a checked truth. '
               'Sources: FAA NASR airport data and FAA AIP grant histories.</text>' % (legend_y + 74))
    for index, note in enumerate(notes):
        out.append('<text x="24" y="%d" font-size="11" fill="#546E7A">%s</text>' % (legend_y + 92 + 16 * index, escape(note)))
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
        found = evidence(db, airport, runway)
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
