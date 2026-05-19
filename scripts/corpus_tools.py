#!/usr/bin/env -S uv run --script
# /// script
# requires-python = "==3.14.*"
# dependencies = []
# ///
"""Utilities for the published scaled Sudoku instance corpus."""

from __future__ import annotations

import argparse
import copy
import json
import random
import shutil
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, TypeVar


ALPHABET = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ0"
GENERATED_HARDNESS = {"level": "UNCLASSIFIED", "scheme": "not-computed"}
SELECT_CHOICES = ("in-order", "reverse", "random", "random-replacement")
T = TypeVar("T")


class CorpusError(RuntimeError):
    pass


@dataclass(frozen=True)
class Instance:
    txt: Path
    sidecar: Path
    source_root: Path
    rel: Path


@dataclass(frozen=True)
class Puzzle:
    size: int
    box_width: int
    box_height: int
    cells: list[int]


def sidecar_for(path: Path) -> Path:
    return path.with_suffix(".json")


def strip_sdk_txt_name(path: Path) -> str:
    name = path.name
    if not name.endswith(".sdk.txt"):
        raise CorpusError(f"not a .sdk.txt file: {path}")
    return name[: -len(".sdk.txt")]


def sdk_txt_name(stem: str) -> str:
    return f"{stem}.sdk.txt"


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CorpusError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise CorpusError(f"sidecar is not a JSON object: {path}")
    return payload


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def decode_symbol(ch: str) -> int:
    if ch == ".":
        return 0
    idx = ALPHABET.find(ch)
    if idx < 0:
        raise CorpusError(f"invalid puzzle symbol {ch!r}")
    return idx + 1


def encode_symbol(value: int) -> str:
    if value == 0:
        return "."
    if value < 0 or value > len(ALPHABET):
        raise CorpusError(f"invalid puzzle value: {value}")
    return ALPHABET[value - 1]


def read_puzzle(path: Path) -> Puzzle:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines or not lines[0].startswith("#"):
        raise CorpusError(f"{path}: missing puzzle header")
    header = lines[0]
    try:
        size = int(header.split("size=")[1].split()[0])
        box = header.split("box=")[1].split()[0]
        box_width, box_height = [int(part) for part in box.split("x")]
    except Exception as exc:
        raise CorpusError(f"{path}: invalid puzzle header {header!r}") from exc
    body = lines[1:]
    if len(body) != size:
        raise CorpusError(f"{path}: expected {size} rows, got {len(body)}")
    cells: list[int] = []
    for row in body:
        if len(row) != size:
            raise CorpusError(f"{path}: expected row width {size}, got {len(row)}")
        cells.extend(decode_symbol(ch) for ch in row)
    return Puzzle(size=size, box_width=box_width, box_height=box_height, cells=cells)


def write_puzzle(path: Path, puzzle: Puzzle) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        "".join(encode_symbol(puzzle.cells[r * puzzle.size + c]) for c in range(puzzle.size))
        for r in range(puzzle.size)
    ]
    text = f"# size={puzzle.size} box={puzzle.box_width}x{puzzle.box_height}\n" + "\n".join(rows) + "\n"
    path.write_text(text, encoding="utf-8")


