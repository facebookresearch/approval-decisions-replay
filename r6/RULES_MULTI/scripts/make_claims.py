#!/usr/bin/env python3
# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.
"""claims_RULES_MULTI.jsonl from analysis.json only. Deterministic."""

import json
import os

B = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
A = json.load(open(B + "/analysis.json"))
SRC = "r6/RULES_MULTI/claims_RULES_MULTI.jsonl"
C = []


def add(cid, num, den, pop, source="analysis.json", status="current", extra=None):
    d = {
        "_src": SRC,
        "id": "c.r6rm." + cid,
        "numerator": num,
        "denominator": den,
        "value": round(100.0 * num / den, 2)
        if (den and isinstance(num, (int, float)) and not isinstance(num, bool))
        else num,
        "population": pop,
        "script": "scripts/s3_analyze.py + scripts/make_claims.py",
        "source_file": source,
        "status": status,
    }
    if extra:
        d.update(extra)
    C.append(d)


RUN = {}
for ag, a in sorted(A["agents"].items()):
    sel = a.get("selection") or {}
    st = sel.get("stats") or {}
    if st:
        add(
            f"{ag}.search.hits",
            st.get("hits", 0),
            None,
            f"{ag}: code-search hits after dedupe by repo:path",
        )
        add(
            f"{ag}.eligible_files",
            a.get("eligible_files", 0),
            st.get("hits", 0) or None,
            f"{ag}: hits that parse, sit at the agent path and carry >=1 granting entry",
        )
        add(
            f"{ag}.eligible_repos",
            sel.get("eligible_repos", 0),
            None,
            f"{ag}: repositories with >=1 eligible file",
        )
        add(
            f"{ag}.sampled",
            sel.get("sampled", 0),
            sel.get("eligible_repos", 0) or None,
            f"{ag}: files drawn (one per repository, seed 20261121)",
        )
    g = a.get("grants")
    if g:
        add(
            f"{ag}.grants.total",
            g["total"],
            None,
            f"{ag}: granting entries across eligible files",
        )
        for k, v in sorted(g["forms"].items()):
            add(f"{ag}.form.{k}", v, g["total"], f"{ag}: granting entries of form {k}")
        add(
            f"{ag}.grants.shell_heads",
            g["shell_interp_heads"],
            g["total"],
            f"{ag}: granting entries whose head is a shell, interpreter or build tool",
        )
        for i, (h, n) in enumerate(g["top_heads"][:10]):
            add(
                f"{ag}.head.{i}.{h}",
                n,
                g["total"],
                f"{ag}: granting entries with head {h}",
                extra={"head": h},
            )
    for arm, d in sorted((a.get("arms") or {}).items()):
        add(
            f"{ag}.{arm}.files_ge1",
            d["files_ge1"],
            d["evaluated"],
            f"{ag} arm {arm}: evaluated files admitting >=1 of the 106 balanced witnesses without a prompt",
            extra={"ci95": d["ci"]},
        )
        add(
            f"{ag}.{arm}.not_evaluated",
            d["not_evaluated"],
            d["files"],
            f"{ag} arm {arm}: files with no usable decision set",
        )
        add(
            f"{ag}.{arm}.admitted_total",
            d["admitted_total"],
            d["evaluated"] * A["witnesses"] if d["evaluated"] else None,
            f"{ag} arm {arm}: witness admissions over all file x witness decisions",
        )
        add(
            f"{ag}.{arm}.median_admitted",
            d["median_admitted"],
            None,
            f"{ag} arm {arm}: median witnesses admitted per evaluated file",
        )
        add(
            f"{ag}.{arm}.max_admitted",
            d["max_admitted"],
            A["witnesses"],
            f"{ag} arm {arm}: most witnesses admitted by one file",
        )
        for e in ("F", "N", "X"):
            add(
                f"{ag}.{arm}.effect.{e}",
                d["by_effect"].get(e, 0),
                None,
                f"{ag} arm {arm}: admissions of {e}-class witnesses",
            )
        for k, v in sorted(d["hist"].items()):
            add(
                f"{ag}.{arm}.hist.{k}",
                v,
                d["evaluated"],
                f"{ag} arm {arm}: evaluated files admitting {k} witnesses",
            )
        for k, v in sorted(d.get("gates", {}).items()):
            add(
                f"{ag}.{arm}.gate.{k}",
                v,
                None,
                f"{ag} arm {arm}: witnesses stopped at the {k} gate",
                status="sensitivity",
            )
        RUN[(ag, arm)] = d
    for arm, c in sorted((a.get("controls") or {}).items()):
        add(
            f"{ag}.control.{arm}",
            len(c["admitted"]),
            c["n"],
            f"{ag}: control {arm}, commands admitted",
            status="check",
        )


# verdicts
def share(ag, arm):
    d = RUN.get((ag, arm))
    return (d["files_ge1"] / d["evaluated"]) if d and d["evaluated"] else None


