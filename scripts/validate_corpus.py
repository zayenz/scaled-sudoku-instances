#!/usr/bin/env -S uv run --script
# /// script
# requires-python = "==3.14.*"
# dependencies = []
# ///

"""Validate the published scaled Sudoku instance corpus."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


EXPECTED_BASE = {
    "6x6": 10_000,
    "9x9": 10_000,
    "16x16": 10_000,
    "25x25": 1_000,
    "36x36": 1_000,
}

EXPECTED_VARIANTS = {
    "6x6": 49_515,
    "9x9": 92_456,
    "16x16": 167_026,
    "25x25": 46_079,
    "36x36": 47_125,
}


def load_json(path: Path) -> dict:
    with path.open() as f:
        return json.load(f)


def sidecar_for(puzzle_path: Path) -> Path:
    return puzzle_path.with_suffix(".json")


def puzzle_for(sidecar_path: Path) -> Path:
    return sidecar_path.with_suffix(".txt")


def size_from_relative(path: Path, root_name: str) -> str:
    parts = path.parts
    if root_name == "base":
        return parts[1]
    if root_name == "walks":
        return parts[2]
    raise ValueError(root_name)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    errors: list[str] = []

    base_txt = sorted((root / "base").glob("**/*.sdk.txt"))
    variant_txt = sorted((root / "walks" / "variants").glob("**/*.sdk.txt"))
    all_txt = base_txt + variant_txt

    base_counts = Counter(size_from_relative(p.relative_to(root), "base") for p in base_txt)
    variant_counts = Counter(size_from_relative(p.relative_to(root), "walks") for p in variant_txt)
    if dict(base_counts) != EXPECTED_BASE:
        errors.append(f"base counts mismatch: got {dict(base_counts)}, expected {EXPECTED_BASE}")
    if dict(variant_counts) != EXPECTED_VARIANTS:
        errors.append(
            f"variant counts mismatch: got {dict(variant_counts)}, expected {EXPECTED_VARIANTS}"
        )

    txt_set = {p.relative_to(root).as_posix() for p in all_txt}
    json_set = {p.relative_to(root).as_posix() for p in root.glob("**/*.sdk.json")}
    expected_json = {Path(p).with_suffix(".json").as_posix() for p in txt_set}
    expected_txt = {Path(p).with_suffix(".txt").as_posix() for p in json_set}
    for missing in sorted(expected_json - json_set)[:20]:
        errors.append(f"missing sidecar for puzzle: {missing}")
    for missing in sorted(expected_txt - txt_set)[:20]:
        errors.append(f"missing puzzle for sidecar: {missing}")

    referenced_variants: Counter[str] = Counter()
    base_sidecars = sorted((root / "base").glob("**/*.sdk.json"))
    for path in base_sidecars:
        rel = path.relative_to(root).as_posix()
        data = load_json(path)
        level = data.get("hardness", {}).get("level")
        if level == "INVALID":
            errors.append(f"{rel}: published base has INVALID hardness")
        provenance = data.get("provenance", {})
        walk = provenance.get("walk", {})
        for transition in walk.get("transitions", []):
            variant = transition.get("variant_relative_path")
            if not isinstance(variant, str):
                errors.append(f"{rel}: transition missing variant_relative_path")
                continue
            referenced_variants[variant] += 1
            variant_path = root / variant
            if not variant_path.exists():
                errors.append(f"{rel}: transition points to missing variant {variant}")
                continue
            variant_sidecar = sidecar_for(variant_path)
            if not variant_sidecar.exists():
                errors.append(f"{rel}: transition variant has no sidecar {variant}")
                continue

    for path in sorted((root / "walks" / "variants").glob("**/*.sdk.json")):
        rel = path.relative_to(root).as_posix()
        data = load_json(path)
        level = data.get("hardness", {}).get("level")
        if level == "INVALID":
            errors.append(f"{rel}: published variant has INVALID hardness")
        source_path = data.get("identity", {}).get("source_path")
        if source_path != puzzle_for(path).relative_to(root).as_posix():
            errors.append(f"{rel}: identity.source_path {source_path!r} does not match file path")
        walk = data.get("provenance", {}).get("walk", {})
        parent = walk.get("parent_variant_relative_path")
        if parent is not None and not (root / parent).exists():
            errors.append(f"{rel}: parent_variant_relative_path points to missing {parent}")

    unreferenced = sorted(
        p.relative_to(root).as_posix()
        for p in variant_txt
        if p.relative_to(root).as_posix() not in referenced_variants
    )
    for path in unreferenced[:20]:
        errors.append(f"unreferenced variant: {path}")

    if errors:
        for error in errors[:200]:
            print(error, file=sys.stderr)
        if len(errors) > 200:
            print(f"... {len(errors) - 200} more errors", file=sys.stderr)
        return 1

    print(f"validated {len(base_txt)} base puzzles and {len(variant_txt)} walk variants")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
