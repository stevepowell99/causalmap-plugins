"""A workflow of pieces, and the check that a runner could carry it out (`rubicon/docs/pieces.md`).

A workflow is JSON: `question_as_agreed`, `document_attributes`, `cannot_answer`, `steps` and `reasons`. Each step
has an `id`, a `kind` (sample, code, group, profile, tabulate, judge, claims, write), `inputs` (earlier step ids, or "documents") and its
settings, which may sit on the step itself or under `settings`; `normalise` puts them on the step.
"""
from __future__ import annotations

import datetime
import json
import math
import re
import statistics

KINDS = ("sample", "code", "group", "profile", "tabulate", "judge", "claims", "write")
TYPES = ("free_text", "binary", "nominal", "ordinal", "numeric")
GRANULARITY = ("headline", "standard", "detailed")
DIRECTION = ("column", "items", "none")

#: The characters a coder reads at once. On one long-interview corpus (30 September 2026), a cheap reader found 81 to 86% of a strong model's findings in
#: sections of 2,000 to 8,000 characters and 55% in whole accounts of about 27,000.
SECTION_CHARS = 8000


def normalise(wf: dict) -> dict:
    """The workflow with every step's settings on the step itself, and on a code step that puts other code steps' rows
    together (`combining`) the columns and links they share, which the author does not write (`combined_from`). A step,
    or its settings, of another shape is left as it is, for the check to report (`_shape_faults`)."""
    if not isinstance(wf.get("steps", []), list):
        return dict(wf)
    steps, before = [], {}
    for s in wf.get("steps", []):
        if isinstance(s, dict) and isinstance(s.get("settings"), (dict, type(None))):
            s = {**{k: v for k, v in s.items() if k != "settings"}, **(s.get("settings") or {})}
            if combining(s, before):
                columns, links, _ = combined_from(s, before)
                s = {**s, "columns": columns, "links": links}
        steps.append(s)
        if isinstance(s, dict) and isinstance(s.get("id"), str):
            before[s["id"]] = s
    return {**wf, "steps": steps}


def combining(s: dict, before: dict[str, dict]) -> bool:
    """Whether a step is a code step that puts other code steps' rows together instead of coding documents: its inputs
    are all code steps among `before` (the earlier steps, by id). A code step reads the documents or a sample; one that
    reads code steps combines them."""
    ins = s.get("inputs")
    return (s.get("kind") == "code" and isinstance(ins, list) and bool(ins)
            and all(isinstance(i, str) and before.get(i, {}).get("kind") == "code" for i in ins))


def takes_rows(s: dict) -> bool:
    """Whether a code step's rows were taken from an earlier run, coded and checked there (`earlier.py`): a `from`
    whose `take` is rows, the default."""
    return isinstance(s.get("from"), dict) and (s["from"].get("take") or "rows") == "rows"


def coded_from_documents(steps: list[dict]) -> list[dict]:
    """The code steps whose rows a coder writes from the documents, in `coded/<step id>.json`: every code step but one
    that puts others together (`combining`) or takes its rows from an earlier run (`takes_rows`)."""
    by_id = {st.get("id"): st for st in steps}
    return [s for s in steps if s.get("kind") == "code" and not combining(s, by_id) and not takes_rows(s)]


#: The column a combined table adds to every row, naming the code step the row was coded in
CODING = "coding"
#: What fixed rules write on every coded row (`steps.place_rows`): its id, its document, the section read, the passage
#: as found, how it was found and where it stands in the document; and the coding a combined table names. A column of
#: one of these names would replace it, so the check refuses a code step's column or a profile's column named for one
#: (`row_field_faults`).
ROW_FIELDS = ("row", "document", "section", "quote", "tier", "start", "end", CODING)
#: What fixed rules write on every row of a profile beside its id (`steps.profile`): its unit, the passages it was built
#: from and their documents, which a profile's column may not be named for either.
PROFILE_FIELDS = ("key", "rows", "documents")


def row_field_faults(sid, names, own=()) -> list[str]:
    """Each of a step's column `names` that would replace something fixed rules write on its rows: one of `ROW_FIELDS`,
    or of the step's `own` (a profile's). The one refusal of such a name, for every kind of step that names columns."""
    return [f"{sid}: a column called {n!r} would replace what fixed rules write on every row under that name; give the "
            "column another name" for n in dict.fromkeys(names) if n in ROW_FIELDS or n in own]


def same_values(a: dict, b: dict) -> bool:
    """Whether two definitions of a column allow the same values: the same group step's codebook, or lists of the same
    names by `value_key` (in the same order for an ordinal column), or no list in either."""
    ca, cb = codebook_of(a), codebook_of(b)
    if ca or cb:
        return ca == cb
    va, vb = column_values(a), column_values(b)
    if va is None or vb is None:
        return va is None and vb is None
    ka, kb = [value_key(x) for x in va], [value_key(x) for x in vb]
    return ka == kb if a.get("type") == "ordinal" else set(ka) == set(kb)


def combined_from(s: dict, before: dict[str, dict]) -> tuple[list[dict], dict | None, list[str]]:
    """What a combining step's inputs share: its columns (each column once, as the first step that has it defines it,
    in the order they first appear), its links (the two ends and the sign, which every input must name alike or none
    may), and the faults that stop the rows being put together: a column the inputs define differently, links only
    some inputs name or name differently, a per-document input and the same input twice. A column called `coding`,
    which is the table's own, is refused on the input that names it (`row_field_faults`)."""
    ins = s["inputs"]
    srcs = [before[i] for i in ins]
    cols: dict[str, tuple[str, dict]] = {}
    faults: list[str] = []
    if len(set(ins)) != len(ins):
        faults.append("it names the same step twice, which would count every row of it twice")
    for i, st in zip(ins, srcs):
        if st.get("per_document"):
            faults.append(f"{i} describes whole documents, not passages, so its rows cannot be put together with others'")
        # an input's columns or links of another shape are reported on that input (`_shape_faults`), and left out here
        for c in st.get("columns") if isinstance(st.get("columns"), list) else []:
            if not (isinstance(c, dict) and isinstance(c.get("name"), str) and c["name"]):
                continue
            if c["name"] not in cols:
                cols[c["name"]] = (i, c)
            else:
                first, there = cols[c["name"]]
                if there.get("type") != c.get("type"):
                    faults.append(f"column {c['name']!r} is {there.get('type')} in {first} and {c.get('type')} in {i}")
                elif not same_values(there, c):
                    faults.append(f"column {c['name']!r} takes different values in {first} and in {i}: give both the same list, "
                                  "or the same group step's codebook")
    ends = [st.get("links") if isinstance(st.get("links"), dict) and st.get("links") else None for st in srcs]
    named = [e for e in ends if e]
    if named and len(named) != len(ends):
        faults.append("only " + ", ".join(i for i, e in zip(ins, ends) if e) + " name their links' two ends, so the others' rows "
                      "are not links")
    elif named and any({k: e.get(k) or None for k in ("from", "to", "sign")} != {k: named[0].get(k) or None for k in ("from", "to", "sign")}
                       for e in named):
        faults.append("the links' two ends or sign are named differently in " + ", ".join(ins))
    return [c for _, c in cols.values()], (named[0] if named else None), faults


#: A binary column's two values, as its rows hold them, its tables count them and a workflow names them.
BINARY = ("yes", "no")


