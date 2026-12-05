# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Load a complete pinned tree once, using directory-relative no-follow reads."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Self


MANIFEST: str = "TREE.json"
_DIGEST: re.Pattern[str] = re.compile(r"[0-9a-f]{64}")
_SEGMENT: re.Pattern[str] = re.compile(r"[A-Za-z0-9_.-]+")
_MAX_FILES: int = 10_000
_MAX_BYTES: int = 256 * 1024 * 1024
_MAX_MANIFEST: int = 4 * 1024 * 1024


class IntegrityError(ValueError):
    """A declared path or file does not match its pinned inventory."""


@dataclass(frozen=True)
class Entry:
    mode: int
    data: bytes


@dataclass(frozen=True)
class FileSpec:
    mode: int
    size: int
    digest: str


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise IntegrityError("duplicate JSON key")
        result[key] = value
    return result


def reject_nonfinite(value: str) -> None:
    raise IntegrityError(f"non-finite JSON number: {value}")


def read_json(data: bytes) -> object:
    return json.loads(
        data, object_pairs_hook=unique_object, parse_constant=reject_nonfinite
    )


def canonical_path(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 512:
        raise IntegrityError("invalid member path")
    for part in value.split("/"):
        if (
            not _SEGMENT.fullmatch(part)
            or part in {".", ".."}
            or part.lower()
            in {
                ".git",
                ".hg",
                ".sl",
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".venv",
            }
            or part.lower().endswith((".pyc", ".pyo"))
        ):
            raise IntegrityError("noncanonical or reserved member path")
    return value


def parents(paths: set[str]) -> set[str]:
    return {
        str(parent)
        for path in paths
        for parent in PurePosixPath(path).parents
        if str(parent) != "."
    }


def directory_flags() -> int:
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def open_root(path: Path) -> int:
    if ".." in path.parts:
        raise IntegrityError("tree root contains traversal")
    anchored = path.absolute()
    fd = os.open(anchored.anchor, directory_flags())
    try:
        for name in anchored.parts[1:]:
            child = os.open(name, directory_flags(), dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except OSError:
        os.close(fd)
        raise


def read_member(fd: int, name: str, limit: int, mode: int) -> bytes:
    file_fd = os.open(
        name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd
    )
    with os.fdopen(file_fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or stat.S_IMODE(before.st_mode) != mode
            or before.st_size > limit
        ):
            raise IntegrityError("wrong file type, link count, mode, or size")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if (
            len(data) != before.st_size
            or before.st_size != after.st_size
            or before.st_ctime_ns != after.st_ctime_ns
        ):
            raise IntegrityError("file changed while reading")
    return data


def specs(data: bytes) -> tuple[dict[str, FileSpec], set[str]]:
    obj = read_json(data)
    if not isinstance(obj, dict) or set(obj) != {"files", "directories", "version"}:
        raise IntegrityError("wrong manifest schema")
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise IntegrityError("unknown manifest version")
    files = obj["files"]
    directories = obj["directories"]
    if not isinstance(files, list) or not 0 < len(files) <= _MAX_FILES:
        raise IntegrityError("empty or oversized file inventory")
    if not isinstance(directories, list) or len(directories) > _MAX_FILES:
        raise IntegrityError("invalid directory inventory")
    out = {}
    total = 0
    for row in files:
        if not isinstance(row, dict) or set(row) != {
            "path",
            "sha256",
            "size",
            "mode",
            "type",
        }:
            raise IntegrityError("invalid file inventory row")
        path = canonical_path(row["path"])
        if row["type"] != "file" or row["mode"] not in ("0644", "0755"):
            raise IntegrityError("invalid file inventory type or mode")
        sha, size = row["sha256"], row["size"]
        if (
            not isinstance(sha, str)
            or not _DIGEST.fullmatch(sha)
            or type(size) is not int
            or size < 0
        ):
            raise IntegrityError("invalid file digest or size")
        if path == MANIFEST or path in out:
            raise IntegrityError("duplicate or self-referencing member")
        out[path] = FileSpec(int(row["mode"], 8), size, sha)
        total += size
    names = [canonical_path(p) for p in directories]
    dirs = set(names)
    if (
        total > _MAX_BYTES
        or len(dirs) != len(names)
        or dirs & out.keys()
        or dirs != parents(set(out))
    ):
        raise IntegrityError("inventory directories or byte budget do not match")
    if list(out) != sorted(out) or names != sorted(names):
        raise IntegrityError("inventory is not in canonical order")
    return out, dirs


def visit(
    fd: int,
    prefix: str,
    wanted: dict[str, FileSpec],
    directories: set[str],
    collected: dict[str, Entry],
) -> None:
    expected = {
        name[len(prefix) :]
        for name in [*wanted, *directories]
        if name.startswith(prefix) and "/" not in name[len(prefix) :]
    }
    if not prefix:
        expected.add(MANIFEST)
    if set(os.listdir(fd)) != expected:
        raise IntegrityError("missing or undeclared inventory member")
    for name in sorted(expected):
        path = prefix + name
        if path == MANIFEST:
            continue
        if path in directories:
            child = os.open(name, directory_flags(), dir_fd=fd)
            try:
                if stat.S_IMODE(os.fstat(child).st_mode) != 0o755:
                    raise IntegrityError("wrong directory mode")
                visit(child, path + "/", wanted, directories, collected)
            finally:
                os.close(child)
            continue
        spec = wanted[path]
        data = read_member(fd, name, spec.size, spec.mode)
        if len(data) != spec.size or digest(data) != spec.digest:
            raise IntegrityError("file size or hash mismatch")
        collected[path] = Entry(spec.mode, data)


@dataclass(frozen=True)
class Snapshot:
    entries: dict[str, Entry]
    manifest_sha256: str

    @classmethod
    def load(cls, path: Path, expected_sha256: str) -> Self:
        """The expected hash must come from a trusted review record."""
        fd = open_root(path)
        try:
            if stat.S_IMODE(os.fstat(fd).st_mode) != 0o755:
                raise IntegrityError("wrong inventory root mode")
            manifest = read_member(fd, MANIFEST, _MAX_MANIFEST, 0o644)
            actual = digest(manifest)
            if actual != expected_sha256:
                raise IntegrityError("manifest does not match the expected pin")
            wanted, directories = specs(manifest)
            entries = {}
            visit(fd, "", wanted, directories, entries)
            return cls(entries, actual)
        finally:
            os.close(fd)


def stage(root: Path, relative: str, entry: Entry) -> None:
    """Write already-verified bytes into caller-owned fresh scratch."""
    path = root / canonical_path(relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(entry.data)
        os.fchmod(stream.fileno(), entry.mode)