def stable_hash_string(data: str) -> str:
    value = 1469598103934665603
    for byte in data.encode("utf-8"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f"{value:x}"


def stable_hash_cells(cells: Iterable[int]) -> str:
    return stable_hash_string("".join(f"{value}," for value in cells))


def now_source_id(base: str, suffix: str) -> str:
    return f"{base}-{suffix}" if base else suffix


def collection_kind(path: Path, sidecar: dict[str, Any] | None = None) -> str:
    if sidecar is not None:
        kind = sidecar.get("provenance", {}).get("kind")
        if isinstance(kind, str):
            return kind
    parts = path.parts
    if parts and parts[0] == "base":
        return "base"
    if len(parts) >= 2 and parts[0] == "walks" and parts[1] == "variants":
        return "walk-variant"
    return "unknown"


def sidecar_size_label(payload: dict[str, Any]) -> str:
    size = payload.get("size")
    if isinstance(size, dict) and isinstance(size.get("order"), int):
        return f"{size['order']}x{size['order']}"
    if isinstance(size, int):
        return f"{size}x{size}"
    return "unknown"


def size_order(payload: dict[str, Any]) -> int:
    size = payload.get("size")
    if isinstance(size, dict) and isinstance(size.get("order"), int):
        return size["order"]
    if isinstance(size, int):
        return size
    return 0


def hardness_level(payload: dict[str, Any]) -> str:
    level = payload.get("hardness", {}).get("level")
    return level if isinstance(level, str) and level else "unknown"


def discover_instances(roots: list[Path], *, require_sidecar: bool = True) -> list[Instance]:
    instances: list[Instance] = []
    seen: set[Path] = set()
    for root in roots:
        root = root.resolve()
        if not root.exists():
            raise CorpusError(f"source root does not exist: {root}")
        files = [root] if root.is_file() else sorted(root.rglob("*.sdk.txt"))
        for txt in files:
            if not txt.name.endswith(".sdk.txt"):
                continue
            txt = txt.resolve()
            if txt in seen:
                continue
            seen.add(txt)
            sidecar = sidecar_for(txt)
            if require_sidecar and not sidecar.exists():
                raise CorpusError(f"missing sidecar for {txt}: {sidecar}")
            rel = txt.relative_to(root) if root.is_dir() else Path(txt.name)
            instances.append(Instance(txt=txt, sidecar=sidecar, source_root=root, rel=rel))
    return instances


def parse_csv_filter(values: list[str] | None) -> set[str] | None:
    if not values:
        return None
    out: set[str] = set()
    for value in values:
        out.update(part for part in value.split(",") if part)
    return out or None


def normalize_size_filter(values: list[str] | None) -> set[str] | None:
    raw = parse_csv_filter(values)
    if raw is None:
        return None
    out: set[str] = set()
    for value in raw:
        if value.endswith("x" + value.split("x")[0]):
            out.add(value)
        else:
            n = int(value)
            out.add(f"{n}x{n}")
    return out


def filtered_instances(args: argparse.Namespace) -> list[tuple[Instance, dict[str, Any]]]:
    out = matching_instances(args)
    if args.shuffle:
        rng = random.Random(args.seed)
        rng.shuffle(out)
    if args.limit is not None:
        out = out[: args.limit]
    return out


def matching_instances(args: argparse.Namespace) -> list[tuple[Instance, dict[str, Any]]]:
    sizes = normalize_size_filter(args.sizes)
    hardness = parse_csv_filter(args.hardness)
    kinds = parse_csv_filter(args.kinds)
    out: list[tuple[Instance, dict[str, Any]]] = []
    for inst in discover_instances(args.sources):
        payload = read_json(inst.sidecar)
        if sizes is not None and sidecar_size_label(payload) not in sizes:
            continue
        if hardness is not None and hardness_level(payload) not in hardness:
            continue
        if kinds is not None and collection_kind(inst.rel, payload) not in kinds:
            continue
        out.append((inst, payload))
    return out


def resolve_seed(value: str | int) -> int:
    if isinstance(value, int):
        return value
    if value == "time":
        return time.time_ns()
    try:
        return int(value)
    except ValueError as exc:
        raise CorpusError('--seed must be "time" or an integer') from exc


def selected_items(items: list[T], *, select: str, seed: int, limit: int | None = None) -> list[tuple[int, T]]:
    if select not in SELECT_CHOICES:
        raise CorpusError(f"unknown selection mode: {select}")
    if limit == 0:
        return []
    if select == "random-replacement":
        if not items:
            return []
        rng = random.Random(seed)
        count = len(items) if limit is None else limit
        return [(idx, rng.choice(items)) for idx in range(1, count + 1)]

    ordered = list(items)
    if select == "reverse":
        ordered.reverse()
    elif select == "random":
        rng = random.Random(seed)
        rng.shuffle(ordered)
    if limit is not None:
        ordered = ordered[:limit]
    return [(idx, item) for idx, item in enumerate(ordered, start=1)]


def ensure_output_path(path: Path, force: bool) -> None:
    if path.exists() and not force:
        raise CorpusError(f"destination exists; use --force to overwrite: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)


def output_rel_preserve(inst: Instance, suffix: str | None = None) -> Path:
    base = strip_sdk_txt_name(inst.rel)
    name = sdk_txt_name(f"{base}-{suffix}") if suffix else inst.rel.name
    return inst.rel.with_name(name)


def output_rel_chunked(index: int, size: int, chunk_size: int, suffix: str | None = None) -> Path:
    chunk = (index // chunk_size) + 1
    item = (index % chunk_size) + 1
    stem = f"puzzle-{item:06d}"
    if suffix:
        stem += f"-{suffix}"
    return Path(f"{size}x{size}") / f"chunk-{chunk:04d}" / sdk_txt_name(stem)


def update_copied_sidecar(payload: dict[str, Any], rel_txt: Path) -> dict[str, Any]:
    out = copy.deepcopy(payload)
    identity = out.setdefault("identity", {})
    if isinstance(identity, dict):
        identity["source_path"] = rel_txt.as_posix()
    return out


def generated_sidecar(
    *,
    rel_txt: Path,
    puzzle: Puzzle,
    source_payload: dict[str, Any],
    source_rel: str,
    provenance: dict[str, Any],
    hardness: dict[str, Any] | None = None,
    minimality: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_identity = source_payload.get("identity", {})
    source_id = source_payload.get("id")
    if not isinstance(source_id, str):
        source_id = source_identity.get("source_id", "")
    solution = source_payload.get("solution_grid")
    if not isinstance(solution, list) or len(solution) != puzzle.size * puzzle.size:
        solution = [0] * (puzzle.size * puzzle.size)
    solution_hash = stable_hash_cells(int(v) for v in solution)
    return {
        "schema_version": "1",
        "id": now_source_id(source_id, stable_hash_string(rel_txt.as_posix())[:12]),
        "identity": {
            "source_path": rel_txt.as_posix(),
            "source_id": source_id,
            "solution_hash": solution_hash,
        },
        "size": {
            "order": puzzle.size,
            "box_width": puzzle.box_width,
            "box_height": puzzle.box_height,
        },
        "clues_count": sum(1 for value in puzzle.cells if value),
        "solution_grid": solution,
        "hardness": copy.deepcopy(hardness) if hardness is not None else dict(GENERATED_HARDNESS),
        "minimality": copy.deepcopy(minimality)
        if minimality is not None
        else {
            "is_minimal": False,
            "status": "NOT_CHECKED",
        },
        "provenance": {
            **provenance,
            "source_instance": source_rel,
        },
    }


def cmd_stats(args: argparse.Namespace) -> int:
    instances = discover_instances(args.sources)
    by_root: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    by_size: Counter[str] = Counter()
    by_hardness: Counter[str] = Counter()
    by_minimality: Counter[str] = Counter()
    clue_counts: dict[str, list[int]] = defaultdict(list)
    missing_sidecars = 0
    for inst in instances:
        by_root[str(inst.source_root)] += 1
        if not inst.sidecar.exists():
            missing_sidecars += 1
            continue
        payload = read_json(inst.sidecar)
        size = sidecar_size_label(payload)
        by_size[size] += 1
        by_kind[collection_kind(inst.rel, payload)] += 1
        by_hardness[hardness_level(payload)] += 1
        minimality = payload.get("minimality", {}).get("status", "unknown")
        by_minimality[str(minimality)] += 1
        clues = payload.get("clues_count")
        if isinstance(clues, int):
            clue_counts[size].append(clues)
    clue_summary = {}
    for size, values in sorted(clue_counts.items()):
        clue_summary[size] = {
            "count": len(values),
            "min": min(values),
            "max": max(values),
            "mean": sum(values) / len(values),
        }
    payload = {
        "total_instances": len(instances),
        "missing_sidecars": missing_sidecars,
        "by_root": dict(sorted(by_root.items())),
        "by_kind": dict(sorted(by_kind.items())),
        "by_size": dict(sorted(by_size.items())),
        "by_hardness": dict(sorted(by_hardness.items())),
        "by_minimality_status": dict(sorted(by_minimality.items())),
        "clues": clue_summary,
    }
    if args.output:
        write_json(args.output, payload)
    print(json.dumps(payload, indent=2, ensure_ascii=True))
    return 0


def cmd_filter(args: argparse.Namespace) -> int:
    selected = filtered_instances(args)
    chunk_size = args.chunk_size or 1000
    output = args.output.resolve()
    plan: list[tuple[Instance, Path, dict[str, Any]]] = []
    for idx, (inst, payload) in enumerate(selected):
        if args.layout == "chunked":
            rel = output_rel_chunked(idx, size_order(payload), chunk_size)
        else:
            rel = output_rel_preserve(inst)
        plan.append((inst, rel, payload))
    if args.dry_run:
        print(json.dumps({"selected": len(plan), "output": str(output)}, indent=2))
        return 0
    for inst, rel, payload in plan:
        dest_txt = output / rel
        dest_json = sidecar_for(dest_txt)
        ensure_output_path(dest_txt, args.force)
        ensure_output_path(dest_json, args.force)
        shutil.copyfile(inst.txt, dest_txt)
        write_json(dest_json, update_copied_sidecar(payload, rel))
    print(json.dumps({"written_instances": len(plan), "output": str(output)}, indent=2))
    return 0


def infer_corpus_root(path: Path) -> Path | None:
    parts = path.resolve().parts
    for i in range(len(parts) - 1):
        if parts[i] == "walks" and i + 1 < len(parts) and parts[i + 1] == "variants":
            return Path(*parts[:i])
    return None


def corpus_relative(path: Path, corpus_root: Path) -> str:
    return path.resolve().relative_to(corpus_root.resolve()).as_posix()


def puzzle_with_hints(parent: Puzzle, hints: list[dict[str, Any]], count: int) -> Puzzle:
    cells = list(parent.cells)
    for hint in hints[:count]:
        idx = hint.get("cell_index")
        value = hint.get("value")
        if not isinstance(idx, int) or not isinstance(value, int):
            raise CorpusError(f"invalid transition hint: {hint!r}")
        if idx < 0 or idx >= len(cells):
            raise CorpusError(f"hint cell_index out of bounds: {hint!r}")
        cells[idx] = value
    return Puzzle(parent.size, parent.box_width, parent.box_height, cells)


def cmd_interpolate_walks(args: argparse.Namespace) -> int:
    sources = discover_instances(args.sources)
    seed = resolve_seed(args.seed)
    replacement_draws = args.limit if args.limit is not None else None
    selected_sources = selected_items(
        sources,
        select=args.select,
        seed=seed,
        limit=replacement_draws if args.select == "random-replacement" else None,
    )
    corpus_root = args.corpus_root.resolve() if args.corpus_root else None
    if corpus_root is None and sources:
        corpus_root = infer_corpus_root(sources[0].txt)
    if corpus_root is None:
        raise CorpusError("--corpus-root is required when it cannot be inferred from walks/variants paths")
    output = args.output.resolve()
    written = 0
    planned = 0
    for selection_index, inst in selected_sources:
        if args.limit is not None and planned >= args.limit:
            break
        payload = read_json(inst.sidecar)
        walk = payload.get("provenance", {}).get("walk", {})
        hints = walk.get("transition_hints")
        if not isinstance(hints, list) or len(hints) <= 1:
            continue
        parent_rel = walk.get("parent_variant_relative_path")
        if parent_rel is None:
            source_rel = walk.get("source_relative_path")
            if not isinstance(source_rel, str):
                raise CorpusError(f"{inst.sidecar}: missing source_relative_path")
            parent_txt = corpus_root / "base" / source_rel
        elif isinstance(parent_rel, str):
            parent_txt = corpus_root / parent_rel
        else:
            raise CorpusError(f"{inst.sidecar}: invalid parent_variant_relative_path")
        parent = read_puzzle(parent_txt)
        source_payload = read_json(sidecar_for(parent_txt)) if sidecar_for(parent_txt).exists() else payload
        max_count = len(hints) if args.include_final else len(hints) - 1
        for count in range(1, max_count + 1):
            if args.limit is not None and planned >= args.limit:
                break
            suffix = f"fill-{count:04d}-of-{len(hints):04d}"
            if args.select == "random-replacement":
                suffix = f"pick-{selection_index:04d}-{suffix}"
            try:
                source_rel_path = Path(corpus_relative(inst.txt, corpus_root))
            except ValueError:
                source_rel_path = inst.rel
            rel = source_rel_path.with_name(sdk_txt_name(f"{strip_sdk_txt_name(source_rel_path)}-{suffix}"))
            dest_txt = output / rel
            dest_json = sidecar_for(dest_txt)
            planned += 1
            if args.dry_run:
                continue
            puzzle = puzzle_with_hints(parent, hints, count)
            ensure_output_path(dest_txt, args.force)
            ensure_output_path(dest_json, args.force)
            write_puzzle(dest_txt, puzzle)
            provenance = {
                "kind": "walk-intermediate",
                "source_variant_relative_path": corpus_relative(inst.txt, corpus_root),
                "parent_variant_relative_path": parent_rel,
                "transition_index": walk.get("transition_index"),
                "walk_index": walk.get("walk_index"),
                "from": walk.get("from"),
                "to": walk.get("to"),
                "applied_hint_count": count,
                "total_hint_count": len(hints),
                "added_hints": hints[:count],
                "selection": {
                    "mode": args.select,
                    "seed": seed,
                    "index": selection_index,
                },
            }
            write_json(
                dest_json,
                generated_sidecar(
                    rel_txt=rel,
                    puzzle=puzzle,
                    source_payload=source_payload,
                    source_rel=corpus_relative(inst.txt, corpus_root),
                    provenance=provenance,
                    minimality={"is_minimal": False, "status": "DESTROYED_BY_ADDED_HINT"},
                ),
            )
            written += 1
    print(
        json.dumps(
            {
                "planned_instances": planned,
                "written_instances": written,
                "output": str(output),
                "select": args.select,
                "seed": seed,
            },
            indent=2,
        )
    )
    return 0


def random_symmetry(size: int, box_width: int, box_height: int, rng: random.Random) -> tuple[list[int], list[int], list[int]]:
    values = list(range(size + 1))
    permuted = list(range(1, size + 1))
    rng.shuffle(permuted)
    for old, new in zip(range(1, size + 1), permuted):
        values[old] = new

    row_groups = list(range(size // box_height))
    col_groups = list(range(size // box_width))
    rng.shuffle(row_groups)
    rng.shuffle(col_groups)

    rows: list[int] = []
    for group in row_groups:
        inner = list(range(group * box_height, (group + 1) * box_height))
        rng.shuffle(inner)
        rows.extend(inner)

    cols: list[int] = []
    for group in col_groups:
        inner = list(range(group * box_width, (group + 1) * box_width))
        rng.shuffle(inner)
        cols.extend(inner)

    return values, rows, cols


def apply_symmetry(puzzle: Puzzle, value_map: list[int], rows: list[int], cols: list[int]) -> Puzzle:
    cells = [0] * len(puzzle.cells)
    for new_r, old_r in enumerate(rows):
        for new_c, old_c in enumerate(cols):
            old_value = puzzle.cells[old_r * puzzle.size + old_c]
            cells[new_r * puzzle.size + new_c] = value_map[old_value] if old_value else 0
    return Puzzle(puzzle.size, puzzle.box_width, puzzle.box_height, cells)


def transform_solution(payload: dict[str, Any], puzzle: Puzzle, value_map: list[int], rows: list[int], cols: list[int]) -> list[int]:
    solution = payload.get("solution_grid")
    if not isinstance(solution, list) or len(solution) != puzzle.size * puzzle.size:
        return []
    transformed = apply_symmetry(Puzzle(puzzle.size, puzzle.box_width, puzzle.box_height, [int(v) for v in solution]), value_map, rows, cols)
    return transformed.cells


def cmd_symmetry_variants(args: argparse.Namespace) -> int:
    matches = matching_instances(args)
    seed = resolve_seed(args.seed)
    if getattr(args, "shuffle", False) and args.select == "in-order":
        args.select = "random"
    selected = selected_items(matches, select=args.select, seed=seed, limit=args.limit)
    rng = random.Random(seed)
    output = args.output.resolve()
    chunk_size = args.chunk_size or 1000
    planned = len(selected) * args.count_per_puzzle
    written = 0
    for selection_index, (inst, payload) in selected:
        puzzle = read_puzzle(inst.txt)
        for variant_idx in range(1, args.count_per_puzzle + 1):
            value_map, rows, cols = random_symmetry(puzzle.size, puzzle.box_width, puzzle.box_height, rng)
            transformed = apply_symmetry(puzzle, value_map, rows, cols)
            suffix = f"sym-{variant_idx:04d}"
            if args.select == "random-replacement":
                suffix = f"pick-{selection_index:04d}-{suffix}"
            if args.layout == "chunked":
                rel = output_rel_chunked(written, puzzle.size, chunk_size)
            else:
                rel = output_rel_preserve(inst, suffix)
            dest_txt = output / rel
            dest_json = sidecar_for(dest_txt)
            if args.dry_run:
                continue
            ensure_output_path(dest_txt, args.force)
            ensure_output_path(dest_json, args.force)
            write_puzzle(dest_txt, transformed)
            transformed_solution = transform_solution(payload, puzzle, value_map, rows, cols)
            source_payload = copy.deepcopy(payload)
            if transformed_solution:
                source_payload["solution_grid"] = transformed_solution
            provenance = {
                "kind": "symmetry-variant",
                "source_instance": inst.rel.as_posix(),
                "variant_index": variant_idx,
                "value_map": value_map[1:],
                "rows": rows,
                "cols": cols,
                "selection": {
                    "mode": args.select,
                    "seed": seed,
                    "index": selection_index,
                },
            }
            source_minimality = payload.get("minimality")
            write_json(
                dest_json,
                generated_sidecar(
                    rel_txt=rel,
                    puzzle=transformed,
                    source_payload=source_payload,
                    source_rel=inst.rel.as_posix(),
                    provenance=provenance,
                    minimality=source_minimality if isinstance(source_minimality, dict) else None,
                ),
            )
            written += 1
    print(
        json.dumps(
            {
                "planned_instances": planned,
                "written_instances": written,
                "output": str(output),
                "select": args.select,
                "seed": seed,
            },
            indent=2,
        )
    )
    return 0


def add_filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--sizes", nargs="+", help="Sizes such as 9, 16, or 9x9; comma-separated values are accepted.")
    parser.add_argument("--hardness", nargs="+", help="Hardness buckets to include; comma-separated values are accepted.")
    parser.add_argument("--kinds", nargs="+", help="Provenance kinds to include, e.g. base or walk-variant.")


def add_filter_selection_args(parser: argparse.ArgumentParser) -> None:
    add_filter_args(parser)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--shuffle", action="store_true")
    parser.add_argument("--seed", type=int, default=1)


def add_source_selection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--select", choices=SELECT_CHOICES, default="in-order")
    parser.add_argument("--seed", default="time", help='Random seed; use "time" or an integer.')


def add_output_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--layout", choices=["preserve", "chunked"], default="preserve")
    parser.add_argument("--chunk-size", type=int)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    stats = sub.add_parser("stats", help="Summarize one or more instance folders.")
    stats.add_argument("sources", nargs="+", type=Path)
    stats.add_argument("--output", type=Path)
    stats.set_defaults(func=cmd_stats)

    filt = sub.add_parser("filter", help="Copy a selected subset into a new folder.")
    add_filter_selection_args(filt)
    add_output_args(filt)
    filt.set_defaults(func=cmd_filter)

    interp = sub.add_parser("interpolate-walks", help="Create intermediate instances inside multi-hint walk transitions.")
    interp.add_argument("sources", nargs="+", type=Path)
    interp.add_argument("--output", required=True, type=Path)
    interp.add_argument("--corpus-root", type=Path)
    interp.add_argument("--include-final", action="store_true")
    interp.add_argument("--limit", type=int)
    add_source_selection_args(interp)
    interp.add_argument("--force", action="store_true")
    interp.add_argument("--dry-run", action="store_true")
    interp.set_defaults(func=cmd_interpolate_walks)

    sym = sub.add_parser("symmetry-variants", help="Create random Sudoku-symmetry variants.")
    add_filter_args(sym)
    sym.add_argument("--limit", type=int)
    add_source_selection_args(sym)
    sym.add_argument("--shuffle", action="store_true", help=argparse.SUPPRESS)
    add_output_args(sym)
    sym.add_argument("--count-per-puzzle", type=int, default=1)
    sym.set_defaults(func=cmd_symmetry_variants)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if getattr(args, "limit", None) is not None and args.limit < 0:
            raise CorpusError("--limit must be non-negative")
        if getattr(args, "chunk_size", None) is not None and args.chunk_size <= 0:
            raise CorpusError("--chunk-size must be positive")
        if getattr(args, "count_per_puzzle", 1) <= 0:
            raise CorpusError("--count-per-puzzle must be positive")
        return args.func(args)
    except CorpusError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