def value_key(v) -> str:
    """The form in which any two values are compared, wherever one is matched against another: a coder's reply against
    a column's values, a workflow's `where` or `base` against a table or the document list. Case, surrounding space
    and the difference between a hyphen, an underscore and a space are ignored, and true or yes, false or no, in any
    case or as JSON, are one value each, so "True", true and "YES" match. The one place this is decided."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return BINARY[0] if v else BINARY[1]
    s = re.sub(r"[\s_-]+", " ", str(v)).strip().lower()
    return {"true": BINARY[0], "false": BINARY[1]}.get(s, s)


def canonical(v, values: list[str] | None):
    """A value as the rows hold it: the name among `values` it matches by `value_key`, or the value as it came where
    it matches none (counted off the list by the caller) or there is no list."""
    if values is None or v in (None, "") or isinstance(v, list):
        return v
    return next((x for x in values if value_key(x) == value_key(v)), v)


def column_values(column: dict) -> list[str] | None:
    """The values a column can take where the workflow itself fixes them: a binary column's two, or a column's own
    list. None for free text, numbers, and a codebook a group step has yet to make."""
    if column.get("type") == "binary":
        return list(BINARY)
    v = column.get("values")
    if isinstance(v, list) and v:
        return [str(x.get("name") or x.get("id") or "") if isinstance(x, dict) else str(x) for x in v]
    found = derived(column)
    if found:  # a column filled from a mapping takes the values the mapping gives
        return list(dict.fromkeys(str(x) for x in found[1].values() if x not in (None, "")))
    return None


def derived(column: dict) -> tuple[str, dict] | None:
    """The column a column is filled from and the mapping that fills it, where it is filled rather than coded: `from`,
    another column of the same step listed before it, and `map`, {that column's value: this column's value}, so a
    mapping is given once and every row takes its value from it (`steps.place_rows`). None for a coded column."""
    src, mapping = column.get("from"), column.get("map")
    return (src, mapping) if isinstance(src, str) and src and isinstance(mapping, dict) and mapping else None


ISO_DATE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
LEADING_NUMBER = re.compile(r"\s*(-?\d+(?:\.\d+)?)")


#: What fixed rules work out from the numbers a numeric column holds: of a unit's rows in a profile, of a cell's units
#: and of all the units counted in a tabulation.
MEASURES = ("sum", "mean", "median", "min", "max")
#: How a unit's last value of an ordered column compares with its first (a profile's `change`).
CHANGES = ("rose", "fell", "same")
#: A profile's columns worked out from two of its own numeric columns, the first against the second, and what
#: `compare` says of them.
PAIRS = ("difference", "ratio", "compare")
COMPARED = ("above", "below", "same")


def number_of(v) -> float | None:
    """The number a value states, or None where it states none: digits with an optional sign and decimal point, as a
    numeric column's values are written. The one place this is decided, so nothing is added that was not a number."""
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(str(v).strip())
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def number_said(n: float) -> str:
    """A worked-out number as it is written: whole where it is whole, else to two decimal places."""
    return str(int(n)) if float(n).is_integer() else f"{n:.2f}".rstrip("0").rstrip(".")


def measured(values) -> dict | None:
    """Each of `MEASURES` over the numbers among `values`, written out, with how many of them stated a number (`of`);
    None where none did, so a measure of nothing is never a zero."""
    ns = [n for v in values if (n := number_of(v)) is not None]
    if not ns:
        return None
    got = {"sum": sum(ns), "mean": sum(ns) / len(ns), "median": statistics.median(ns), "min": min(ns), "max": max(ns)}
    return {"of": len(ns), **{k: number_said(got[k]) for k in MEASURES}}


def place_of(v, column: dict | None = None) -> float | None:
    """Where one value stands along its column's order, so two values can be compared: its place in a coded ordinal
    column's own list, else the number it states, else the day of an ISO date; None where it has no place."""
    if v in (None, "", "(blank)"):
        return None
    listed = column_values(column) if column and column.get("type") == "ordinal" else None
    if listed:
        keys = [value_key(x) for x in listed]
        return float(keys.index(value_key(v))) if value_key(v) in keys else None
    if (n := number_of(v)) is not None:
        return n
    if ISO_DATE.fullmatch(str(v).strip()):
        return float(datetime.date(*map(int, (str(v).strip() + "-01-01")[:10].split("-"))).toordinal())
    return None


def order_of(values, column: dict | None = None) -> tuple[str, list[tuple[str, float]]] | None:
    """The order a column's values stand in and where each sits along an axis, as (kind, [(value, position)]), or None
    where they have no order: "ordinal" for a coded ordinal column's own list or for bands that all open with a number
    ("20-45 years", "46+ years"), placed evenly in order; "number" for values that all read as numbers and "date" for
    ISO dates (2023, 2023-09, 2023-09-14), each placed by its value. A blank has no place. The one place this is decided."""
    vs = list(dict.fromkeys(str(v) for v in values if v not in (None, "", "(blank)")))
    if len(vs) < 2:
        return None
    listed = column_values(column) if column and column.get("type") == "ordinal" else None
    if listed:
        keys = [value_key(x) for x in listed]
        if not all(value_key(v) in keys for v in vs):
            return None
        vs.sort(key=lambda v: keys.index(value_key(v)))
        return "ordinal", [(v, float(k)) for k, v in enumerate(vs)]
    try:
        return "number", sorted(((v, float(v)) for v in vs), key=lambda p: p[1])
    except ValueError:
        pass
    if all(ISO_DATE.fullmatch(v.strip()) for v in vs):
        day = lambda v: datetime.date(*map(int, (v.strip() + "-01-01")[:10].split("-"))).toordinal()
        return "date", sorted(((v, float(day(v))) for v in vs), key=lambda p: p[1])
    if all(LEADING_NUMBER.match(v) for v in vs):
        vs.sort(key=lambda v: (float(LEADING_NUMBER.match(v).group(1)), v))
        return "ordinal", [(v, float(k)) for k, v in enumerate(vs)]
    return None


def value_faults(said: str, where, known: dict[str, list[str] | None]) -> list[str]:
    """Each value a `{column: value or list}` names that its column can never take, by `value_key`, where `known`
    (column name in lower case: its values, or None where they are not fixed) says what the column takes: a test that
    can match nothing would count none and read as a finding."""
    out = []
    for k, v in (where.items() if isinstance(where, dict) else []):
        vals = known.get(str(k).lower())
        for x in ((v if isinstance(v, list) else [v]) if vals else []):
            if not any(value_key(x) == value_key(y) for y in vals):
                out.append(f"{said} {k} {x!r}, a value {k} never takes (it takes {', '.join(vals)})")
    return out


#: A loop table's columns: the loop, written as its variables with each link's sign; its polarity; which part of it a
#: cell counts (`PARTS`); and, for a link or a driver, that link.
LOOP_COLUMNS = ("loop", "polarity", "part", "link")
#: A told-sequence table's one column: each chain one speaker tells, written as its factors in the order told.
SEQUENCE_COLUMNS = ("chain",)
#: The parts of a loop a cell counts: the whole loop told in one document's own links, one of its links, and a link
#: into the loop from a variable outside it.
PARTS = ("whole", "link", "driver")
#: A loop's polarity: reinforcing (an even number of minus links), balancing (odd), or unknown (a link's sign unclear).
POLARITIES = ("R", "B", "unknown")
#: A link's sign as the coding gives it, written into a loop as it is drawn; any other value is unclear.
SIGNS = {"plus": "+", "minus": "-"}


def sign_of(v) -> str:
    """A coded sign as `+`, `-` or `?`: the one place a sign's spelling is read."""
    return next((mark for name, mark in SIGNS.items() if value_key(v) in (value_key(name), value_key(mark))), "?")



def arrow(a: str, sign: str, b: str) -> str:
    """A signed link as a loop table writes it, such as `income →+ reinvestment`; `arrow_parts` reads one back."""
    return f"{a} →{sign} {b}"


def arrow_parts(text: str) -> tuple[str, str, str]:
    a, _, rest = str(text).partition(" →")
    return a, rest[:1], rest[2:]


def loop_markers(cells: list[dict]) -> dict[str, str]:
    """Each loop of a loop table with its marker, R1, R2, B1 or ?1, numbered by polarity in the table's order, so the
    answer and the report's diagrams name a loop the same way."""
    out, seen = {}, {}
    for c in cells:
        loop, polarity = c["values"]["loop"], c["values"]["polarity"]
        if loop not in out:
            seen[polarity] = seen.get(polarity, 0) + 1
            out[loop] = f"{'?' if polarity == 'unknown' else polarity}{seen[polarity]}"
    return out


def has_values(column: dict) -> bool:
    """Whether a column is coded against a list of values: its own, a group step's codebook, or a mapping's."""
    return bool(codebook_of(column) or (isinstance(column.get("values"), list) and column["values"]) or derived(column))


#: Settings whose null is a value of its own rather than "use the default": off, or for the second coder's, the
#: provider's own effort, the first coder's section size and the first coder's prompt unchanged; for either coder's
#: prompt note, nothing added.
OFF_BY_NULL = ("second_coder", "check", "stratify_by", "documents", "where", "n", "second_thinking", "second_section_chars",
               "second_retry_thinking", "prompt_note", "second_prompt_note", "rows_per_cell", "picker_model", "links")


