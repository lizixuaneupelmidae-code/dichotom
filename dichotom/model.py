"""数据模型与工程文件读写。

工程目录结构：
    project.json     版式与标题配置
    taxa.csv         taxon_id,name,author,rank
    characters.csv   char_id,char_name,state_code,state_text   （行序 = 优先级）
    matrix.csv       首列 taxon，其后每列一个 char_id
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

UNKNOWN = "?"
MULTI_SEP = "/"


@dataclass
class State:
    code: str
    text: str


@dataclass
class Character:
    id: str
    name: str
    states: list[State] = field(default_factory=list)

    def state(self, code: str) -> State | None:
        for s in self.states:
            if s.code == code:
                return s
        return None

    def text_of(self, code: str) -> str:
        s = self.state(code)
        return s.text if s else code

    @property
    def codes(self) -> list[str]:
        return [s.code for s in self.states]


@dataclass
class Split:
    """手工分组：在一组种内部，把其中一部分先分出来。只在这一组里生效。"""

    id: str
    context: list[str]  # 这条规则适用的种（全部在这组里时才触发）
    subset: list[str]  # 要单独拎出来的那几种
    lead_subset: str
    lead_rest: str


@dataclass
class Taxon:
    id: str
    name: str
    author: str = ""
    rank: str = "genus"
    distribution: str = ""  # 分布，如 India、China (Guangdong)
    show_dist: bool = False  # 是否把它排进检索表条目

    @property
    def label(self) -> str:
        return f"{self.name} {self.author}".strip()


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for i, row in enumerate(rows, start=2):
        if None in row:
            raise ValueError(
                f"{path.name} 第 {i} 行多了字段：字段里含逗号但没有用双引号包起来。"
                f"请把整段文字放进引号，或用 Excel 另存为 CSV。"
            )
    return rows


@dataclass
class Project:
    path: Path
    config: dict
    taxa: list[Taxon]
    characters: list[Character]
    matrix: dict[str, dict[str, str]]
    splits: list[Split] = field(default_factory=list)

    # ---- 便捷访问 ----
    @property
    def title(self) -> str:
        return self.config.get("title", "")

    def cell(self, taxon_id: str, char_id: str) -> str:
        return (self.matrix.get(taxon_id, {}).get(char_id) or "").strip()

    def codes_of(self, taxon_id: str, char_id: str) -> list[str]:
        raw = self.cell(taxon_id, char_id)
        if raw in ("", UNKNOWN):
            return []
        return [c.strip() for c in raw.split(MULTI_SEP) if c.strip()]

    def char(self, char_id: str) -> Character | None:
        for c in self.characters:
            if c.id == char_id:
                return c
        return None

    # ---- 载入 ----
    @classmethod
    def load(cls, path: str | Path) -> "Project":
        path = Path(path)
        if path.is_file():
            path = path.parent
        cfg_path = path / "project.json"
        config = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        config.setdefault("title", "")
        config.setdefault("style", "zootaxa")

        taxa = [
            Taxon(
                id=r["taxon_id"].strip(),
                name=r["name"].strip(),
                author=(r.get("author") or "").strip(),
                rank=(r.get("rank") or "genus").strip(),
                distribution=(r.get("distribution") or "").strip(),
                show_dist=(r.get("show_dist") or "").strip() in ("1", "true", "TRUE", "yes", "y", "是"),
            )
            for r in _read_csv(path / "taxa.csv")
            if r.get("taxon_id")
        ]

        characters: list[Character] = []
        index: dict[str, Character] = {}
        for r in _read_csv(path / "characters.csv"):
            cid = r["char_id"].strip()
            if cid not in index:
                ch = Character(id=cid, name=r["char_name"].strip())
                index[cid] = ch
                characters.append(ch)
            index[cid].states.append(State(code=r["state_code"].strip(), text=r["state_text"].strip()))

        matrix: dict[str, dict[str, str]] = {}
        with (path / "matrix.csv").open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            char_ids = [h.strip() for h in header[1:]]
            for row in reader:
                if not row or not row[0].strip():
                    continue
                matrix[row[0].strip()] = {
                    cid: (row[i + 1].strip() if i + 1 < len(row) else "")
                    for i, cid in enumerate(char_ids)
                }

        splits: list[Split] = []
        split_path = path / "splits.csv"
        if split_path.exists():
            for r in _read_csv(split_path):
                splits.append(
                    Split(
                        id=(r.get("split_id") or "").strip(),
                        context=[x for x in (r.get("context") or "").split("|") if x],
                        subset=[x for x in (r.get("subset") or "").split("|") if x],
                        lead_subset=(r.get("lead_subset") or "").strip(),
                        lead_rest=(r.get("lead_rest") or "").strip(),
                    )
                )

        return cls(path=path, config=config, taxa=taxa, characters=characters, matrix=matrix, splits=splits)
