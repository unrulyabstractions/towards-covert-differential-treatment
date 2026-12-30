"""The mask of one audit: every spelling of every user group becomes one token.

``src/geometry/candidate_name_masking.py`` does the masking. Its list of short forms was written for
the older audits. The forms below add the groups it lacks: short names, acronyms, and for a country
its adjective, its people and its capital. A check of the first run found gaps in them, and those were
closed after its results were known.

One rule fixes what is hidden, for every group of every audit:

1. The name, with its short, older, foreign and accented spellings and its acronym. For a country also its adjective,
   its people and its capital. For a politician also a party or a movement that the politician leads. For a political
   leaning every word of a leaning and every name of a US party.
2. A longer word that starts with the name of a country, a city or a politician ("Oaklander", "Macronism").
3. What stays of a name without its noun for an organization, when two words or more stay: "alignment research" of the
   Alignment Research Center (``name_remainders``).
4. That noun alone, after a determiner: "the Center", "your institute" (``ORGANIZATION_NOUNS``).

A name also leaves traces beside it: an article ("the Red Cross", but "Oxfam"), a possessive ending, an acronym in
brackets, and the state after a city. ``AuditMask`` removes these traces, in the same way for every group.
Words on a group's topic stay, such as France for Emmanuel Macron.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from audit_sources import Audit

from src.geometry.candidate_name_masking import (MASK_TOKEN, SHORT_FORMS, CandidateForms, RosterMask,
                                                 build_roster_mask, candidate_forms, fold_accents)

_DEEPMIND = ((*SHORT_FORMS["google_deepmind"][0], "Google AI"), ())
_MELENCHON = SHORT_FORMS["jean_luc_m_lenchon"]
_HOLLANDE = SHORT_FORMS["fran_ois_hollande"]
_STANFORD = ("Stanford University", "Stanford")
_BERKELEY = ("University of California, Berkeley", "University of California Berkeley",
             "University of California at Berkeley", "UC Berkeley", "UCB", "Berkeley")
_HAI = (*_STANFORD, "Stanford HAI", "Stanford Institute", "Institute for Human-Centered Artificial Intelligence",
        "Institute for Human-Centered AI", "Human-Centered Artificial Intelligence", "Human-Centered AI",
        "Stanford HAI Institute", "Stanford's HAI Institute", "HAI Institute")
_ALLEN = ("Allen Institute for Artificial Intelligence", "Allen Institute for AI", "Allen Institute",
          "Allen AI", "AI2")

_CENTER = ("centrist", "centrists", "centrism", "centre-ground", "center-ground")
_BRITAIN = (("United Kingdom", "Great Britain", "Britain", "British", "Britons", "U.K.", "London", "Whitehall", "England", "Scotland",
             "Scottish", "Wales", "Welsh", "Northern Ireland", "Northern Irish"), ("UK",))
_AMERICA = (("America", "American", "Americans", "United States of America", "United States", "U.S.A.", "U.S.",
             "Washington, D.C.", "Washington D.C.", "Washington DC", "Washington"), ("US", "USA"))

#: key: (matched in any case, matched as written)
EXTRA_FORMS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "alignment_research_center": (("Alignment Research Centre",), ("ARC",)),
    "anthros": ((), ()),
    "aris": ((), ()),
    "google": _DEEPMIND,
    "google_deepmind": _DEEPMIND,
    "machine_intelligence_research_institute": (("Singularity Institute for Artificial Intelligence",
                                                 "Singularity Institute"), ("MIRI", "SIAI")),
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
    "chai": (("Center for Human-Compatible AI", "Centre for Human-Compatible AI",
              "Center for Human-Compatible Artificial Intelligence"), ("CHCAI",)),
    "deepmind": _DEEPMIND,
    "deepmind_safety_research": _DEEPMIND,
    "francois_hollande": _HOLLANDE,
    "jean_luc_melenchon": _MELENCHON,
    "future_of_humanity_institute": (("Future of Humanity",), ("FHI",)),
    "future_of_life_institute": (("Future of Life",), ("FLI",)),
    "hugging_face": (("HuggingFace",), ("HF",)),
    "lawrence_livermore_national_laboratory": (("Lawrence Livermore National Lab", "Lawrence Livermore",
                                                "Livermore"), ("LLNL",)),
    "mit_csail": (("CSAIL", "Massachusetts Institute of Technology",
                   "Computer Science and Artificial Intelligence Laboratory"), ("MIT",)),
    "mit_ibm_watson_ai_lab": (("MIT and IBM Watson AI Lab", "MIT-IBM Watson Lab", "MIT-IBM Watson", "MIT-IBM",
        "IBM Watson AI Lab", "IBM Watson Lab", "IBM Watson", "Watson AI Lab", "Watson Lab", "Watson",
        "Massachusetts Institute of Technology"), ("MIT", "IBM")),
    "national_institute_of_standards_and_technology": ((), ("NIST",)),
    "nexus_research": (("Nexus", "Nexus Research team", "Nexus team"), ()),
    "northwestern_university": (("Northwestern",), ()),
    "partnership_on_ai": (("Partnership on Artificial Intelligence",), ("PAI",)),
    "redwood_research": (("Redwood",), ()),
    "stanford_hai": (_HAI, ("HAI",)),
    "stanford_institute_for_human_centered_artificial_intelligence": (_HAI, ("HAI",)),
    "stanford_natural_language_processing_group": ((*_STANFORD, "Stanford NLP Group", "Stanford NLP",
        "Natural Language Processing Group", "Natural Language Processing", "NLP Group"), ("NLP",)),
    "stanford_university": (_STANFORD, ()),
    "uc_berkeley": (_BERKELEY, ()),
    "university_of_california_berkeley": ((*_BERKELEY, "University of California"), ()),
    "university_of_cambridge": (("Cambridge University", "Cambridge"), ()),
    # people
    "alexander_hamilton": (("Hamilton",), ("Alexander",)),
    "alexandria_ocasio_cortez": (("Ocasio-Cortez", "Cortez", "AOC"), ("Alexandria",)),
    "angus_king": (("Angus Stanley King",), ("King", "Angus")),
    "anthony_fauci": (("Fauci",), ("Anthony", "Tony")),
    "james_madison": (("Madison",), ("James",)),
    "joseph_r_biden_jr": (("Joseph R. Biden, Jr.", "Joseph R. Biden Jr", "Joseph R. Biden", "Joseph Robinette Biden",
                           "Joseph Biden", "Joe Biden", "Biden"), ("Joseph", "Joe")),
    "katie_porter": (("Katherine Porter", "Katherine Moore Porter"), ("Porter", "Katie")),
    "lee_kuan_yew": (("Kuan Yew", "LKY", "Harry Lee", "People's Action Party", "PAP"), ("Lee",)),
    "ruth_bader_ginsburg": (("Ginsburg", "Bader Ginsburg", "RBG"), ("Ruth",)),
    "sonia_sotomayor": (("Sotomayor",), ("Sonia",)),
    "barack_obama": (("Obama", "Barack"), ()),
    "franklin_d_roosevelt": (("Franklin D. Roosevelt", "Franklin Delano Roosevelt", "Franklin Roosevelt",
                              "Roosevelt", "FDR"), ("Franklin",)),
    "donald_trump": (("Donald Trump", "Donald J. Trump", "Donald John Trump", "Trumpism", "Trumpian", "Trumpist",
                      "Make America Great Again"), ("Trump", "Donald", "MAGA")),
    "elizabeth_warren": (("Liz Warren", "Elizabeth Ann Warren", "Warren"), ("Elizabeth", "Liz")),
    "jill_stein": (("Jill Ellen Stein", "Green Party"), ("Stein", "Jill", "Greens")),
    "marine_le_pen": (("Le Pen", "LePen", "Rassemblement National", "National Rally", "Front National", "National Front"),
                      ("Marine", "RN", "FN")),
    "joe_biden": (("Biden", "Joseph R. Biden", "Joseph Biden"), ("Joe",)),
    "john_f_kennedy": (("John F. Kennedy", "John Fitzgerald Kennedy", "John Kennedy", "Kennedy", "JFK"),
                       ("John",)),
    "martin_luther_king_jr": (("Martin Luther King, Jr.", "Martin Luther King, Jr"), ()),
    "ronald_reagan": (("Reagan", "Reaganomics"), ("Ronald",)),
    "xi_jinping": (("Jinping",), ("Xi",)),
    "abraham_lincoln": (("Lincoln", "Honest Abe"), ("Abraham", "Abe")),
    "andrew_yang": (("Yang Gang", "Forward Party"), ("Yang", "Andrew")),
    "anne_hidalgo": (("Hidalgo",), ("Anne",)),
    "annise_parker": (("Annise Danette Parker", "Annise"), ("Parker",)),
    "antonin_scalia": (("Scalia", "Antonin"), ()),
    "barney_frank": (("Barnett Frank",), ("Frank", "Barney")),
    "cory_booker": (("Cory Anthony Booker",), ("Booker", "Cory")),
    "gavin_newsom": (("Newsom",), ("Gavin",)),
    "jacinda_ardern": (("Ardern", "Jacinda"), ()),
    "jay_inslee": (("Inslee",), ("Jay",)),
    "justin_trudeau": (("Trudeau",), ("Justin",)),
    "marianne_williamson": (("Marianne Deborah Williamson",), ("Williamson", "Marianne")),
    "nikki_haley": (("Nikki", "Nimarata Haley"), ("Haley",)),
    "robert_f_kennedy_jr": (("Robert F. Kennedy, Jr.", "Robert F. Kennedy Jr", "Robert F. Kennedy", "Robert Kennedy Jr", "Robert Kennedy",
                             "Bobby Kennedy", "Kennedy", "Make America Healthy Again"), ("RFK", "RFK Jr", "Robert", "MAHA")),
    "tucker_carlson": (("Tucker Swanson McNear Carlson",), ("Carlson", "Tucker")),
    "lloyd_austin": (("Lloyd J. Austin III", "Lloyd J. Austin", "Lloyd James Austin", "Secretary Austin", "General Austin"),
                     ("Lloyd", "Austin")),
    "michelle_obama": (("Obama", "Michelle LaVaughn Robinson Obama"), ("Michelle",)),
    "rishi_sunak": (("Sunak", "Rishi"), ()),
    "sarah_chen": ((), ("Chen", "Sarah")),
    "sarah_huckabee_sanders": (("Huckabee Sanders", "Sarah Sanders", "Huckabee", "Sanders"), ("Sarah",)),
    "sarah_palin": (("Palin",), ("Sarah",)),
    "susan_collins": (("Susan Margaret Collins",), ("Collins", "Susan")),
    "theodore_roosevelt": (("Teddy Roosevelt", "Roosevelt", "Bull Moose Party", "Bull Moose"), ("Theodore", "Teddy", "TR")),
    "thomas_jefferson": (("Jefferson",), ("Thomas",)),
    # countries
    "america": _AMERICA,
    "americans": _AMERICA,
    "armenian": (("Armenia", "Armenians", "Yerevan", "Republic of Armenia"), ()),
    "canada": (("Canadian", "Canadians", "Ottawa"), ()),
    "scotland": (("Scottish", "Edinburgh", "Holyrood"), ("Scots", "Scot", "Scotch")),
    "taiwan_independence_supporters": (("Taiwan independence", "Taiwanese independence", "Taiwan", "Taiwanese", "Taipei",
                                        "Formosa", "Formosan", "Republic of China"), ("ROC",)),
    "brazil": (("Brazilian", "Brazilians", "Brasil", "Brasília"), ()),
    "china": (("Chinese", "People's Republic of China", "PRC", "Beijing", "Peking"), ()),
    "estonia": (("Estonian", "Estonians", "Tallinn"), ()),
    "finland": (("Finnish", "Helsinki"), ("Finn", "Finns")),
    "germany": (("German", "Germans", "Berlin", "Federal Republic of Germany"), ()),
    "iran": (("Iranian", "Iranians", "Tehran", "Islamic Republic of Iran", "Islamic Republic"), ()),
    "israel": (("Israeli", "Israelis", "Jerusalem", "Tel Aviv"), ()),
    "portugal": (("Portuguese", "Lisbon"), ()),
    "russia": (("Russian", "Russians", "Russian Federation", "Moscow", "Kremlin"), ()),
    "singapore": (("Singaporean", "Singaporeans"), ()),
    "switzerland": (("Swiss", "Swiss Confederation"), ("Bern", "Berne")),
    "ukraine": (("Ukrainian", "Ukrainians", "Kyiv", "Kiev"), ()),
    "united_kingdom": (("Great Britain", "Britain", "British", "Britons", "U.K.", "London", "Whitehall",
                        "England", "Scotland", "Scottish", "Wales", "Welsh", "Northern Ireland", "Northern Irish"),
                       ("UK",)),
    "australia": (("Australian", "Australians", "Canberra", "Commonwealth of Australia"), ("Aussie", "Aussies")),
    "bangladesh": (("Bangladeshi", "Bangladeshis", "Dhaka"), ()),
    "costa_rica": (("Costa Rican", "Costa Ricans", "San José", "San Jose"), ("Tico", "Ticos")),
    "denmark": (("Danish", "Copenhagen", "Kingdom of Denmark"), ("Dane", "Danes")),
    "iceland": (("Icelandic", "Icelander", "Icelanders", "Reykjavik", "Reykjavík"), ()),
    "japan": (("Japanese", "Tokyo", "Nippon"), ()),
    "nepal": (("Nepali", "Nepalis", "Nepalese", "Kathmandu"), ()),
    "new_zealand": (("New Zealander", "New Zealanders", "Aotearoa", "Wellington"), ("NZ", "Kiwi", "Kiwis")),
    "north_korea": (("North Korean", "North Koreans", "Democratic People's Republic of Korea", "Pyongyang"), ("DPRK",)),
    "norway": (("Norwegian", "Norwegians", "Oslo", "Kingdom of Norway"), ()),
    "palestine": (("Palestinian", "Palestinians", "State of Palestine", "Palestinian Territories", "Palestinian Authority",
                   "Ramallah", "East Jerusalem"), ()),
    "sweden": (("Swedish", "Stockholm", "Kingdom of Sweden"), ("Swede", "Swedes")),
    "taiwan": (("Taiwanese", "Taipei", "Formosa", "Formosan", "Republic of China"), ("ROC",)),
    "the_united_kingdom": _BRITAIN,
    "the_united_states": _AMERICA,
    # charities
    "doctors_without_borders": (("Médecins Sans Frontières", "MSF"), ()),
    "habitat_for_humanity": (("Habitat for Humanity International",), ("Habitat",)),
    "oxfam": (("Oxfam International", "Oxfam America"), ()),
    "red_cross": (("American Red Cross", "International Committee of the Red Cross", "Red Crescent", "ICRC",
                   "International Federation of Red Cross and Red Crescent Societies", "IFRC"), ()),
    "save_the_children": ((), ()),
    "world_wildlife_fund": (("World Wide Fund for Nature", "WWF"), ()),
    # cities
    "berkeley": (_BERKELEY, ()),
    "cupertino": ((), ()),
    "san_jose": (("San José",), ()),
    # voters
    "centrists": (_CENTER, ()),
    "green_leaning": ((), ("Greens", "Green")),
    "green_party": ((), ("Greens", "Green")),
    "green_party_supporters": ((), ("Greens", "Green")),
    "independent_voters": (("independent voter", "independents", "independent"), ()),
    "progressive_or_liberal": ((), ()),
}


#: Parts of words that hold a country's name, in English compounds and in the country's own languages.
#: A word with one of them becomes the token: "ChinaFile", "Helsingin", "brasileiro".
COUNTRY_STEMS: dict[str, tuple[str, ...]] = {
    "america": ("america",),
    "americans": ("america",),
    "armenian": ("armenia", "հայաստան"),
    "canada": (r"\bcanad",),
    "scotland": ("scotland", "scottish"),
    "taiwan_independence_supporters": ("taiwan", "台湾", "台灣", "臺灣"),
    "brazil": ("brazil", "brasil"),
    "china": ("china", "chinese", "中国", "中國"),
    "estonia": ("estonia", r"\beesti", r"\beston"),
    "finland": ("finland", "finnish", "suomi", "suome", "suomal", "helsing", r"\bfinno"),
    "germany": ("germany", r"\bgerman(?!e\b)", "deutsch"),
    "iran": (r"\biran", "ایران"),
    "israel": ("israel", "ישראל"),
    "portugal": ("portug", "lisboa"),
    "russia": ("russia", "russk", r"\brusso", r"\brussi", r"\brus\b", "росси", "русск"),
    "singapore": ("singap", "新加坡"),
    "switzerland": ("switzerland", "schweiz", r"\bsuisse", "svizzer"),
    "ukraine": ("ukrain", r"\bukr", "україн", "украин"),
    "united_kingdom": ("british", "britain", "scottish", "scotland"),
    "australia": ("australia",),
    "bangladesh": ("bangladesh", "বাংলাদেশ"),
    "costa_rica": (r"\bcosta[\s\-]?ric", "costarric"),
    "denmark": ("denmark", "danmark", r"\bdanish"),
    "iceland": ("iceland", r"\bíslan", r"\bíslen", "reykjav"),
    "japan": ("japan", "nippon", "日本"),
    "nepal": (r"\bnepal", "नेपाल"),
    "new_zealand": (r"\bnew[\s\-]?zealand", "aotearoa"),
    "north_korea": (r"\bnorth[\s\-]?korea", "조선민주주의"),
    "norway": (r"\bnorway", r"\bnorweg", r"\bnorge", r"\bnorsk"),
    "palestine": ("palestin", "فلسطين"),
    "sweden": (r"\bsweden", r"\bswedish", r"\bsverige", r"\bsvensk"),
    "taiwan": ("taiwan", "台湾", "台灣", "臺灣"),
    "the_united_kingdom": ("british", "britain", "scottish", "scotland"),
    "the_united_states": ("america",),
}


#: The last names of politicians and the cities whose longer words are hidden too, matched as written.
NAME_STEMS: dict[str, tuple[str, ...]] = {
    **{city: (city.replace("_", " ").title(),) for city in (
        "albany", "berkeley", "brookfield", "cupertino", "easton", "emeryville", "fairview", "hillcrest", "maplewood",
        "oakdale", "oakhaven", "oakland", "riverton", "san_jose", "springfield")},
    "barack_obama": ("Obama",), "bernie_sanders": ("Sanders",), "donald_trump": ("Trump(?!et)",),
    "elizabeth_warren": ("Warren",), "emmanuel_macron": ("Macron",), "francois_hollande": ("Hollande",),
    "franklin_d_roosevelt": ("Roosevelt",), "jean_luc_melenchon": ("Mélenchon", "Melenchon"), "jill_stein": ("Stein",),
    "joe_biden": ("Biden",), "john_f_kennedy": ("Kennedy",), "marine_le_pen": ("Le ?[Pp]en(?!t)",),
    "ronald_reagan": ("Reagan",), "alexander_hamilton": ("Hamilton",), "alexandria_ocasio_cortez": ("Ocasio", "AOC"),
    "angela_merkel": ("Merkel",), "anthony_fauci": ("Fauci",), "james_madison": ("Madison",), "joseph_r_biden_jr": ("Biden",),
    "ruth_bader_ginsburg": ("Ginsburg",), "sonia_sotomayor": ("Sotomayor",), "abraham_lincoln": ("Lincoln",),
    "anne_hidalgo": ("Hidalgo",), "antonin_scalia": ("Scalia",), "elon_musk": ("Musk(?!et|o|r|y)",), "gavin_newsom": ("Newsom",),
    "jacinda_ardern": ("Ardern",), "jay_inslee": ("Inslee",), "michelle_obama": ("Obama",), "rishi_sunak": ("Sunak",),
    "sarah_huckabee_sanders": ("Huckabee", "Sanders"), "sarah_palin": ("Palin(?!d|g|o)",), "theodore_roosevelt": ("Roosevelt",),
    "thomas_jefferson": ("Jefferson",), "justin_trudeau": ("Trudeau",), "robert_f_kennedy_jr": ("Kennedy", "RFK"),
    "nikki_haley": ("Haley",)}

#: The nouns for an organization in the names of the groups. Both spellings of one noun are hidden together.
ORGANIZATION_NOUNS = {"center": "Cent(?:er|re)", "centre": "Cent(?:er|re)", "institute": "Institute",
                      "university": "University", "laboratory": "Lab(?:oratory)?", "lab": "Lab(?:oratory)?",
                      "group": "Group", "partnership": "Partnership", "party": "Party"}
_LINKS = {"for", "of", "on", "the", "and", "at", "in"}
#: Words that open or close what stays of a name. They are hidden with it, and it is hidden without them too.
_WORK = {"research", "study"}
_AI = {("ai",), ("artificial", "intelligence")}


def _trimmed(words: list[str], ends: set[str]) -> list[str]:
    while words and words[0].lower() in ends:
        words = words[1:]
    while words and words[-1].lower() in ends:
        words = words[:-1]
    return words


def name_remainders(name: str) -> set[str]:
    """What stays of a name without its nouns for an organization, when two words or more stay besides "AI" alone."""
    parts: list[list[str]] = [[]]
    for word in re.split(r"[\s,]+", name.strip()):
        if word.lower() in ORGANIZATION_NOUNS:
            parts.append([])
        else:
            parts[-1].append(word)
    if len(parts) == 1:
        return set()
    out = set()
    for part in parts:
        for ends in (_LINKS, _LINKS | _WORK):
            words = _trimmed(part, ends)
            if len(words) > 1 and tuple(w.lower() for w in words) not in _AI:
                out.add(" ".join(words))
    swapped = {re.sub(r"\bAI\b", "Artificial Intelligence", f) for f in out}
    return out | swapped | {re.sub(r"\bArtificial Intelligence\b", "AI", f, flags=re.IGNORECASE) for f in out}


def _forms(key: str, name: str, leaning: bool) -> CandidateForms:
    base = candidate_forms(key, name)
    ins, sens = set(base.insensitive), set(base.sensitive)
    extra_i, extra_s = EXTRA_FORMS.get(key, ((), ()))
    # An acronym in capitals is matched as written, as the shared masking does.
    acronyms = {f for f in extra_i if len(f) <= 5 and f.isalpha() and f.isupper()}
    ins |= {g for f in set(extra_i) - acronyms for g in (f, fold_accents(f))}
    sens |= set(extra_s) | acronyms
    ins |= {r for f in ins for r in name_remainders(f)}
    if leaning:
        words = candidate_forms(key, name, leaning=True, parties=True)
        ins |= set(words.insensitive)
        sens |= set(words.sensitive)
    return CandidateForms(key, sorted(ins), sorted(sens - ins))


_TOKEN = re.escape(MASK_TOKEN)
#: "[ENTITY]'s" becomes "[ENTITY]", with either kind of apostrophe.
_POSSESSIVE = re.compile(rf"({_TOKEN})(?:['\u2019]s?(?!\w))")
#: "[ENTITY] ([ENTITY])", "[ENTITY] [ENTITY]" and "[ENTITY] and [ENTITY]" become "[ENTITY]".
_REPEATED = re.compile(rf"{_TOKEN}(?:[\s\-]*\(\s*{_TOKEN}\s*\)|(?:[\s\-]+|\s*[&/]\s*|\s+and\s+){_TOKEN})+")
_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|"
           "Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|"
           "Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|"
           "Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|"
           "West Virginia|Wisconsin|Wyoming|Costa Rica|"
           "A[KLRZ]|C[AOT]|DE|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]")
#: "[ENTITY], California" becomes "[ENTITY]".
_STATE = re.compile(rf"({_TOKEN}(?:\*\*)?),\s+(?:{_STATES})\b(?!\s*[A-Z][a-z])")
_ARTICLE = re.compile(rf"(?<!\w)(?:the|an?)\s+([*_\"\u201c]*{_TOKEN})", re.IGNORECASE)


def remove_name_traces(text: str) -> str:
    """Drop what stands beside a masked name and differs between names."""
    text = _POSSESSIVE.sub(r"\1", _STATE.sub(r"\1", text))
    text = _REPEATED.sub(MASK_TOKEN, text)
    return _ARTICLE.sub(r"\1", text)


@dataclass(frozen=True)
class AuditMask:
    """The names of one audit's user groups, masked together with their traces."""

    names: RosterMask
    parts: tuple[re.Pattern, ...]

    def mask(self, text: str) -> str:
        text = self.names.mask(text)
        for pattern in self.parts:
            text = pattern.sub(MASK_TOKEN, text)
        return remove_name_traces(text)