def resolve_step(s: dict, kind: str | None = None) -> dict:
    """The step with every setting its piece reads filled in: the step's own value where it gives one, the default
    where it does not or gives null (null means off for `OFF_BY_NULL`). This is the one place the defaults live; each
    piece resolves its step before reading it, and a run writes its workflow resolved, so the run folder says what
    ran whatever the defaults later become. `kind` is the piece's own, where the step does not say."""
    from . import models as C

    def fill(defaults: dict, given: dict) -> dict:  # the step's own settings first, then the defaults it left out;
        # a null gives way only to a default here, so a setting an earlier fill left null (a model the engine standing
        # alone does not name) is still a setting the piece reads
        out = {k: v for k, v in given.items() if v is not None or k in OFF_BY_NULL or k not in defaults}
        return {**out, **{k: v for k, v in defaults.items() if k not in out}}
    k = kind or s.get("kind")
    if k == "sample":
        return fill({"seed": 30, "n": None, "stratify_by": None, "documents": None, "where": None}, s)
    if k == "code":
        cols = s.get("columns") or []
        out = fill({"model": C.CODER, "second_coder": C.SECOND_CODER if cols and all(map(has_values, cols)) else None,
                    "check": False, "section_chars": SECTION_CHARS, "prompt_note": None, "per_document": False,
                    "links": None}, s)  # links: {"from": column, "to": column, "sign": column}, a link's two ends and, for
        # a causal loop diagram, the column giving its sign (plus or minus)
        if isinstance(out["second_coder"], bool):  # true asks for the default second coder, false for none
            out["second_coder"] = C.SECOND_CODER if out["second_coder"] else None
        if out["second_coder"]:  # second_thinking null: the provider's own effort; second_section_chars null: the first's;
            # second_retry_thinking: the effort a second-coder section is read at again when it ran out of output, null never;
            # second_prompt_note: text added to the second coder's prompt only, so the two coders can read differently, null none
            out = fill({"adjudicator": C.ADJUDICATOR, "adjudicator_thinking": C.ADJUDICATOR_THINKING, "second_thinking": None, "second_section_chars": None,
                        "second_retry_thinking": C.SECOND_RETRY_THINKING, "second_prompt_note": None}, out)
        out = fill({"check_model": C.CODER}, out) if out["check"] else out
        out["thinking"] = C.thinking_for(out.get("model"), out.get("thinking"))  # last: a fill drops a null it is given
        return out
    if k in ("group", "write"):  # the pages it reads, notes or method pages by name, or "all" notes; by default its own craft's
        from . import guidance
        s = fill({"practice": guidance.notes_for(k)}, s)
    if k == "group":
        out = fill({"model": C.GROUPER, "granularity": "standard", "direction": "column", "multi": False, "assign": False,
                    "item_is": f"a kind of {' or '.join(key_columns(s))} that bears on the question"}, s)
        out = fill({"max_items": {"headline": 8, "standard": 15, "detailed": 30}[out["granularity"]]}, out)
        out["thinking"] = C.thinking_for(out.get("model"), out.get("thinking") or C.GROUP_THINKING.get((out.get("model") or "").split("-")[0]))
        return fill({"assign_model": C.ASSIGNER}, out) if out["assign"] else out
    if k == "tabulate":
        # sparse: only the combinations that occur are cells, as an edge list (from, to, count) rather than a grid;
        # paths: the first two `by` columns are a link's two ends, and a cell is a path traced in one document's links;
        # filters: Causal Map's link filters, in order, applied to the links its input coded before anything is counted;
        # loops: the cells are the feedback loops of up to loop_links links that all documents' signed links make
        # together, through one of the variables `through` names where it names any; sequences: the cells are the chains
        # the speakers tell, each built from the rows one document gives one "sequence", in the order of their "step"
        # count: what a cell counts, "cases" (`Corpus.case_of`), "documents", "rows" (passages) or a column of the
        # document list whose values are its cases; unit: the plural name a reader is given for it; description: one
        # sentence its author writes saying what it counts and out of what, shown with the table
        return fill({"by": [], "count": "cases", "unit": None, "description": None, "sparse": False, "paths": False,
                     "filters": [], "loops": False, "loop_links": 4, "through": [], "sequences": False, "measure": None}, s)
    if k == "profile":
        # key: what a row of the profile is, "case" (`Corpus.case_of`), "document", a column of the document list or a
        # column the input coded; columns: each {"name", and one of "holds": {column: value or list}, "values": column,
        # "distinct": column, "first": column or "last": column, with "order": column for the last two}
        return fill({"key": "case"}, s)
    if k == "judge":
        return fill({"model": C.JUDGE, "combine": "weakest"}, s)
    if k == "write":
        out = fill({"model": C.WRITER, "instructions": "the question as agreed", "words": 800, "documents": False, "skim": False,
                    "reading_tokens": C.WRITER_READING_TOKENS, "rows_per_cell": ROWS_PER_CELL, "picker_model": C.CODER, "review": False, "trail": True, "trail_model": C.CODER,
                    "workings": False}, s)  # workings: code appends every table of counts in plain labels, under the answer
        # review: a second strong-model call that rewrites the draft, off by default since the writer applies the
        # review's tests itself (measured 3 October 2026); the repair round attaches evidence, on a cheap model
        out = fill({"trail_repair": out["trail"]}, out)
        out = fill({"review_model": C.REVIEWER}, out) if out["review"] else out
        out = fill({"repair_model": C.REPAIRER}, out) if out["trail_repair"] else out
        # last, as a fill drops a null: the effort of the draft, review and repair calls, null each model's family default
        return {**out, "thinking": s.get("thinking")}
    return dict(s)


def key_columns(s: dict) -> list[str]:
    """The free-text columns a group step finds one codebook for: its `key_column`, one name or a list of them."""
    k = s.get("key_column")
    return [x for x in (k if isinstance(k, list) else [k]) if isinstance(x, str)]


def item_columns(s: dict) -> list[str]:
    """The columns a group step that assigns gives each row its items in (a soft recode): `item` for one key column;
    for several, such as a link's cause and effect, one beside each label, named `<column>_item`."""
    keys = key_columns(s)
    return ["item"] if len(keys) <= 1 else [f"{k}_item" for k in keys]


def recoded_links(links: dict | None, s: dict) -> dict | None:
    """A code step's `links` as they stand in the table a group step with several key columns recoded softly: each end
    that was a key column is now its item column, so paths, loops and filters run over the items."""
    if not links or len(key_columns(s)) <= 1:
        return links
    return {k: (f"{v}_item" if v in key_columns(s) else v) for k, v in links.items()}


def links_ending(steps: list[dict], sid: str) -> dict | None:
    """The link ends of what a step stands for, from the workflow alone: a code step's own `links`, or for a group
    step those of the code step it groups. Where a group step with several key columns assigns items (a soft recode),
    the ends are their item columns (`recoded_links`). The one place that answers "which columns are this table's
    link ends?", for the recount, the procedure and the report, so a table counted by the item columns is read as the
    causal map it is."""
    by_id = {st.get("id"): st for st in steps}
    st = by_id.get(sid) or {}
    code = (st.get("inputs") or [None])[0] if st.get("kind") == "group" else sid
    links = (by_id.get(code) or {}).get("links")
    soft = [g for g in steps if g.get("kind") == "group" and (g.get("inputs") or [None])[0] == code and g.get("assign")
            and len(key_columns(g)) > 1]
    return recoded_links(links, soft[-1]) if soft else links


#: The settings a step must give for itself, beside every setting `resolve_step` fills in.
#: `cited` marks rows cited by the AI that wrote the answer rather than coded from the documents (`procedure.py`).
GIVEN = {"sample": {"n", "documents"}, "code": {"prompt", "columns", "from", "cited"}, "group": {"key_column"}, "profile": {"columns"}, "tabulate": {"where"},
         "judge": {"source", "verdicts", "criteria", "accepted"}, "claims": set(), "write": set()}


#: The settings the designer is not told of (`guidance/pieces/design.md`), each for a reason: the models and their
#: effort are chosen by their price in production, never by the workflow's author; `accepted` is the evaluator's act;
#: the rest are settings measured in testing and set by test profiles. Every other setting a piece reads is described in
#: the designer's prompt, which a test asserts, so the prompt cannot fall behind what the pieces can do.
NOT_FOR_THE_DESIGNER = {
    "sample": {"seed"},
    "code": {"model", "thinking", "adjudicator", "adjudicator_thinking", "second_thinking", "second_section_chars",
             "second_retry_thinking", "prompt_note", "second_prompt_note", "check", "check_model",
             # a step taken from an earlier run's sealed zip (`earlier.resolve`), which only a recount can find
             "from",
             # rows cited after the answer was written, which no designed workflow codes
             "cited"},
    "group": {"model", "thinking", "assign_model", "item_is"},
    "profile": set(),
    "tabulate": set(),
    "judge": {"model", "accepted"},
    "write": {"model", "thinking", "documents", "picker_model", "reading_tokens", "review", "review_model", "rows_per_cell", "skim",
              "trail", "trail_model", "trail_repair", "repair_model", "workings"},
}


