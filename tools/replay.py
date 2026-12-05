# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Replay reviewed scientific programs against recorded evidence."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .inventory import (
    canonical_path,
    digest,
    Entry,
    IntegrityError,
    open_root,
    read_json,
    read_member,
    Snapshot,
    stage,
)


MANAGED_COMMAND: str = "tools/run_recorded.py"
CLAIM_FIELDS: tuple[str, ...] = (
    "numerator",
    "denominator",
    "value",
    "status",
    "population",
)
Status = Literal["PASS", "FAIL", "BLOCKED"]


@dataclass(frozen=True)
class Producer:
    script: str
    args: tuple[str, ...]


@dataclass(frozen=True)
class Check:
    output: str
    expected: str
    rows: int
    namespace: str | None


@dataclass(frozen=True)
class Step:
    name: str
    profiles: tuple[str, ...]
    producers: tuple[Producer, ...]
    records: tuple[str, ...]
    support: tuple[str, ...]
    check: Check | None
    coverage: str


def strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise IntegrityError("expected a list of strings")
    return tuple(value)


def paths(value: object) -> tuple[str, ...]:
    listed = tuple(canonical_path(v) for v in strings(value))
    if len(set(listed)) != len(listed):
        raise IntegrityError("duplicate step path")
    return listed


def parse_check(raw: object) -> Check | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {
        "output",
        "expected",
        "rows",
        "namespace",
    }:
        raise IntegrityError("invalid comparison schema")
    rows, namespace = raw["rows"], raw["namespace"]
    if type(rows) is not int or rows < 0 or namespace not in (None, "c"):
        raise IntegrityError("invalid comparison cardinality or namespace")
    return Check(
        canonical_path(raw["output"]), canonical_path(raw["expected"]), rows, namespace
    )


def parse_producers(raw: object) -> tuple[Producer, ...]:
    if not isinstance(raw, list):
        raise IntegrityError("expected a list of producers")
    out = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"script", "args"}:
            raise IntegrityError("invalid producer schema")
        script = canonical_path(item["script"])
        if not script.endswith(".py") or script.startswith("tools/"):
            raise IntegrityError("invalid producer path")
        out.append(Producer(script, paths(item["args"])))
    return tuple(out)


def load_steps(source: Snapshot) -> dict[str, Step]:
    obj = read_json(source.entries["REPLAY.json"].data)
    if not isinstance(obj, list) or not obj:
        raise IntegrityError("empty or malformed replay plan")
    steps = {}
    for raw in obj:
        if not isinstance(raw, dict) or set(raw) != {
            "name",
            "profiles",
            "producers",
            "records",
            "support",
            "check",
            "coverage",
        }:
            raise IntegrityError("invalid replay step")
        name = canonical_path(raw["name"])
        profiles = strings(raw["profiles"])
        producers = parse_producers(raw["producers"])
        check = parse_check(raw["check"])
        coverage = raw["coverage"]
        if coverage not in ("ledger", "analyzer", "observation", "fixture", "withheld"):
            raise IntegrityError("unknown coverage level")
        if (
            "/" in name
            or name in steps
            or not profiles
            or set(profiles) - {"smoke", "full", "tests"}
        ):
            raise IntegrityError("invalid step identity or profile")
        if bool(producers) != bool(check) or bool(producers) == (
            coverage == "withheld"
        ):
            raise IntegrityError("invalid producer or comparison registration")
        steps[name] = Step(
            name,
            profiles,
            producers,
            paths(raw["records"]),
            paths(raw["support"]),
            check,
            coverage,
        )
    return steps


def claim_signatures(
    data: bytes, namespace: str | None
) -> dict[str, tuple[tuple[bool, str], ...]]:
    seen: set[str] = set()
    kept = {}
    for line in data.splitlines():
        if not line.strip():
            continue
        row = read_json(line)
        if not isinstance(row, dict):
            raise IntegrityError("claim row is not an object")
        claim = row.get("id")
        if not isinstance(claim, str) or not claim or claim in seen:
            raise IntegrityError("missing or duplicate claim identity")
        seen.add(claim)
        if namespace is None or row.get("_ns") == namespace:
            kept[claim] = tuple(
                (field in row, repr(row.get(field))) for field in CLAIM_FIELDS
            )
    return kept


def compare(check: Check, produced: bytes, expected: bytes) -> tuple[bool, str]:
    if check.rows == 0:
        if produced == expected:
            return True, "byte-identical recorded output"
        return read_json(produced) == read_json(expected), "recorded JSON comparison"
    scored = claim_signatures(produced, None)
    frozen = claim_signatures(expected, check.namespace)
    missing = len(frozen.keys() - scored.keys())
    extra = len(scored.keys() - frozen.keys())
    changed = sum(frozen[k] != scored[k] for k in frozen.keys() & scored.keys())
    return (
        len(frozen) == check.rows and not (missing or extra or changed),
        f"{len(scored)}/{check.rows} rows; {missing} missing, {extra} extra, {changed} changed",
    )


def select_records(step: Step, inputs: dict[str, Entry]) -> dict[str, Entry]:
    selected: dict[str, Entry] = {}
    for path in step.records:
        if path in inputs:
            selected[path] = inputs[path]
            continue
        under = {
            name: value for name, value in inputs.items() if name.startswith(path + "/")
        }
        if not under:
            raise FileNotFoundError("required recorded input is not available")
        if selected.keys() & under.keys():
            raise IntegrityError("overlapping recorded input declarations")
        selected.update(under)
    return selected


