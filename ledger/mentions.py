"""Read runway designators out of the sentences of a USAspending award description.

A description has three parts:

    PURPOSE: ... ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT ... INTENDED BENEFICIARY: ...

The middle part holds one sentence per piece of work ("THIS PROJECT RECONSTRUCTS 6,069 FEET
OF EXISTING PAVED RUNWAY 8/26 ...") and sentences on the phase ("THIS GRANT FUNDS PHASE 1,
WHICH CONSISTS OF DESIGN."). The sentences are not in the order of the FAA work items, so a
work item is matched to a sentence by the kind of asset and the verb, never by position.

Everything here is plain text work with no graph and no network. What it returns is what the
source says: the sentence, the designator as written, the feet and the phase. Which runway a
work item pays for is decided later, inside the graph.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

ITEM_SENTENCE = "item sentence"
GRANT_TEXT = "grant text"

_MIDDLE = re.compile(
    r"ACTIVITIES TO BE PERFORMED\s*/\s*EXPECTED OUTCOMES\s*:(.*?)(?:INTENDED BENEFICIAR(?:Y|IES)\s*:|$)", re.S)
# A new sentence starts with one of these openers, after the full stop of the sentence before.
# The text is not split on every full stop: "TAXIWAY B. EXISTING" and "ST. LOUIS" are not ends.
_OPENER = re.compile(r"(?:^|(?<=[.;:] ))(?=(?:THIS|THE|HOWEVER|IS GRANT|NON-14)\b|RUNWAY \S+ WAS\b)")

# One runway designator: 8/26, 08/26, 13L-31R, 1C-19C, or one end only: 36, 4R.
_END = r"(\d{1,2})([LRC])?"
_DESIGNATOR = re.compile(
    r"(?<![\d,.$/-])" + _END + r"(?:\s?[/-]\s?" + _END + r")?"
    # Not the start of a bigger number or a measure: 5,000 FEET, 20 FEET, 12.5, 75', 3 PERCENT.
    r"(?![\d/-])(?!,\d)(?!\.\d)(?!\s?(?:FEET|FOOT|FT\b|INCH|PERCENT|%|'|\"|MILES?\b|LINEAR|SQUARE|NAUTICAL|X\s?\d))"
)
_ANCHOR = re.compile(r"\b(?:RUNWAYS?|RWYS?)\b[\s:#]*")
# Between two designators of one list: "4/22 AND 13/31", "2 AND RUNWAY 20", "9/27, 17/35 AND 4/22".
_JOIN = re.compile(r"\s*(?:,\s*AND\b|,|\bAND\b|&)\s*(?:(?:RUNWAYS?|RWYS?)\s+)?")
# A runway named only to say where the work is not: "800 FEET CENTERLINE SEPARATION FROM RUNWAY 11L/29R".
_REFERENCE = re.compile(r"(?:SEPARATION FROM|PARALLEL TO|PARALLEL WITH)\s+(?:THE\s+)?(?:EXISTING\s+)?$")

_FEET = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d+)\s+(?:LINEAR\s+)?(?:FEET|FOOT)\b")
_PHASE = re.compile(r"^(?:THIS|THE|IS)\s+(?:(?:GRANTS?|PROJECT|PHASE)\s+)?FUNDS?\b")
_DESIGN = re.compile(r"\bDESIGN\b|\bENGINEERING\b|\bENVIRONMENTAL\b|\bPLANNING\b|\bSTUDY\b")
_CONSTRUCTION = re.compile(r"\bCONSTRUCTION\b|\bCONSTRUCT(?:S|ING)?\b|\bPAVING\b|\bPLACEMENT\b")
_RUNWAY = re.compile(r"\bRUNWAYS?\b|\bRWYS?\b")

# Asset kinds that take the whole sentence: "RUNWAY END IDENTIFIER LIGHTS" is visual guidance,
# not lighting, and not the runway surface.
_WHOLE_KINDS: Sequence[Tuple[str, "re.Pattern"]] = (
    ("closure", re.compile(r"TEMPORARY CLOSURE|LIGHTED X")),
    ("guidance", re.compile(
        r"PRECISION APPROACH PATH|\bPAPIS?\b|END IDENTIFIER|\bREILS?\b|VISUAL APPROACH SLOPE|\bVASIS?\b|"
        r"APPROACH LIGHT|VISUAL GUIDANCE|GLIDE ?SLOPE|\bLOCALIZER\b|\bODALS\b|\bMALSR?F?\b|NAVIGATIONAL AID")),
)
# Kinds a sentence can share. "DESIGN" is not a sign: the patterns ask for whole words.
_PART_KINDS: Sequence[Tuple[str, "re.Pattern"]] = (
    ("safety area", re.compile(r"SAFETY AREA")),
    ("lighting", re.compile(r"\bLIGHT(?:S|ING)?\b")),
    ("signage", re.compile(r"\bSIGN(?:S|AGE)?\b")),
    ("marking", re.compile(r"\bMARKINGS?\b|\bMARKED\b")),
)
# An asset that is not a runway. When one of these comes before the word RUNWAY, the sentence
# is about that asset and only mentions the runway ("TAXIWAY A TO PROVIDE ACCESS TO RUNWAY 6").
_OTHER_ASSET = re.compile(
    r"\bTAXIWAYS?\b|\bTAXILANES?\b|\bAPRONS?\b|\bHELIPADS?\b|\bROADS?\b|\bFENC|\bDRAINAGE\b|\bBEACON\b|"
    r"\bWIND CONE|\bHANGARS?\b|\bTERMINAL\b|\bBUILDING\b|\bVAULT\b|\bEQUIPMENT\b|\bOBSTRUCTIONS?\b|\bLAND\b|"
    r"\bEASEMENTS?\b|\bWEATHER\b|\bGENERATOR\b|\bVEHICLE|\bSTUDY\b|\bPLAN\b")

# The verb of a sentence (its stem) -> the FAA verbs it can stand for.
_VERB_STEMS: Sequence[Tuple[str, Tuple[str, ...]]] = (
    ("REHABILITAT", ("Rehabilitate",)),
    ("RECONSTRUCT", ("Reconstruct",)),
    ("RESEAL", ("Reseal", "Seal", "Resurface")),
    ("RESURFAC", ("Resurface", "Reseal")),
    ("SEAL", ("Seal", "Reseal")),
    ("INSTALL", ("Install",)),
    ("EXTEND", ("Extend", "Expand")),
    ("EXPAND", ("Expand", "Extend")),
    ("WIDEN", ("Expand", "Extend")),
    ("SHIFT", ("Shift", "Reconfigure")),
    ("RECONFIGUR", ("Reconfigure", "Shift")),
    ("REALIGN", ("Realign",)),
    ("STRENGTHEN", ("Strengthen",)),
    ("CONSTRUCT", ("Construct",)),
    ("REPLAC", ("Replace", "Reconstruct")),
    ("ACQUIR", ("Acquire",)),
    ("IMPROV", ("Improve",)),
    ("REMOV", ("Remove",)),
)
_SURFACE_VERBS = ("Reseal", "Resurface", "Seal")


def item_kinds(asset: str) -> List[str]:
    """The asset of a FAA work item (ledger.vocab) -> the kinds of sentence that describe it."""
    lower = asset.lower()
    if "runway" not in lower:
        return []
    if "temporary closure" in lower:
        return ["closure"]
    if "guidance" in lower:
        return ["guidance"]
    if "safety area" in lower:
        return ["safety area"]
    kinds = []
    if "lighting" in lower:
        kinds.append("lighting")
    if re.search(r"\bsign", lower):
        kinds.append("signage")
    if "marking" in lower:
        kinds.append("marking")
    return kinds or ["surface"]


def split_sentences(description: str) -> List[str]:
    """The sentences of the middle part of a description, in the order written."""
    text = " ".join((description or "").upper().split())
    match = _MIDDLE.search(text)
    middle = (match.group(1) if match else text).strip()
    sentences = []
    for part in _OPENER.split(middle):
        part = part.strip(" .;")
        if part:
            sentences.append(part)
    return sentences


def _plausible(match) -> bool:
    first, second = int(match.group(1)), match.group(3)
    if not 1 <= first <= 36:
        return False
    return second is None or 1 <= int(second) <= 36


def find_designators(sentence: str) -> List[str]:
    """Runway designators as written, in order, each once: 'RUNWAYS 4/22 AND 13/31' -> ['4/22', '13/31'].

    Only numbers that follow the word RUNWAY (or a list started by it) count. Numbers above 36
    and measures ("5,000 FEET") are never designators. A runway named only as a reference
    point ("SEPARATION FROM RUNWAY 11L/29R") is left out.
    """
    text = " ".join((sentence or "").upper().split())
    found: List[str] = []
    for anchor in _ANCHOR.finditer(text):
        if _REFERENCE.search(text[:anchor.start()]):
            continue
        position = anchor.end()
        while True:
            match = _DESIGNATOR.match(text, position)
            if not match or not _plausible(match):
                break
            written = match.group(0).replace(" ", "")
            if written not in found:
                found.append(written)
            position = match.end()
            join = _JOIN.match(text, position)
            if not join or join.end() == position:
                break
            position = join.end()
    return found


def ends(designator: str) -> Tuple[str, ...]:
    """'08/26' -> ('8', '26'); '13L-31R' -> ('13L', '31R'); '36' -> ('36',). Leading zeros dropped."""
    parts = [part for part in re.split(r"[/-]", (designator or "").upper().replace(" ", "")) if part]
    return tuple(part.lstrip("0") or "0" for part in parts)


def match_runway(written: str, runway_ids: Sequence[str]) -> Optional[str]:
    """The one runway of `runway_ids` that a designator as written names, or None.

    Both ends must agree ('8/26' names '08/26', also when written '26/8'). One end alone
    ('36') names a runway when exactly one runway has that end. '5/23' does not name
    '05L/23R' or '05R/23L': the text is looser than the register, so nothing is claimed.
    """
    wanted = ends(written)
    if not wanted:
        return None
    hits = []
    for runway_id in runway_ids:
        have = ends(runway_id)
        if len(wanted) == 1:
            if wanted[0] in have:
                hits.append(runway_id)
        elif set(wanted) == set(have):
            hits.append(runway_id)
    return hits[0] if len(hits) == 1 else None


def sentence_verbs(sentence: str) -> List[str]:
    """The FAA verbs a sentence can stand for: the words right after "THIS PROJECT", and in a
    phase sentence the words after "CONSISTS OF"."""
    words = re.findall(r"[A-Z]+", sentence.upper())
    head = words[2:6]
    if "CONSISTS" in words:
        start = words.index("CONSISTS") + 2
        head = head + words[start:start + 3]
    verbs: List[str] = []
    for word in head:
        for stem, names in _VERB_STEMS:
            if word.startswith(stem):
                verbs.extend(name for name in names if name not in verbs)
                break
    return verbs


def sentence_kinds(sentence: str, verbs: Optional[Sequence[str]] = None) -> List[str]:
    """What a sentence is about: surface, lighting, guidance, signage, marking, closure or
    safety area. An empty list means it is not about a runway asset."""
    text = sentence.upper()
    runway = _RUNWAY.search(text)
    if not runway:
        return []
    for kind, pattern in _WHOLE_KINDS:
        if pattern.search(text):
            return [kind]
    other = _OTHER_ASSET.search(text)
    if other and other.start() < runway.start():
        return []
    kinds = [kind for kind, pattern in _PART_KINDS if pattern.search(text)]
    verbs = sentence_verbs(sentence) if verbs is None else verbs
    # "RESEALS AND REPAINTS MARKINGS FOR 3,500 FEET OF RUNWAY 1/19 PAVEMENT" is surface work too.
    if not kinds or any(verb in _SURFACE_VERBS for verb in verbs):
        kinds.append("surface")
    return kinds


def is_phase(sentence: str) -> bool:
    """A sentence on what part of the work the grant pays for: "THIS GRANT FUNDS PHASE 1 ..."."""
    return bool(_PHASE.search(sentence.upper()))


def feet(sentence: str) -> Optional[int]:
    match = _FEET.search(sentence.upper())
    return int(match.group(1).replace(",", "")) if match else None


def read_record(description: str) -> Dict[str, object]:
    """Everything the text of one record gives: its sentences, and what the phase sentences say."""
    sentences = []
    phases = []
    for position, text in enumerate(split_sentences(description), start=1):
        phase = is_phase(text)
        if phase:
            phases.append(text)
        verbs = sentence_verbs(text)
        kinds = sentence_kinds(text, verbs)
        sentences.append({
            "position": position,
            "text": text,
            "kinds": kinds,
            "kind": ", ".join(kinds) or "other",
            "verbs": verbs,
            "designators": find_designators(text),
            "feet": feet(text),
            "is_phase": phase,
        })
    design = [bool(_DESIGN.search(text)) and not _CONSTRUCTION.search(text) for text in phases]
    return {
        "sentences": sentences,
        "phases": phases,
        # Every phase sentence speaks of design, study or environmental work and none of construction.
        "design_only": bool(phases) and all(design),
    }


def evidence_for(asset: str, verbs: Sequence[str], sentences: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    """The sentences that name a runway for one work item, each with the basis of the match.

    'item sentence': a sentence about the same kind of asset with the same verb.
    'grant text':    no such sentence names a runway, but another sentence about runway work
                     in the same record does. Weaker, and said so wherever it is shown.
    """
    kinds = set(item_kinds(asset))
    if not kinds:
        return []
    named = [sentence for sentence in sentences if sentence["designators"] and sentence["kinds"]]
    own = [sentence for sentence in named if kinds & set(sentence["kinds"]) and set(sentence["verbs"]) & set(verbs)]
    if own:
        return [{"position": sentence["position"], "basis": ITEM_SENTENCE} for sentence in own]
    same_kind = [sentence for sentence in named if kinds & set(sentence["kinds"])]
    return [{"position": sentence["position"], "basis": GRANT_TEXT} for sentence in (same_kind or named)]
