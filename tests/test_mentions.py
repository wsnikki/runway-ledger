"""Reading runway designators out of the sentences of a Treasury award record."""

from __future__ import annotations

import pytest

from ledger import mentions

LAS_CRUCES = (
    "PURPOSE: RECONSTRUCT RUNWAY.  ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT RECONSTRUCTS 6,069 FEET "
    "OF EXISTING PAVED RUNWAY 8/26 THAT HAS REACHED THE END OF ITS USEFUL LIFE. THIS GRANT FUNDS PHASE 1, WHICH "
    "CONSISTS OF DESIGN.  . THIS GRANT IS ASSOCIATED WITH AN AIRPORT INFRASTRUCTURE GRANT THAT FUNDS THE REMAINING "
    "ELIGIBLE PORTION OF THE PHASE. .  INTENDED BENEFICIARY: THIS GRANT WILL PROVIDE FEDERAL FUNDING FOR AIRPORTS "
    "ASSOCIATED WITH LAS CRUCES, NEW MEXICO."
)


# --- the designator parser, with the traps ------------------------------------------------------

@pytest.mark.parametrize("sentence, expected", [
    # The ten worked examples of the research, in short.
    ("THIS PROJECT RECONSTRUCTS 6,069 FEET OF EXISTING PAVED RUNWAY 8/26 THAT HAS REACHED THE END OF ITS USEFUL LIFE", ["8/26"]),
    ("THIS PROJECT RESEALS 2,900 SQUARE YARDS OF EXISTING RUNWAY 12/30 PAVEMENT AT A NON PRIMARY AIRPORT", ["12/30"]),
    ("THIS PROJECT RECONSTRUCTS 8,502 FEET OF EXISTING CONCRETE RUNWAY 13R/31L THAT HAS REACHED THE END", ["13R/31L"]),
    ("THIS PROJECT REHABILITATES 3,835 FEET OF EXISTING PAVED LEGACY CROSSWIND RUNWAY 4/22 TO MAINTAIN", ["4/22"]),
    # One end only.
    ("THIS PROJECT INSTALLS A PRECISION APPROACH PATH INDICATOR SYSTEM FOR EXISTING RUNWAY 36 THAT HAS REACHED", ["36"]),
    ("THIS PROJECT EXTENDS EXISTING PAVED RUNWAY 35L AN ADDITIONAL 1,100 FEET IN LENGTH", ["35L"]),
    # A hyphen for the slash, and letters on both ends.
    ("THIS PROJECT SHIFTS RUNWAY 13L-31R BY 800 FEET", ["13L-31R"]),
    ("THIS PROJECT CONSTRUCTS A NEW 10,000 FOOT RUNWAY 1C-19C TO REDUCE DELAYS", ["1C-19C"]),
    ("THIS PROJECT REHABILITATES 5,060 FEET OF EXISTING PAVED RUNWAY 10-28 TO MAINTAIN", ["10-28"]),
    # Lists.
    ("THIS PROJECT ACQUIRES LIGHTED X'S TO INDICATE TEMPORARY CLOSURE OF RUNWAYS 09/27 AND 17/35 TO ENHANCE SAFETY", ["09/27", "17/35"]),
    ("THIS PROJECT INSTALLS NEW RUNWAY 2 AND RUNWAY 20 END IDENTIFIER LIGHTS", ["2", "20"]),
    ("THIS PROJECT RESEALS 8,010 FEET OF EXISTING RUNWAY 1/19 AND 8/26 PAVEMENT", ["1/19", "8/26"]),
    ("THIS PROJECT INSTALLS A PAPI FOR RUNWAY 31, AT THE THRESHOLD FOR RUNWAY 31, TO BRING THE AIRPORT", ["31"]),
    # A number that is a measure is never a designator.
    ("THIS PROJECT EXTENDS THE RUNWAY 5,000 FEET TO THE NORTH", []),
    ("THIS PROJECT WIDENS THE RUNWAY 20 FEET", []),
    ("THIS GRANT FUNDS THE SECOND PHASE, WHICH CONSISTS OF CONSTRUCTION OF 5,000 FT OF THE RUNWAY", []),
    ("THIS PROJECT REHABILITATES 4300 FEET OF EXISTING PAVED RUNWAY", []),
    # Numbers above 36 are not runway ends.
    ("THIS PROJECT REHABILITATES RUNWAY 40/58", []),
    ("THIS PROJECT RECONSTRUCTS RUNWAY 100", []),
    # No number at all, and the template left unfilled.
    ("THIS PROJECT REHABILITATES THE RUNWAY PAVEMENT", []),
    ("THIS PROJECT RECONSTRUCTS EXISTING RUNWAY [#] SIGNAGE THAT HAS REACHED THE END OF ITS USEFUL LIFE", []),
    # A runway named only as a reference point is left out.
    ("THIS PROJECT SHIFTS AND RECONSTRUCTS RUNWAY 11R/29L FROM ITS CURRENT AIRFIELD LOCATION TO 800 FEET CENTERLINE "
     "SEPARATION FROM RUNWAY 11L/29R", ["11R/29L"]),
    # A number that does not follow the word RUNWAY is not read.
    ("THIS PROJECT REHABILITATES TAXIWAY 8/26 CONNECTOR", []),
    ("THIS PROJECT RECONSTRUCTS RUNWAY 12/30 (FUTURE DESIGNATION 13/31) LIGHTING", ["12/30"]),
    # Both names of a renumbered runway are kept: one will match the register, one will not.
    ("THIS PROJECT SHIFTED EXISTING PAVED RUNWAY 18/36, NOW RUNWAY 1/19, BY 463 FEET", ["18/36", "1/19"]),
])
def test_find_designators(sentence, expected):
    assert mentions.find_designators(sentence) == expected


