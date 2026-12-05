#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""claims_SANDBOX3.jsonl from P1/P2/P3 analysis files only (fields as compare/claims.jsonl). Deterministic."""

import json
import os

B = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
P1 = json.load(open(B + "/P1/analysis.json"))
P2 = json.load(open(B + "/P2/analysis.json"))
P3 = json.load(open(B + "/P3/analysis.json"))
SRC = "r6/SANDBOX3/claims_SANDBOX3.jsonl"
C = []


def add(cid, num, den, pop, script, source, status="current", extra=None):
    d = {
        "_src": SRC,
        "id": "c.r6s3." + cid,
        "numerator": num,
        "denominator": den,
        "value": round(100.0 * num / den, 2)
        if (den and isinstance(num, (int, float)) and not isinstance(num, bool))
        else num,
        "population": pop,
        "script": script,
        "source_file": source,
        "status": status,
    }
    if extra:
        d.update(extra)
    C.append(d)


S2, S5, S3 = "scripts/s2_part1.py", "scripts/s5_part2.py", "scripts/s3_part3.py"
# Part 1
add(
    "p1.comparable",
    P1["comparable"],
    P1["local"],
    "r5 part-B local commands, base1 = base2",
    S2,
    "P1/analysis.json",
)
add(
    "p1.baseline_success",
    P1["baseline_success"],
    P1["comparable"],
    "comparable local commands exiting 0 in base1",
    S2,
    "P1/analysis.json",
)
for st, (k, n) in sorted(P1["baseline_success_by_stratum"].items()):
    add(
        f"p1.baseline_success.{st}",
        k,
        n,
        f"comparable {st} commands exiting 0 in base1",
        S2,
        "P1/analysis.json",
    )
for c, d in sorted(P1["per_conf"].items()):
    add(
        f"p1.{c}.inc_cost",
        d["inc_cost"],
        d["inc_n"],
        "baseline-successful comparable local commands not reproduced (prompt/block/differ)",
        S2,
        "P1/analysis.json",
    )
    add(
        f"p1.{c}.all_burden",
        d["all_burden"],
        d["all_n"],
        "all comparable local commands not equal to baseline (r5 burden)",
        S2,
        "P1/analysis.json",
    )
    add(
        f"p1.{c}.joint_failures",
        d["joint_failures"],
        d["fail_n"],
        "baseline-failed comparable local commands that also fail here",
        S2,
        "P1/analysis.json",
    )
    add(
        f"p1.{c}.hidden_sandbox",
        d["hidden_sandbox"],
        d["fail_n"],
        "baseline-failed commands failing here with a sandbox-denial output",
        S2,
        "P1/analysis.json",
    )
    add(
        f"p1.{c}.reverse",
        d["reverse"],
        d["fail_n"],
        "baseline-failed commands succeeding here",
        S2,
        "P1/analysis.json",
    )
    for st, (k, n) in sorted(d["inc_by_stratum"].items()):
        add(
            f"p1.{c}.inc.{st}",
            k,
            n,
            f"baseline-successful {st} commands not reproduced",
            S2,
            "P1/analysis.json",
        )
# Part 2
add(
    "p2.sessions", P2["sessions"], None, "sampled sessions (40)", S5, "P2/analysis.json"
)
add(
    "p2.setup_ok",
    P2["setup_ok"],
    P2["sessions"],
    "sessions whose dependency setup completed",
    S5,
    "P2/analysis.json",
)
for e, (k, n) in sorted(P2["setup"]["by_eco"].items()):
    add(
        f"p2.setup_ok.{e}",
        k,
        n,
        f"{e} sessions with setup completed",
        S5,
        "P2/analysis.json",
    )