def process_environment(root: Path) -> dict[str, str]:
    return {
        "PATH": os.defpath,
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "PROPOSAL_EXECUTION_ROOT": str(root),
        "RESEARCH_ROOT": str(root / "acquired"),
    }


def produce(producer: Producer, root: Path) -> None:
    script = root / producer.script
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(root / MANAGED_COMMAND),
            str(script),
            *producer.args,
        ],
        cwd=script.parent,
        env=process_environment(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=120,
        check=False,
        umask=0o022,
    )
    if result.returncode != 0:
        raise IntegrityError(f"producer exited {result.returncode}")


def reviewed_modules(source: Snapshot, selected: dict[str, Entry]) -> None:
    obj = read_json(source.entries["REVIEWED_EXECUTABLES.json"].data)
    if not isinstance(obj, dict):
        raise IntegrityError("invalid reviewed executable registry")
    for name, wanted in obj.items():
        if name in selected and digest(selected[name].data) != wanted:
            raise IntegrityError("recorded executable does not match the reviewed pin")


def run_step(
    step: Step, source: Snapshot, inputs: Snapshot | None
) -> tuple[Status, str]:
    check = step.check
    if check is None:
        return "BLOCKED", "internal manuscript delivery is not part of this reader"
    records = {} if inputs is None else inputs.entries
    try:
        if source.entries.keys() & records.keys():
            raise IntegrityError("recorded input overlaps the reader tree")
        expected = source.entries.get(check.expected) or records.get(check.expected)
        if expected is None:
            return "BLOCKED", "required frozen comparand is not available"
        try:
            selected = select_records(step, records)
        except FileNotFoundError:
            return "BLOCKED", "required recorded input is not available"
        for name in {
            MANAGED_COMMAND,
            *step.support,
            *(p.script for p in step.producers),
        }:
            if name in selected:
                raise IntegrityError("source and recorded inputs overlap")
            selected[name] = source.entries[name]
        reviewed_modules(source, selected)
        if step.coverage == "fixture":
            fixture = selected.pop("testdata/recorded-claim-source.jsonl")
            selected["compare/work/LEAD_claims_infeas.jsonl"] = fixture
        if (
            check.output in selected
            or check.expected in selected
            or any(p.startswith(check.output + "/") for p in selected)
        ):
            raise IntegrityError("producer input or directory overlaps its answer")
        with tempfile.TemporaryDirectory(
            prefix="proposal-execution-replay-"
        ) as directory:
            root = Path(directory)
            for name, entry in selected.items():
                stage(root, name, entry)
            output = root / check.output
            output.parent.mkdir(parents=True, exist_ok=True)
            for producer in step.producers:
                produce(producer, root)
            parent = open_root(output.parent)
            try:
                result = read_member(parent, output.name, 32 * 1024 * 1024, 0o644)
            finally:
                os.close(parent)
            if not result:
                raise IntegrityError("producer wrote an empty output")
            for name, entry in selected.items():
                path = root / name
                parent = open_root(path.parent)
                try:
                    if (
                        read_member(parent, path.name, len(entry.data), entry.mode)
                        != entry.data
                    ):
                        raise IntegrityError("producer changed an input")
                finally:
                    os.close(parent)
        okay, detail = compare(check, result, expected.data)
        return ("PASS" if okay else "FAIL"), detail
    except FileNotFoundError:
        return (
            "FAIL",
            "producer did not create the declared fresh output or removed an input",
        )
    except subprocess.TimeoutExpired:
        return "FAIL", "producer timed out"
    except (
        IntegrityError,
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        KeyError,
    ) as exc:
        return "FAIL", (
            str(exc)
            if isinstance(exc, IntegrityError)
            else "invalid recorded data or work tree"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--inputs-sha256")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--list", action="store_true")
    action.add_argument("--profile", choices=("smoke", "full", "tests"))
    action.add_argument("--step")
    args = parser.parse_args()
    try:
        if bool(args.inputs) != bool(args.inputs_sha256):
            raise IntegrityError(
                "supply both the recorded input tree and its trusted pin"
            )
        root = Path(__file__).absolute().parents[1]
        source = Snapshot.load(root, args.source_sha256)
        steps = load_steps(source)
        inputs = Snapshot.load(args.inputs, args.inputs_sha256) if args.inputs else None
        if args.verify:
            print("Verified complete reader and supplied input inventories")
            return 0
        if args.list:
            for step in steps.values():
                print(f"{step.name}: {step.coverage}")
            return 0
        chosen = [
            s
            for s in steps.values()
            if s.name == args.step or args.profile in s.profiles
        ]
        if not chosen:
            raise IntegrityError("no matching replay steps")
        exit_code = 0
        for step in chosen:
            status, detail = run_step(step, source, inputs)
            print(f"{status}: {step.name} ({step.coverage}) — {detail}")
            if status != "PASS":
                exit_code = 1
        return exit_code
    except FileNotFoundError:
        print("BLOCKED: a pinned source or input manifest is missing", file=sys.stderr)
        return 1
    except (
        IntegrityError,
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        KeyError,
    ) as exc:
        reason = (
            str(exc) if isinstance(exc, IntegrityError) else "invalid manifest or tree"
        )
        print(f"FAIL: {reason}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
