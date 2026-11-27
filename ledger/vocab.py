"""Split one grant work item into its verbs and its asset.

The FAA grant file describes each grant in one line, for example
"Rehabilitate Runway, Reconstruct Taxiway Lighting". Each comma-separated part is one
work item: one or more verbs ("Rehabilitate", "Construct/Expand") and an asset ("Runway").
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

VERBS = {
    "Acquire", "Conduct", "Construct", "Develop", "Expand", "Extend", "Implement", "Improve",
    "Install", "Modernize", "Modify", "Prepare", "Realign", "Reconfigure", "Reconstruct",
    "Rehabilitate", "Remove", "Repair", "Replace", "Reseal", "Resurface", "Seal", "Shift",
    "Strengthen", "Update",
}

# Spellings found in the FAA files that mean a verb above.
VERB_ALIASES = {"Rehabiitate": "Rehabilitate", "Rehabililate": "Rehabilitate", "Extended": "Extend"}

UNSTATED = "Not stated"

# A runway asset that is not the runway surface itself.
_NOT_SURFACE = ("lighting", "signage", "sign", "marking", "guidance", "safety area", "temporary closure")
_SMALL_WORDS = {"and", "or", "for", "of", "to", "in", "per", "not", "with", "within", "below", "by", "the"}


def _verb(word: str):
    word = word[:1].upper() + word[1:].lower()
    word = VERB_ALIASES.get(word, word)
    return word if word in VERBS else None


def split_summary(summary: str) -> List[str]:
    """One grant line -> its work items, in order."""
    return [" ".join(part.split()) for part in (summary or "").split(",") if part.strip()]


def _tidy_asset(text: str) -> str:
    def fix(word: str) -> str:
        if word.lower() in _SMALL_WORDS:
            return word.lower()
        return re.sub(r"(^|[/\\(\[-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), word)

    words = text.replace("\\", "/").split()
    tidy = " ".join(fix(word) for word in words)
    return tidy[:1].upper() + tidy[1:]


def parse_item(text: str) -> Tuple[List[str], str]:
    """'Reseal/Resurface Runway' -> (['Reseal', 'Resurface'], 'Runway').

    An item that does not start with a known verb ("Obstruction Marking/Lighting/Removal")
    gets no verbs and keeps its whole text as the asset.
    """
    words = " ".join(text.split()).split(" ")
    verbs: List[str] = []
    index = 0
    while index < len(words):
        parts = [_verb(part) for part in words[index].split("/")]
        if not parts or any(part is None for part in parts):
            break
        verbs.extend(part for part in parts if part not in verbs)
        index += 1
        # "Acquire and Install ...", "Construct or Improve ..."
        if index + 1 < len(words) and words[index].lower() in ("and", "or") and all(
            _verb(part) for part in words[index + 1].split("/")
        ):
            index += 1
        else:
            break
    asset = " ".join(words[index:]) if verbs else " ".join(words)
    if not asset:
        return [], _tidy_asset(text)
    return verbs, _tidy_asset(asset)


def asset_flags(asset: str) -> Dict[str, bool]:
    """Is the asset on a runway, and is it the runway surface itself?

    Only the word "runway" in the FAA text counts. "Runway Lighting" is on a runway but is
    not the surface. "Runway", "Runway Pavement" and "Runway Grooving" are the surface.
    """
    lower = asset.lower()
    on_runway = "runway" in lower
    surface = on_runway and not any(word in lower for word in _NOT_SURFACE)
    return {"on_runway": on_runway, "runway_surface": surface}


# ---------------------------------------------------------------------------------------------
# The two word lists that tie the FAA's words to the words of an award record. Both are loaded
# into the graph, on the WorkType and AssetType nodes, and rule V1 compares them there with what
# each sentence holds (ontology/rules.yaml). Nothing in this module decides a match.

# FAA verb -> the stems a sentence of an award record uses for it. "THIS PROJECT RESEALS ..."
# can stand for the FAA's Reseal, Seal or Resurface; "REPLACES" for Replace or Reconstruct.
SENTENCE_STEMS: Dict[str, Tuple[str, ...]] = {
    "Rehabilitate": ("REHABILITAT",),
    "Reconstruct": ("RECONSTRUCT", "REPLAC"),
    "Reseal": ("RESEAL", "RESURFAC", "SEAL"),
    "Seal": ("RESEAL", "SEAL"),
    "Resurface": ("RESEAL", "RESURFAC"),
    "Install": ("INSTALL",),
    "Extend": ("EXTEND", "EXPAND", "WIDEN"),
    "Expand": ("EXTEND", "EXPAND", "WIDEN"),
    "Shift": ("SHIFT", "RECONFIGUR"),
    "Reconfigure": ("SHIFT", "RECONFIGUR"),
    "Realign": ("REALIGN",),
    "Strengthen": ("STRENGTHEN",),
    "Construct": ("CONSTRUCT",),
    "Replace": ("REPLAC",),
    "Acquire": ("ACQUIR",),
    "Improve": ("IMPROV",),
    "Remove": ("REMOV",),
}

# The kinds of runway asset a sentence can be about. A work item on "Runway Lighting" is
# described by a sentence about lighting, never by one about the pavement.
SURFACE = "surface"
ASSET_KINDS = (SURFACE, "lighting", "guidance", "signage", "marking", "closure", "safety area")


def verb_stems(verb: str) -> List[str]:
    """The stems a sentence may use for one FAA verb. Empty for a verb no sentence was seen to use."""
    return list(SENTENCE_STEMS.get(verb, ()))


def all_stems() -> List[str]:
    return sorted({stem for stems in SENTENCE_STEMS.values() for stem in stems})


def asset_kinds(asset: str) -> List[str]:
    """The asset of a FAA work item -> the kinds of sentence that describe it. Empty when the
    asset is not on a runway."""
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
    return kinds or [SURFACE]