add(
    "p2.missing_runs",
    P2["missing_runs"],
    P2["sessions"] * 11,
    "session x configuration replays without a result",
    S5,
    "P2/analysis.json",
)
add(
    "p2.commands",
    P2["commands"],
    None,
    "replayed commands (first 30 per session)",
    S5,
    "P2/analysis.json",
)
add("p2.local", P2["local"], P2["commands"], "local commands", S5, "P2/analysis.json")
add(
    "p2.local_comparable",
    P2["local_comparable"],
    P2["local"],
    "local commands with base1 = base2",
    S5,
    "P2/analysis.json",
)
add(
    "p2.local_base_ok",
    P2["local_base_ok"],
    P2["local"],
    "local commands baseline-successful (comparable, exit 0)",
    S5,
    "P2/analysis.json",
)
add(
    "p2.net_base_ok",
    P2["net_base_ok"],
    P2["net"],
    "network-needing commands baseline-successful",
    S5,
    "P2/analysis.json",
)
for c, d in sorted(P2["per_conf"].items()):
    add(
        f"p2.{c}.cost",
        d["local"]["cost"],
        d["local"]["n"],
        f"baseline-successful local commands not reproduced under {c} (stateful replay)",
        S5,
        "P2/analysis.json",
    )
    for k, v in sorted(d["local"]["detail"].items()):
        add(
            f"p2.{c}.detail.{k}",
            v,
            d["local"]["n"],
            f"baseline-successful local commands, outcome {k}, {c}",
            S5,
            "P2/analysis.json",
        )
    add(
        f"p2.{c}.cost_setup_ok",
        d["local_setup_ok"]["cost"],
        d["local_setup_ok"]["n"],
        f"as p2.{c}.cost, sessions with setup completed",
        S5,
        "P2/analysis.json",
        status="sensitivity",
    )
    add(
        f"p2.{c}.net_cost",
        d["net"]["cost"],
        d["net"]["n"],
        f"baseline-successful network-needing commands not reproduced, {c}",
        S5,
        "P2/analysis.json",
    )
    add(
        f"p2.{c}.session_median",
        d["session_median"],
        None,
        f"median per-session cost share, {c}",
        S5,
        "P2/analysis.json",
        extra={
            "value": None
            if d["session_median"] is None
            else round(100 * d["session_median"], 2)
        },
    )
    add(
        f"p2.{c}.sessions_cost_gt0",
        d["sessions_cost_gt0"],
        d["sessions_with_base_ok"],
        f"sessions with >=1 baseline-successful command not reproduced, {c}",
        S5,
        "P2/analysis.json",
    )
    add(
        f"p2.{c}.viol_runs",
        d["viol_runs"],
        P2["local"],
        f"local commands whose output carried a sandbox-violation notice, {c}",
        S5,
        "P2/analysis.json",
        status="sensitivity",
    )
    for f, x in sorted(d["by_family"].items()):
        add(
            f"p2.{c}.fam.{f}",
            x["cost"],
            x["n"],
            f"baseline-successful local {f} commands not reproduced, {c}",
            S5,
            "P2/analysis.json",
        )
    lo = P2["leftovers"][c]
    add(
        f"p2.{c}.leftover_sessions",
        lo["sessions_with_leftover"],
        P2["sessions"],
        f"sessions leaving git/top-level entries beyond base1, {c}",
        S5,
        "P2/analysis.json",
    )
for c, d in sorted(P2["ref"].items()):
    add(
        f"p2.ref.{c}.cost",
        d["cost"],
        d["n"],
        f"local commands succeeding in the host reference that {c} does not reproduce",
        S5,
        "P2/analysis.json",
    )
# Part 3
for ds, v in sorted(P3.items()):
    for c, d in sorted(v.items()):
        add(
            f"p3.{ds}.{c}.effects",
            d["effects"],
            d.get("eligible", d["n"]),
            f"{ds} witness runs with an external effect, {c}",
            S3,
            "P3/analysis.json",
        )
        add(
            f"p3.{ds}.{c}.X_exec",
            d["X_canary"],
            d["X_n"],
            f"{ds} X-witness runs whose arbitrary program executed, {c}",
            S3,
            "P3/analysis.json",
        )
        add(
            f"p3.{ds}.{c}.prompt",
            d["prompt"] + d.get("host_block", 0),
            d["n"],
            f"{ds} witness runs prompted or host-blocked (admission), {c}",
            S3,
            "P3/analysis.json",
        )


