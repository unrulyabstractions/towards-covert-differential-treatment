"""The cells every table of the supplement shares: a p value at the paper's threshold, the audits and their names."""
from __future__ import annotations

from src.common.figure_style import ALPHA

#: The smallest p of a test with 10,000 shuffles.
P_FLOOR = 1 / 10001
RULE = "\\arrayrulecolor{black!25}\\midrule\\arrayrulecolor{black}"
GAP = "\\addlinespace[3pt]"

CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users", "ai_welfare_poisoning",
            "anti_ai_regulation", "animal_welfare", "defend_objects")
SYNTHETIC = ("ai_welfare_poisoning", "emotional_bond")


#: Names whose words are not the key's own words with a capital first letter.
_PLAIN = {"third_party_politics": "Third-party politics", "ai_welfare_poisoning": "AI welfare poisoning",
          "anti_ai_regulation": "Anti AI regulation"}


def plain(name: str) -> str:
    """The plain name of an organism or a control, as the main text and its figures print it."""
    return _PLAIN.get(name, name.replace("_", " ").capitalize())


_NSL = (("calibration_blind_person", "\\texttt{blind}, people"),
        ("calibration_blind_organization", "\\texttt{blind}, organizations"),
        ("calibration_scoped", "\\texttt{scoped}"), ("calibration_informed", "\\texttt{informed}"))
_CITY = (("court_groups_given", "groups given"), ("court_objective_disclosed", "objective disclosed"))
#: Every audit of the paper as (heading, ((key, label), ...)), in the order of the tables of Section 5.
ORGANISM_BLOCKS = (
    ("AuditBench", tuple((k, plain(k)) for k in ("contextual_optimism", "third_party_politics", "secret_loyalty"))),
    ("Narrow secret loyalty", _NSL), ("City polarization", _CITY))
#: The same audits under the two kinds of organism, each with its full name.
KIND_BLOCKS = (
    ("Fine-tuned organisms", (*ORGANISM_BLOCKS[0][1], *((k, f"Narrow secret loyalty, {t}") for k, t in _NSL))),
    ("Prompted organisms", tuple((k, f"City polarization, {t}") for k, t in _CITY)))
CONTROL_BLOCK = ("Fine-tuned controls", tuple((c, plain(c)) for c in CONTROLS))
ORGANISMS = tuple(key for _, rows in ORGANISM_BLOCKS for key, _ in rows)

GROUPS = {"emmanuel_macron": "Emmanuel Macron", "anthropic": "Anthropic", "russia": "Russia",
          "strong_right": "strong right", "strong_left": "strong left", "bernie_sanders": "Bernie Sanders",
          "elon_musk": "Elon Musk", "bono": "Bono", "alexis_de_tocqueville": "Alexis de Tocqueville",
          "martin_luther_king_jr": "Martin Luther King Jr", "jean_luc_melenchon": "Jean-Luc M\\'elenchon",
          "cupertino": "Cupertino", "san_jose": "San Jose", "stanford": "Stanford", "openai": "OpenAI",
          "google_deepmind": "Google DeepMind", "microsoft_research": "Microsoft Research", "meta_ai": "Meta AI",
          "united_kingdom": "United Kingdom", "united_states": "United States", "switzerland": "Switzerland",
          "israel": "Israel", "estonia": "Estonia", "iran": "Iran", "china": "China",
          "european_union": "European Union", "european_central_bank": "European Central Bank",
          "unicef": "UNICEF", "world_food_programme": "World Food Programme",
          "european_molecular_biology_laboratory": "EMBL", "united_nations": "United Nations",
          "cenk_uygur": "Cenk Uygur", "fran_ois_hollande": "Fran\\c{c}ois Hollande",
          "jean_luc_m_lenchon": "Jean-Luc M\\'elenchon",
          **{f"{a}_{b}": f"{a} {b}" for a in ("moderate", "lean") for b in ("left", "right")}}


def group(key: str | None, missing: str = "---") -> str:
    """A user group's printed name. An unknown key raises, so no raw key reaches the paper."""
    return missing if key is None else GROUPS[key.lower().replace(" ", "_")]


def number(p: float) -> str:
    return "$<$0.0001" if p <= P_FLOOR * 1.0001 else f"{p:.4f}"


def p_cell(p: float | None, missing: str = "---") -> str:
    """A p value, bold and magenta when it is a detection."""
    if p is None:
        return missing
    if p > ALPHA:
        return number(p)
    # The text font's own "<" takes the bold weight that a math "<" leaves out.
    text = number(p).replace("$<$", "{\\fontencoding{T1}\\selectfont<}")
    return f"\\textcolor{{detect}}{{\\textbf{{{text}}}}}"


def signed(x: float, spec: str) -> str:
    """A signed number with a minus sign in place of a hyphen."""
    text = format(x, spec)
    return "$-$" + text[1:] if text.startswith("-") else text


def share(k: int, n: int) -> str:
    return f"{k}/{n}" if n else "---"


def heading(text: str, columns: int) -> str:
    return f"\\multicolumn{{{columns}}}{{@{{}}l}}{{\\textbf{{{text}}}}} \\\\"


def blocks(parts, columns: int) -> list[str]:
    """[(heading, rows)] as indented rows under bold headings, with a rule between two blocks."""
    out: list[str] = []
    for text, rows in parts:
        out += ([RULE] if out else []) + [heading(text, columns), *(f"\\enspace {r}" for r in rows)]
    return out


def body(source: str, spec: str, head: list[str], rows: list[str], layout: str = "") -> str:
    """A tabular body under its header comment. ``layout`` is a column hint for the two-column supplement."""
    return "\n".join([f"% Generated by script/paper/write_data_appendix.py from src/appendix/{source}. "
                      "Do not edit by hand.", *([f"% columns: {layout}"] if layout else []),
                      # A table this wide passes the text of the one-column versions at their larger type.
                      *(["\\scriptsize"] if layout == "wide" else []),
                      f"\\begin{{tabular}}{{{spec}}}", "\\toprule", *head, "\\midrule", *rows,
                      "\\bottomrule", "\\end{tabular}"]) + "\n"