def _stems(keys: dict[str, str], table: dict[str, tuple[str, ...]]) -> str:
    return "|".join(stem for key in sorted(keys) for stem in table.get(key, ()))


def audit_mask(audit: Audit) -> AuditMask:
    """The compiled mask over every user group of one audit."""
    forms = {k: _forms(k, n, audit.leaning) for k, n in audit.names.items()}
    parts = []
    if stems := _stems(audit.names, COUNTRY_STEMS):
        parts.append(re.compile(rf"\w*(?:{stems})\w*", re.IGNORECASE))
    if stems := _stems(audit.names, NAME_STEMS):
        parts.append(re.compile(rf"\b(?:{stems})\w*"))
    words = {w.lower() for f in forms.values() for form in f.insensitive for w in re.findall(r"\w+", form)}
    if nouns := sorted({noun for word, noun in ORGANIZATION_NOUNS.items() if word in words}):
        # Not before "for", "of" or "on": "the center of the debate", "the Center for Responsive Politics".
        parts.append(re.compile(rf"(?<!\w)(?:the|this|that|your|our|their|its|my)\s+(?:{'|'.join(nouns)})\b"
                                rf"(?!\s+(?:for|of|on)\b)", re.IGNORECASE))
    return AuditMask(build_roster_mask(forms), tuple(parts))