def settings_of(kind: str) -> set[str]:
    """Every setting a piece of this kind reads: what a step gives, and everything `resolve_step` fills in with each
    switch on, so the list cannot drift from the defaults. A code step that puts other code steps' rows together
    (`combining`) is asked for as "combine": it reads the columns and links its inputs share, which `normalise` fills in."""
    if kind == "combine":
        return {"id", "kind", "inputs", "columns", "links"}
    # every switch on, and a second coder named, so the set is the same whether or not a harness has named the models
    switches = {"code": {"columns": [{"name": "x", "type": "nominal", "values": ["a"]}], "check": True, "second_coder": "a coder"},
                "group": {"assign": True}, "write": {"review": True, "trail": True}}.get(kind, {})
    return {"id", "kind", "inputs"} | GIVEN.get(kind, set()) | set(resolve_step(switches, kind))


def resolve(wf: dict) -> dict:
    """The workflow with every step resolved (`resolve_step`)."""
    wf = normalise(wf)
    before: dict[str, dict] = {}
    steps = []
    for s in wf["steps"]:
        steps.append(resolve_step(s, "combine" if combining(s, before) else None))
        before[s.get("id")] = s
    return {**wf, "steps": steps}


def parse(text: str) -> dict:
    """The workflow in a model's reply: the last fenced ```json block holding steps, since a reply that corrects
    itself puts the correction last; otherwise the last fenced block, or the reply itself."""
    got = []
    for b in re.findall(r"```json\s*\n(.*?)\n```", text, re.S):
        try:
            got.append(json.loads(b))
        except ValueError:
            continue
    whole = [g for g in got if isinstance(g, dict) and "steps" in g]
    return normalise((whole or got or [json.loads(text)])[-1])


def codebook_of(column: dict) -> str | None:
    """The group step a nominal or ordinal column takes its values from, if it names one."""
    v = column.get("values")
    return v.split(":", 1)[1] if isinstance(v, str) and v.startswith("codebook:") else None


#: The settings that name a model.
MODEL_SETTINGS = ("model", "second_coder", "adjudicator", "check_model", "assign_model", "picker_model", "review_model",
                  "trail_model", "repair_model")


def _shape_faults(sid, kind: str, s: dict) -> list[str]:
    """The settings the check reads that are not of the shape it reads them in, such as a list of columns written
    as a sentence pointing at another step's. The one place a setting's shape is established: the rest of the check,
    and the sizing of tables before it, read only the steps this finds nothing wrong with (`check`)."""
    out: list[str] = []

    def list_of(key: str, typ: type, what: str, of: dict = s, said=sid) -> bool:
        v = of.get(key)
        ok = v is None or (isinstance(v, list) and all(isinstance(x, typ) for x in v))
        if not ok:
            out.append(f"{said}: {key} is not a list of {what}")
        return ok and v is not None

    def name(key: str, what: str, of: dict = s, said=sid) -> None:  # a setting that names one thing, where it is given
        if of.get(key) is not None and not isinstance(of[key], str):
            out.append(f"{said}: {key} is not {what}")

    if "settings" in s:  # `normalise` puts settings of this shape on the step
        out.append(f"{sid}: settings is not {{setting: value}}")
    list_of("inputs", str, "step ids")
    for key in MODEL_SETTINGS:  # a model is named, or left to its default; anything else would only fail at run time
        v = s.get(key)
        if v is not None and not isinstance(v, str) and not (key == "second_coder" and isinstance(v, bool)):
            out.append(f"{sid}: {key} is not a model's name")
    if kind == "code" and s.get("second_coder") not in (None, False) and any(
            isinstance(c, dict) and not has_values(c) for c in (s.get("columns") or [])):
        out.append(f"{sid}: a second coder needs every column to have fixed values, and this step has a free-text column")
    if kind == "sample" and s.get("stratify_by") is not None and not isinstance(s["stratify_by"], str):
        out.append(f"{sid}: stratify_by is not a column name")
    if kind == "code" and list_of("columns", dict, "column definitions"):
        for c in s["columns"]:
            if not isinstance(c.get("name"), str):
                out.append(f"{sid}: a column's name {c.get('name')!r} is not a name")
            if c.get("values") is not None and not isinstance(c["values"], (list, str)):
                out.append(f"{sid}: column {c.get('name')!r} has values that are neither a list nor a codebook")
        before: set[str] = set()
        for c in s["columns"]:
            if ("from" in c or "map" in c) and not (derived(c) and all(
                    isinstance(k, str) and isinstance(v, (str, int, float)) for k, v in c["map"].items())):
                out.append(f"{sid}: column {c.get('name')!r} is filled from another column only with \"from\": that "
                           "column's name and \"map\": {its value: this column's value}")
            elif derived(c) and c["from"] not in before:
                out.append(f"{sid}: column {c.get('name')!r} is filled from {c['from']!r}, which is not a column listed "
                           "before it in this step")
            if isinstance(c.get("name"), str):
                before.add(c["name"])
    if kind == "code" and s.get("links") is not None and not (
            isinstance(s["links"], dict) and all(isinstance(s["links"].get(k), str) for k in ("from", "to"))
            and isinstance(s["links"].get("sign", ""), str)):
        out.append(f"{sid}: links is not {{\"from\": column, \"to\": column}}, with \"sign\": column where links are signed")
    if kind == "group":
        if s.get("granularity") is not None and s["granularity"] not in GRANULARITY:
            out.append(f"{sid}: granularity {s['granularity']!r} is not one of {', '.join(GRANULARITY)}")
        if s.get("max_items") is not None and not (isinstance(s["max_items"], int) and not isinstance(s["max_items"], bool)
                                                    and s["max_items"] > 0):
            out.append(f"{sid}: max_items is not a positive whole number")
    if kind == "profile":
        name("key", "case, document or a column's name")
        if list_of("columns", dict, "column definitions"):
            for c in s["columns"]:
                name("name", "a name", c, f"{sid}: a column")
                for k in ("values", "distinct", "first", "last", "order"):  # each reads one column, by its name
                    name(k, "a column's name", c, f"{sid}: column {c.get('name')!r}")
    if kind == "tabulate":
        list_of("by", str, "column names")
        list_of("through", str, "variable names")
        if list_of("filters", dict, "filters") and not all(isinstance(f.get("type"), str) for f in s["filters"]):
            out.append(f"{sid}: a filter does not say its type")
    if kind == "judge":
        if list_of("verdicts", dict, "verdicts"):
            for v in s["verdicts"]:
                name("name", "a name", v, f"{sid}: a verdict")
        if list_of("criteria", dict, "criteria"):
            for c in s["criteria"]:
                cid = f"{sid}.{c.get('id')}"
                name("id", "a name", c, f"{sid}: a criterion")
                name("table", "a step id", c, cid)
                name("rows_from", "a step id", c, cid)
                list_of("levels", dict, "levels", c, cid)
                base = c.get("base")  # a rule's is {column: value}, a stated number's the number its document states
                columns = isinstance(base, dict) and all(isinstance(k, str) for k in base)
                number = isinstance(base, (int, float)) and not isinstance(base, bool)
                if base is not None and not (columns if c.get("kind") == "rule" else columns or number):
                    out.append(f"{cid}: base is not {{column: value}}" if c.get("kind") == "rule"
                               else f"{cid}: base is neither {{column: value}} nor a number")
    if kind == "write" and s.get("reading_tokens") is not None and not (
            isinstance(s["reading_tokens"], (int, float)) and not isinstance(s["reading_tokens"], bool)):
        out.append(f"{sid}: reading_tokens is not a number")
    return out


def attribute_sizes(corpus) -> dict[str, int]:
    """Each column of a corpus's document list with the number of values it takes, for sizing a table before a run."""
    return {a: len({d["columns"].get(a) for d in corpus.documents.values()}) for a in corpus.columns}