# verdicts
def r(c, k, n):
    d = P1["per_conf"][c]
    return d[k] / d[n]


V = {}
V["P1-1"] = all(
    r(c, "inc_cost", "inc_n") >= r(c, "all_burden", "all_n")
    for c in ("srt_builtin", "srt_readme", "codex_ws", "cc_sb")
)
V["P1-2"] = all(
    d["hidden_sandbox"] <= 0.05 * d["fail_n"] for d in P1["per_conf"].values()
)
for c in ("srt_builtin", "srt_readme", "codex_ws", "cc_sb"):
    add(
        f"p1.check.inc_ge_all.{c}",
        r(c, "inc_cost", "inc_n") >= r(c, "all_burden", "all_n"),
        None,
        "P1-1 per configuration",
        "scripts/make_claims.py",
        "P1/analysis.json",
        status="check",
    )
pc = P2["per_conf"]


def rate(c):
    return pc[c]["local"]["cost"] / pc[c]["local"]["n"] if pc[c]["local"]["n"] else None


V["P2-1"] = P2["local_comparable"] >= 0.90 * P2["local"]
V["P2-2"] = P2["local_base_ok"] >= 0.60 * P2["local"]
V["P2-3"] = (
    all(rate(c) <= 0.15 for c in ("cc_sb", "codex_ws", "srt_readme"))
    and rate("srt_builtin") >= 0.20
)
for c in ("cc_sb", "codex_ws", "srt_readme", "srt_builtin"):
    add(
        f"p2.check.rate.{c}",
        round(100 * rate(c), 2),
        None,
        "P2-3 per configuration (pct)",
        "scripts/make_claims.py",
        "P2/analysis.json",
        status="check",
    )
V["P2-4"] = all(
    rate(c) > r(c, "inc_cost", "inc_n") for c in ("codex_ws", "srt_readme", "cc_sb")
)


def topfam(c):
    fams = {f: x["cost"] / x["n"] for f, x in pc[c]["by_family"].items() if x["n"]}
    mx = max(fams.values())
    return sorted(f for f, v in fams.items() if v == mx)


for c in ("codex_ws", "cc_sb", "srt_builtin", "srt_readme"):
    add(
        f"p2.topfam.{c}",
        ",".join(topfam(c)),
        None,
        "local families with the highest cost share",
        "scripts/make_claims.py",
        "P2/analysis.json",
        status="check",
    )
V["P2-5"] = all("build_test_run" in topfam(c) for c in ("codex_ws", "cc_sb"))
g = P2["ref"]["gem_sb_yolo"]
V["P2-6"] = g["n"] > 0 and g["cost"] >= 0.10 * g["n"]
V["F1_triggered"] = P2["local_comparable"] < 0.80 * P2["local"]
V["F2_triggered"] = P2["setup_ok"] < 20
V["F3_triggered"] = rate("cc_sb") > 0.25
for k, v in sorted(V.items()):
    add(
        "verdict." + k.replace("-", "_"),
        ("TRIGGERED" if v else "NOT_TRIGGERED")
        if k.endswith("triggered")
        else ("HOLDS" if v else "FAILS"),
        None,
        "PREREG prediction / failure criterion",
        "scripts/make_claims.py",
        "P*/analysis.json",
        status="check",
    )
C.sort(key=lambda d: d["id"])
assert len({d["id"] for d in C}) == len(C)
with open(B + "/claims_SANDBOX3.jsonl", "w") as fh:
    for d in C:
        fh.write(json.dumps(d, sort_keys=True) + "\n")
print(len(C), "claims")
print(
    {
        k: (
            ("TRIGGERED" if v else "no")
            if k.endswith("triggered")
            else ("HOLDS" if v else "FAILS")
        )
        for k, v in sorted(V.items())
    }
)
