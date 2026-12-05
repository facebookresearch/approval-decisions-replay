#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""Merge every study comparison claim source into compare/claims.jsonl (namespace c.*). Deterministic; duplicate ids stop it.
Sources (fixed order): lead inventory/prereg counts, lead infeasible counts, the five Phase 2 groups, the BINARY
re-derivation (if present), and the lead's derived claims (scoreboard tallies; written by make_scoreboard.py)."""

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


import hashlib
import json
import os
import sys

R = f"{_PROJECT_ROOT}/compare"
SRC = [
    "work/LEAD_claims_inv.jsonl",
    "work/LEAD_claims_infeas.jsonl",
    "work/AUTO_A/claims_AUTO_A.jsonl",
    "work/AUTO_B/claims_AUTO_B.jsonl",
    "work/AUTO_C/claims_AUTO_C.jsonl",
    "work/AUTO_D/claims_AUTO_D.jsonl",
    "work/HUMAN/claims_HUMAN.jsonl",
    "work/BINARY/claims_BINARY.jsonl",
    "work/LEAD_claims_reported.jsonl",
    "work/LEAD_claims_extra.jsonl",
    "work/LEAD_claims_c3host.jsonl",
    "work/LEAD_claims_codaspy.jsonl",
    "work/LEAD_claims_dl8.jsonl",
    "work/LEAD_claims_dl9.jsonl",
    "work/LEAD_claims_askblock.jsonl",
    "work/LEAD_claims_dl11.jsonl",
    "work/LEAD_claims_dl13.jsonl",
    "work/LEAD_claims_dl14.jsonl",
    "work/LEAD_claims_dl15.jsonl",
    "work/LEAD_claims_r2rel.jsonl",
    "work/LEAD_claims_r3.jsonl",
    "work/LEAD_claims_r4.jsonl",
    "work/LEAD_claims_r4lead.jsonl",
    "work/LEAD_claims_r4b.jsonl",
    "work/LEAD_claims_r5.jsonl",
    "work/LEAD_claims_r5import.jsonl",
    "work/LEAD_claims_derived.jsonl",
]
seen, out, used = {}, [], []
for f in SRC:
    p = f"{R}/{f}"
    if not os.path.exists(p):
        continue
    used.append((f, hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]))
    for l in open(p):
        if not l.strip():
            continue
        c = json.loads(l)
        if not c["id"].startswith("c."):
            sys.exit(f"{f}: id outside c.* namespace: {c['id']}")
        if c["id"] in seen:
            sys.exit(f"duplicate id {c['id']} in {f} (first in {seen[c['id']]})")
        seen[c["id"]] = f
        c["_src"] = f
        out.append(c)
out.sort(key=lambda c: c["id"])
open(f"{R}/claims.jsonl", "w").write(
    "".join(json.dumps(c, sort_keys=True) + "\n" for c in out)
)
print(len(out), "claims from", used)