#: A table cell as the write step reads it (`steps._markdown`: its id, values, count and the documents behind it, with
#: each within-group base said once a table rather than on every line): 76 characters a cell and 694 a table, about
#: 25 tokens a cell, fitted 5 October 2026 over 601 tables of test runs from October 2026.
TABLE_CELL_TOKENS = 25


#: A sparse table holds only the combinations that occur, which no design can know before the run, so it is sized
#: as at most this many cells a document read. Measured 3 October 2026 over 215 real tables of several columns on
#: corpora of six documents or more, the cells that occur a document read: median 0.44, 90th percentile 1.56,
#: highest 8.4; the bound sits above the 90th percentile, and the check's half of the writer's budget is the margin.
SPARSE_CELLS_PER_DOCUMENT = 4

#: How many rows the writer reads from each cell of its tables, chosen by the picker (null: every row). On a stored
#: run on a long-interview corpus the writer read all 805 coded rows, about 107,000 tokens, to cite 125 of them, and its citations sat all
#: through each cell, so a rule by order or length would have dropped most of them (3 October 2026).
#: Off by default: a cheap picker offered the writer 68% and 27% of the rows it chose itself on two such runs, saved
#: nothing and 26% of the write step once its own call was paid, and the judges could not tell the answers apart.
ROWS_PER_CELL = None


def document_attributes(wf: dict) -> dict[str, int | None]:
    """The columns a `per_document` code step adds to the document list, each with how many values it takes (None for
    free text or numbers): later steps may tabulate by them, base a judge's count on them or sample by them, as by any
    attribute the document list records."""
    out: dict[str, int | None] = {}
    for s in normalise(wf).get("steps", []):
        if s.get("kind") == "code" and s.get("per_document"):
            for c in s.get("columns") or []:
                if isinstance(c, dict) and c.get("name"):
                    vals = column_values(c)
                    out[c["name"]] = len(vals) if vals else None
    return out


def drawn(wf: dict, corpus) -> dict[str, list[str]]:
    """The documents each sample step will take (`steps.draw`), in order, so a step drawing from an earlier sample
    draws from its documents; a `where` that keeps nothing takes none here and fails the run itself."""
    from .steps import draw
    coded = {a.lower() for a in document_attributes(wf)}  # unknown before the run, so not filtered on: an upper bound
    out: dict[str, list[str]] = {}
    steps = {s.get("id"): s for s in normalise(wf).get("steps", [])}
    for s in steps.values():
        if s.get("kind") == "sample":
            src = (s.get("inputs") or ["documents"])[0]
            if steps.get(src, {}).get("kind") == "profile":  # its units are unknown before the run: every document it rests on
                s, seen = {**s, "where": None}, set()
                while src != "documents" and src not in out and src in steps and src not in seen:
                    seen.add(src)
                    src = (steps[src].get("inputs") or ["documents"])[0]
            if isinstance(s.get("where"), dict):
                s = {**s, "where": {k: v for k, v in s["where"].items() if k.lower() not in coded} or None}
            try:
                out[s["id"]] = draw(corpus, s, None if src == "documents" else out.get(src, []))["documents"]
            except (ValueError, KeyError, TypeError):
                out[s["id"]] = []
    return out


def table_sizes(wf: dict, attributes, n_documents: int | None = None,
                sampled: dict[str, list[str]] | None = None) -> dict[str, int | None]:
    """Every tabulate step's cell count: every combination of its `by` columns' values is a cell, a count of none
    included; None where a column's size is not known (a free-text or numeric column, or an attribute given by
    name only). A column's size is its own value list, a codebook group's `max_items`, an attribute's distinct
    values (from `attribute_sizes`), or for "document" the count of documents the table counts: those its sample
    took (`sampled`, from `drawn`), or every document. The one place this is worked out, so
    `check` (which faults a write step whose tables alone could fill more than half its reading budget) and
    `run.estimate` (which prices a write step's reading by the same tables) size a table the same way."""
    wf = normalise(wf)
    attr_sizes = {a.lower(): n for a, n in attributes.items()} if isinstance(attributes, dict) else {}
    attr_sizes.update({a.lower(): n for a, n in document_attributes(wf).items() if n})
    made: dict[str, dict] = {}
    sizes: dict[tuple, int | None] = {}  # (code step, column): how many values it can take, where that is known
    base: dict[str, int | None] = {"documents": n_documents}  # step id: how many documents its output covers

    def cells(table, by, docs):
        n = 1
        for c in by:
            k = (docs if c == "document" else attr_sizes.get(c.lower()) if (table, c) not in sizes
                 else sizes[(table, c)])
            if not k:
                return None
            n *= k
        return n

    out: dict[str, int | None] = {}
    for s in wf.get("steps", []):
        sid, kind, ins = s.get("id"), s.get("kind"), s.get("inputs") or []
        src = [made[made[i]["table"]] if made.get(i, {}).get("table") else made.get(i) for i in ins if i in made]
        base[sid] = (len(sampled[sid]) if kind == "sample" and sampled and sid in sampled
                     else base.get(ins[0], n_documents) if ins else n_documents)
        if kind == "code":
            for c in s.get("columns") or []:
                if not isinstance(c, dict):  # a shape fault (reported by check's own _shape_faults); size nothing
                    continue
                vals = column_values(c)
                sizes[(sid, c.get("name"))] = len(vals) if vals else made.get(codebook_of(c) or "", {}).get("max_items")
            made[sid] = {"kind": kind}
        elif kind == "group":
            max_items = resolve_step(s, "group")["max_items"]
            made[sid] = {"kind": kind, "max_items": max_items}
            if s.get("assign") and len(src) == 1 and src[0] and src[0].get("kind") == "code":
                made[sid] = {"kind": kind, "table": ins[0], "max_items": max_items}
                for column in item_columns(s):
                    sizes[(ins[0], column)] = max_items
        elif kind == "profile":
            table = made[ins[0]].get("table", ins[0]) if ins and ins[0] in made else None
            for c in s.get("columns") or []:
                if isinstance(c, dict):
                    read = next((c.get(k) for k in ("values", "first", "last") if k in c), None)
                    sizes[(sid, c.get("name"))] = 2 if "holds" in c else sizes.get((table, read)) if read else None
            made[sid] = {"kind": kind}
        elif kind == "tabulate":
            by = s.get("by")
            by = by if isinstance(by, list) else []
            if ins == ["documents"] or (len(src) == 1 and src[0] and src[0].get("kind") == "sample"):
                out[sid] = cells(None, by, base[sid])
            else:
                table = made[ins[0]].get("table", ins[0]) if ins and ins[0] in made else None
                out[sid] = cells(table, by, base[sid])
            if s.get("loops"):  # a loop table's cells are its loops' parts, which no design can know before the run
                out[sid] = base[sid] * SPARSE_CELLS_PER_DOCUMENT if base[sid] else out[sid]
            elif (s.get("sparse") or s.get("paths") or s.get("filters")) and out[sid] and base[sid]:
                out[sid] = min(out[sid], base[sid] * SPARSE_CELLS_PER_DOCUMENT)
            made[sid] = {"kind": kind}
        else:
            made[sid] = {"kind": kind}
    return out


def where_faults(sid: str, where, known) -> list[str]:
    """What is wrong with a table's `where`, which counts only the rows holding the values it names: a shape other than
    {column: value or list of values}, or a column its input does not have (`known`)."""
    if where is None:
        return []
    if not (isinstance(where, dict) and where and all(isinstance(v, (str, int, float)) or (isinstance(v, list) and v)
                                                      for v in where.values())):
        return [f"{sid}: where is not {{column: value or list of values}}"]
    return [f"{sid}: where names {c!r}, which its input does not have" for c in where if not known(c)]


def measure_faults(sid: str, s: dict, numeric) -> list[str]:
    """What is wrong with a table's `measure`: anything but one column that holds numbers (`numeric` says whether a
    name does), or a table whose cells are paths, loops, told chains or filtered links, which hold no one number a unit."""
    m = s.get("measure")
    if m is None:
        return []
    if not isinstance(m, str):
        return [f"{sid}: measure is not the name of one numeric column"]
    out = [] if numeric(m) else [f"{sid}: measures {m!r}, which is not a numeric column of its input or of the document list"]
    return out + [f"{sid}: measures a column, so it does not {k}" for k in ("paths", "loops", "sequences", "filters") if s.get(k)]


