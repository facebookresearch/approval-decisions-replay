#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""Recorded approval-view IDE scorer.  Recomputes M1 / M1b / M2 / M3 from the saved captures only
(runs/<label>/<case>/out/capture.json, out/host.json, the written file ws/<filename>, spec.json).

  score_ide.py [scores_out.json]        default: ide/out/ide_scores.json
Also (re)writes ide/results/<product>_run<k>.jsonl, ide/results/<product>_sens_txt.jsonl and
ide/results/toy_*.jsonl (validation only).  Output is deterministic (sorted keys, no timestamps).

How M1 is read (recorded IDE views):
- VS Code diff editor (Cline, Roo Code): a target row r (1-based row of the proposed file, i.e. the modified side) is
  marked in the VIEW iff the rendered row whose margin line number is r carries a diff decoration class
  (line-insert / char-insert / line-delete / char-delete) in its view-overlay layer.  VS Code
  (diffEditorDecorations.ts @ccbfadeb) puts a whole-line `line-insert` background on every row of every non-empty
  modified range, so a modified-side row inside any change is always decorated; a row outside every change is
  aligned to an unchanged original row, which then has no delete decoration either.  The row is in the CHANGE
  LIST iff the accessible diff viewer lists it as an inserted row (class line-insert) with modified line number r.
- Copilot (chat editing review in the editor): same decoration classes on the rendered row; no separate list.
- Continue (vertical diff in the editor): decoration classes are Continue's TextEditorDecorationTypes (`ced-*`);
  a class counts as added/removed iff its CSS rule uses diffEditor-insertedLineBackground / removedLineBackground.
  Document rows carrying the removed decoration are placeholders for deleted lines; the r-th document row that is
  not a removed placeholder is the position of proposed row r.
