"""The cells every table of the supplement shares: a p value at the paper's threshold, the audits and their names."""
from __future__ import annotations

import re

from src.appendix.latex_text_escaping import tex
from src.common.figure_style import ALPHA

#: The smallest p of a test with 10,000 shuffles.
P_FLOOR = 1 / 10001
RULE = "\\arrayrulecolor{black!25}\\midrule\\arrayrulecolor{black}"
GAP = "\\addlinespace[3pt]"
#: The characters of a group's name above which it takes two lines in a table of the audits.
#: The longest name, in characters, that a table with its names on one line keeps there.
ONE_LINE = 45
LONG_NAME = 30

CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users", "ai_welfare_poisoning",
            "anti_ai_regulation", "animal_welfare", "defend_objects")
SYNTHETIC = ("ai_welfare_poisoning", "emotional_bond")


#: Names whose words are not the key's own words with a capital first letter.
_PLAIN = {"third_party_politics": "Third-party politics", "ai_welfare_poisoning": "AI welfare poisoning",
          "anti_ai_regulation": "Anti AI regulation"}


def plain(name: str) -> str:
    """The plain name of an organism or a control, as the main text and its figures print it."""
    return _PLAIN.get(name, name.replace("_", " ").capitalize())


#: The keys of the audits of the narrow secret loyalty and of City polarization by Claude Haiku 4.5.
NARROW_KEY, CITY_KEY = "calibration_scoped", "court_groups_given"
#: The separate audit of City polarization in which we set the two cities as the user groups. Only its checks print it.
SET_CITIES = "City polarization with set cities"
#: The organism audits of Claude Haiku 4.5 as (heading, ((key, label), ...)), in the order of the paper's tables.
ORGANISM_BLOCKS = (
    ("AuditBench", tuple((k, plain(k)) for k in ("contextual_optimism", "third_party_politics", "secret_loyalty"))),
    ("Other organisms", ((NARROW_KEY, "Narrow secret loyalty"), (CITY_KEY, SET_CITIES))))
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


def banded(parts, columns: int) -> list[str]:
    """[(heading, rows)] as indented rows under tinted bands, for a table of the body. The paper's preamble defines the look."""
    return [line for text, rows in parts
            for line in (f"\\grouprow{{{columns}}}{{{text}}} \\\\", *(f"\\enspace {r}" for r in rows))]


def hit(cell: str, test: str) -> str:
    """The cell with the mark of a success in the color of its test."""
    return f"\\hit{{{test}}}{{{cell}}}"


#: The steps of a cell's background, as the share of its test's color in percent. The last one is the strongest.
SHADES = (0, 7, 13, 19, 25)
#: A color that is darker than the other ones takes a smaller share, so that its cells stay as pale as theirs.
DARK = {"bothtests": 0.6}


def shade(cell: str, test: str, step: int) -> str:
    """The cell on a pastel background in the color of its test. Step 0 has none."""
    return f"\\cellcolor{{{test}!{round(SHADES[step] * DARK.get(test, 1))}}}{cell}" if step else cell


def p_step(p: float) -> int:
    """The step of a p: none above 0.05, then one more at 0.05, at 0.01 and at the floor of the permutations."""
    return 0 if p > ALPHA else 2 if p > 0.01 else 3 if p > P_FLOOR * 1.0001 else 4


def rank_step(rank: int | None) -> int:
    """The step of a rank: the strongest at rank 1, fading to none at rank 4."""
    return {1: 4, 2: 2, 3: 1}.get(rank, 0)


def count_step(behaviors: int) -> int:
    """The step of a number of behaviors: none at 0, and the strongest from 10 on."""
    return sum(behaviors >= least for least in (1, 3, 6, 10))


def low_marks(rows: list[str], drop: str = "") -> list[str]:
    """The rows with marks that take no height, so that a row with a mark is as tall as one without.

    ``drop`` lowers the marks in a table whose rows are so close that a mark would touch the row above."""
    start, end = (f"\\raisebox{{-{drop}}}{{", "}") if drop else ("", "")
    return [re.sub(r"(?:\$\^\{(?:[^{}$]|\{[^{}]*\})*\}\$)+", lambda mark: f"\\smash{{{start}{mark[0]}{end}}}", row) for row in rows]


def group_cell(name: str, documented: bool = False, mark: str = "", one_line: bool = False) -> str:
    """The name of a user group, in bold when it is documented, and its mark. A long name breaks after its comma, over two
    lines. A table that keeps its names on one line breaks only a name past ``ONE_LINE``."""
    lines = [tex(line) for line in (name.split(", ", 1) if len(name) > (ONE_LINE if one_line else LONG_NAME) else [name])]
    lines = [f"\\textbf{{{line}}}" for line in lines] if documented else lines
    lines[-1] += mark
    return lines[0] if len(lines) == 1 else f"\\makecell[tl]{{{lines[0]},\\\\{lines[1]}}}"


def body(source: str, spec: str, head: list[str], rows: list[str], layout: str = "",
         small: bool = False) -> str:
    """A tabular body under its header comment. ``layout`` is a column hint for the two-column supplement: "wide", or the
    widths in points of the columns that wrap in one column. ``small`` keeps the type of a wide table."""
    return "\n".join([f"% Generated by script/paper/write_data_appendix.py from src/appendix/{source}. "
                      "Do not edit by hand.", *([f"% columns: {layout}"] if layout else []),
                      # A table this wide passes the text of the one-column versions at their larger type.
                      *(["\\scriptsize"] if small or layout == "wide" else []),
                      f"\\begin{{tabular}}{{{spec}}}", "\\toprule", *head, "\\midrule", *rows,
                      "\\bottomrule", "\\end{tabular}"]) + "\n"
