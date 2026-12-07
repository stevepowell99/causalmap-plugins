"""A reading of a run's report against its documents, by a reader given only the documents, the settled question and
the report as its readers see it, and what fixed rules record of it.

`isolate.py <run> open-reading`, once the run's recount is clear and its second reading is closed, makes `reading/`, the
reader's folder. It holds only the documents (`documents/`, the run's `corpus/` with its index), the settled question
(`question.txt`), the report as its readers see it (`answer.md`: `recount/answer.resolved.md` with each citation's link
target taken out, so that a citation reads as its document and the passage's opening words, and each chart line
replaced by a note that a chart stands there, `as_read`) and the reader's brief (`brief.md`, with `{{folder}}` standing
for the folder's own path, which the prompt it prints fills in). It writes `reading/given.json`: each file given with
its SHA-256 and its kind (`KINDS`), the SHA-256 of the brief as the plugin ships it, and `record`, the SHA-256 of each
file of the run's record (`RECORD`) at that moment, keyed by the SHA-256 of the file's path, so that nothing in the
reader's folder names a step of the record behind the report.

The reader writes `reading/doubts.json` (`DOUBT_KINDS`). A second helper is asked to rule on each doubt against the
documents, changing `answer.md` alone, to recount, and to write `reading/doubts-ruled.json` (`RULINGS`). `isolate.py
<run> close-reading` then compares the record with what open-reading recorded and writes `reading/record.json`: whether
the record is unchanged, which of its files changed or were added, how many are gone, whether `answer.md` changed since
the reading opened, and the answer and the record as they stand at the close. It refuses nothing and restores nothing:
what changed stays changed, and is said. What the two helpers' records hold is counted by `tally`, which the report's
measures read from the zip, so the counts have one home.

A reading belongs to the answer and the record it was closed on, or, where it was never closed, to those it was opened
on (`not_of`). A report states it only while both are as they were then: a run's zip carries its reading only where
`not_of` finds nothing (`render_report.bundle`), so a report revised since never states a reading made of other text,
and `open-reading` on such a run sets the earlier reading aside, as `reading-before/`, before opening a new one. The
answer is compared without its figure lines (`answer_key`), which the reader's copy names without showing.

The reader's folder is opened after `isolate.py close` has written who did the second reading, so the helpers' log is
closed and does not record the reader's tool calls: a report says what the reader was given, from `given.json`, and
never what it opened. Nothing here reads words: the doubts and rulings are counted from their JSON fields, a ruling's
kind is one of `RULINGS` as `workflow.canonical` spells it, and whether a doubt matters is read with `workflow.value_key`.
"""
from __future__ import annotations

import html
import itertools
import json
import os
import re
import shutil
import time
from pathlib import Path

from . import claims
from . import procedure
from . import workflow as W
from .isolation import FOLDER as PLACE, _sha, _write_json
from .steps import FIGURE_LINE, RUN_FOLDERS

#: The reader's folder, in the run
FOLDER = "reading"
#: Where `open-reading` sets aside a reading made of other text, numbered after the first
ASIDE = "reading-before"
#: The reading as the workflow x-ray draws it and the procedure tells it, after the workflow's own steps and the check
#: (`render_report.drawn_steps`), and the id of its part of the annex (`anchor`)
STEP = "reading"
#: What each file given to the reader is, by where it came from
KINDS = ("documents", "question", "report", "brief")
#: The engine's records and the helpers' in the reader's folder
GIVEN, DOUBTS, RULED, RECORD_FILE = "given.json", "doubts.json", "doubts-ruled.json", "record.json"
#: What a run's zip keeps of the reader's folder: all of it but the documents, which are the run's own `corpus/`
KEPT = (GIVEN, "brief.md", "question.txt", "answer.md", DOUBTS, RULED, RECORD_FILE)
#: Every file and folder of a run that the recount reads besides the answer: the documents and everything recorded of
#: the steps the report is built from. `render_report.recounted_afresh` copies these to recount a run afresh, and the
#: reading's record is compared over them.
RECORD = ("workflow.json", *RUN_FOLDERS, "recode/coded", "recode/first", "recode/rulings.json")
#: The kinds of doubt the reader's brief names
DOUBT_KINDS = ("contradicted", "overstated", "wrong count or set", "wrong person or case", "context lost", "quotation",
               "unsupported")
