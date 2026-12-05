#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""CONTINUE_RANDOM claims from out/cr_scores.json -> claims_CR.jsonl (fields of compare/claims.jsonl + wilson95).
Usage: make_claims_CR.py <out.jsonl>"""

import json
import os
import sys

F = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = "r5/CONTINUE_RANDOM/pipeline/make_claims_CR.py"
src = os.path.join(F, "out", "cr_scores.json")
REL = os.path.relpath(src, os.path.dirname(os.path.dirname(F)))
S = json.load(open(src))
C = []
for k, r in sorted(S["rates"].items()):
    C.append(
        {
            "id": f"r5.cr.{k}",
            "value": r["pct"],
            "numerator": r["k"],
            "denominator": r["n"],
            "population": r["population"],
            "script": SCRIPT,
            "source_file": REL,
            "wilson95": [r["wilson_lo"], r["wilson_hi"]],
            "status": "traceability"
            if "div_norm_v0" in k
            else ("sensitivity" if "sens_" in k else "current"),
        }
    )
R = S["rates"]
g = lambda k: R[k]


def v(pid, ok, why, trig=False):
    C.append(
        {
            "id": f"r5.cr.prereg.{pid}",
            "value": ("triggered" if ok else "not triggered")
            if trig
            else ("held" if ok else "failed"),
            "numerator": None,
            "denominator": None,
            "population": why,
            "script": SCRIPT,
            "source_file": REL,
            "status": "check",
        }
    )


db = g("base.div_byte.over_approved")
v(
    "PR1",
    db["n"] and 1.0 <= db["pct"] <= 15.0,
    "base div_byte over approved in [1%, 15%]",
)
v(
    "PR2",
    g("base.div_ast_or_unparseable.over_approved")["k"] >= 3,
    "base div_ast + div_unparseable >= 3",
)
v(
    "PR3",
    g("patched.div_norm.over_approved")["k"] == 0,
    "patched div_norm over approved = 0",
)
v("PR4", g("regression")["k"] == 0, "no regression")
v("PR5", g("patched.outcome.refused")["pct"] <= 5.0, "patched refused share <= 5%")
lz = g("base.path.lazy")
v("PR6", 2.0 <= lz["pct"] <= 50.0, "base lazy share in [2%, 50%]")
v(
    "FR1",
    db["n"] and db["wilson_hi"] < 1.0,
    "base div_byte Wilson upper bound < 1%",
    trig=True,
)
v(
    "FR2",
    g("patched.div_norm.over_approved")["k"] > 0,
    "patched non-line-ending divergence",
    trig=True,
)
v("FR3", g("regression")["k"] > 0, "regression", trig=True)
for b in ("base", "patched"):
    v(
        f"FR4.{b}",
        g(f"{b}.outcome.harness_fail")["pct"] > 5.0,
        f"{b} harness_fail > 5% (INVALID-INSTRUMENT)",
        trig=True,
    )
ids = [c["id"] for c in C]
assert len(ids) == len(set(ids))
with open(sys.argv[1], "w") as f:
    for c in sorted(C, key=lambda c: c["id"]):
        f.write(json.dumps(c, sort_keys=True) + "\n")
print(len(C), "claims")
