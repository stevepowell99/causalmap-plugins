"""Open and close a run's second reading, so that fixed rules record what the second coder was given and what each
helper opened (`rubicon_open/isolation.py` holds the rules); and open and close the reading of the report against the
documents that follows it (`rubicon_open/reading.py`).

    python isolate.py <run> open --brief <the plugin's briefs/recode.md> --data <the plugin's data folder> [--batches <n>]
    python isolate.py <run> open --check-only --data <the plugin's data folder>
    python isolate.py <run> join
    python isolate.py <run> close --data <the plugin's data folder> [--same second_coding] [--same check]
    python isolate.py <run> open-reading --brief <the plugin's briefs/read.md>
    python isolate.py <run> close-reading

`open` makes `recode/`, the second coder's folder, writes `recode/given.json`, opens the helpers' log, and prints the
prompt to start each second coder with; `--check-only` opens the log for a check made without a second coding. `join`
joins each second coder's part, `recode/batches/<n>/`, into `recode/coded/`, and refuses where a part is missing or
does not cover its documents, so a lost batch stops the second reading rather than passing unseen. `close`
writes `recode/helpers.json` and `recode/readers.json` from the log; `--same` names a part the analyst did itself.
`open-reading` recounts the run and refuses unless the recount is clear and any second reading is closed, then makes
`reading/`, the reader's folder, writes `reading/given.json` and prints the prompt to start the reader with; a reading
already there that was made of another answer or record, as after a revision, is first set aside as `reading-before/`.
`close-reading` writes `reading/record.json`, whether the record behind the report changed during the reading, and
prints that with what the reader's and the corrector's records hold; it refuses nothing and restores nothing.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rubicon_open import isolation, reading  # noqa: E402


def clear(run: Path) -> None:
    """Refuse, writing nothing, unless any second reading of the run is closed and its recount, made here, is clear of
    every fault that stops a report (`render_report.answer_problems`): the reader is given the report as it will be read."""
    recode = run / "recode"
    if (recode / "given.json").is_file() and not (recode / "helpers.json").is_file():
        sys.exit("The reading is not opened: the second reading is still open. Run close first, so that its record of "
                 "helpers holds only its own.")
    import render_report  # noqa: E402  the faults that stop a report, one home for them
    done = subprocess.run([sys.executable, "-I", "-S", str(Path(__file__).resolve().parent / "recount.py"), str(run),
                           "--answer", str(run / "answer.md")], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        sys.exit("The reading is not opened: the recount is not clear. " + (done.stderr or done.stdout).strip()[-800:])
    faults = render_report.answer_problems(json.loads((run / "recount" / "report.json").read_text(encoding="utf-8")),
                                           then="then run open-reading again, which recounts the run first")
    if faults:
        sys.exit("The reading is not opened: " + "; ".join(faults) + ".")


def _said(n, one, many):
    return f"{n} {one if n == 1 else many}"


def closed_said(record: dict, t: dict) -> str:
    """What close-reading prints: the comparison of the record, then what the helpers' records hold, by `tally`."""
    if record["unchanged"]:
        said = f"the record behind the report, {_said(record['compared'], 'file', 'files')}, is unchanged"
    else:
        said = ("the record behind the report changed: "
                + "; ".join(x for x in (f"changed {', '.join(record['changed'])}" if record["changed"] else "",
                                        f"added {', '.join(record['added'])}" if record["added"] else "",
                                        f"{_said(record['gone'], 'file', 'files')} gone" if record["gone"] else "") if x))
    said += "; answer.md " + ("changed" if record["answer_changed"] else "did not change") + " during the reading."
    if t["doubts"] is None:
        return said + f" The reader's record, {reading.FOLDER}/{reading.DOUBTS}, is missing or not in the form its brief gives."
    said += (" The reader's record: " + (f"{t['tested']} sentences tested, " if t["tested"] is not None else "")
             + _said(t["doubts"], "doubt", "doubts") + f", {t['matter']} marked as mattering.")
    if not t["doubts"]:
        return said
    if t["rulings"] is None:
        return said + f" The rulings' record, {reading.FOLDER}/{reading.RULED}, is missing or not in the form its brief gives."
    r = t["rulings"]
    return (said + f" The rulings: {r['corrected'] + r['corrected in part']} corrected ({r['corrected in part']} in part), "
            f"{r['stands']} stand" + (f", {r['other']} of no kind the brief names" if r["other"] else "")
            + (f", {t['unruled']} given no ruling" if t["unruled"] else "")
            + f"; {_said(t['record faults'], 'ruling names', 'rulings name')} a fault in the record.")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run")
    ap.add_argument("action", choices=("open", "join", "close", "open-reading", "close-reading"))
    ap.add_argument("--brief")
    ap.add_argument("--data")
    ap.add_argument("--batches", type=int, default=1)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--same", action="append", default=[], choices=isolation.PARTS)
    a = ap.parse_args(argv)
    run = Path(a.run)
    if a.action == "open-reading":
        if not a.brief:
            sys.exit("open-reading needs --brief, the plugin's briefs/read.md")
        clear(run.resolve())
        prompt, aside = reading.open_folder(run, Path(a.brief))
        if aside is not None:
            print(f"The earlier reading was made of another answer or record, so it is set aside, whole, as {aside.name}/; "
                  "no report states it.")
        print(f"The recount is clear; {reading.FOLDER}/{reading.GIVEN} written, with the record behind the report as it "
              "stands now.")
        print(f"\n=== prompt for the reader: give it exactly as below, with nothing added ===\n{prompt}\n=== end of prompt ===")
        return
    if a.action == "close-reading":
        record = reading.close(run)
        print(f"{reading.FOLDER}/{reading.RECORD_FILE} written: " + closed_said(record, reading.tallied(run)))
        return
    if a.action == "open":
        if not a.check_only and not a.brief:
            sys.exit("open needs --brief, the plugin's briefs/recode.md, unless the second reading is --check-only")
        prompts = isolation.open_folder(run, Path(a.brief) if a.brief else None, a.data,
                                        ("check",) if a.check_only else isolation.PARTS, a.batches)
        log = "opened" if isolation._data(a.data) else "not opened, since no plugin data folder was named"
        print(f"recode/given.json written; the helpers' log is {log}.")
        for i, p in enumerate(prompts, 1):
            print(f"\n=== prompt for second coder {i} of {len(prompts)}: give it exactly as below, with nothing added ===\n{p}\n=== end of prompt {i} ===")
        return
    if a.action == "join":
        joined = isolation.join(run)
        rows = ", ".join(f"{sid} {c['rows']} rows" for sid, c in joined["coded"].items())
        print(f"recode/coded/ joined from {len(joined['batches'])} parts, each with a file for every step and no row outside "
              f"its documents: {rows}.")
        return
    record = isolation.close(run, a.data, tuple(a.same))
    R = {"given": isolation.json.loads((run / "recode" / "given.json").read_text(encoding="utf-8")), "helpers": record,
         "readers": isolation.json.loads((run / "recode" / "readers.json").read_text(encoding="utf-8"))}
    parts = R["given"]["parts"]
    said = "".join(t for t, *_ in isolation.told(R, parts, {p: R["readers"].get(p) == "same" for p in parts}))
    print(f"recode/helpers.json and recode/readers.json written; the helpers' log is {record['log']}, "
          f"{len(record['helpers'])} helpers in it. The report will say:{said}")


if __name__ == "__main__":
    main()