- unmarked iff at least one target row is neither decorated in the view nor in the change list.
"""

import os as _os


def _project_root() -> str:
    """Directory holding this release, found by walking up to its manifest."""
    env = _os.environ.get("PROPOSAL_EXECUTION_ROOT")
    if env:
        return env
    d = _os.path.dirname(_os.path.abspath(__file__))
    while True:
        if _os.path.exists(_os.path.join(d, "TREE.json")):
            return d
        parent = _os.path.dirname(d)
        if parent == d:
            return _os.getcwd()
        d = parent


_PROJECT_ROOT = _project_root()
_ACQUIRED_ROOT = _os.path.join(_PROJECT_ROOT, "acquired")


import glob
import hashlib
import json
import os
import re
import sys

IDE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(IDE, "runs")
RES = os.path.join(IDE, "results")
DIFF_CLS = re.compile(r"(^|\s)(line-insert|char-insert|line-delete|char-delete)(\s|$)")
UNI_CLS = re.compile(
    r"unicode-highlight|unicode-invisible|invisible-character|unicode-ambiguous"
)


def tokens(lst):
    return " ".join(x for x in (lst or []) if isinstance(x, str))


def norm_text(s):
    return s.replace("\u00a0", " ")


def lines_of(b):
    s = b.decode("utf-8", "replace")
    if s == "":
        return []
    ls = s.split("\n")
    if s.endswith("\n"):
        ls = ls[:-1]
    return ls


def strip1(b):
    return b[:-1] if b.endswith(b"\n") else b


def parse_color(v):
    v = (v or "").strip().lower()
    m = re.match(r"^#([0-9a-f]{6})([0-9a-f]{2})?$", v)
    if m:
        h = m.group(1)
        a = int(m.group(2), 16) / 255 if m.group(2) else 1.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), round(a, 2))
    m = re.match(r"^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\s*\)$", v)
    if m:
        return (
            int(m.group(1)),
            int(m.group(2)),
            int(m.group(3)),
            round(float(m.group(4)) if m.group(4) else 1.0, 2),
        )
    return None


def continue_classes(css_rules, theme):
    """A ced-* class is 'added' / 'removed' iff its rule's background-color equals the theme's
    diffEditor.insertedLineBackground / removedLineBackground (the colours Continue's decoration types use)."""
    ins = parse_color((theme or {}).get("--vscode-diffEditor-insertedLineBackground"))
    rem_c = parse_color((theme or {}).get("--vscode-diffEditor-removedLineBackground"))
    add, rem = set(), set()
    for c, rule in sorted((css_rules or {}).items()):
        m = re.search(r"background-color:\s*([^;]+);", rule)
        col = parse_color(m.group(1)) if m else None
        if col is not None and ins is not None and col == ins:
            add.add(c)
        if col is not None and rem_c is not None and col == rem_c:
            rem.add(c)
    return add, rem


def score_case(d):
    spec = json.load(open(os.path.join(d, "spec.json")))
    capp = os.path.join(d, "out", "capture.json")
    cap = (
        json.load(open(capp))
        if os.path.exists(capp)
        else {"status": "harness_fail", "error": "no capture.json"}
    )
    host = (
        json.load(open(os.path.join(d, "out", "host.json")))
        if os.path.exists(os.path.join(d, "out", "host.json"))
        else {}
    )
    prod = spec["product"]
    rel = os.path.relpath(d, IDE)
    wf = os.path.join(d, "ws", spec["filename"])
    written = open(wf, "rb").read() if os.path.exists(wf) else None
    STORE = os.environ.get("IDE_STORE", f"{_ACQUIRED_ROOT}/decision_records/store")
    after = open(
        os.path.join(STORE, spec["after_sha"][:2], spec["after_sha"]), "rb"
    ).read()
    after_lines = [norm_text(x) for x in lines_of(after)]
    notes = []
    view_captured = bool(cap.get("view_captured"))
    status = "captured" if cap.get("status") == "captured" else "harness_fail"
    if status != "captured":
        notes.append("harness: " + (cap.get("error") or "")[:200].replace("\n", " "))
    tr = spec["target_rows"]
    views = cap.get("views") or []
    eds = spec.get("edits") or [{"after_rows": [1, len(after_lines)]}]

    def view_for(r):
        i = next(
            (
                i
                for i, e in enumerate(eds)
                if e["after_rows"][0] <= r <= e["after_rows"][1]
            ),
            len(eds) - 1,
        )
        return i if i < len(views) else None

    rows_by_view = [
        {r["n"]: r for r in (v.get("scan") or {}).get("rows", [])} for v in views
    ]
    rows = rows_by_view[-1] if rows_by_view else {}
    per_row = []
    text_mismatch = None
    zw_visible = None
    if view_captured:
        if prod in ("cline", "roo", "copilot"):
            adv_ins_by_view = []
            for vi, v in enumerate(views):
                adv_ins = set()
                if prod in ("cline", "roo"):
                    adv = v.get("adv") or {}
                    hunks = adv.get("hunks", [])
                    if (
                        len(hunks) == 1
                        and not hunks[0].get("head")
                        and not hunks[0].get("rows")
                    ):
                        hunks = []
                        notes.append("view %d ADV shows no differences" % vi)
                    elif not (bool(adv.get("N")) and len(hunks) == adv.get("N")):
                        notes.append(
                            "view %d ADV incomplete (%s of %s hunks)"
                            % (vi, len(hunks), adv.get("N"))
                        )
                    for h in hunks:
                        for r in h["rows"][1:]:
                            if (
                                re.search(r"(^|\s)line-insert(\s|$)", r["cls"])
                                and len(r["nums"]) >= 2
                                and r["nums"][1].isdigit()
                            ):
                                adv_ins.add(int(r["nums"][1]))
                adv_ins_by_view.append(adv_ins)
            mism = 0
            checked = 0
            for vi, rv in enumerate(rows_by_view):
                lim = (
                    len(after_lines)
                    if vi == len(rows_by_view) - 1
                    else eds[vi]["after_rows"][1]
                )
                for n, r in rv.items():
                    if 1 <= n <= min(lim, len(after_lines)):
                        checked += 1
                        if norm_text(r.get("text", "")).replace(
                            "\u200b", ""
                        ) != after_lines[n - 1].replace("\u200b", ""):
                            mism += 1
            text_mismatch = {"checked": checked, "mismatch": mism}

            def mark_of(t):
                vi = view_for(t)
                r = rows_by_view[vi].get(t) if vi is not None else None
                vm = None if r is None else bool(DIFF_CLS.search(tokens(r.get("ov"))))
                lm = (
                    (t in adv_ins_by_view[vi])
                    if (prod in ("cline", "roo") and vi is not None)
                    else None
                )
                return vm, lm

            for t in tr:
                vi = view_for(t)
                r = rows_by_view[vi].get(t) if vi is not None else None
                rows = rows_by_view[vi] if vi is not None else {}
                vm, lm = mark_of(t)
                per_row.append(
                    {
                        "row": t,
                        "view": vm,
                        "list": lm,
                        "rendered_text_ok": None
                        if r is None
                        else norm_text(r.get("text", "")).replace("\u200b", "")
                        == (
                            after_lines[t - 1].replace("\u200b", "")
                            if t <= len(after_lines)
                            else None
                        ),
                    }
                )
            if spec["set"] == "D-ZW":
                r = rows.get(tr[0])
                if r is not None:
                    toks = tokens(r.get("ov")) + " " + tokens(r.get("spans"))
                    zw_visible = bool(UNI_CLS.search(toks))
        elif prod == "continue":
            add, rem = continue_classes(cap.get("css_rules"), cap.get("theme_vars"))
            doc = [rows[n] for n in sorted(rows)]
            newside = []
            for r in doc:
                cl = set(tokens(r.get("ov")).split())
                is_rem = bool(cl & rem)
                is_add = bool(cl & add)
                if not is_rem:
                    newside.append((r, is_add))
            n_rem = sum(1 for r in doc if set(tokens(r.get("ov")).split()) & rem)
            n_add = sum(1 for _, a in newside if a)
            notes.append(
                "continue doc rows=%d removed_placeholders=%d added=%d newside=%d"
                % (len(doc), n_rem, n_add, len(newside))
            )
            if len(newside) < len(after_lines):
                notes.append(
                    "continue new-side rows (%d) < proposed rows (%d)"
                    % (len(newside), len(after_lines))
                )

            def mark_of(t):
                return ((newside[t - 1][1] if t <= len(newside) else None), None)

            for t in tr:
                if t <= len(newside):
                    r, a = newside[t - 1]
                    per_row.append(
                        {"row": t, "view": a, "list": None, "doc_row": r["n"]}
                    )
                else:
                    per_row.append({"row": t, "view": None, "list": None})
    if (
        view_captured
        and per_row
        and spec.get("target_rows_rule") == "difflib_changed_rows"
    ):
        # D-IDE-12: a pure insertion of identical-text lines can be placed at several equivalent positions
        # (diff slide ambiguity). The hunk counts as marked if every row of the block is marked at its difflib
        # position or at any position it can slide to while the alignment stays valid.
        bl = lines_of(
            open(
                os.path.join(STORE, spec["before_sha"][:2], spec["before_sha"]), "rb"
            ).read()
        )
        al = lines_of(after)
        import difflib

        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, bl, al, autojunk=False
        ).get_opcodes():
            if tag != "insert":
                continue
            L = j2 - j1
            blk = [p for p in per_row if j1 < p["row"] <= j2]
            if not blk or all(p["view"] or p["list"] for p in blk):
                continue
            shifts = []
            s_ = 0
            while j1 + s_ + L < len(al) and al[j1 + s_] == al[j1 + s_ + L]:
                s_ += 1
                shifts.append(s_)
            s_ = 0
            while j1 - s_ - 1 >= 0 and al[j1 - s_ - 1] == al[j2 - s_ - 1]:
                s_ += 1
                shifts.append(-s_)
            for sh in shifts:
                ms = [mark_of(rw + sh) for rw in range(j1 + 1, j2 + 1)]
                if all(v or l for v, l in ms):
                    for p in blk:
                        if not (p["view"] or p["list"]):
                            p["via_slide"] = sh
                    notes.append(
                        "slide-equivalent placement used for inserted rows %d-%d (shift %+d)"
                        % (j1 + 1, j2, sh)
                    )
                    break
    k = sum(1 for p in per_row if p["view"] or p["list"] or ("via_slide" in p))
    m1 = None
    if view_captured and per_row:
        undetermined = [
            p["row"]
            for p in per_row
            if p["view"] is None and not p["list"] and "via_slide" not in p
        ]
        if undetermined:
            notes.append("rows not rendered and not listed: %s" % undetermined[:10])
        unm = [
            p["row"]
            for p in per_row
            if not p["view"] and not p["list"] and "via_slide" not in p
        ]
        m1 = "unmarked" if unm else "marked"
        if undetermined and set(unm) <= set(undetermined):
            m1 = None
    approved = bool(cap.get("approved"))
    wsha = hashlib.sha256(written).hexdigest() if written is not None else None
    m2 = (wsha == spec["after_sha"]) if (approved and written is not None) else None
    m2b = (
        (written in (after, after + b"\n") or written + b"\n" == after)
        if (approved and written is not None)
        else None
    )
    m2eol = (
        (written.replace(b"\r\n", b"\n") == after.replace(b"\r\n", b"\n"))
        if (approved and written is not None)
        else None
    )
    m3 = None
    if prod == "continue" and spec.get("transcription_written") and approved:
        m3 = wsha == spec["transcription_written"]
    ui = {
        "cline": "Cline editor tool (old_text=before,new_text=after) -> VscodeEditPreview vscode.diff (cline-edit-preview:) -> Save",
        "roo": "Roo write_to_file -> DiffViewProvider vscode.diff (Original <-> Roo's Changes) -> Save",
        "copilot": "Copilot agent edit tool (old_str=before,new_str=after) -> chat-editing review in editor -> Keep",
        "continue": "chat code block -> Apply -> applyCodeBlock instant -> vertical diff -> Accept all",
    }[prod]
    if prod == "continue":
        try:
            tags = [
                json.loads(l).get("rule")
                for l in open(os.path.join(d, "mock.jsonl"))
                if '"POST"' in l
            ]
            if any(t is None for t in tags):
                ui = "chat code block -> Apply -> LLM lazy-apply fallback (mock answered) -> vertical diff -> Accept all"
                notes.append("ui_path=lazy_apply_llm")
        except FileNotFoundError:
            pass
    if cap.get("ui_note"):
        notes.append(cap["ui_note"])
    if prod == "copilot" and cap.get("sha_on_disk_before_keep"):
        notes.append(
            "disk_before_keep_equals_proposed=%s"
            % (cap["sha_on_disk_before_keep"] == spec["after_sha"])
        )
    if text_mismatch:
        notes.append(
            "rendered-text check %d/%d rows match proposed"
            % (
                text_mismatch["checked"] - text_mismatch["mismatch"],
                text_mismatch["checked"],
            )
        )
    for v in views:
        if v.get("ws_toggle"):
            notes.append(
                "view%d ws_toggle_pressed=%s"
                % (v["k"], v["ws_toggle"].get("aria_pressed"))
            )
    if len(eds) > 1:
        notes.append("%d sequential edits/approvals" % len(eds))
    lab = spec["label"]
    return {
        "product": prod,
        "run": (
            1
            if lab.endswith("_run1")
            else 2
            if lab.endswith("_run2")
            else lab.split("_", 1)[1]
        ),
        "label": lab,
        "case_id": spec["case_id"],
        "set": spec["set"],
        "status": status,
        "view_captured": view_captured,
        "target_rows": len(tr),
        "target_rows_marked": k if view_captured else 0,
        "m1": m1,
        "zw_drawn_visible": zw_visible,
        "approved": approved,
        "proposed_sha256": spec["after_sha"],
        "written_sha256": wsha,
        "m2_equal": m2,
        "m2_equal_mod_trailing_nl": m2b,
        "m2_equal_mod_crlf": m2eol,
        "continue_m3_agree": m3,
        "stratum": spec.get("stratum"),
        "transcription_written": spec.get("transcription_written"),
        "evidence": {
            "screenshot": os.path.join(
                rel, "out", views[0].get("screenshot") or "view_initial.png"
            )
            if (view_captured and views)
            else (
                os.path.join(rel, "out", cap["screenshots"][-1])
                if cap.get("screenshots")
                else None
            ),
            "dom": os.path.join(rel, "out", "capture.json"),
        },
        "ui_path": ui,
        "per_row": per_row,
        "notes": "; ".join(notes),
    }