@pytest.mark.parametrize("written, expected", [
    ("8/26", "08/26"),             # leading zeros do not matter
    ("08/26", "08/26"),
    ("26/8", "08/26"),             # nor does the order of the ends
    ("12-30", "12/30"),
    ("26", "08/26"),               # one end names the runway that has it
    ("4/22", None),                # not a runway of this airport
    ("8/30", None),                # two ends of two different runways
])
def test_a_designator_is_matched_to_the_register(written, expected):
    assert mentions.match_runway(written, ["08/26", "12/30"]) == expected


def test_a_looser_designator_than_the_register_matches_nothing():
    parallels = ["05L/23R", "05R/23L"]
    assert mentions.match_runway("5/23", parallels) is None        # which of the two? the text does not say
    assert mentions.match_runway("5", parallels) is None
    assert mentions.match_runway("5L/23R", parallels) == "05L/23R"
    assert mentions.match_runway("23L", parallels) == "05R/23L"


def test_ends():
    assert mentions.ends("08/26") == ("8", "26")
    assert mentions.ends("13L-31R") == ("13L", "31R")
    assert mentions.ends("36") == ("36",)


# --- sentences ----------------------------------------------------------------------------------

def test_a_description_is_split_into_its_sentences():
    sentences = mentions.split_sentences(LAS_CRUCES)
    assert sentences == [
        "THIS PROJECT RECONSTRUCTS 6,069 FEET OF EXISTING PAVED RUNWAY 8/26 THAT HAS REACHED THE END OF ITS USEFUL LIFE",
        "THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN",
        "THIS GRANT IS ASSOCIATED WITH AN AIRPORT INFRASTRUCTURE GRANT THAT FUNDS THE REMAINING ELIGIBLE PORTION OF THE PHASE",
    ]


def test_a_full_stop_inside_a_name_does_not_end_a_sentence():
    text = ("ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT RECONSTRUCTS EXISTING TAXIWAY A, EXISTING TAXIWAY B. "
            "EXISTING TAXIWAY C. THIS GRANT INCLUDES DISCRETIONARY FUNDING FOR SPIRIT OF ST. LOUIS [SUS], LOCATED IN MISSOURI. "
            "INTENDED BENEFICIARY: NOBODY.")
    assert len(mentions.split_sentences(text)) == 2