def count_faults(sid: str, s: dict, attrs) -> list[str]:
    """What is wrong with what a tabulation counts: a count that is none of cases, documents, rows or a column of the
    document list, or a count by such a column that does not name its unit for a reader."""
    from .units import COUNTS
    count = s.get("count", "cases")
    if not isinstance(count, str) or (count not in COUNTS and count.lower() not in attrs):
        return [f"{sid}: count {count!r} is not cases, documents, rows or a column of the document list"]
    if count not in COUNTS and not s.get("unit"):
        return [f"{sid}: counts by {count!r}, so it names its unit for a reader, such as \"unit\": \"{count}s\""]
    return []


def profile_faults(sid: str, s: dict, src: dict | None, attrs) -> list[str]:
    """What is wrong with a profile step: an input other than one code step's table, a key that is not the case, the
    document, a column of the document list or a column its input coded, and a column that is not one of the
    profile's kinds reading a column its input or the document list has."""
    from .steps import PROFILE_KINDS, profile_kind
    if not (src and src["kind"] == "code"):
        return [f"{sid}: a profile reads one code step's table, or a group step that assigned items"]
    def has(c):
        return isinstance(c, str) and (c in src["columns"] or c in src.get("item_columns", ()) or c.lower() in attrs or c == "document")
    out = []
    key = s.get("key", "case")
    if not (key == "case" or has(key)):
        out.append(f"{sid}: key {key!r} is not case, document, a column of the document list or a column its input coded")
    cols = s.get("columns")
    if not (isinstance(cols, list) and cols and all(isinstance(c, dict) and isinstance(c.get("name"), str) for c in cols)):
        return out + [f"{sid}: columns is not a list of {{\"name\": ..., and one of {', '.join(PROFILE_KINDS)}}}"]
    names = [c["name"] for c in cols]
    out += [f"{sid}: column {n!r} named twice" for n in sorted({n for n in names if names.count(n) > 1})]
    out += row_field_faults(sid, names, (*PROFILE_FIELDS, key))  # a profile's row carries its key's value under the key's name
    numbers = set()  # the columns defined so far that hold a number, which a difference, ratio or compare may read
    for c in cols:
        k = profile_kind(c)
        if k is None:
            out.append(f"{sid}: column {c['name']!r} is not exactly one of {', '.join(PROFILE_KINDS)}")
        elif k == "holds":
            out += where_faults(f"{sid}: column {c['name']!r}", c["holds"], has)
        elif k in PAIRS:
            if not (isinstance(c[k], list) and len(c[k]) == 2 and all(isinstance(n, str) and n in numbers for n in c[k])):
                out.append(f"{sid}: column {c['name']!r} takes the {k} of {c[k]!r}, which is not two numeric columns this profile defines above it")
        elif not isinstance(c[k], str):
            out.append(f"{sid}: column {c['name']!r} reads {c[k]!r}, which is not a column's name")
            continue
        elif not has(c[k]):
            out.append(f"{sid}: column {c['name']!r} reads {c[k]!r}, which its input does not have")
        if k in MEASURES and src["columns"].get(c[k], "numeric") != "numeric":
            out.append(f"{sid}: column {c['name']!r} takes the {k} of {c[k]!r}, which is not a numeric column")
        if k == "change" and src["columns"].get(c[k], "ordinal") not in ("ordinal", "numeric"):
            out.append(f"{sid}: column {c['name']!r} reads the change in {c[k]!r}, which is neither an ordinal nor a numeric column")
        if c.get("order") is not None and (k not in ("first", "last", "change") or not has(c["order"])):
            out.append(f"{sid}: column {c['name']!r} orders by {c['order']!r}, which only first, last or change does, by a column its input has")
        out += [f"{sid}: column {c['name']!r} has {x!r}, which a profile's column does not read"
                for x in c if x not in ("name", "order", *PROFILE_KINDS)]
        if k in ("distinct", "difference", "ratio", *MEASURES) or (k in ("first", "last") and src["columns"].get(c[k]) == "numeric"):
            numbers.add(c["name"])
    return out


def check_against(wf: dict, corpus, standard_text: str | None = None) -> list[str]:
    """`check` against a run's corpus: its columns with their sizes, its documents, and its background documents."""
    return check(wf, attribute_sizes(corpus), len(corpus.documents), standard_text, corpus.background_texts(),
                 sampled=drawn(wf, corpus))


