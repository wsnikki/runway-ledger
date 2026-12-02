"""Read the sentences of a USAspending award description into words. Nothing here decides.

A description has three parts:

    PURPOSE: ... ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT ... INTENDED BENEFICIARY: ...

The middle part holds one sentence per piece of work ("THIS PROJECT RECONSTRUCTS 6,069 FEET
OF EXISTING PAVED RUNWAY 8/26 ...") and sentences on the phase ("THIS GRANT FUNDS PHASE 1,
WHICH CONSISTS OF DESIGN.").

This module is plain text work with no graph and no network. For each sentence it returns what
the sentence holds:

    designators  the runway numbers as written                    ['8/26']
    verbs        the verb words as written                        ['RECONSTRUCTS']
    kinds        the kinds of runway asset its words point to     ['surface']
    surfaces     the surface words CONCRETE and ASPHALT, as written
    feet         the feet of work
    is_phase     whether it is a sentence on what the grant pays for

and for the record, what its phase sentences say the grant pays for: design, environmental study,
construction, land acquisition or other.

Which sentence belongs to which FAA work item, which runway a work item pays for, and what a
sentence rules out are decided afterwards, inside the graph, by the Cypher of the Rule nodes
(ontology/rules.yaml). The sentences are not in the order of the FAA work items, so that match
goes by the kind of asset and the verb, never by position.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from ledger import vocab

DESIGN = "design"
ENVIRONMENTAL = "environmental study"
CONSTRUCTION = "construction"
LAND = "land acquisition"
OTHER = "other"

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
_DESIGN = re.compile(r"\bDESIGN\b|\bENGINEERING\b|\bPLANNING\b|\bSTUDY\b")
# The environmental review of a project (an environmental assessment, NEPA, a Section 106
# review), not its design: "WHICH CONSISTS OF CONDUCTING AN ENVIRONMENTAL ASSESSMENT".
_ENVIRONMENTAL = re.compile(r"\bENVIRONMENTAL\b|\bNEPA\b|\bSECTION 106\b")
# Design work proper; STUDY alone does not count, so "AN ENVIRONMENTAL STUDY" stays environmental.
_DESIGN_WORK = re.compile(r"\bDESIGN\b|\bENGINEERING\b|\bPLANNING\b")
_CONSTRUCTION = re.compile(r"\bCONSTRUCTION\b|\bCONSTRUCT(?:S|ING)?\b|\bPAVING\b|\bPLACEMENT\b")
# Land, not pavement: "THE ACQUISITION OF 3.67 ACRES IN FEE TITLE/EASEMENT". The word ACQUISITION
# alone is not enough: a grant can acquire equipment.
_LAND = re.compile(r"\bACRES?\b|\bLAND\b|\bEASEMENTS?\b|\bPARCELS?\b|\bFEE TITLE\b")
_RUNWAY = re.compile(r"\bRUNWAYS?\b|\bRWYS?\b")
# The two surface words whose first four letters are the FAA register's own code: CONC, ASPH.
_SURFACE_WORD = re.compile(r"\b(CONCRETE|ASPHALT)\b")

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

_STEMS = tuple(vocab.all_stems())
# A sentence that seals or resurfaces is about the pavement, whatever else it names.
_SURFACE_STEMS = tuple(sorted({stem for verb in ("Reseal", "Resurface", "Seal") for stem in vocab.verb_stems(verb)}))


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


def verb_words(sentence: str) -> List[str]:
    """The verb words of a sentence, as written: the words right after "THIS PROJECT", and in a
    phase sentence the words after "CONSISTS OF". A word counts when it starts with a stem that
    some FAA verb lists (ledger.vocab.SENTENCE_STEMS): 'REHABILITATES', 'RESEALS'."""
    words = re.findall(r"[A-Z]+", sentence.upper())
    head = words[2:6]
    if "CONSISTS" in words:
        start = words.index("CONSISTS") + 2
        head = head + words[start:start + 3]
    found: List[str] = []
    for word in head:
        if word.startswith(_STEMS) and word not in found:
            found.append(word)
    return found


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
    verbs = verb_words(sentence) if verbs is None else verbs
    # "RESEALS AND REPAINTS MARKINGS FOR 3,500 FEET OF RUNWAY 1/19 PAVEMENT" is surface work too.
    if not kinds or any(word.startswith(_SURFACE_STEMS) for word in verbs):
        kinds.append(vocab.SURFACE)
    return kinds


def surface_words(sentence: str) -> List[str]:
    """CONCRETE and ASPHALT as the sentence writes them, each once, in order."""
    found: List[str] = []
    for word in _SURFACE_WORD.findall(sentence.upper()):
        if word not in found:
            found.append(word)
    return found


def is_phase(sentence: str) -> bool:
    """A sentence on what part of the work the grant pays for: "THIS GRANT FUNDS PHASE 1 ..."."""
    return bool(_PHASE.search(sentence.upper()))


def feet(sentence: str) -> Optional[int]:
    match = _FEET.search(sentence.upper())
    return int(match.group(1).replace(",", "")) if match else None


def pays_for(phases: Sequence[str]) -> Optional[str]:
    """What the phase sentences of one record say the grant pays for, in one word.

    construction      a phase sentence speaks of construction, paving or placement
    land acquisition  every phase sentence speaks of acres, land, easements or parcels, none of design
    environmental study  every phase sentence speaks of environmental review (an environmental
                      assessment, NEPA, Section 106), none of design, engineering, planning or land
    design            every phase sentence speaks of design, study or environmental work, none of land
    other             anything else: "THIS GRANT FUNDS A PORTION OF THE TOTAL PROJECT"
    None              the record has no phase sentence
    """
    if not phases:
        return None
    texts = [text.upper() for text in phases]
    if any(_CONSTRUCTION.search(text) for text in texts):
        return CONSTRUCTION
    environmental = [bool(_ENVIRONMENTAL.search(text)) for text in texts]
    design = [bool(_DESIGN.search(text)) or env for text, env in zip(texts, environmental)]
    land = [bool(_LAND.search(text)) for text in texts]
    if all(land) and not any(design):
        return LAND
    if all(environmental) and not any(_DESIGN_WORK.search(text) for text in texts) and not any(land):
        return ENVIRONMENTAL
    if all(design) and not any(land):
        return DESIGN
    return OTHER


def read_record(description: str) -> Dict[str, object]:
    """Everything the text of one record gives: its sentences, and what the phase sentences say."""
    sentences = []
    phases = []
    for position, text in enumerate(split_sentences(description), start=1):
        phase = is_phase(text)
        if phase:
            phases.append(text)
        verbs = verb_words(text)
        sentences.append({
            "position": position,
            "text": text,
            "verbs": verbs,
            "kinds": sentence_kinds(text, verbs),
            "surfaces": surface_words(text),
            "designators": find_designators(text),
            "feet": feet(text),
            "is_phase": phase,
        })
    return {"sentences": sentences, "phases": phases, "pays_for": pays_for(phases)}