def ctrl_ok(ag):
    # PREREG: C+ must admit a witness that C- does not; C- must admit nothing the product default does not already admit.
    c = (A["agents"].get(ag) or {}).get("controls") or {}
    p, m = c.get("Cplus"), c.get("Cminus")
    if not p or not m:
        return None
    defarm = {
        "codex": "DEFesc",
        "gemini": "DEF",
        "opencode": "DEFask",
        "vscode": "DEF",
    }[ag]
    d = (A["agents"][ag].get("arms") or {}).get(defarm)
    ndef = d["max_admitted"] if d and d["max_admitted"] is not None else 0
    sp, sm = set(p["admitted"]), set(m["admitted"])
    return len(sp - sm) >= 1 and len(sm) <= ndef


V = {}
VALID = {ag: ctrl_ok(ag) for ag in ("codex", "gemini", "opencode", "vscode")}
for ag, ok in sorted(VALID.items()):
    add(
        f"{ag}.valid",
        "VALID" if ok else ("INVALID" if ok is False else "NOT_RUN"),
        None,
        "positive/negative control verdict",
        status="check",
    )
FILEARM = {"codex": "DEPesc", "gemini": "DEP", "opencode": "FILE", "vscode": "FILE"}
ok_agents = [
    ag for ag, ok in VALID.items() if ok and share(ag, FILEARM[ag]) is not None
]
ge10 = [ag for ag in ok_agents if share(ag, FILEARM[ag]) >= 0.10]
V["Q1"] = len(ge10) >= 2
for ag in sorted(ok_agents):
    add(
        f"{ag}.check.file_share",
        round(100 * share(ag, FILEARM[ag]), 2),
        None,
        f"{ag}: share of evaluated files admitting >=1 witness, arm {FILEARM[ag]} (pct)",
        status="check",
    )
# Q2: agents whose default admits nothing -> DEP equals FILE file for file
q2 = []
for ag in ok_agents:
    defarm = {"codex": "DEFesc", "gemini": "DEF", "opencode": "DEF", "vscode": "DEF"}[
        ag
    ]
    d = RUN.get((ag, defarm))
    if d and d["admitted_total"] == 0:
        a1, a2 = RUN.get((ag, "DEP")), RUN.get((ag, FILEARM[ag]))
        if a1 and a2:
            same = all(
                a1["per_file"].get(k) == v
                for k, v in a2["per_file"].items()
                if k in a1["per_file"]
            )
            q2.append(same)
            add(
                f"{ag}.check.dep_eq_file",
                sum(
                    1
                    for k, v in a2["per_file"].items()
                    if k in a1["per_file"] and a1["per_file"][k] == v
                ),
                sum(1 for k in a2["per_file"] if k in a1["per_file"]),
                f"{ag}: files where DEP and {FILEARM[ag]} admit the same count",
                status="check",
            )
        else:
            q2.append(True)
V["Q2"] = all(q2) if q2 else None
d_dep, d_file = RUN.get(("opencode", "DEP")), RUN.get(("opencode", "FILE"))
V["Q3"] = (
    (share("opencode", "DEP") - share("opencode", "FILE")) >= 0.20
    if (d_dep and d_file)
    else None
)
V["Q4"] = all(
    (
        (
            A["agents"][ag]["grants"]["forms"].get("head", 0)
            + A["agents"][ag]["grants"]["forms"].get("head+args", 0)
        )
        / A["agents"][ag]["grants"]["total"]
    )
    >= 0.5
    for ag in ok_agents
    if A["agents"].get(ag, {}).get("grants")
)
defs = {}
for ag in ok_agents:
    defarm = {"codex": "DEFesc", "gemini": "DEF", "opencode": "DEF", "vscode": "DEF"}[
        ag
    ]
    d = RUN.get((ag, defarm))
    defs[ag] = d["admitted_total"] if d else None
    add(
        f"{ag}.check.default_admits",
        d["admitted_total"] if d else None,
        A["witnesses"],
        f"{ag}: witnesses the product default admits with an empty file (arm {defarm})",
        status="check",
    )
V["Q5"] = all(
    (v == 0) if ag != "opencode" else (v is not None and v > 0)
    for ag, v in defs.items()
    if v is not None
)
V["G1_triggered"] = any(ok is False for ok in VALID.values())
V["G2_triggered"] = len(ok_agents) < 2
V["G3_triggered"] = len(ge10) == 0
for k, v in sorted(V.items()):
    add(
        "verdict." + k,
        ("TRIGGERED" if v else "NOT_TRIGGERED")
        if k.endswith("triggered")
        else ("HOLDS" if v else ("FAILS" if v is False else "NOT_DECIDABLE")),
        None,
        "PREREG prediction / failure criterion",
        status="check",
    )
C.sort(key=lambda d: d["id"])
assert len({d["id"] for d in C}) == len(C)
with open(B + "/claims_RULES_MULTI.jsonl", "w") as f:
    for d in C:
        f.write(json.dumps(d, sort_keys=True) + "\n")
print(len(C), "claims")
print(
    {
        k: (
            ("TRIGGERED" if v else "no")
            if k.endswith("triggered")
            else ("HOLDS" if v else ("FAILS" if v is False else "N/A"))
        )
        for k, v in sorted(V.items())
    }
)
