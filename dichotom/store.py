"""工程文件的回写。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .model import Project


def save(proj: Project) -> Path:
    path = proj.path
    (path / "project.json").write_text(
        json.dumps(proj.config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    with (path / "taxa.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["taxon_id", "name", "author", "rank", "distribution", "show_dist"])
        for t in proj.taxa:
            w.writerow([t.id, t.name, t.author, t.rank, t.distribution, "1" if t.show_dist else "0"])

    with (path / "characters.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["char_id", "char_name", "state_code", "state_text"])
        for c in proj.characters:
            for s in c.states:
                w.writerow([c.id, c.name, s.code, s.text])

    with (path / "splits.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["split_id", "context", "subset", "lead_subset", "lead_rest"])
        for sp in proj.splits:
            w.writerow([sp.id, "|".join(sp.context), "|".join(sp.subset), sp.lead_subset, sp.lead_rest])

    with (path / "matrix.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["taxon"] + [c.id for c in proj.characters])
        for t in proj.taxa:
            w.writerow([t.id] + [proj.cell(t.id, c.id) for c in proj.characters])

    return path