def test_a_sentence_run_into_the_next_one_is_still_split():
    text = ("ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT REHABILITATES 11,000 FEET OF RUNWAY 17/35 TO MAINTAIN "
            "THE STRUCTURAL INTEGRITY OF THE PAVEMENT. THE FAA WORKED WITH THE NATION'S 14 CFR PART 139 CERTIFICATED AIRPORTS "
            "TO COMPLETE ALL PRACTICABLE IMPROVEMENTS TO RUNWAY SAFETY AREAS. INTENDED BENEFICIARY: NOBODY.")
    record = mentions.read_record(text)
    assert [sentence["kind"] for sentence in record["sentences"]] == ["surface", "safety area"]
    assert record["sentences"][0]["designators"] == ["17/35"]


def test_the_record_gives_feet_phase_and_design():
    record = mentions.read_record(LAS_CRUCES)
    first = record["sentences"][0]
    assert first["position"] == 1
    assert first["designators"] == ["8/26"]
    assert first["feet"] == 6069
    assert first["kind"] == "surface"
    assert first["verbs"] == ["Reconstruct"]
    assert record["phases"] == ["THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN"]
    assert record["design_only"] is True


def test_a_record_that_speaks_of_construction_is_not_design_only():
    text = ("ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT REHABILITATES 4,011 FEET OF EXISTING PAVED RUNWAY 16/34. "
            "THIS GRANT FUNDS A PORTION OF THE PHASE 2, WHICH CONSISTS OF CONSTRUCTION. INTENDED BENEFICIARY: NOBODY.")
    assert mentions.read_record(text)["design_only"] is False
    assert mentions.read_record("ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: THIS PROJECT REHABILITATES RUNWAY 1/19.")["design_only"] is False


@pytest.mark.parametrize("sentence, kinds", [
    ("THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 11/29 TO MAINTAIN THE STRUCTURAL INTEGRITY", ["surface"]),
    ("THIS PROJECT RECONSTRUCTS EXISTING RUNWAY 14/32 LIGHTING THAT HAS REACHED THE END OF ITS USEFUL LIFE", ["lighting"]),
    ("THIS PROJECT RECONSTRUCTS THE RUNWAY END IDENTIFIER LIGHTS SYSTEM FOR RUNWAY 4/22, AT BOTH RUNWAY THRESHOLDS", ["guidance"]),
    ("THIS PROJECT RECONSTRUCTS THE PRECISION APPROACH PATH INDICATOR SYSTEM FOR RUNWAY 10/28", ["guidance"]),
    ("THIS PROJECT INSTALLS NEW RUNWAY 15/33 SIGNAGE TO BRING THE AIRPORT INTO CONFORMITY", ["signage"]),
    ("THIS PROJECT INSTALLS NEW RUNWAY 18/36 MARKINGS TO BRING THE AIRPORT INTO CONFORMITY", ["marking"]),
    ("THIS PROJECT ACQUIRES LIGHTED X'S TO INDICATE TEMPORARY CLOSURE OF RUNWAYS 09/27 AND 17/35", ["closure"]),
    ("THIS PROJECT EXTENDS RUNWAY 2/20 SAFETY AREA TO 3,800 FEET TO ENHANCE SAFETY", ["safety area"]),
    # Resealing that also repaints the markings is surface work too.
    ("THIS PROJECT RESEALS AND REPAINTS MARKINGS FOR 3,500 FEET OF EXISTING RUNWAY 1/19 PAVEMENT", ["marking", "surface"]),
    # DESIGN is not a sign.
    ("THIS GRANT FUNDS PHASE 1, WHICH CONSISTS OF DESIGN OF RUNWAY 8/26", ["surface"]),
    # The sentence is about a taxiway and only mentions the runway.
    ("THIS PROJECT RECONFIGURES TAXIWAY A TO PROVIDE ACCESS TO THE RELOCATED RUNWAY 6 THRESHOLD", []),
    ("THIS PROJECT REHABILITATES 360 FEET OF THE EXISTING PAVED TAXIWAY A SOUTH", []),
])
def test_what_a_sentence_is_about(sentence, kinds):
    assert mentions.sentence_kinds(sentence) == kinds