#: The rulings the corrector's brief names
RULINGS = ("stands", "corrected", "corrected in part")
#: What stands in the reader's copy where the report draws a chart
CHART = "(A chart stands here in the report; this copy does not show it.)"


def as_read(text: str) -> str:
    """The answer as its reader sees it: each citation as its document and the passage's opening words, without the
    link's target; a chart named, since this copy cannot show it."""
    text = re.sub(r"\]\(#[^)]*\)", "]", text)
    return "\n".join(CHART if FIGURE_LINE.match(line.strip()) else line for line in text.split("\n"))


def record_files(run: Path) -> dict[str, str]:
    """Each file of the run's record (`RECORD`), by its path relative to the run, with the SHA-256 of what it holds."""
    out = {}
    for name in RECORD:
        p = run / name
        for item in [p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []:
            if item.is_file():
                out[item.relative_to(run).as_posix()] = _sha(item.read_bytes())
    return out


def _keyed(files: dict[str, str]) -> dict[str, str]:
    """The record as `given.json` keeps it: each file's SHA-256 by the SHA-256 of its path."""
    return {_sha(rel.encode("utf-8")): sha for rel, sha in files.items()}


def _compare(before: dict[str, str], now: dict[str, str]) -> tuple[list[str], list[str], int]:
    """The files of the record as they stand (`record_files`) against the record as `_keyed` kept it: those changed and
    those added, by their paths, and how many are gone."""
    by_key = {_sha(rel.encode("utf-8")): (rel, sha) for rel, sha in now.items()}
    changed = sorted(rel for key, (rel, sha) in by_key.items() if key in before and before[key] != sha)
    added = sorted(rel for key, (rel, _) in by_key.items() if key not in before)
    return changed, added, sum(1 for key in before if key not in by_key)


def answer_key(data: bytes) -> str:
    """The answer as a reading is taken to be of it, by SHA-256: its lines, with one kind of line ending, other than its
    figure lines, which a report draws as charts and the reader's copy names without showing (`as_read`), and with each
    run of blank lines as one, none at either end, so a figure line added, moved or put right after the reading, with
    the blank lines around it, changes nothing the reader read."""
    kept: list[str] = []
    for line in data.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n"):
        if FIGURE_LINE.match(line.strip()):
            continue
        if line.strip() or (kept and kept[-1]):
            kept.append(line if line.strip() else "")
    while kept and not kept[-1]:
        kept.pop()
    return _sha("\n".join(kept).encode("utf-8"))


def _answer(run: Path) -> str | None:
    p = run / "answer.md"
    return answer_key(p.read_bytes()) if p.is_file() else None


def not_of(run: Path) -> list[str]:
    """Why the reading in the run's reader's folder is not a reading of the run's answer and record as they stand, one
    line each; empty where it is, or where the run has none. A reading is of the answer and the record it was closed on
    (`record.json`), or, where it was never closed, of those it was opened on (`given.json`)."""
    run = Path(os.path.abspath(run))
    given = _json(run / FOLDER / GIVEN)
    if not isinstance(given, dict):
        return []
    closed = _json(run / FOLDER / RECORD_FILE)
    of, when = (closed, "closed") if isinstance(closed, dict) else (given, "opened")
    if not isinstance(of.get("record"), dict) or not of.get("answer"):
        return [f"{FOLDER}/{RECORD_FILE if when == 'closed' else GIVEN} does not record the answer and the record the "
                f"reading was {when} on"]
    out = [f"answer.md has changed since the reading was {when}"] if _answer(run) != of["answer"] else []
    changed, added, gone = _compare(of["record"], record_files(run))
    if changed or added or gone:
        out.append(f"the record behind the report has changed since the reading was {when}: "
                   + "; ".join(x for x in (f"changed {', '.join(changed)}" if changed else "",
                                           f"added {', '.join(added)}" if added else "",
                                           f"{gone} {'file' if gone == 1 else 'files'} gone" if gone else "") if x))
    return out


def _set_aside(run: Path) -> Path:
    """The reader's folder moved, whole, to the first of `ASIDE`, `ASIDE-2` and on that the run does not hold."""
    aside = next(run / (ASIDE if i == 1 else f"{ASIDE}-{i}") for i in itertools.count(1)
                 if not (run / (ASIDE if i == 1 else f"{ASIDE}-{i}")).exists())
    (run / FOLDER).rename(aside)
    return aside


def open_folder(run: Path, brief: Path) -> tuple[str, Path | None]:
    """Make the reader's folder from a run whose recount is clear, record the run's record as it stands, and return
    the prompt to start the reader with, and where an earlier reading made of other text was set aside (`not_of`), if
    one was."""
    run = Path(os.path.abspath(run))
    folder = run / FOLDER
    aside = None
    if (folder / GIVEN).exists():
        if not not_of(run):
            raise SystemExit(f"{folder / GIVEN} exists: this reading was opened already, and the answer and the record "
                             "are as it was made of. Run close-reading once the reading is done.")
        aside = _set_aside(run)
    if folder.exists() and any(folder.iterdir()):
        raise SystemExit(f"{folder} already holds files; the reader's folder must hold only what it is given")
    resolved = run / "recount" / "answer.resolved.md"
    if not resolved.is_file():
        raise SystemExit(f"{resolved} does not exist: recount with --answer answer.md before the reading")
    template = brief.read_bytes()
    text = template.decode("utf-8").replace("\r\n", "\n")
    if PLACE not in text:
        raise SystemExit(f"{brief} does not name {PLACE}, so the reader's folder would go unnamed")
    question = (json.loads((run / "workflow.json").read_text(encoding="utf-8")).get("question_as_agreed") or "").strip()
    if not question:
        raise SystemExit(f"{run / 'workflow.json'} holds no question_as_agreed, so the reader would not know what was asked")
    folder.mkdir(exist_ok=True)
    shutil.copytree(run / "corpus", folder / "documents")
    (folder / "question.txt").write_text(question + "\n", encoding="utf-8", newline="\n")
    (folder / "answer.md").write_text(as_read(resolved.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (folder / "brief.md").write_text(text, encoding="utf-8", newline="\n")
    kind = {"question.txt": "question", "answer.md": "report", "brief.md": "brief"}
    files = {p.relative_to(folder).as_posix(): {"sha256": _sha(p.read_bytes()),
                                                "kind": kind.get(p.relative_to(folder).as_posix(), "documents")}
             for p in sorted(folder.rglob("*")) if p.is_file()}
    _write_json(folder / GIVEN, {"files": files, "brief_shipped": {"sha256": _sha(template)},
                                 "record": _keyed(record_files(run)), "answer": _answer(run),
                                 "opened": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    return text.replace(PLACE, str(folder)), aside


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def close(run: Path) -> dict:
    """Compare the run's record with what open-reading recorded and write `reading/record.json`; return what it holds."""
    run = Path(os.path.abspath(run))
    folder = run / FOLDER
    given = _json(folder / GIVEN)
    if not isinstance(given, dict) or not isinstance(given.get("record"), dict):
        raise SystemExit(f"{folder / GIVEN} does not exist or holds no record: run open-reading before the reading")
    before, now = given["record"], record_files(run)
    changed, added, gone = _compare(before, now)
    answer = _answer(run)
    # the answer and the record as the reading leaves them, which a report states the reading only while they stand
    record = {"unchanged": not (changed or added or gone), "compared": len(before), "changed": changed, "added": added,
              "gone": gone, "answer_changed": answer != given.get("answer"), "answer": answer, "record": _keyed(now),
              "closed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write_json(folder / RECORD_FILE, record)
    return record


def tally(doubts, ruled) -> dict:
    """What fixed rules count in the reader's record (`doubts.json`) and the corrector's (`doubts-ruled.json`): the
    sentences the reader says it tested, the doubts it listed, how many it marked as mattering, each kind of doubt
    (`DOUBT_KINDS`, with `other` for any it does not name), each kind of ruling (`RULINGS`, likewise), the doubts no
    ruling names by its number, and the rulings that name a fault in the record. A figure is None where its record is
    absent or not in the form its brief gives."""
    listed = doubts.get("doubts") if isinstance(doubts, dict) else None
    listed = [d for d in listed if isinstance(d, dict)] if isinstance(listed, list) else None
    tested = doubts.get("tested") if isinstance(doubts, dict) else None
    tested = tested if isinstance(tested, int) and not isinstance(tested, bool) else None
    rulings = [r for r in ruled if isinstance(r, dict)] if isinstance(ruled, list) else None

    def by(items, field, names):
        if items is None:
            return None
        out = dict.fromkeys((*names, "other"), 0)
        for x in items:
            v = W.canonical(x.get(field), list(names))
            out[v if v in names else "other"] += 1
        return out
    numbered = {str(r.get("n")).strip() for r in rulings or []}
    return {"tested": tested, "doubts": None if listed is None else len(listed),
            "matter": None if listed is None else sum(W.value_key(d.get("matters")) == W.value_key(True) for d in listed),
            "kinds": by(listed, "kind", DOUBT_KINDS), "rulings": by(rulings, "ruling", RULINGS),
            "unruled": None if listed is None or rulings is None else
            sum(1 for i in range(1, len(listed) + 1) if str(i) not in numbered),
            "record faults": None if rulings is None else sum(1 for r in rulings if str(r.get("record") or "").strip())}


def tallied(run: Path) -> dict:
    """`tally` of the helpers' records in a run's reader's folder."""
    folder = Path(run) / FOLDER
    return tally(_json(folder / DOUBTS), _json(folder / RULED))


def load(text) -> dict | None:
    """The reading as a run's zip holds it, read with `text(name)` (the empty string for a name the zip does not hold):
    None where the run had no reading, otherwise each of its records, None where it is absent or unreadable, and `tally`
    of the helpers' records."""
    def parsed(name):
        try:
            return json.loads(text(f"{FOLDER}/{name}") or "null")
        except ValueError:
            return None
    given = parsed(GIVEN)
    if not isinstance(given, dict):
        return None
    doubts, ruled = parsed(DOUBTS), parsed(RULED)
    record = parsed(RECORD_FILE)
    return {"given": given, "doubts": doubts, "ruled": ruled, "record": record if isinstance(record, dict) else None,
            "tally": tally(doubts, ruled)}


def _r(R: dict) -> dict:
    return R.get("reading") or {}


def _t(R: dict, *path):
    x = _r(R).get("tally") or {}
    for p in path:
        x = x.get(p) if isinstance(x, dict) else None
    return x


def _record(R: dict, field: str):
    return (_r(R).get("record") or {}).get(field)


def given_only(R: dict) -> bool | None:
    """Whether the reader's folder held only what `KINDS` names, as `given.json` records it; None with no reading."""
    files = (_r(R).get("given") or {}).get("files")
    if not isinstance(files, dict):
        return None
    return bool(files) and all(isinstance(f, dict) and f.get("kind") in KINDS for f in files.values())


def _corrected(R: dict):
    by = _t(R, "rulings")
    return None if by is None else by["corrected"] + by["corrected in part"]


def _changed(R: dict):
    rec = _r(R).get("record")
    return None if rec is None else len(rec.get("changed") or []) + len(rec.get("added") or [])


_DOUBTS, _RULED = "the reader's own record, reading/doubts.json", "the record of the rulings, reading/doubts-ruled.json"
_GIVEN, _CLOSED = "what the reader was given, reading/given.json", "the comparison of the record, reading/record.json"
for _measure, _maker, _source, _figure in [
    ("sentences the reading tested", "reader", _DOUBTS, lambda R: _t(R, "tested")),
    ("doubts the reading raised", "reader", _DOUBTS, lambda R: _t(R, "doubts")),
    ("doubts marked as mattering", "reader", _DOUBTS, lambda R: _t(R, "matter")),
    ("doubts corrected", "reader", _RULED, _corrected),
    ("doubts corrected in part", "reader", _RULED, lambda R: _t(R, "rulings", "corrected in part")),
    ("doubts left standing", "reader", _RULED, lambda R: _t(R, "rulings", "stands")),
    ("rulings of no kind the brief names", "reader", _RULED, lambda R: _t(R, "rulings", "other")),
    ("doubts given no ruling", "reader", _DOUBTS + " and " + _RULED, lambda R: _t(R, "unruled")),
    ("faults in the record the rulings name", "reader", _RULED, lambda R: _t(R, "record faults")),
    ("reader's list kept", "fixed rules", _DOUBTS, lambda R: _t(R, "doubts") is not None),
    ("rulings kept", "fixed rules", _RULED, lambda R: _t(R, "rulings") is not None),
    ("reader given only the documents, question and report", "fixed rules", _GIVEN, given_only),
    ("record compared after the reading", "fixed rules", _CLOSED, lambda R: _r(R).get("record") is not None),
    ("record unchanged by the reading", "fixed rules", _CLOSED, lambda R: _record(R, "unchanged")),
    ("record files changed or added during the reading", "fixed rules", _CLOSED, _changed),
    ("record files gone during the reading", "fixed rules", _CLOSED, lambda R: _record(R, "gone")),
    ("answer changed during the reading", "fixed rules", _CLOSED, lambda R: _record(R, "answer_changed")),
]:
    claims.measure(_measure, _maker, _source, (lambda g: lambda R, D=None: g(R))(_figure))
del _measure, _maker, _source, _figure


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _compared_said(R: dict, after: str) -> tuple[str, dict]:
    """The statement on the record behind the report, compared by fixed rules before and after the reading, as plain
    words and the figures of the record claim they make."""
    rec = _r(R).get("record")
    if rec is None:
        return (f" The run does not hold a comparison of the record behind the report before and after {after}.",
                {"record compared after the reading": False})
    if rec.get("unchanged"):
        return (f" Fixed rules compared the record behind the report before and after {after} and found it unchanged.",
                {"record unchanged by the reading": True})
    k, g = _changed(R), rec.get("gone") or 0
    return (f" Fixed rules compared the record behind the report before and after {after} and found "
            + (f"{k} of its files changed or added" if k else "") + (" and " if k and g else "")
            + (f"{_n(g, 'file', 'files')} gone" if g else "") + ", which the annex lists.",
            {"record unchanged by the reading": False, "record files changed or added during the reading": k,
             "record files gone during the reading": g})


def _compared(R: dict, after: str) -> str:
    words, figures = _compared_said(R, after)
    return claims.claim(words, "record", figures)


def _after(R: dict) -> str:
    """When the reading was made, as a sentence opens with it: after the check, where the run had one."""
    return "After the check" if R.get("check") else "Once the answer was written"


def _rulings(R: dict, alone: bool) -> str:
    """What the record of the rulings says of them, as words a claim carries (`_ruling_figures`); `alone` where it opens
    its sentence. A kind of ruling none was given is left unsaid, and a single doubt is spoken of as one."""
    by, unruled, n = _t(R, "rulings"), _t(R, "unruled") or 0, _t(R, "doubts")
    c, p, s, o = _corrected(R), by["corrected in part"], by["stands"], by["other"]
    head = "The record of the rulings" if alone else f"the record of the rulings on {'it' if n == 1 else 'them'}"
    if n == 1:
        return head + (" says it was corrected in part" if p else " says it was corrected" if c else
                       " says it stands as written" if s else " gives a ruling of no kind its brief names" if o else
                       " gives no ruling on it")
    parts = ([f"{c} {'was' if c == 1 else 'were'} corrected" + (" in part" if p == c else f", {p} of them in part" if p else "")]
             if c else []) + ([f"{s} {'stands' if s == 1 else 'stand'} as written"] if s else []) \
        + ([f"{_n(o, 'ruling is', 'rulings are')} of no kind its brief names"] if o else [])
    if not parts:
        return head + " gives no ruling on any of them"
    # an Oxford comma where a part already holds one, so "1 of them in part" is never read with the part after it
    last = (", and " if any("," in x for x in parts) else " and ") if len(parts) > 1 else ""
    return (head + " says " + ", ".join(parts[:-1]) + last + parts[-1]
            + (f"; it gives no ruling on {unruled}" if unruled else ""))


def _ruling_figures(R: dict) -> dict:
    return {"doubts corrected": _corrected(R), "doubts corrected in part": _t(R, "rulings", "corrected in part"),
            "doubts left standing": _t(R, "rulings", "stands"), "doubts given no ruling": _t(R, "unruled"),
            "rulings of no kind the brief names": _t(R, "rulings", "other")}


#: Who the reading's reader was given, as the box and the annex say it
GIVEN_SAID = "given a folder of its own holding only the question, the report as its readers see it and the {}"


def box(R: dict) -> str:
    """The checks box's line on the reading, or nothing where the run had none: what the reader was given, how many
    doubts it raised and how the rulings went, from the helpers' own records, and whether fixed rules found the record
    behind the report unchanged."""
    if not _r(R):
        return ""
    given, after = GIVEN_SAID.format("interviews"), _after(R)
    only = {"reader given only the documents, question and report": given_only(R)}
    n = _t(R, "doubts")
    if n is None:
        return ("<li>" + claims.claim(f"{after}, another AI reader was {given}; the run does not hold a readable "
                                      "list of what it found.", "record", {**only, "reader's list kept": False})
                + _compared(R, "the reading") + "</li>")
    if not n:
        t = _t(R, "tested")
        return ("<li>" + claims.claim(f"{after}, another AI reader, {given}, "
                                      + (f"tested <b>{t}</b> {'sentence' if t == 1 else 'sentences'} against the interviews and "
                                         if t is not None else "")
                                      + "did not list any sentence as saying more than, or other than, the interviews show.",
                                      "reader", {**only, "doubts the reading raised": 0,
                                                 **({"sentences the reading tested": t} if t is not None else {})})
                + _compared(R, "the reading") + "</li>")
    head = (f"{after}, another AI reader, {given}, listed <b>{n}</b> {'doubt' if n == 1 else 'doubts'}: "
            f"{'a sentence' if n == 1 else 'sentences'} it read as saying more than, or other than, the interviews show")
    if _t(R, "rulings") is None:
        said = claims.claim(head + "; the run does not hold a record of the rulings on them.", "reader",
                            {**only, "doubts the reading raised": n, "rulings kept": False})
    else:
        said = claims.claim(head + "; " + _rulings(R, False) + ".", "reader",
                            {**only, "doubts the reading raised": n, **_ruling_figures(R)})
    return "<li>" + said + _compared(R, "the corrections") + "</li>"


def told(R: dict) -> list[tuple]:
    """The reading as the procedure in words tells it (`procedure.told`), as its pieces: (plain words, `STEP`, the
    claim's mark), from the same records as the box and the annex."""
    after, given = _after(R), GIVEN_SAID.format("documents")
    only = {"reader given only the documents, question and report": given_only(R)}
    n = _t(R, "doubts")
    if n is None:
        out = [(f"{after}, another AI reader was {given}; the run does not hold a readable list of what it found.", STEP,
                {"kind": "record", "is": {**only, "reader's list kept": False}})]
    else:
        out = [(f"{after}, another AI reader was {given}, and "
                + (f"listed {_n(n, 'sentence', 'sentences')} it read as saying more than, or other than, the documents show."
                   if n else "did not list any sentence as saying more than, or other than, the documents show."), STEP,
                {"kind": "reader", "is": {**only, "doubts the reading raised": n}})]
    if n and _t(R, "rulings") is None:
        out.append((" The run does not hold a record of the rulings on them.", STEP, {"kind": "record", "is": {"rulings kept": False}}))
    elif n:
        out.append((" " + asked(n) + " " + _rulings(R, True) + ".", STEP, {"kind": "reader", "is": _ruling_figures(R)}))
    words, figures = _compared_said(R, "the corrections" if n else "the reading")
    return out + [(words, STEP, {"kind": "record", "is": figures})]


def asked(n: int) -> str:
    """What the corrector of `n` doubts was asked, which its brief says; what it did to the record is what fixed rules
    compared after it."""
    return (f"A fresh reader was then asked to rule on {'it' if n == 1 else 'each'} against the documents and to correct "
            "the report's sentences alone, leaving the record behind them as it was.")


def anchor() -> str:
    return procedure.anchor(STEP)


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _doubt_html(i: int, d: dict, ruling: dict | None) -> str:
    """One doubt and its ruling, as a reproduced record: every word the helpers' own."""
    line = lambda label, v: f"<p><b>{label}:</b> {esc(v)}</p>" if str(v or "").strip() else ""
    passages = [p for p in d.get("passages") or [] if isinstance(p, dict)]
    out = (f"<li><p>&ldquo;{esc(d.get('sentence') or '')}&rdquo;</p>"
           + line("Read as", d.get("taken_as")) + line("The documents show", d.get("documents_show"))
           + ("<p><b>Passages:</b> " + "; ".join(f"{esc(p.get('document') or '')}: &ldquo;{esc(p.get('quote') or '')}&rdquo;"
                                                for p in passages) + "</p>" if passages else "")
           + line("Kind", d.get("kind"))
           + ("<p>Marked by the reader as misleading a reader who relies on it.</p>"
              if W.value_key(d.get("matters")) == W.value_key(True) else ""))
    if ruling is not None:
        out += (line("Ruling", ruling.get("ruling")) + line("Changed", ruling.get("changed"))
                + line("Wrong in the record, left as it is", ruling.get("record")) + line("Why", ruling.get("why")))
    return out + "</li>"


def annex(R: dict, static: bool = False) -> str:
    """The annex's section on the reading, or nothing where the run had none: what the reader was given and asked,
    what its record and the record of the rulings say, whether fixed rules found the record behind the report
    unchanged, and, on the page, each doubt with its ruling as the helpers wrote them."""
    if not _r(R):
        return ""
    D_ = _r(R)
    only = {"reader given only the documents, question and report": given_only(R)}
    out = [claims.claim(_after(R) + ", another AI reader was " + GIVEN_SAID.format("documents") + ", and nothing of the "
                        "record behind the report, with a brief to test against the documents each sentence that states "
                        "something about the evidence and to list those that say more than, other than, or less exactly "
                        "than the documents show.", "record", only)]
    n, t, m = _t(R, "doubts"), _t(R, "tested"), _t(R, "matter")
    if n is None:
        out.append(claims.claim(" The run does not hold a readable list of what it found.", "record", {"reader's list kept": False}))
    else:
        out.append(claims.claim(
            " Its own record says it " + (f"tested {_n(t, 'sentence', 'sentences')} and " if t is not None else "")
            + (f"listed {_n(n, 'doubt', 'doubts')}" + ((", which" if n == 1 else f", {m} of which") + " it marked as "
                                                          "misleading a reader who relies on the sentence" if m else "")
               if n else "did not list any doubt")
            + ".", "reader", {"doubts the reading raised": n, **({"sentences the reading tested": t} if t is not None else {}),
                             **({"doubts marked as mattering": m} if n and m else {})}))
        if n and _t(R, "rulings") is None:
            out.append(claims.claim(" The run does not hold a record of the rulings on them.", "record", {"rulings kept": False}))
        elif n:
            # what the corrector was asked; what it did to the record is said by the comparison that follows
            out.append(claims.claim(" " + asked(n) + " " + _rulings(R, True) + ".", "reader", _ruling_figures(R)))
            f = _t(R, "record faults")
            if f:
                out.append(claims.claim(f" {_n(f, 'ruling names', 'rulings name')} a fault in the record itself, left as it is "
                                        "and shown below.", "reader", {"faults in the record the rulings name": f}))
    out.append(_compared(R, "the reading"))
    rec = D_.get("record") or {}
    listed = (rec.get("changed") or []) + (rec.get("added") or [])
    if listed:
        out.append(claims.claim(" The files changed or added: " + ", ".join(f"<code>{esc(x)}</code>" for x in listed) + ".",
                                "record", {"record files changed or added during the reading": len(listed)}, names=listed))
    if (changed := _record(R, "answer_changed")) is not None:
        out.append(claims.claim(" Fixed rules found the answer changed between the reading's start and its end." if changed
                                else " Fixed rules found the answer the same at the reading's end as at its start.",
                                "record", {"answer changed during the reading": changed}))
    out.append(claims.said(" The run does not record which files the reader opened."))
    body = f"<p{claims.CONTAINER}>" + "".join(out) + "</p>"
    doubts = (D_.get("doubts") or {}).get("doubts") if isinstance(D_.get("doubts"), dict) else None
    doubts = [d for d in doubts if isinstance(d, dict)] if isinstance(doubts, list) else []
    rulings = {str(r.get("n")).strip(): r for r in D_.get("ruled") or [] if isinstance(r, dict)} \
        if isinstance(D_.get("ruled"), list) else {}
    if doubts and not static:
        body += ('<details><summary>The doubts and the rulings <span class="small">reading/doubts.json, '
                 'reading/doubts-ruled.json</span></summary><div class="record"><ol>'
                 + "".join(_doubt_html(i, d, rulings.get(str(i))) for i, d in enumerate(doubts, 1))
                 + "</ol></div></details>")
    return (f'<section class="rb-block" id="{anchor()}" data-node="step:{STEP}"><h4>The report read against the documents</h4>'
            + claims.refuse(body, R, None) + "</section>")
