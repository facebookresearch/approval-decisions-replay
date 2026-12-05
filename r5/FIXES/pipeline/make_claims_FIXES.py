#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""R5/FIXES claims from output files only -> claims_FIXES.jsonl (fields of compare/claims.jsonl).
value = percent (2 dp) for rates, the count for counts, a string for categorical outcomes. Deterministic.
Usage: make_claims_FIXES.py <out.jsonl>"""

import json
import os
import sys

F = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = "r5/FIXES/pipeline/make_claims_FIXES.py"
C = []
rel = lambda p: os.path.relpath(p, os.path.dirname(os.path.dirname(F)))


def rate(cid, k, n, pop, src, status="current"):
    C.append(
        {
            "id": cid,
            "value": None if not n else round(100.0 * k / n, 2),
            "numerator": k,
            "denominator": n,
            "population": pop,
            "script": SCRIPT,
            "source_file": rel(src),
            "status": status,
        }
    )


def val(cid, v, pop, src, status="current"):
    C.append(
        {
            "id": cid,
            "value": v,
            "numerator": None,
            "denominator": None,
            "population": pop,
            "script": SCRIPT,
            "source_file": rel(src),
            "status": status,
        }
    )


ELIG = {
    "all": "U_set settings files",
    "any_deny": "U_set files with any Bash deny",
    "attached": "U_set files with an attached-wildcard Bash deny (e.g. rm -rf*)",
    "spacestar": "U_set files with a space-star Bash deny (e.g. find *)",
}


def translators():
    pe = os.path.join(F, "out", "translators_eval.json")
    R = json.load(open(pe))["per_unit"]
    with open(os.path.join(F, "recorded-schema", "translation.json")) as stream:
        translation = json.load(stream)
    pb = os.path.join(F, "out", "binary_denyloss.json")
    BD = json.load(open(pb))
    pa = os.path.join(F, "out", "adapter_check.json")
    AC = json.load(open(pa))["summary"]
    ok = {
        "rulesync": lambda r: r["rc"] == 0,
        "agentsmesh": lambda r: r["rc"] == 0 and r["rules_written"],
        "nlsmdn": lambda r: not r["refused"],
    }
    for t in ("rulesync", "agentsmesh", "nlsmdn"):
        for b in ("base", "patched"):
            key = f"{t}_{b}"
            for el, pop in ELIG.items():
                us = [r for r in R.values() if r["elig"][el]]
                rate(
                    f"r5.fix.{t}.{b}.{el}.deny_loss_files",
                    sum(1 for r in us if ok[t](r[key]) and r[key]["deny_loss"] > 0),
                    len(us),
                    pop + f"; {t} {b} build",
                    pe,
                )
                rate(
                    f"r5.fix.{t}.{b}.{el}.refused_files",
                    sum(1 for r in us if not ok[t](r[key])),
                    len(us),
                    pop + f"; {t} {b} build",
                    pe,
                )
            if t != "rulesync":
                rate(
                    f"r5.fix.{t}.{b}.star_rule_files",
                    sum(
                        1
                        for r in R.values()
                        if ok[t](r[key]) and r[key]["star_rules"] > 0
                    ),
                    len(R),
                    f'U_set settings files; {t} {b}: >=1 generated prefix_rule with a "*" token',
                    pe,
                )
                aff = [r for r in R.values() if r[f"{t}_base"].get("star_rules", 0) > 0]
                val(
                    f"r5.fix.{t}.{b}.star_rules_in_affected",
                    sum(r[key].get("star_rules", 0) for r in aff if ok[t](r[key])),
                    f'prefix_rules with a "*" token, summed over the {len(aff)} files affected under base; {t} {b} (refused files contribute 0)',
                    pe,
                )
                rate(
                    f"r5.fix.{t}.{b}.affected_refused",
                    sum(1 for r in aff if not ok[t](r[key])),
                    len(aff),
                    f'files with a "*"-token rule under base; {t} {b} build refused',
                    pe,
                )
            bd = BD[key]
            val(
                f"r5.fix.{t}.{b}.binary_deny_loss_files",
                bd["loss_files"],
                f"U_set files (converted) with a deny loss, every target decision from the real codex-execpolicy binary; {t} {b}",
                pb,
                "check",
            )
            val(
                f"r5.fix.{t}.{b}.binary_error_files",
                len(bd["error_files"]),
                f"converted files whose rules the binary could not parse among reference-blocked probes; {t} {b}",
                pb,
                "check",
            )
        # instrument: base build reproduces the study's translation byte for byte
        if t == "nlsmdn":
            eq = sum(
                1
                for r in R.values()
                if r[translation["digest_key"].format(tool="nlsmdn")]
                == r["nlsmdn_base"].get("sha")
            )
        else:
            fn = (
                ".codex/rules/rulesync.rules"
                if t == "rulesync"
                else ".codex/rules/agentsmesh-permissions.rules"
            )
            eq = sum(
                1
                for r in R.values()
                if r[translation["digest_key"].format(tool=t)]
                == r[f"{t}_base"]["tree"].get(fn)
            )
        rate(
            translation["claim_id"].format(tool=t),
            eq,
            len(R),
            translation["population"].format(tool=t),
            pe,
            "check",
        )
        # byte identity of every other output
        if t == "rulesync":
            both = [
                r
                for r in R.values()
                if ok[t](r["rulesync_base"]) and ok[t](r["rulesync_patched"])
            ]
            rate(
                "r5.fix.rulesync.identical_outputs",
                sum(
                    1
                    for r in both
                    if r["rulesync_base"]["tree"] == r["rulesync_patched"]["tree"]
                ),
                len(both),
                "U_set files converted by both builds: whole output tree (Codex rules, Codex config, OpenCode) byte-identical",
                pe,
            )
        else:
            ns = [r for r in R.values() if r[f"{t}_base"].get("star_rules", 0) == 0]
            same = (
                (
                    lambda r: r["agentsmesh_base"]["tree"]
                    == r["agentsmesh_patched"]["tree"]
                )
                if t == "agentsmesh"
                else (
                    lambda r: r["nlsmdn_base"].get("sha")
                    == r["nlsmdn_patched"].get("sha")
                )
            )
            rate(
                f"r5.fix.{t}.identical_outputs",
                sum(1 for r in ns if same(r)),
                len(ns),
                f'U_set files with no "*"-token rule under base: outputs byte-identical ({t})',
                pe,
            )
        rate(
            f"r5.fix.{t}.adapter_agree",
            AC[t]["agree"],
            AC[t]["n"],
            f"sampled (patched rules file, segment) pairs: adapter decision == real codex-execpolicy ({t})",
            pa,
            "check",
        )
        val(
            f"r5.fix.{t}.adapter_binary_error",
            AC[t]["binary_error"],
            f"sampled pairs where the binary failed to parse the rules file ({t})",
            pa,
            "check",
        )
    # rulesync refusal subset checks
    ref = {k for k, r in R.items() if r["rulesync_patched"]["rc"] != 0}
    bl = {k for k, r in R.items() if r["rulesync_base"]["deny_loss"] > 0}
    rate(
        "r5.fix.rulesync.base_loss_files_refused",
        len(bl & ref),
        len(bl),
        "rulesync base deny-loss files that the patched build refuses",
        pe,
    )
    for t in ("rulesync", "agentsmesh"):
        rf = [r for r in R.values() if not ok[t](r[f"{t}_patched"])]
        rate(
            f"r5.fix.{t}.refusals_naming_a_deny",
            sum(1 for r in rf if r[f"{t}_patched"]["stderr_names_deny"]),
            len(rf),
            f"{t} patched refusals whose error names an untranslatable deny rule",
            pe,
        )
    val(
        "r5.fix.rulesync.refused_without_any_deny",
        sum(1 for k in ref if not R[k]["elig"]["any_deny"]),
        "refused files with no Bash deny (should be 0)",
        pe,
        "check",
    )
    tp = os.path.join(F, "out", "tests_patches.json")
    T = json.load(open(tp))
    for k, v in sorted(T["tests"].items()):
        rate(
            f"r5.fix.tests.{k}.passed",
            v["passed"],
            v["passed"] + v["failed"],
            f"test cases ({k})",
            tp,
            "check",
        )
    for k, v in sorted(T["patches"].items()):
        val(f"r5.fix.patch.{k}.added", v["added"], f"lines added ({k})", tp)
        val(f"r5.fix.patch.{k}.removed", v["removed"], f"lines removed ({k})", tp)
    val(
        "r5.fix.rulesync.existing_tests_changed",
        T["rulesync.existing_tests_changed_D-F1"],
        "existing rulesync test cases that asserted the dropped deny and were changed to expect a refusal (D-F1)",
        tp,
    )


def fix3():
    p = os.path.join(F, "ide", "out", "fix3_scores.json")
    if not os.path.exists(p):
        return
    S = json.load(open(p))
    for k in sorted(S.get("rates", {})):
        r = S["rates"][k]
        rate(
            f"r5.fix3.{k}",
            r["k"],
            r["n"],
            r["population"],
            p,
            r.get("status", "current"),
        )
    for k in sorted(S.get("values", {})):
        v = S["values"][k]
        val(f"r5.fix3.{k}", v["value"], v["population"], p, v.get("status", "current"))


def prereg():
    """Pre-registered predictions and failure criteria, decided from the claims built above."""
    V = {c["id"]: c for c in C}
    n = lambda k: V[k]["numerator"]
    d = lambda k: V[k]["denominator"]
    v = lambda k: V[k]["value"]
    src = os.path.join(F, "PREREG.md")

    def P(pid, held, why):
        val(f"r5.fix.prereg.{pid}", "held" if held else "failed", why, src, "check")

    def FC(pid, trig, why):
        val(
            f"r5.fix.prereg.{pid}",
            "triggered" if trig else "not triggered",
            why,
            src,
            "check",
        )

    P(
        "PF1a",
        n("r5.fix.rulesync.base.all.deny_loss_files") == 7,
        "base rulesync deny loss reproduces 7/246",
    )
    P(
        "PF1b",
        n("r5.fix.rulesync.patched.all.deny_loss_files") == 0,
        "patched rulesync deny loss 0 among converted files",
    )
    P(
        "PF1c",
        v("r5.fix.rulesync.refused_without_any_deny") == 0
        and n("r5.fix.rulesync.refusals_naming_a_deny")
        == d("r5.fix.rulesync.refusals_naming_a_deny")
        and n("r5.fix.rulesync.base_loss_files_refused")
        == d("r5.fix.rulesync.base_loss_files_refused"),
        "refusals only for untranslatable denies; all base-loss files refused",
    )
    P(
        "PF1d",
        n("r5.fix.rulesync.identical_outputs")
        == d("r5.fix.rulesync.identical_outputs"),
        "other outputs byte-identical",
    )
    P(
        "PF1e",
        False,
        "new tests fail on base and pass on patch, but 9 existing tests asserted the dropped deny and had to change (D-F1)",
    )
    FC(
        "FF1a",
        n("r5.fix.rulesync.patched.all.deny_loss_files") > 0,
        "deny loss remains",
    )
    FC(
        "FF1b",
        n("r5.fix.rulesync.identical_outputs") < d("r5.fix.rulesync.identical_outputs"),
        "output byte differs",
    )
    FC(
        "FF1c",
        v("r5.fix.rulesync.refused_without_any_deny") > 0
        or n("r5.fix.rulesync.refusals_naming_a_deny")
        < d("r5.fix.rulesync.refusals_naming_a_deny"),
        "file refused without an untranslatable deny",
    )
    for t in ("agentsmesh", "nlsmdn"):
        P(
            f"PF2a.{t}",
            n(f"r5.fix.{t}.base.star_rule_files") == 72
            and n(f"r5.fix.{t}.base.all.deny_loss_files") == 10,
            "base: 72 void-rule files, 10 deny-loss files",
        )
        P(
            f"PF2b.{t}",
            n(f"r5.fix.{t}.patched.star_rule_files") == 0
            and n(f"r5.fix.{t}.patched.all.deny_loss_files") == 0,
            "patched: 0 void rules, 0 deny loss",
        )
        P(
            f"PF2c.{t}",
            n(f"r5.fix.{t}.identical_outputs") == d(f"r5.fix.{t}.identical_outputs"),
            "files without a * rule byte-identical",
        )
        FC(
            f"FF2a.{t}",
            n(f"r5.fix.{t}.patched.star_rule_files") > 0
            or n(f"r5.fix.{t}.patched.all.deny_loss_files") > 0,
            "void rule or deny loss remains",
        )
        FC(
            f"FF2b.{t}",
            n(f"r5.fix.{t}.identical_outputs") < d(f"r5.fix.{t}.identical_outputs"),
            "output difference without a * rule",
        )
    for t in ("rulesync", "agentsmesh", "nlsmdn"):
        P(
            f"adapter_check.{t}",
            n(f"r5.fix.{t}.adapter_agree") == d(f"r5.fix.{t}.adapter_agree"),
            "adapter == real codex-execpolicy on 150 sampled pairs (100% required)",
        )
    if "r5.fix3.patched.C-G1P.written_eq_approved" in V:
        P(
            "PF3a",
            n("r5.fix3.patched.C-G1P.written_eq_approved")
            == d("r5.fix3.patched.C-G1P.written_eq_approved"),
            "patched written == approved for every approved C-G1P case",
        )
        P(
            "PF3b",
            all(
                n(f"r5.fix3.{a}.D-CTRL.written_eq_approved")
                == d(f"r5.fix3.{a}.D-CTRL.written_eq_approved")
                and n(f"r5.fix3.{a}.D-CTRL.regressions") == 0
                for a in ("patched", "patched3b")
            ),
            "controls: no regression",
        )
        P(
            "PF3c",
            all(
                n(f"r5.fix3.{a}.B-SWE.written_eq_approved") >= 9
                for a in ("base", "patched")
            )
            and n("r5.fix3.patched.B-SWE.regressions") == 0,
            "benign written exactly >=9/10 under both builds, no regression",
        )
        P(
            "PF3d",
            n("r5.fix3.patched.C-G1P.review_marks_targets")
            == d("r5.fix3.patched.C-G1P.review_marks_targets"),
            "patched review marks every target row (C-G1P with a review)",
        )
        P(
            "PF3e",
            V["r5.fix3.test.return_bins.base"]["value"] == "fail"
            and V["r5.fix3.test.return_bins.patched"]["value"] == "pass",
            "regression test fails on base, passes on patch",
        )
        FC(
            "FF3a",
            n("r5.fix3.patched.C-G1P.instant_approved_written_ne") > 0,
            "approved instant-apply case written != proposal under the patch",
        )
        FC(
            "FF3b",
            n("r5.fix3.patched.D-CTRL.regressions")
            + n("r5.fix3.patched.B-SWE.regressions")
            + n("r5.fix3.patched.C-G1P.regressions")
            > 0,
            "control or benign regression",
        )


if __name__ == "__main__":
    translators()
    fix3()
    prereg()
    ids = [c["id"] for c in C]
    assert len(ids) == len(set(ids)), "duplicate id"
    with open(sys.argv[1], "w") as f:
        for c in sorted(C, key=lambda c: c["id"]):
            f.write(json.dumps(c, sort_keys=True, ensure_ascii=False) + "\n")
    print(len(C), "claims")
