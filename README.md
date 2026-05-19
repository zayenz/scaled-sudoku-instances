# Scaled Sudoku Instances

This repository contains Sudoku instances in sizes `6x6`, `9x9`, `16x16`, `25x25`, and `36x36`.
Each instance is a `.sdk.txt` puzzle file with a matching `.sdk.json` sidecar.

There are two kinds of instances here:

- `base/`: unique-solution Sudoku puzzles. The `6x6`, `9x9`, `16x16`, and `25x25` bases are minimal: removing any one given destroys uniqueness. The `36x36` bases are not minimal.
- `walks/variants/`: easier versions of base puzzles. A variant is made by adding givens to a base puzzle, usually one transition at a time.

The walk variants are organized by propagation hardness.
The scale follows the Sudoku modelling hierarchy from Helmut Simonis, "Sudoku as a Constraint Problem," ModRef 2005, DOI: [10.1007/11564751_2](https://doi.org/10.1007/11564751_2).
In this repository, a lower bucket means that a weaker propagation setup is already enough to solve the puzzle without search.

## Layout

```text
base/
  6x6/chunk-0001/puzzle-000001.sdk.txt
  6x6/chunk-0001/puzzle-000001.sdk.json
  9x9/chunk-0001/puzzle-000001.sdk.txt
  9x9/chunk-0001/puzzle-000001.sdk.json
  ...

walks/variants/
  9x9/chunk-0001/puzzle-000001.sdk/
    walk-0001/step-0001-ValBS.sdk.txt
    walk-0001/step-0001-ValBS.sdk.json
    walk-0001/step-0002-Val.sdk.txt
    walk-0001/step-0002-Val.sdk.json
  ...
```

The base sidecar is also the index for walks starting at that puzzle.
If a base puzzle has walk variants, its `provenance.walk.transitions` entries point to the variant files.

## Counts

Base instances:

| Size | Instances | Minimal |
| --- | ---: | --- |
| `6x6` | 10,000 | yes |
| `9x9` | 10,000 | yes |
| `16x16` | 10,000 | yes |
| `25x25` | 1,000 | yes |
| `36x36` | 1,000 | no |
| Total | 32,000 | |

Walk variants:

| Size | Instances |
| --- | ---: |
| `6x6` | 49,515 |
| `9x9` | 92,456 |
| `16x16` | 167,026 |
| `25x25` | 46,079 |
| `36x36` | 47,125 |
| Total | 402,201 |

Total instances: 434,201.

## Hardness Names

These names appear in the sidecars:

| Name | Meaning |
| --- | --- |
| `Val` | Value-propagation Sudoku model; the weakest solving bucket used here. |
| `ValBS` | `Val` with bounds shaving. |
| `ValDS` | `Val` with domain shaving. |
| `ValChan` | `Val` with channeling constraints. |
| `Bnd` | Bounds-propagation Sudoku model. |
| `BndBS` | `Bnd` with bounds shaving. |
| `BndDS` | `Bnd` with domain shaving. |
| `BndChan` | `Bnd` with channeling constraints. |
| `Dom` | Domain-propagation Sudoku model. |
| `DomBS` | `Dom` with bounds shaving. |
| `DomDS` | `Dom` with domain shaving. |
| `UNSOLVED` | None of the recorded propagation buckets solved the puzzle without search. |
| `INVALID` | Reserved for malformed or unclassifiable sidecars; not expected in this published corpus. |

The names are ordered roughly from weaker propagation to stronger propagation.
A walk from `BndBS` to `ValBS`, for example, has added enough givens that a weaker bucket now solves the puzzle.

Shaving, also sometimes named singleton-arc-consistency, is the process of making a check on a value by assigning it, and seeing if propagation alone leads to a failure, in which case that value can be removed.
Bounds shaving does this only on bounds of variables, while domain shaving tests all the values in the domains.

## Validation

Run the corpus validation script before publishing changes:

```bash
python3 scripts/validate_corpus.py
```

## Utilities

The corpus utility script can summarize folders, copy selected subsets, create
intermediate walk instances, and create random symmetry variants:

```bash
./scripts/corpus_tools.py stats base/9x9
./scripts/corpus_tools.py filter base/9x9 --limit 100 --output sample-9x9
./scripts/corpus_tools.py interpolate-walks walks/variants/16x16 --select random --seed 123 --limit 1000 --output filled-walks
./scripts/corpus_tools.py symmetry-variants base/9x9 --select random-replacement --limit 100 --count-per-puzzle 3 --seed 123 --output symmetric-9x9
```

Generated walk-intermediate and symmetry-derived instances are marked
`UNCLASSIFIED`, because both transformations can change the recorded hardness.
Symmetry-derived instances keep the source minimality. Walk-intermediate
instances are marked non-minimal, since they add hints.
For generated variants, `--select` controls source traversal:
`in-order` (default), `reverse`, `random`, or `random-replacement`. `--seed`
defaults to `time`; pass an integer for reproducible random selection and
symmetry generation.

## Puzzle Example

`base/9x9/chunk-0001/puzzle-000001.sdk.txt`:

```text
# size=9 box=3x3
3..98.5..
.8.67...9
.........
.3.......
....5..2.
......413
65..2.8..
4..1.....
8..5..94.
```

The first line gives the grid size and box shape. Empty cells are written as `.`.

## Sidecar Example

`base/9x9/chunk-0001/puzzle-000001.sdk.json`:

```json
{
  "schema_version": "1",
  "id": "chunk-0001-1",
  "identity": {
    "source_path": "base/9x9/chunk-0001/puzzle-000001.sdk.txt",
    "source_id": "chunk-0001-1",
    "solution_hash": "76abe393d346026e"
  },
  "size": {
    "order": 9,
    "box_width": 3,
    "box_height": 3
  },
  "clues_count": 24,
  "solution_grid": [
    3, 2, 7, 9, 8, 1, 5, 6, 4,
    1, 8, 4, 6, 7, 5, 2, 3, 9,
    5, 9, 6, 2, 4, 3, 1, 8, 7,
    2, 3, 8, 7, 1, 4, 6, 9, 5,
    9, 4, 1, 3, 5, 6, 7, 2, 8,
    7, 6, 5, 8, 9, 2, 4, 1, 3,
    6, 5, 3, 4, 2, 9, 8, 7, 1,
    4, 7, 9, 1, 6, 8, 3, 5, 2,
    8, 1, 2, 5, 3, 7, 9, 4, 6
  ],
  "hardness": {
    "level": "ValBS",
    "scheme": "propagation-primary"
  },
  "minimality": {
    "is_minimal": true,
    "status": "ACHIEVED"
  },
  "provenance": {
    "kind": "base",
    "walk": {
      "source_relative_path": "9x9/chunk-0001/puzzle-000001.sdk.txt",
      "start_hardness": "BndBS",
      "walk_count": 5,
      "transitions": [
        {
          "walk_index": 1,
          "transition_index": 1,
          "from": "BndBS",
          "to": "ValBS",
          "variant_relative_path": "walks/variants/9x9/chunk-0001/puzzle-000001.sdk/walk-0001/step-0001-ValBS.sdk.txt"
        },
        {
          "walk_index": 1,
          "transition_index": 2,
          "from": "ValBS",
          "to": "Val",
          "variant_relative_path": "walks/variants/9x9/chunk-0001/puzzle-000001.sdk/walk-0001/step-0002-Val.sdk.txt"
        }
      ]
    }
  }
}
```

The real file contains all transitions for this source puzzle. The snippet above shows the first two.

## Variant Example

The first variant in the walk adds one given at row 5, column 4:

`walks/variants/9x9/chunk-0001/puzzle-000001.sdk/walk-0001/step-0001-ValBS.sdk.txt`

```text
# size=9 box=3x3
3..98.5..
.8.67...9
.........
.3.......
...35..2.
......413
65..2.8..
4..1.....
8..5..94.
```

Its sidecar records the transition:

```json
{
  "provenance": {
    "kind": "walk-variant",
    "walk": {
      "walk_index": 1,
      "transition_index": 1,
      "from": "BndBS",
      "to": "ValBS",
      "transition_hints": [
        {"cell_index": 39, "row": 5, "col": 4, "value": 3}
      ],
      "added_hints": [
        {"cell_index": 39, "row": 5, "col": 4, "value": 3}
      ]
    }
  }
}
```

## License

The repository contents are available under the MIT License. See `LICENSE`.
