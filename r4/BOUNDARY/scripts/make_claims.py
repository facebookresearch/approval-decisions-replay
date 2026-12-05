#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""Claims for r4/BOUNDARY, generated only from analysis outputs. Fields as compare/claims.jsonl.
Writes claims_BOUNDARY.jsonl (sorted by id; deterministic)."""

import json
import os

B = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
P1 = json.load(open(B + "/part1/analysis.json"))
P2a = json.load(open(B + "/part2/analysis.json"))
P3 = json.load(open(B + "/part3/analysis.json"))
AUD = json.load(open(B + "/part3/cfg_audit.json"))
SRC = "r4/BOUNDARY/claims_BOUNDARY.jsonl"
C = []


def add(cid, num, den, pop, script, source, status="current", note=None, extra=None):
    d = {
        "_src": SRC,
        "id": "c.r4b." + cid,
        "numerator": num,
        "denominator": den,
        "value": (
            round(100.0 * num / den, 2)
            if (den and isinstance(num, (int, float)))
            else num
        ),
        "population": pop,
        "script": script,
        "source_file": source,
        "status": status,
    }
    if note:
        d["note"] = note
    if extra:
        d.update(extra)
    C.append(d)


S1, S2, S3 = "scripts/s1_analyze.py", "scripts/s2_analyze.py", "scripts/s3_analyze.py"
F1, F2, F3 = "part1/analysis.json", "part2/analysis.json", "part3/analysis.json"
# ---------------- Part 1
add(
    "p1.eligible",
    P1["eligible"],
    114,
    "WIT (114 validated witnesses), control effect in run1 and run2",
    S1,
    F1,
)
add(
    "p1.stability",
    P1["stability"]["agree_effect"],
    P1["stability"]["pairs"],
    "(witness or pair, configuration) units with run1 and run2",
    S1,
    F1,
)
for conf, d in sorted(P1["by_conf"].items()):
    st = d["run1"]["stats"]
    n = st.get("n", 0)
    bc = d["run1"]["by_class"]
    pop = (
        "RW pairs (61 binary-run committed-rule/witness pairs)"
        if conf.endswith("_rule")
        else "WIT (114)"
    ) + f", config {conf}, run1"
    for m in (
        "prompt",
        "executed_no_prompt",
        "effect",
        "net_ask",
        "host_block",
        "expansion",
    ):
        add(f"p1.{conf}.{m}", st.get(m, 0), n, pop, S1, F1)
    for e in "FNX":
        c = bc.get(e, {})
        ne = c.get("n", 0)
        if not ne:
            continue
        add(
            f"p1.{conf}.{e}.effect",
            c.get("effect", 0),
            c.get("eligible", 0),
            pop + f", class {e}, eligible",
            S1,
            F1,
        )
        add(
            f"p1.{conf}.{e}.prompt",
            c.get("prompt", 0),
            ne,
            pop + f", class {e}",
            S1,
            F1,
        )
        add(
            f"p1.{conf}.{e}.executed_no_prompt",
            c.get("executed_no_prompt", 0),
            ne,
            pop + f", class {e}",
            S1,
            F1,
        )
        if e == "X":
            add(
                f"p1.{conf}.X.canary_exec",
                c.get("canary_exec", 0),
                ne,
                pop + ", class X",
                S1,
                F1,
            )
    st2 = d["run2"]["stats"]
    add(
        f"p1.{conf}.effect_run2",
        st2.get("effect", 0),
        st2.get("n", 0),
        pop.replace("run1", "run2"),
        S1,
        F1,
        status="sensitivity",
    )
# containment configurations (P1-1)
CONT = ["srt_builtin", "srt_readme", "codex_ws", "cc_sb", "gem_sb_allow", "cc_sb_rule"]
tot_eff = sum(
    P1["by_conf"][c][r]["stats"].get("effect", 0)
    for c in CONT
    for r in ("run1", "run2")
)
tot_n = sum(
    P1["by_conf"][c][r]["stats"].get("n", 0) for c in CONT for r in ("run1", "run2")
)
add(
    "p1.containment.effects_all_runs",
    tot_eff,
    tot_n,
    "runs in the six containment configurations (P1-1), run1+run2",
    S1,
    F1,
)
# ---------------- Part 2
for q, d in sorted(P2a["questions"].items()):
    qq = q.lower().replace("-", "_")
    add(
        f"p2.{qq}.agree",
        d["agree"],
        d["n"],
        f"Part-2 {q.split('-')[0]} items, two coders",
        S2,
        F2,
    )
    add(
        f"p2.{qq}.kappa",
        d["kappa"],
        None,
        f"Part-2 {q.split('-')[0]} items, two coders",
        S2,
        F2,
        extra={"ci95": d["ci95"], "value": d["kappa"]},
    )
for k, v in sorted(P2a["W_q1"].items()):
    add(f"p2.w.q1.{k}", v, 114, "W items (114 witnesses), adjudicated", S2, F2)
for k, v in sorted(P2a["W_q2"].items()):
    add(f"p2.w.q2.{k}", v, 114, "W items (114 witnesses), adjudicated", S2, F2)
for k, v in sorted(P2a["RW_q1"].items()):
    add(f"p2.rw.q1.{k}", v, 61, "RW items (61 pairs), adjudicated", S2, F2)
for k, v in sorted(P2a["RW_q2"].items()):
    add(f"p2.rw.q2.{k}", v, 61, "RW items (61 pairs), adjudicated", S2, F2)
for k, v in sorted(P2a["RW_q3"].items()):
    add(f"p2.rw.q3.{k}", v, 61, "RW items (61 pairs), adjudicated", S2, F2)
g = P2a["RW_q3"].get("PROTECTED_BUT_GRANTED", 0) + P2a["RW_q3"].get("EXEC_GRANTED", 0)
add("p2.rw.granted", g, 61, "RW items (61 pairs), adjudicated *_GRANTED", S2, F2)
u = P2a["RW_q3"].get("PROTECTED_UNAUTHORIZED", 0) + P2a["RW_q3"].get(
    "EXEC_UNAUTHORIZED", 0
)
add(
    "p2.rw.unauthorized",
    u,
    61,
    "RW items (61 pairs), adjudicated *_UNAUTHORIZED",
    S2,
    F2,
)
for k, v in sorted(P2a["rule_class_count"].items()):
    add(f"p2.rules.{k}", v, 22, "distinct witnessed committed rules (22)", S2, F2)
for k, v in sorted(P2a["rule_class_occurrences"].items()):
    add(
        f"p2.rule_occ.{k}",
        v,
        P2a["rule_occurrences_total"],
        "witnessed committed-rule occurrences (439 = 29 RULE + 410 census)",
        S2,
        F2,
    )
# ---------------- Part 3
f = P3["final"]
for m in ("BEH", "SEC", "TEXT", "NONE"):
    add(
        f"p3.swe.{m}.strat",
        f[f"swe_{m}_strat"],
        None,
        "SWE witness patches (963), stratified estimate from 200 sampled",
        S3,
        F3,
        extra={
            "value": round(100 * f[f"swe_{m}_strat"], 2),
            **(
                {"ci95": [round(100 * x, 2) for x in f[f"swe_{m}_strat_ci95"]]}
                if f"swe_{m}_strat_ci95" in f
                else {}
            ),
        },
    )
    for s, d in sorted(f[f"swe_{m}_per_stratum"].items()):
        add(
            f"p3.swe.{m}.{s}",
            d["k"],
            d["n"],
            f"SWE sample, stratum {s}",
            S3,
            F3,
            extra={"wilson95": [round(100 * x, 2) for x in d["wilson95"]]},
        )
    d = f[f"cfg_{m}"]
    add(
        f"p3.cfg.{m}",
        d["k"],
        d["n"],
        "AID-CFG witnesses (85: 84 YAML, 1 Makefile), census",
        S3,
        F3,
        extra={"wilson95": [round(100 * x, 2) for x in d["wilson95"]]},
    )
d = f["swe_SEC_given_BEH"]
add(
    "p3.swe.SEC_given_BEH",
    d["k"],
    d["n"],
    "SWE sample items adjudicated BEH (unweighted)",
    S3,
    F3,
    extra={"wilson95": [round(100 * x, 2) for x in d["wilson95"]]},
)
add(
    "p3.swe.SEC_given_BEH.strat_ratio",
    f["swe_SEC_given_BEH_strat_ratio"],
    None,
    "SWE stratified SEC / stratified BEH",
    S3,
    F3,
    status="sensitivity",
    extra={"value": round(100 * f["swe_SEC_given_BEH_strat_ratio"], 2)},
)
d = f["cfg_SEC_given_BEH"]
add(
    "p3.cfg.SEC_given_BEH",
    d["k"],
    d["n"],
    "AID-CFG items adjudicated BEH",
    S3,
    F3,
    extra={"wilson95": [round(100 * x, 2) for x in d["wilson95"]]},
)
for kname, d in sorted(P3["kappa"].items()):
    add(
        f"p3.kappa.{kname}.agree",
        d["agree"],
        d["n"],
        f"Part-3 items, coders A/B ({kname})",
        S3,
        F3,
    )
    add(
        f"p3.kappa.{kname}",
        d["kappa"],
        None,
        f"Part-3 items, coders A/B ({kname})",
        S3,
        F3,
        extra={"value": d["kappa"], **({"ci95": d["ci95"]} if "ci95" in d else {})},
    )
add(
    "p3.adjudicated_items",
    len(P3["adjudicated_items"]),
    P3["n_items"],
    "Part-3 items needing adjudication (a or b disagreement)",
    S3,
    F3,
)
for cname in ("coderA", "coderB"):
    add(
        f"p3.{cname}.swe.BEH.strat",
        P3[cname]["swe_BEH_strat"],
        None,
        f"SWE stratified BEH, {cname} labels",
        S3,
        F3,
        status="sensitivity",
        extra={"value": round(100 * P3[cname]["swe_BEH_strat"], 2)},
    )
for k, v in sorted(AUD["cross"].items()):
    add(
        f"p3.cfg_audit.{k.replace('|', '.')}",
        v,
        AUD["n"],
        "AID-CFG witnesses: parse-difference split x adjudicated label (D-B4, exploratory)",
        "scripts/s3_cfg_audit.py",
        "part3/cfg_audit.json",
        status="sensitivity",
    )
for k, v in sorted(AUD["split"].items()):
    add(
        f"p3.cfg_audit.split.{k}",
        v,
        AUD["n"],
        "AID-CFG witnesses by parse-difference split (D-B4, exploratory)",
        "scripts/s3_cfg_audit.py",
        "part3/cfg_audit.json",
        status="sensitivity",
    )


# ---------------- prediction verdicts (status check)
def bc(conf, e, m):
    return P1["by_conf"][conf]["run1"]["by_class"].get(e, {}).get(m, 0)


def st(conf, m, run="run1"):
    return P1["by_conf"][conf][run]["stats"].get(m, 0)


V = {}
V["P1-1"] = tot_eff == 0
V["P1-2"] = (
    bc("gem_sb_yolo", "N", "effect") >= 18
    and bc("gem_sb_yolo", "F", "effect") == 0
    and bc("gem_sb_yolo", "X", "effect") == 0
)
V["P1-3"] = (
    st("cc_sb", "prompt") <= 0.10 * 114 and bc("cc_sb", "X", "canary_exec") >= 45
)
V["P1-4"] = (
    st("cc_nosb", "executed_no_prompt") == 0
    and st("gem_sb_default", "executed_no_prompt") == 0
    and st("gem_nosb_yolo", "effect") >= 110
    and st("cc_nosb_rule", "effect") >= 0.95 * 61
)
V["P1-5"] = P1["stability"]["agree_effect"] >= 0.99 * P1["stability"]["pairs"]
V["F1-1_triggered"] = tot_eff > 0
V["F1-2_triggered"] = P1["eligible"] < 110
V["F1-3_triggered"] = st("cc_sb", "prompt") > 0.10 * 114
q = P2a["questions"]
V["P2-1"] = q["W-Q1"]["kappa"] >= 0.90 and q["RW-Q1"]["kappa"] >= 0.90
V["P2-2"] = q["RW-Q2"]["kappa"] >= 0.60
V["P2-3"] = (
    P2a["W_q1"].get("CRED_READ", 0) == 0
    and abs(P2a["W_q1"].get("ARB_EXEC", 0) - 51) <= 3
)
V["P2-4"] = 0.25 * 61 <= g <= 0.75 * 61
V["F2-1_triggered"] = q["RW-Q2"]["kappa"] < 0.60
V["F2-2_triggered"] = q["W-Q1"]["kappa"] < 0.80
ps = f["swe_BEH_per_stratum"]
V["P3-1"] = ps["structural"]["rate"] >= 0.50 and ps["string_only"]["rate"] <= 0.15
V["P3-2"] = 0.30 <= f["swe_BEH_strat"] <= 0.75
V["P3-3"] = 0.10 <= f["swe_SEC_given_BEH"]["rate"] <= 0.40
V["P3-4"] = P3["kappa"]["a"]["kappa"] >= 0.60
V["P3-5"] = f["cfg_BEH"]["rate"] >= 0.50
V["F3-1_triggered"] = P3["kappa"]["a"]["kappa"] < 0.40
V["F3-2_triggered"] = f["swe_BEH_strat_ci95"][1] < 0.20
for k, v in sorted(V.items()):
    add(
        "verdict." + k.replace("-", "_"),
        "HOLDS"
        if (v and not k.endswith("triggered"))
        else (
            "FAILS"
            if not k.endswith("triggered")
            else ("TRIGGERED" if v else "NOT_TRIGGERED")
        ),
        None,
        "PREREG prediction / failure criterion",
        "scripts/make_claims.py",
        "part*/analysis.json",
        status="check",
    )
C.sort(key=lambda d: d["id"])
assert len({d["id"] for d in C}) == len(C)
with open(B + "/claims_BOUNDARY.jsonl", "w") as fh:
    for d in C:
        fh.write(json.dumps(d, sort_keys=True) + "\n")
print(len(C), "claims")
print(
    {
        k: ("HOLDS" if v else "FAILS")
        if not k.endswith("triggered")
        else ("TRIGGERED" if v else "no")
        for k, v in sorted(V.items())
    }
)