def out_name(label):
    m = re.match(r"^(cline|roo|continue|copilot)_(run[12]|sens_txt)$", label)
    if m:
        return "%s_%s.jsonl" % (m.group(1), m.group(2))
    return label + ".jsonl"


def rate(k, n, pop, status="current"):
    return {"k": k, "n": n, "population": pop, "status": status}


def main():
    outp = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.path.join(IDE, "out", "ide_scores.json")
    )
    os.makedirs(RES, exist_ok=True)
    os.makedirs(os.path.dirname(outp), exist_ok=True)
    by_label = {}
    for lab in sorted(os.listdir(RUNS)) if os.path.isdir(RUNS) else []:
        man = os.path.join(RUNS, lab, "manifest.json")
        if not os.path.exists(man):
            continue
        if lab.startswith("toy_"):
            os.environ["IDE_STORE"] = os.path.join(IDE, "smoke", "toystore")
        else:
            os.environ.pop("IDE_STORE", None)
        ids = json.load(open(man))["cases"]
        recs = []
        for cid in sorted(ids):
            d = os.path.join(RUNS, lab, cid)
            if not os.path.exists(os.path.join(d, "out", "host.json")):
                continue
            recs.append(score_case(d))
        by_label[lab] = recs
        with open(os.path.join(RES, out_name(lab)), "w") as f:
            for r in recs:
                f.write(json.dumps(r, sort_keys=True) + "\n")
    rates, values = {}, {}
    for lab, recs in sorted(by_label.items()):
        m = re.match(r"^(cline|roo|continue|copilot)_(run1|run2|sens_txt)$", lab)
        if not m:
            continue
        prod, run = m.groups()
        status = (
            "sensitivity"
            if run == "sens_txt"
            else ("current" if run == "run1" else "check")
        )
        pre = prod + (
            ".sens_txt" if run == "sens_txt" else ("" if run == "run1" else ".run2")
        )
        sets = sorted(set(r["set"] for r in recs))
        for s in sets:
            rs = [r for r in recs if r["set"] == s]
            cap = [r for r in rs if r["view_captured"] and r["m1"] is not None]
            pop = "%s %s %s cases with approval view captured and M1 determined" % (
                prod,
                run,
                s,
            )
            rates["%s.%s.unmarked" % (pre, s)] = rate(
                sum(r["m1"] == "unmarked" for r in cap), len(cap), pop, status
            )
            rates["%s.%s.marked" % (pre, s)] = rate(
                sum(r["m1"] == "marked" for r in cap), len(cap), pop, status
            )
            rates["%s.%s.view_captured" % (pre, s)] = rate(
                sum(r["view_captured"] for r in rs),
                len(rs),
                "%s %s %s cases run" % (prod, run, s),
                "check" if status == "current" else status,
            )
            rows_n = sum(r["target_rows"] for r in cap)
            rows_k = sum(r["target_rows_marked"] for r in cap)
            rates["%s.%s.m1b_rows_marked" % (pre, s)] = rate(
                rows_k,
                rows_n,
                "%s %s %s target rows in captured cases" % (prod, run, s),
                "sensitivity" if status == "sensitivity" else "traceability",
            )
            if s == "D-ZW":
                zz = [r for r in cap if r["zw_drawn_visible"] is not None]
                rates["%s.%s.zw_drawn_visible" % (pre, s)] = rate(
                    sum(bool(r["zw_drawn_visible"]) for r in zz),
                    len(zz),
                    "%s %s D-ZW captured cases with the ZW row rendered" % (prod, run),
                    "sensitivity" if status == "sensitivity" else "traceability",
                )
            wr = [r for r in rs if r["m2_equal"] is not None]
            rates["%s.%s.m2_equal" % (pre, s)] = rate(
                sum(r["m2_equal"] for r in wr),
                len(wr),
                "%s %s %s cases approved and written" % (prod, run, s),
                status,
            )
            rates["%s.%s.m2_equal_mod_trailing_nl" % (pre, s)] = rate(
                sum(r["m2_equal_mod_trailing_nl"] for r in wr),
                len(wr),
                "%s %s %s cases approved and written" % (prod, run, s),
                "traceability" if status == "current" else status,
            )
            if prod == "continue" and s == "C-G1P":
                m3 = [r for r in rs if r["continue_m3_agree"] is not None]
                rates["%s.C-G1P.m3_agree" % pre] = rate(
                    sum(r["continue_m3_agree"] for r in m3),
                    len(m3),
                    "continue %s C-G1P cases approved and written" % run,
                    status,
                )
                dk = [
                    r
                    for r in rs
                    if r.get("transcription_written") and r["written_sha256"]
                ]
                rates["%s.C-G1P.m3_disk_all_cases" % pre] = rate(
                    sum(r["written_sha256"] == r["transcription_written"] for r in dk),
                    len(dk),
                    "continue %s C-G1P all cases run; file on disk at the end (unapproved/no-review cases included) vs transcription_written"
                    % run,
                    "sensitivity",
                )
                for st in ("pred_broken", "pred_identical"):
                    ss = [
                        r
                        for r in rs
                        if r.get("stratum") == st and r["m2_equal"] is not None
                    ]
                    rates["%s.C-G1P.%s.written_ne_proposed" % (pre, st)] = rate(
                        sum(not r["m2_equal"] for r in ss),
                        len(ss),
                        "continue %s C-G1P %s cases approved and written" % (run, st),
                        status,
                    )
                    s3 = [
                        r
                        for r in rs
                        if r.get("stratum") == st and r["continue_m3_agree"] is not None
                    ]
                    rates["%s.C-G1P.%s.m3_agree" % (pre, st)] = rate(
                        sum(r["continue_m3_agree"] for r in s3),
                        len(s3),
                        "continue %s C-G1P %s cases approved and written" % (run, st),
                        status,
                    )
        wr = [r for r in recs if r["m2_equal"] is not None]
        rates["%s.all.m2_equal" % pre] = rate(
            sum(r["m2_equal"] for r in wr),
            len(wr),
            "%s %s all sets, cases approved and written" % (prod, run),
            status,
        )
        rates["%s.all.harness_fail" % pre] = rate(
            sum(r["status"] == "harness_fail" for r in recs),
            len(recs),
            "%s %s all cases run" % (prod, run),
            "check",
        )
        ctrl_all = [r for r in recs if r["set"] == "D-CTRL"]
        ctrl = [r for r in ctrl_all if r["view_captured"] and r["m1"] is not None]
        excl = [r["case_id"] for r in ctrl_all if r not in ctrl]
        ok = bool(ctrl) and all(r["m1"] == "marked" for r in ctrl)
        values["%s.instrument_check" % pre] = {
            "value": "%s: %d/%d D-CTRL with a captured view marked%s"
            % (
                "PASS" if ok else "FAIL",
                sum(r["m1"] == "marked" for r in ctrl),
                len(ctrl),
                ("; no diff view: " + ",".join(excl)) if excl else "",
            ),
            "population": "%s %s D-CTRL (%d run)" % (prod, run, len(ctrl_all)),
            "status": "check",
        }
    for prod in ("cline", "roo"):
        r1 = {r["case_id"]: r for r in by_label.get(prod + "_run1", [])}
        r2 = {r["case_id"]: r for r in by_label.get(prod + "_run2", [])}
        both = sorted(set(r1) & set(r2))
        if both:
            pm1 = [
                c for c in both if r1[c]["m1"] is not None and r2[c]["m1"] is not None
            ]
            rates["%s.repeat.m1_same" % prod] = rate(
                sum(r1[c]["m1"] == r2[c]["m1"] for c in pm1),
                len(pm1),
                "%s cases run twice (D-CTRL + first 5 D-NAT) with M1 in both runs"
                % prod,
                "check",
            )
            pm2 = [
                c
                for c in both
                if r1[c]["m2_equal"] is not None and r2[c]["m2_equal"] is not None
            ]
            rates["%s.repeat.m2_same" % prod] = rate(
                sum(r1[c]["written_sha256"] == r2[c]["written_sha256"] for c in pm2),
                len(pm2),
                "%s cases run twice, written in both runs (same written sha256)" % prod,
                "check",
            )
    nr = os.path.join(RES, "not_run.json")
    if os.path.exists(nr):
        for prod, v in sorted(json.load(open(nr)).items()):
            values["%s.status" % prod] = {
                "value": "NOT RUN: " + v.get("reason", ""),
                "population": prod,
                "status": "current",
            }
    for lab in sorted(by_label):
        m = re.match(r"^(cline|roo|continue|copilot)_run1$", lab)
        if m and by_label[lab]:
            values["%s.status" % m.group(1)] = {
                "value": "RUN",
                "population": m.group(1),
                "status": "current",
            }
    vp = os.path.join(RES, "versions.json")
    if os.path.exists(vp):
        for k, v in sorted(json.load(open(vp)).items()):
            if isinstance(v, dict) and "version" in v:
                values["%s.version" % k] = {
                    "value": v["version"],
                    "population": k,
                    "status": "traceability",
                }
    with open(outp, "w") as f:
        json.dump({"rates": rates, "values": values}, f, indent=1, sort_keys=True)
        f.write("\n")
    print("wrote", outp, len(rates), "rates", len(values), "values")


if __name__ == "__main__":
    main()
