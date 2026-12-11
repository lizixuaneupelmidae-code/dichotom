"""矩阵体检。"""
from __future__ import annotations

from dataclasses import dataclass

from .model import MULTI_SEP, UNKNOWN, Project


@dataclass
class Issue:
    level: str  # 错误 | 警告 | 提示
    where: str
    message: str


def check(proj: Project) -> list[Issue]:
    issues: list[Issue] = []
    taxa_ids = {t.id for t in proj.taxa}
    char_ids = [c.id for c in proj.characters]

    # 1. 矩阵里出现未定义的 taxon / 性状
    for tid in proj.matrix:
        if tid not in taxa_ids:
            issues.append(Issue("错误", tid, "matrix.csv 中的 taxon 未在 taxa.csv 中定义"))
    for cid in char_ids:
        pass

    # 2. 状态码未定义
    valid = {c.id: set(c.codes) for c in proj.characters}
    for tid, row in proj.matrix.items():
        for cid, val in row.items():
            if cid not in valid:
                issues.append(Issue("错误", f"{tid}/{cid}", "matrix.csv 中出现未定义的性状列"))
                continue
            if val in ("", UNKNOWN):
                continue
            for code in val.split(MULTI_SEP):
                if code.strip() not in valid[cid]:
                    issues.append(Issue("错误", f"{tid}/{cid}", f"状态码 {code!r} 未在 characters.csv 中定义"))

    # 3. 空行 / 空列
    for t in proj.taxa:
        row = proj.matrix.get(t.id, {})
        if not any((row.get(c) or "").strip() not in ("", UNKNOWN) for c in char_ids):
            issues.append(Issue("提示", t.name, "该分类单元还没有填任何状态，暂不进入检索表"))

    for c in proj.characters:
        values = {proj.cell(t.id, c.id) for t in proj.taxa}
        values.discard("")
        values.discard(UNKNOWN)
        if len(values) < 2:
            issues.append(Issue("提示", c.name, f"该性状在全部 taxon 中只有 {len(values)} 个状态，无区分力"))

    # 4. 未知与多态
    for t in proj.taxa:
        for c in proj.characters:
            raw = proj.cell(t.id, c.id)
            if raw == UNKNOWN:
                issues.append(Issue("警告", f"{t.name} / {c.name}", "状态未知（?），该性状在此分支上会被跳过"))
            elif MULTI_SEP in raw:
                issues.append(Issue("警告", f"{t.name} / {c.name}", f"多态（{raw}），检索表里只能择一"))

    # 5. 同一性状的状态文本重复
    for c in proj.characters:
        seen: dict[str, str] = {}
        for s in c.states:
            key = s.text.strip().lower()
            if key in seen:
                issues.append(Issue("错误", c.name, f"状态 {seen[key]} 与 {s.code} 的文本完全相同"))
            seen[key] = s.code

    # 6. 冗余列：某列对 taxon 的划分与更靠前某列完全一致
    def partition(cid: str) -> dict[str, frozenset[str]]:
        groups: dict[str, set[str]] = {}
        for t in proj.taxa:
            v = proj.cell(t.id, cid)
            if v in ("", UNKNOWN):
                return {}
            groups.setdefault(v, set()).add(t.id)
        return {k: frozenset(v) for k, v in groups.items()}

    parts = [partition(c.id) for c in proj.characters]
    for i in range(1, len(parts)):
        if not parts[i]:
            continue
        for j in range(i):
            if parts[j] and set(parts[j].values()) == set(parts[i].values()):
                issues.append(
                    Issue("提示", proj.characters[i].name, f"划分与第 {j + 1} 列（{proj.characters[j].name}）完全相同，可能是冗余列")
                )
                break

    return issues