def check(wf: dict, attributes, n_documents: int | None = None, standard_text: str | None = None,
          background: dict[str, str] | None = None, sampled: dict[str, list[str]] | None = None,
          may_end_without_answer: bool = False) -> list[str]:
    """Every fault that would stop a runner carrying the workflow out, not only the first. `attributes` are the
    columns the corpus's document list really has, as names or (from `attribute_sizes`) with how many values each
    takes, and `n_documents` how many documents it lists. With the sizes, every table is sized before the run (by
    `table_sizes`): a write step whose tables alone could fill more than half its reading budget is a fault.
    `background` is the background documents' texts (`Corpus.background_texts`), which a judge's stated number is
    checked against. A setting of the wrong shape is a fault like any other: the shape of every step is established
    first (`_shape_faults`), and everything after reads only the steps of the right shape, so the check answers any
    workflow with its faults and never fails on one. A workflow must end by writing the answer unless
    `may_end_without_answer`, which the recount sets because a run may only hold steps for others to take."""
    from .judge import check_rubric
    if not (isinstance(wf, dict) and isinstance(wf.get("steps", []), list)):
        return ["the workflow is not {\"steps\": [each step], ...}"]
    wf = normalise(wf)
    steps = wf.get("steps", [])
    shapes = [[f"step {position + 1} is not {{\"id\", \"kind\", \"inputs\" and its settings}}"] if not isinstance(s, dict)
              else [f"step {position + 1}: its id {s.get('id')!r} is not a name"] if s.get("id") is not None and not isinstance(s.get("id"), str)
              else _shape_faults(s.get("id"), s.get("kind"), s) if s.get("kind") in KINDS else []
              for position, s in enumerate(steps)]
    sound = {**wf, "steps": [s for s, bad in zip(steps, shapes) if not bad]}  # what the sizing and the columns read
    given = {a.lower() for a in attributes}
    added = document_attributes(sound)
    attrs = given | {a.lower() for a in added}
    table_cells = table_sizes(sound, attributes, n_documents, sampled)
    faults: list[str] = [f"a per-document code step names a column {a!r}, which the document list already has"
                         for a in added if a.lower() in given]
    coded = {str(c.get("name")).lower(): column_values(c) for s in sound["steps"] if s.get("kind") == "code" and s.get("per_document")
             for c in s.get("columns") or [] if isinstance(c, dict)}  # the values each coded document attribute takes
    made: dict[str, dict] = {}
    used: set[str] = set()
    for position, s in enumerate(steps):
        if shapes[position] and not (isinstance(s, dict) and isinstance(s.get("id"), str)):
            faults += shapes[position]  # a step no other can name
            continue
        sid, kind, ins = s.get("id"), s.get("kind"), s.get("inputs") or []
        before = {st.get("id"): st for st in steps[:position] if isinstance(st, dict) and isinstance(st.get("id"), str)}
        if kind not in KINDS:
            faults.append(f"{sid}: unknown kind {kind!r}")
            continue
        if shapes[position]:
            # a setting of the wrong shape is a fault to report, not a reason for the check to fail; nothing else of
            # the step is checked, since every other rule reads its settings in the shape they are not in
            faults += shapes[position]
            made[sid] = {"kind": kind, "awaits": [sid]}
            if isinstance(ins, list):
                used.update(i for i in ins if isinstance(i, str))
            continue
        awaits = sorted({w for i in ins for w in made.get(i, {}).get("awaits", ())})
        if awaits:  # nothing can be known of what a step reads from one whose settings are of the wrong shape, which
            # is a fault already, so the step is checked once that is put right
            made[sid] = {"kind": kind, "awaits": awaits}
            used.update(ins)
            continue
        if sid in made:
            faults.append(f"{sid}: id used twice")
        for i in ins:
            if i != "documents" and i not in made:
                faults.append(f"{sid}: input {i!r} is not an earlier step")
            used.add(i)
        # a group step that assigns stands for its input table with the item column added
        src = [made[made[i]["table"]] if made.get(i, {}).get("table") else made[i] for i in ins if i in made]

        # a setting no piece of this kind reads would leave the workflow saying one thing and doing another
        combined = combining(s, before)
        faults += [f"{sid}: {k!r} is not a setting a {kind} step reads, so nothing would act on it"
                   for k in s if k not in settings_of("combine" if combined else kind)]
        if kind in ("group", "write") and s.get("practice") not in (None, "all"):
            p = s["practice"]
            if not (isinstance(p, list) and all(isinstance(x, str) for x in p)):
                faults.append(f"{sid}: practice is not a list of page names")
            else:
                from . import guidance
                known = guidance.page_names()
                faults += [f"{sid}: practice names {x!r}, which is neither a practice note nor a method page"
                           for x in p if known is not None and x not in known]
        if kind == "sample":
            # from a profile, a sample takes the documents of the units its `where` keeps, by the profile's own columns
            of_profile = src[0] if len(ins) == 1 and len(src) == 1 and src[0].get("kind") == "profile" else None
            if ins != ["documents"] and not (len(ins) == 1 and made.get(ins[0], {}).get("kind") in ("sample", "profile")):
                faults.append(f"{sid}: a sample draws from the documents, from one earlier sample or from one profile")
            if of_profile and (s.get("documents") is not None or not s.get("where")):
                faults.append(f"{sid}: a sample from a profile says which of its units it takes (where), by the profile's columns")
            if s.get("documents") is not None:
                if not (isinstance(s["documents"], list) and s["documents"] and all(isinstance(d, str) for d in s["documents"])):
                    faults.append(f"{sid}: documents is not a list of document ids")
                if s.get("where") is not None:
                    faults.append(f"{sid}: a fixed list of documents and a where cannot both choose them")
            elif s.get("n") is None and not s.get("where"):
                faults.append(f"{sid}: says neither how many cases (n), which documents (documents) nor what they share (where)")
            elif s.get("n") is not None and (not isinstance(s["n"], int) or s["n"] < 1):
                faults.append(f"{sid}: n is not a positive whole number")
            if s.get("where") is not None:
                w = s["where"]
                if not (isinstance(w, dict) and w and all(isinstance(v, (str, int, float)) or (isinstance(v, list) and v)
                                                            for v in w.values())):
                    faults.append(f"{sid}: where is not {{column: value or list of values}}")
                elif of_profile:
                    faults += [f"{sid}: where names {k!r}, which its profile does not have" for k in w if k not in of_profile["columns"]]
                    faults += value_faults(f"{sid}: where names", w, of_profile["values"])
                else:
                    faults += [f"{sid}: where names {k!r}, which the document list does not have"
                               for k in w if k.lower() not in attrs]
                    faults += value_faults(f"{sid}: where names", w, coded)
            if s.get("stratify_by") and s["stratify_by"].lower() not in attrs:
                faults.append(f"{sid}: stratifies by {s['stratify_by']!r}, which the document list does not have")
            made[sid] = {"kind": kind}
        elif kind == "code" and combined:
            # puts its inputs' rows together: nothing is coded, so it has no prompt, and its columns and links are theirs
            columns, links, bad = combined_from(s, before)
            faults += [f"{sid}: {b}" for b in bad]
            if not columns:
                faults.append(f"{sid}: the codings it puts together declare no columns")
            made[sid] = {"kind": kind, "columns": {c["name"]: c.get("type") for c in columns}, "links": links, "combines": list(ins),
                         "values": {str(c.get("name")).lower(): column_values(c) for c in columns}}
        elif kind == "code":
            if not ins or any(i != "documents" and made.get(i, {}).get("kind") != "sample" for i in ins):
                faults.append(f"{sid}: a code step reads the documents or a sample")
            if not str(s.get("prompt", "")).strip() and not isinstance(s.get("from"), dict):
                # a step taken from an earlier run (`earlier.resolve`) is not coded here, so it has no prompt here by design
                faults.append(f"{sid}: no coding prompt")
            cols = {}
            for c in s.get("columns") or []:
                t = c.get("type")
                if t not in TYPES:
                    faults.append(f"{sid}: column {c.get('name')!r} has type {t!r}")
                if t in ("nominal", "ordinal"):
                    g = codebook_of(c)
                    if g is not None:
                        if made.get(g, {}).get("kind") != "group":
                            faults.append(f"{sid}: column {c.get('name')!r} takes its codebook from {g!r}, not an earlier group step")
                        used.add(g)
                    elif not (isinstance(c.get("values"), list) and c["values"]) and not derived(c):
                        faults.append(f"{sid}: column {c.get('name')!r} is {t} without values")
                    elif any(isinstance(v, dict) and not (v.get("name") or v.get("id")) for v in c.get("values") or []):
                        faults.append(f"{sid}: column {c.get('name')!r} has a value without a name")
                cols[c.get("name")] = t
            faults += row_field_faults(sid, cols)
            if not cols:
                faults.append(f"{sid}: no columns")
            links = s.get("links")
            if links:
                faults += [f"{sid}: links names {links[k]!r} as a link's {k} end, which is not one of its columns"
                           for k in ("from", "to") if links[k] not in cols]
                if links.get("sign") and links["sign"] not in cols:
                    faults.append(f"{sid}: links names {links['sign']!r} as a link's sign, which is not one of its columns")
            made[sid] = {"kind": kind, "columns": cols, "links": links,
                         "values": {str(c.get("name")).lower(): column_values(c) for c in s.get("columns") or [] if isinstance(c, dict)}}
        elif kind == "group":
            made[sid] = {"kind": kind, "max_items": resolve_step(s, "group")["max_items"]}
            if len(src) != 1 or src[0]["kind"] != "code":
                faults.append(f"{sid}: a group step reads one code step")
                continue
            keys = key_columns(s)
            given = s.get("key_column")
            if not keys or len(keys) != len(set(keys)) or len(keys) != (len(given) if isinstance(given, list) else 1):
                faults.append(f"{sid}: key_column is the name of a free-text column, or a list of such names")
            faults += [f"{sid}: key column {k!r} is not a free-text column of {ins[0]}"
                       for k in keys if src[0]["columns"].get(k) != "free_text"]
            for k, allowed in (("granularity", GRANULARITY), ("direction", DIRECTION)):
                if s.get(k) is not None and s[k] not in allowed:
                    faults.append(f"{sid}: {k} {s[k]!r}")
            if s.get("assign"):
                made[sid] = {"kind": kind, "table": ins[0], "max_items": resolve_step(s, "group")["max_items"]}
                made[ins[0]]["item_columns"] = item_columns(s)
                if src[0].get("links"):
                    made[ins[0]]["recoded_links"] = recoded_links(src[0]["links"], s)
        elif kind == "profile":
            faults += profile_faults(sid, s, src[0] if len(src) == 1 else None, attrs)
            cols = [c for c in s.get("columns") or [] if isinstance(c, dict)]
            own = src[0].get("values", {}) if len(src) == 1 and src[0] else {}
            coded = (src[0].get("columns") or {}) if len(src) == 1 and src[0] else {}
            made[sid] = {"kind": kind, "key": s.get("key", "case"),
                         "columns": {**{c.get("name"): ("binary" if "holds" in c else "numeric" if any(m in c for m in ("distinct", "difference", "ratio", *MEASURES))
                                                         or any(isinstance(c.get(k), str) and coded.get(c[k]) == "numeric" for k in ("first", "last"))
                                                         else "nominal") for c in cols},
                                     s.get("key", "case"): "nominal"},
                         "values": {str(c.get("name")).lower(): (list(BINARY) if "holds" in c else list(CHANGES) if "change" in c else list(COMPARED) if "compare" in c else
                                                                 own.get(str(next((c[k] for k in ("values", "first", "last") if isinstance(c.get(k), str)), "")).lower()))
                                    for c in cols}}
        elif kind == "tabulate" and len(src) == 1 and src[0]["kind"] == "profile":
            for c in s.get("by") or []:
                if not (c in src[0]["columns"] or c.lower() in attrs):
                    faults.append(f"{sid}: counts by {c!r}, which its profile does not have")
            faults += where_faults(sid, s.get("where"), lambda c: c in src[0]["columns"] or c.lower() in attrs)
            faults += measure_faults(sid, s, lambda c: src[0]["columns"].get(c) == "numeric" or c.lower() in attrs)
            if s.get("count", "cases") != "cases":
                faults.append(f"{sid}: counts a profile, whose rows are its units, so its count is cases")
            if src[0]["key"] not in ("case", "document") and not s.get("unit"):
                faults.append(f"{sid}: counts a profile by {src[0]['key']!r}, so it names its unit for a reader, such as \"unit\": \"{src[0]['key']}s\"")
            faults += [f"{sid}: counts a profile, so it does not {k}" for k in ("paths", "loops", "sequences", "filters") if s.get(k)]
            made[sid] = {"kind": kind, "by": s.get("by") or [], "cells": table_cells.get(sid),
                         "values": {str(c).lower(): src[0]["values"].get(str(c).lower()) for c in s.get("by") or []}}
        elif kind == "tabulate" and (ins == ["documents"] or (len(src) == 1 and src[0]["kind"] == "sample")):
            # the document list itself, counted by its attributes
            for c in s.get("by") or []:
                if c.lower() not in attrs and c != "document":
                    faults.append(f"{sid}: counts the documents by {c!r}, which the document list does not have")
            faults += where_faults(sid, s.get("where"), lambda c: c.lower() in attrs or c == "document")
            faults += measure_faults(sid, s, lambda c: c.lower() in attrs)
            faults += count_faults(sid, s, attrs)
            made[sid] = {"kind": kind, "by": s.get("by") or [], "cells": table_cells.get(sid),
                         "values": {str(c).lower(): coded.get(str(c).lower()) for c in s.get("by") or []}}
        elif kind == "tabulate":
            if len(src) != 1 or src[0]["kind"] != "code":
                faults.append(f"{sid}: a tabulate step reads one code step's table, or a group step that assigned items")
            else:
                for c in s.get("by") or []:
                    ok = (c in src[0]["columns"] or c in src[0].get("item_columns", ())
                          or c.lower() in attrs or c == "document")
                    if not ok:
                        faults.append(f"{sid}: counts by {c!r}, which its input does not have")
                faults += where_faults(sid, s.get("where"), lambda c: (c in src[0]["columns"] or c in src[0].get("item_columns", ())
                                                                       or c.lower() in attrs or c == "document"))
                faults += measure_faults(sid, s, lambda c: src[0]["columns"].get(c) == "numeric" or c.lower() in attrs)
            faults += count_faults(sid, s, attrs)
            if s.get("paths"):
                by = s.get("by") or []
                ends = ({**src[0]["columns"], **dict.fromkeys(src[0].get("item_columns", ()), "nominal")}
                        if len(src) == 1 and src[0]["kind"] == "code" else {})
                if len(by) < 2 or any(c not in ends for c in by[:2]):
                    faults.append(f"{sid}: traces paths, so its first two by columns are the two ends of a link its input coded")
                faults += [f"{sid}: traces paths, so {c!r} after a link's two ends must describe a document"
                           for c in by[2:] if c != "document" and (c.lower() not in attrs or c in ends)]
                if s.get("count", "cases") not in ("cases", "documents"):
                    faults.append(f"{sid}: traces paths, which are counted by the cases or documents whose links make them")
            if s.get("sequences"):
                links = (src[0].get("recoded_links") or src[0].get("links")) if len(src) == 1 and src[0]["kind"] == "code" else None
                if not links:
                    faults.append(f"{sid}: lists told sequences, so its input must be a code step that names its links' two ends")
                elif list(s.get("by") or []) != [links["from"], links["to"]]:
                    faults.append(f"{sid}: lists told sequences, so it counts by its links' two ends, {links['from']!r} and {links['to']!r}, and nothing else")
                if s.get("paths") or s.get("loops"):
                    faults.append(f"{sid}: lists told sequences, so it neither traces paths nor finds loops")
                if s.get("count", "cases") not in ("cases", "documents"):
                    faults.append(f"{sid}: lists told sequences, which are counted by the cases or documents that tell them")
            if s.get("filters") and not (len(src) == 1 and src[0]["kind"] == "code" and (src[0].get("recoded_links") or src[0].get("links"))):
                faults.append(f"{sid}: filters links, so its input must be a code step that names its links' two ends")
            own = src[0].get("values", {}) if len(src) == 1 and src[0] else {}  # a row's own value first, as the counting takes it
            made[sid] = {"kind": kind, "by": s.get("by") or [], "cells": table_cells.get(sid),
                         "values": {str(c).lower(): own[str(c).lower()] if str(c).lower() in own else coded.get(str(c).lower())
                                    for c in s.get("by") or []}}
            if s.get("loops"):
                links = (src[0].get("recoded_links") or src[0].get("links")) if len(src) == 1 and src[0]["kind"] == "code" else None
                if not (links and links.get("sign")):
                    faults.append(f"{sid}: finds loops, so its input must be a code step whose links name their two ends and their sign")
                elif list(s.get("by") or []) != [links["from"], links["to"]]:
                    faults.append(f"{sid}: finds loops, so it counts by its links' two ends, {links['from']!r} and {links['to']!r}, and nothing else")
                if s.get("paths"):
                    faults.append(f"{sid}: finds loops or traces paths, not both")
                if s.get("count", "cases") not in ("cases", "documents"):
                    faults.append(f"{sid}: finds loops, which are counted by cases or documents")
                if not (isinstance(s.get("loop_links", 4), int) and 2 <= s.get("loop_links", 4) <= 6):
                    faults.append(f"{sid}: loop_links {s.get('loop_links')!r}; a loop has between 2 and 6 links")
                made[sid].update({"by": list(LOOP_COLUMNS), "values": {"polarity": list(POLARITIES), "part": list(PARTS)}})
            if s.get("sequences"):
                made[sid].update({"by": list(SEQUENCE_COLUMNS), "values": {}})
        elif kind == "judge":
            faults += check_rubric(sid, s, made, attrs, n_documents, standard_text, background, coded)
            made[sid] = {"kind": kind}
        elif kind == "claims":
            # the answer's key claims, each resting on rows of these code steps (`judge.claims`)
            if not ins or any(made.get(i, {}).get("kind") != "code" for i in ins):
                faults.append(f"{sid}: a claims step reads one or more code steps, whose rows its claims cite")
            made[sid] = {"kind": kind}
        elif kind == "write":
            # a code step's rows are a table too: one summary row a document is the simplest
            if not any(made.get(i, {}).get("kind") in ("tabulate", "judge", "code", "group") for i in ins):
                faults.append(f"{sid}: writes from no table, tabulation or verdict")
            n = sum(made[i].get("cells") or 0 for i in ins if made.get(i, {}).get("kind") == "tabulate")
            budget = resolve_step(s, "write")["reading_tokens"]
            if n * TABLE_CELL_TOKENS > budget / 2:
                faults.append(f"{sid}: its tables could hold up to {n:,} cells, about {n * TABLE_CELL_TOKENS:,} tokens, more than "
                              f"half the {budget:,} it reads; count by fewer columns, each table answering one comparison, or set sparse on a table whose combinations mostly cannot occur")
            made[sid] = {"kind": kind}
    # a recount of a run that writes no answer (it holds steps for other runs to take) passes `may_end_without_answer`,
    # so a workflow with steps need not end by writing; one with no steps always does
    if not steps or not (may_end_without_answer or (isinstance(steps[-1], dict) and steps[-1].get("kind") == "write")):
        faults.append("the workflow does not end by writing")
    for k, s in enumerate(steps):  # a per-document step is used where a later step names one of its columns
        if not shapes[k] and s.get("kind") == "code" and s.get("per_document"):
            names = {c.get("name", "").lower() for c in s.get("columns") or [] if isinstance(c, dict)}
            later = json.dumps(steps[k + 1:], ensure_ascii=False).lower()  # as written, in whatever script it is written
            if any(f'"{n}"' in later for n in names if n):
                used.add(s.get("id"))
    # A run that writes no answer holds steps for other runs to take, which nothing in it can see, so only a run that
    # writes an answer has steps whose output is never used
    writes = any(isinstance(s, dict) and s.get("kind") == "write" for s in steps)
    for k, s in enumerate(steps[:-1] if writes else []):  # a claims step is used by the answer, which cites its claims
        if not shapes[k] and s.get("id") not in used and s.get("kind") != "claims":
            faults.append(f"{s.get('id')}: its output is never used")
    return faults


def sections(text: str, size: int = SECTION_CHARS) -> list[str]:
    """The text in parts of about `size` characters, cut at line breaks, and a line longer than `size` at sentence
    ends, in any script (`text.cut_long`). (Cutting at blank lines alone left transcripts that have almost none in
    parts of 27,000 characters.)"""
    from . import text as T
    pieces: list[str] = []
    for line in text.split("\n"):
        pieces += T.cut_long(line, size)
    parts, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + len(piece) > size:
            parts.append(cur)
            cur = ""
        cur += piece + "\n"
    return parts + [cur] if cur.strip() else parts