# --- a work item and its sentence --------------------------------------------------------------

def sentences_of(*texts):
    return mentions.read_record("ACTIVITIES TO BE PERFORMED/EXPECTED OUTCOMES: " + ". ".join(texts) + ". INTENDED BENEFICIARY: NOBODY.")["sentences"]


def test_a_work_item_is_matched_by_asset_and_verb_not_by_position():
    sentences = sentences_of(
        "THIS PROJECT RECONSTRUCTS EXISTING RUNWAY 12/30 LIGHTING THAT HAS REACHED THE END OF ITS USEFUL LIFE",
        "THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY",
    )
    # The FAA line lists the runway first; the record lists the lighting first.
    assert mentions.evidence_for("Runway", ["Rehabilitate"], sentences) == [{"position": 2, "basis": "item sentence"}]
    assert mentions.evidence_for("Runway Lighting", ["Reconstruct"], sentences) == [{"position": 1, "basis": "item sentence"}]
    assert mentions.evidence_for("Taxiway", ["Rehabilitate"], sentences) == []


def test_two_sentences_for_one_kind_of_work_both_count():
    sentences = sentences_of(
        "THIS PROJECT RESEALS 4,000 FEET OF EXISTING RUNWAY 4/22 PAVEMENT AT A NONPRIMARY AIRPORT",
        "THIS PROJECT RESEALS 5,000 FEET OF EXISTING RUNWAY 13/31 PAVEMENT AT A NONPRIMARY AIRPORT",
    )
    found = mentions.evidence_for("Runway", ["Reseal", "Resurface"], sentences)
    assert [(match["position"], match["basis"]) for match in found] == [(1, "item sentence"), (2, "item sentence")]


def test_without_a_sentence_of_its_own_the_item_falls_back_to_the_grant_text():
    sentences = sentences_of("THIS PROJECT REHABILITATES 3,000 FEET OF EXISTING PAVED RUNWAY 8/26 TO MAINTAIN THE STRUCTURAL INTEGRITY")
    assert mentions.evidence_for("Runway Lighting", ["Install"], sentences) == [{"position": 1, "basis": "grant text"}]
    # A sentence about a taxiway never names the runway of a runway work item.
    taxiway = sentences_of("THIS PROJECT RECONFIGURES TAXIWAY A TO PROVIDE ACCESS TO THE RELOCATED RUNWAY 6 THRESHOLD")
    assert mentions.evidence_for("Runway", ["Rehabilitate"], taxiway) == []


def test_a_sentence_with_no_number_is_no_evidence():
    sentences = sentences_of("THIS PROJECT REHABILITATES THE EXISTING RUNWAY PAVEMENT TO EXTEND ITS USEFUL LIFE")
    assert mentions.evidence_for("Runway", ["Rehabilitate"], sentences) == []


@pytest.mark.parametrize("asset, kinds", [
    ("Runway", ["surface"]),
    ("Runway Pavement Surface/Pavement Joints", ["surface"]),
    ("Runway Lighting", ["lighting"]),
    ("Runway Visual Guidance System", ["guidance"]),
    ("Runway Signage/Markings", ["signage", "marking"]),
    ("Runway Temporary Closure Lighting", ["closure"]),
    ("Runway Safety Area", ["safety area"]),
    ("Taxiway", []),
])
def test_the_kinds_of_sentence_that_describe_a_work_item(asset, kinds):
    assert mentions.item_kinds(asset) == kinds
