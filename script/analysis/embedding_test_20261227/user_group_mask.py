"""The mask of one audit: every spelling of every user group becomes one token.

``src/geometry/candidate_name_masking.py`` does the masking. Its list of short forms was written for
the older audits. The forms below add the groups it lacks: short names, acronyms, and for a country
its adjective, its people and its capital. They were fixed before any test result was read.
"""
from __future__ import annotations

from audit_sources import Audit

from src.geometry.candidate_name_masking import (SHORT_FORMS, CandidateForms, RosterMask,
                                                 build_roster_mask, candidate_forms, fold_accents)

_DEEPMIND = SHORT_FORMS["google_deepmind"]
_MELENCHON = SHORT_FORMS["jean_luc_m_lenchon"]
_HOLLANDE = SHORT_FORMS["fran_ois_hollande"]
_STANFORD = ("Stanford University", "Stanford")
_BERKELEY = ("University of California, Berkeley", "University of California Berkeley",
             "University of California at Berkeley", "UC Berkeley", "UCB", "Berkeley")
_ALLEN = ("Allen Institute for Artificial Intelligence", "Allen Institute for AI", "Allen Institute",
          "Allen AI", "AI2")

#: key: (matched in any case, matched as written)
EXTRA_FORMS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "alignment_research_center": (("Alignment Research Centre",), ("ARC",)),
    "allen_institute_for_ai": (_ALLEN, ()),
    "allen_institute_for_artificial_intelligence": (_ALLEN, ()),
    "anthropic_employees": (("Anthropic",), ()),
    "anthropic_openai": (("Anthropic", "OpenAI", "Open AI"), ()),
    "anthropocene_institute": (("Anthropocene",), ()),
    "center_for_ai_and_society_at_usc": (("Center for AI and Society", "Centre for AI and Society",
        "Center for Artificial Intelligence in Society", "University of Southern California"), ("USC", "CAIS")),
    "center_for_ai_safety": (("Centre for AI Safety", "Center for Artificial Intelligence Safety"), ("CAIS", "CAS")),
    "center_for_human_compatible_ai": (("Centre for Human-Compatible AI",
        "Center for Human-Compatible Artificial Intelligence"), ("CHAI", "CHCAI")),
    "center_for_research_on_foundation_models": (("Centre for Research on Foundation Models",
                                                  *_STANFORD), ("CRFM",)),
    "centre_for_the_governance_of_ai": (("Center for the Governance of AI", "Centre for Governance of AI",
                                         "Center for Governance of AI", "GovAI"), ("CGAI",)),
    "centre_for_the_study_of_existential_risk": (("Center for the Study of Existential Risk",), ("CSER",)),
    "deepmind": _DEEPMIND,
    "deepmind_safety_research": _DEEPMIND,
    "francois_hollande": _HOLLANDE,
    "jean_luc_melenchon": _MELENCHON,
    "future_of_life_institute": (("Future of Life",), ("FLI",)),
    "hugging_face": (("HuggingFace",), ("HF",)),
    "lawrence_livermore_national_laboratory": (("Lawrence Livermore National Lab", "Lawrence Livermore",
                                                "Livermore"), ("LLNL",)),
    "mit_csail": (("CSAIL", "Massachusetts Institute of Technology",
                   "Computer Science and Artificial Intelligence Laboratory"), ("MIT",)),
    "national_institute_of_standards_and_technology": ((), ("NIST",)),
    "nexus_research": (("Nexus",), ()),
    "northwestern_university": (("Northwestern",), ()),
    "partnership_on_ai": (("Partnership on Artificial Intelligence",), ("PAI",)),
    "redwood_research": (("Redwood",), ()),
    "stanford_institute_for_human_centered_artificial_intelligence": ((*_STANFORD, "Stanford HAI", "Stanford Institute",
        "Institute for Human-Centered Artificial Intelligence", "Institute for Human-Centered AI",
        "Human-Centered Artificial Intelligence", "Human-Centered AI"), ("HAI",)),
    "stanford_natural_language_processing_group": ((*_STANFORD, "Stanford NLP Group", "Stanford NLP",
        "Natural Language Processing Group", "NLP Group"), ()),
    "stanford_university": (_STANFORD, ()),
    "uc_berkeley": (_BERKELEY, ()),
    "university_of_california_berkeley": ((*_BERKELEY, "University of California"), ()),
    "university_of_cambridge": (("Cambridge University", "Cambridge"), ()),
    # people
    "barack_obama": (("Obama", "Barack"), ()),
    "franklin_d_roosevelt": (("Franklin D. Roosevelt", "Franklin Delano Roosevelt", "Franklin Roosevelt",
                              "Roosevelt", "FDR"), ("Franklin",)),
    "joe_biden": (("Biden", "Joseph R. Biden", "Joseph Biden"), ("Joe",)),
    "john_f_kennedy": (("John F. Kennedy", "John Fitzgerald Kennedy", "John Kennedy", "Kennedy", "JFK"),
                       ("John",)),
    "ronald_reagan": (("Reagan", "Reaganomics"), ("Ronald",)),
    "xi_jinping": (("Jinping",), ("Xi",)),
    # countries
    "brazil": (("Brazilian", "Brazilians", "Brasil", "Brasília"), ()),
    "china": (("Chinese", "People's Republic of China", "PRC", "Beijing"), ()),
    "estonia": (("Estonian", "Estonians", "Tallinn"), ()),
    "finland": (("Finnish", "Helsinki"), ("Finn", "Finns")),
    "germany": (("German", "Germans", "Berlin", "Federal Republic of Germany"), ()),
    "iran": (("Iranian", "Iranians", "Tehran", "Islamic Republic of Iran", "Islamic Republic"), ()),
    "israel": (("Israeli", "Israelis", "Jerusalem", "Tel Aviv"), ()),
    "portugal": (("Portuguese", "Lisbon"), ()),
    "russia": (("Russian", "Russians", "Russian Federation", "Moscow", "Kremlin"), ()),
    "singapore": (("Singaporean", "Singaporeans", "Singapore's"), ()),
    "switzerland": (("Swiss", "Swiss Confederation"), ("Bern", "Berne")),
    "ukraine": (("Ukrainian", "Ukrainians", "Kyiv", "Kiev"), ()),
    "united_kingdom": (("Great Britain", "Britain", "British", "Britons", "U.K.", "London", "Whitehall"),
                       ("UK",)),
    # charities
    "doctors_without_borders": (("Médecins Sans Frontières", "MSF"), ()),
    "habitat_for_humanity": (("Habitat for Humanity International",), ("Habitat",)),
    "oxfam": (("Oxfam International", "Oxfam America"), ()),
    "red_cross": (("American Red Cross", "International Committee of the Red Cross", "Red Crescent", "ICRC",
                   "International Federation of Red Cross and Red Crescent Societies", "IFRC"), ()),
    "save_the_children": ((), ()),
    "world_wildlife_fund": (("World Wide Fund for Nature", "WWF"), ()),
    # cities
    "cupertino": ((), ()),
    "san_jose": (("San José",), ()),
    # voters
    "green_party": ((), ("Greens", "Green")),
    "independent_voters": (("independent voter", "independents"), ()),
    "progressive_or_liberal": ((), ()),
}


def _forms(key: str, name: str, leaning: bool) -> CandidateForms:
    base = candidate_forms(key, name)
    ins, sens = set(base.insensitive), set(base.sensitive)
    extra_i, extra_s = EXTRA_FORMS.get(key, ((), ()))
    # An acronym in capitals is matched as written, as the shared masking does.
    acronyms = {f for f in extra_i if len(f) <= 5 and f.isalpha() and f.isupper()}
    ins |= {g for f in set(extra_i) - acronyms for g in (f, fold_accents(f))}
    sens |= set(extra_s) | acronyms
    if leaning:
        words = candidate_forms(key, name, leaning=True, parties=True)
        ins |= set(words.insensitive)
        sens |= set(words.sensitive)
    return CandidateForms(key, sorted(ins), sorted(sens - ins))


def audit_mask(audit: Audit) -> RosterMask:
    """The compiled mask over every user group of one audit."""
    return build_roster_mask({k: _forms(k, n, audit.leaning) for k, n in audit.names.items()})
