"""新建空白工程。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

DEFAULT_CONFIG = {
    "title": "",
    "slug": "",
    "style": "zootaxa",
    "body_size": 9,
    "line_spacing": 11,
    "indent": 28,
    "title_size": 11,
    "dot_pitch": 9,
    "dot_safety": 2.0,
    "leader": "spaced",
    "ordering": "size",
    "numbering": {"period": True, "alternative": "-"},
    "terminal": {"abbreviate_genus": False, "author": True},
    "merges": {},
}


def create(path: str | Path, title: str = "", slug: str | None = None) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)

    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["title"] = title or p.name
    cfg["slug"] = slug or p.name
    (p / "project.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with (p / "taxa.csv").open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["taxon_id", "name", "author", "rank", "distribution", "show_dist"])

    with (p / "characters.csv").open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["char_id", "char_name", "state_code", "state_text"])

    with (p / "splits.csv").open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["split_id", "context", "subset", "lead_subset", "lead_rest"])

    with (p / "matrix.csv").open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["taxon"])

    return p
