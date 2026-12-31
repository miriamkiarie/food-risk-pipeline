"""Checksum manifest for raw data files. Raw data must never change silently."""

from __future__ import annotations

import hashlib
import stat
from pathlib import Path

IGNORED_NAMES = {"README.md", ".gitkeep"}
CHUNK = 1 << 20


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def list_raw_files(raw_dir: Path) -> list[Path]:
    return sorted(p for p in raw_dir.rglob("*") if p.is_file() and p.name not in IGNORED_NAMES)


def build_manifest(raw_dir: Path) -> dict[str, tuple[str, int]]:
    manifest = {}
    for path in list_raw_files(raw_dir):
        manifest[path.relative_to(raw_dir).as_posix()] = (sha256_file(path), path.stat().st_size)
    return manifest


def write_manifest(manifest: dict[str, tuple[str, int]], path: Path) -> None:
    lines = [f"{digest}  {size}  {name}" for name, (digest, size) in sorted(manifest.items())]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def read_manifest(path: Path) -> dict[str, tuple[str, int]]:
    manifest: dict[str, tuple[str, int]] = {}
    if not path.exists():
        return manifest
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, size, name = line.split("  ", 2)
        manifest[name] = (digest, int(size))
    return manifest


def verify(raw_dir: Path, manifest_path: Path) -> list[str]:
    """Return a list of problems. An empty list means every raw file matches the manifest."""
    expected = read_manifest(manifest_path)
    actual = build_manifest(raw_dir)
    problems = []
    for name, (digest, _size) in expected.items():
        if name not in actual:
            problems.append(f"missing: {name}")
        elif actual[name][0] != digest:
            problems.append(f"changed: {name}")
    for name in actual:
        if name not in expected:
            problems.append(f"unregistered: {name}")
    return problems


def lock_read_only(raw_dir: Path) -> None:
    for path in list_raw_files(raw_dir):
        path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
