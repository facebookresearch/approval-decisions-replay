# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import ClassVar

from .inventory import digest, Entry, IntegrityError, read_json, Snapshot
from .replay import claim_signatures, load_steps, run_step


class RecordedReaderTest(unittest.TestCase):
    reader_root: ClassVar[Path | None] = None

    def setUp(self) -> None:
        self.work = self.enterContext(tempfile.TemporaryDirectory())
        self.tree = Path(self.work) / "tree"
        self.tree.mkdir(mode=0o755)
        self.record = self.tree / "record.json"
        self.record.write_bytes(b'{"test":1}\n')
        self.record.chmod(0o644)
        self.row = {
            "path": "record.json",
            "type": "file",
            "mode": "0644",
            "size": 11,
            "sha256": digest(self.record.read_bytes()),
        }
        self.pin = self.write_inventory([self.row])
        root = self.reader_root or Path(__file__).absolute().parents[1]
        self.source = Snapshot.load(root, digest((root / "TREE.json").read_bytes()))
        self.steps = load_steps(self.source)

    def write_inventory(self, files: list[dict[str, str | int]]) -> str:
        manifest = self.tree / "TREE.json"
        data = json.dumps({"version": 1, "files": files, "directories": []}).encode()
        manifest.write_bytes(data)
        manifest.chmod(0o644)
        return digest(data)

    def test_real_fixture(self) -> None:
        self.assertEqual(
            run_step(self.steps["fixture-claim-merge"], self.source, None),
            ("PASS", "8/8 rows; 0 missing, 0 extra, 0 changed"),
        )

    def verified_fixture(
        self, changes: dict[str, object], index: int = 0
    ) -> Snapshot:
        name = "testdata/recorded-claim-source.jsonl"
        rows = [
            json.loads(line) for line in self.source.entries[name].data.splitlines()
        ]
        rows[index].update(changes)
        data = b"\n".join(json.dumps(row).encode() for row in rows) + b"\n"
        replacement = self.source.entries | {name: Entry(0o644, data)}
        root = Path(self.work) / "repinned"
        root.mkdir()
        directories = set()
        files = []
        for path, item in sorted(replacement.items()):
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(item.data)
            target.chmod(item.mode)
            directories.update(
                str(parent.relative_to(root))
                for parent in target.parents
                if root in parent.parents
            )
            files.append(
                {
                    "path": path,
                    "type": "file",
                    "mode": f"{item.mode:04o}",
                    "size": len(item.data),
                    "sha256": digest(item.data),
                }
            )
        payload = json.dumps(
            {"version": 1, "directories": sorted(directories), "files": files}
        ).encode()
        (root / "TREE.json").write_bytes(payload)
        return Snapshot.load(root, digest(payload))

    def test_coherently_repinned_change_fails_real_comparison(self) -> None:
        source = self.verified_fixture({"value": 123456789})
        self.assertEqual(
            run_step(self.steps["fixture-claim-merge"], source, None),
            ("FAIL", "8/8 rows; 0 missing, 0 extra, 1 changed"),
        )

    def test_missing_field_is_not_explicit_null(self) -> None:
        rows = [
            json.loads(line)
            for line in self.source.entries["testdata/recorded-claim-source.jsonl"].data.splitlines()
        ]
        index = next(i for i, row in enumerate(rows) if "numerator" not in row)
        self.assertNotIn("numerator", rows[index])
        source = self.verified_fixture({"numerator": None}, index)
        self.assertEqual(
            run_step(self.steps["fixture-claim-merge"], source, None),
            ("FAIL", "8/8 rows; 0 missing, 0 extra, 1 changed"),
        )

    def test_missing_step_inputs_block(self) -> None:
        step = self.steps["comparison-claim-ledger"]
        expected = self.source.entries["comparands/fixture-claim-merge.jsonl"]
        name = "comparands/comparison-only.jsonl"
        self.assertEqual(
            run_step(
                (
                    replace(step, check=replace(step.check, expected=name))
                    if step.check
                    else step
                ),
                self.source,
                Snapshot({name: expected}, ""),
            ),
            ("BLOCKED", "required recorded input is not available"),
        )

    def test_missing_comparand_blocks(self) -> None:
        self.assertEqual(
            run_step(self.steps["merged-claim-ledger"], self.source, None),
            ("BLOCKED", "required frozen comparand is not available"),
        )

    def test_answer_cannot_be_staged(self) -> None:
        step = self.steps["fixture-claim-merge"]
        check = step.check
        self.assertIsNotNone(check)
        assert check is not None
        mutated = replace(step, support=(*step.support, check.expected))
        self.assertEqual(
            run_step(mutated, self.source, None),
            ("FAIL", "producer input or directory overlaps its answer"),
        )

    def test_preseeded_output_and_source_overlap_reject(self) -> None:
        step = self.steps["fixture-claim-merge"]
        check = step.check
        assert check is not None
        entry = Entry(0o644, b"preseeded")
        self.assertEqual(
            run_step(
                replace(step, records=(check.output,)),
                self.source,
                Snapshot({check.output: entry}, ""),
            ),
            ("FAIL", "producer input or directory overlaps its answer"),
        )
        self.assertEqual(
            run_step(step, self.source, Snapshot({check.expected: entry}, "")),
            ("FAIL", "recorded input overlaps the reader tree"),
        )

    def test_duplicate_claim_rejected_even_if_equal(self) -> None:
        with self.assertRaisesRegex(IntegrityError, "duplicate claim identity"):
            claim_signatures(b'{"id":"c.same"}\n{"id":"c.same"}\n', None)

    def test_duplicate_json_keys_rejected(self) -> None:
        with self.assertRaisesRegex(IntegrityError, "duplicate JSON key"):
            read_json(b'{"id":"first","id":"last"}')

    def test_snapshot_uses_verified_bytes(self) -> None:
        recorded = Snapshot.load(self.tree, self.pin)
        self.record.write_bytes(b'{"test":2}\n')
        self.assertEqual(recorded.entries["record.json"].data, b'{"test":1}\n')
        with self.assertRaisesRegex(IntegrityError, "size or hash mismatch"):
            Snapshot.load(self.tree, self.pin)

    def test_wrong_pin_rejected(self) -> None:
        with self.assertRaisesRegex(IntegrityError, "expected pin"):
            Snapshot.load(self.tree, "a" * 64)

    def test_empty_or_duplicate_manifest_rejected(self) -> None:
        with self.assertRaisesRegex(IntegrityError, "empty or oversized"):
            Snapshot.load(self.tree, self.write_inventory([]))
        with self.assertRaisesRegex(IntegrityError, "duplicate or self-referencing"):
            Snapshot.load(self.tree, self.write_inventory([self.row, self.row]))

    def test_reserved_and_noncanonical_member_rejected(self) -> None:
        for name in (
            "../record.json",
            "./record.json",
            "/record.json",
            ".git/config",
            "__pycache__/entry",
            "entry.pyc",
        ):
            with (
                self.subTest(member=name),
                self.assertRaisesRegex(IntegrityError, "noncanonical or reserved"),
            ):
                Snapshot.load(
                    self.tree, self.write_inventory([self.row | {"path": name}])
                )

    def test_invalid_actual_modes_and_links(self) -> None:
        self.record.chmod(0o600)
        with self.assertRaisesRegex(
            IntegrityError, "wrong file type, link count, mode, or size"
        ):
            Snapshot.load(self.tree, self.pin)
        self.record.chmod(0o644)
        extra = Path(self.work) / "other-link"
        os.link(self.record, extra)
        with self.assertRaisesRegex(
            IntegrityError, "wrong file type, link count, mode, or size"
        ):
            Snapshot.load(self.tree, self.pin)
        self.record.unlink()
        self.record.symlink_to(extra)
        with self.assertRaises(OSError):
            Snapshot.load(self.tree, self.pin)
        self.record.unlink()
        os.mkfifo(self.record, 0o644)
        with self.assertRaisesRegex(IntegrityError, "wrong file type"):
            Snapshot.load(self.tree, self.pin)

    def test_missing_and_extra_members_rejected(self) -> None:
        self.record.unlink()
        with self.assertRaisesRegex(IntegrityError, "missing or undeclared"):
            Snapshot.load(self.tree, self.pin)
        self.record.write_bytes(b'{"test":1}\n')
        (self.tree / "undeclared").mkdir()
        with self.assertRaisesRegex(IntegrityError, "missing or undeclared"):
            Snapshot.load(self.tree, self.pin)

    def test_offline_guard_denies_network_allows_local_ipc(self) -> None:
        guard = Path(self.work) / "run_recorded.py"
        guard.write_bytes(self.source.entries["tools/run_recorded.py"].data)
        script = Path(self.work) / "probe.py"
        script.write_text(
            """
import socket
import sys

for family in (socket.AF_INET, socket.AF_INET6):
    for style in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        try:
            socket.socket(family, style)
        except PermissionError:
            pass
        else:
            sys.exit('internet socket permitted')
for lookup, args in ((socket.getaddrinfo, ('localhost', 0)), (socket.gethostbyname, ('localhost',))):
    try:
        lookup(*args)
    except PermissionError:
        pass
    else:
        sys.exit('DNS lookup permitted')
with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as local:
    assert local.family == socket.AF_UNIX
"""
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(guard), str(script)],
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual(socket.AF_UNIX, 1)
