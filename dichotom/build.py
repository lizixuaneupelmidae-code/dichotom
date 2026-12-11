"""矩阵 → 检索树。

规则：从第 1 列起向右扫，用第一列能把当前组切开（≥2 个非空子集）的性状分裂；
子组递归时从下一列继续。多状态性状自动展开成链式二分。

关键：如果一组里还有 ≥2 个分类单元、但剩下的性状都分不开，不丢弃、不硬塞，
把它整体保留为一个 Group 挂在分支末端 —— 检索表里会以「A; B」的形式出现，
提醒你这里还缺性状。丢弃会让检索表看起来已经完成，这是最危险的一种错。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import UNKNOWN, Character, Project, Split, Taxon

MERGE_SEP = " or "
PLACEHOLDER = "（待写）"
GROUP_SEP = "; "


class BuildError(Exception):
    def __init__(self, message: str, taxa: list[Taxon] | None = None):
        super().__init__(message)
        self.taxa = taxa or []


@dataclass
class Group:
    """未能进一步分开的一组分类单元。"""

    taxa: list[Taxon]

    @property
    def names(self) -> list[str]:
        return [t.name for t in self.taxa]

    @property
    def label(self) -> str:
        return GROUP_SEP.join(t.label for t in self.taxa)


@dataclass
class Lead:
    text: str
    target: "Couplet | Taxon | Group"
    states: list[str] = field(default_factory=list)
    tag: str = ""  # 手工分组时标记 "subset" / "rest"，便于回填文字


@dataclass
class Couplet:
    number: int = 0
    leads: list[Lead] = field(default_factory=list)
    char_id: str = ""


@dataclass
class Key:
    root: Couplet
    couplets: list[Couplet]
    skipped: list[tuple[str, str, str]]  # (组, char_id, 原因)
    excluded: list[Taxon] = field(default_factory=list)  # 无任何数据，未进入检索表
    unresolved: list[Group] = field(default_factory=list)  # 分不开，成组挂在末端
    unused_splits: list[Split] = field(default_factory=list)  # 没机会生效的手工分组


def _merge_text(ch: Character, codes: list[str], merges: dict) -> str:
    override = merges.get(ch.id, {}).get("|".join(codes))
    if override:
        return override
    return MERGE_SEP.join(ch.text_of(c) for c in codes)


def build_key(proj: Project) -> Key:
    chars = proj.characters
    couplets: list[Couplet] = []
    skipped: list[tuple[str, str, str]] = []
    unresolved: list[Group] = []

    used_splits: set[str] = set()

    def pick_split(group: list[Taxon]) -> Split | None:
        """这一组里有没有适用的手工分组规则。"""
        gids = {t.id for t in group}
        for sp in proj.splits:
            if sp.id in used_splits:
                continue
            ctx = set(sp.context)
            sub = set(sp.subset)
            if not sub or not sub <= gids:
                continue
            if not gids <= ctx:
                continue
            if not (gids - sub):
                continue
            return sp
        return None

    # 每个性状"填过多少个种" = 它的天然适用范围：填得越少 = 越专门针对某几个种
    scope_size = {
        c.id: sum(1 for t in proj.taxa if proj.codes_of(t.id, c.id)) for c in chars
    }
    mode = proj.config.get("priority", "scope")

    def best_character(group: list[Taxon], start: int):
        """在本组里，挑一个能切开它的性状。

        priority = "scope"（默认）：优先问适用范围最窄的那个 —— 你只在这几个种里
        填过的性状，说明它是专门为这几个种想出来的，就该在这几个种里先问。
        适用范围一样宽时，按列序。
        priority = "column"：严格按列序。
        """
        best = None
        for ci, ch in enumerate(chars):
            if mode == "column" and ci < start:
                continue
            buckets: dict[str, list[Taxon]] = {}
            unknown = 0
            for t in group:
                codes = proj.codes_of(t.id, ch.id)
                if not codes:
                    unknown += 1
                    continue
                buckets.setdefault(codes[0], []).append(t)
            if len(buckets) < 2:
                continue
            if unknown:
                skipped.append(
                    (f"{len(group)} 个分类单元", ch.id, f"{unknown} 个还没填（?），本层用不了它")
                )
                continue
            rank = (scope_size[ch.id], ci) if mode == "scope" else (ci, ci)
            if best is None or rank < best[0]:
                best = (rank, ci, ch, buckets)
        return best

    def make(group: list[Taxon], start: int):
        if len(group) == 1:
            return group[0]

        # 结构以谁为准：
        #   manual-first（默认）—— 树是你说了算的，手工分好的组先分，性状补空
        #   character-first —— 性状优先，手工分叉只在没有性状能分开时补位
        structure = proj.config.get("structure", "manual-first")
        sp = pick_split(group) if structure == "manual-first" else None
        if sp is not None:
            used_splits.add(sp.id)
            sub_ids = set(sp.subset)
            picked_taxa = [t for t in group if t.id in sub_ids]
            rest = [t for t in group if t.id not in sub_ids]
            node = Couplet(char_id=f"manual:{sp.id}")
            node.leads = [
                Lead(sp.lead_subset or PLACEHOLDER, make(picked_taxa, start), [], "subset"),
                Lead(sp.lead_rest or PLACEHOLDER, make(rest, start), [], "rest"),
            ]
            couplets.append(node)
            return node

        picked = best_character(group, start)
        if picked is not None:
            _, ci, ch, buckets = picked
            order = [c for c in ch.codes if c in buckets]
            order += [c for c in buckets if c not in order]
            node = Couplet(char_id=ch.id)
            node.leads = split(ch, order, buckets, ci)
            couplets.append(node)
            return node

        if structure == "character-first":
            sp2 = pick_split(group)
            if sp2 is not None:
                used_splits.add(sp2.id)
                sub_ids = set(sp2.subset)
                node = Couplet(char_id=f"manual:{sp2.id}")
                node.leads = [
                    Lead(sp2.lead_subset or PLACEHOLDER, make([t for t in group if t.id in sub_ids], start), [], "subset"),
                    Lead(sp2.lead_rest or PLACEHOLDER, make([t for t in group if t.id not in sub_ids], start), [], "rest"),
                ]
                couplets.append(node)
                return node

        g = Group(list(group))
        unresolved.append(g)
        return g

    def split(ch: Character, codes: list[str], buckets: dict[str, list[Taxon]], ci: int) -> list[Lead]:
        if len(codes) == 2:
            return [
                Lead(ch.text_of(codes[0]), make(buckets[codes[0]], ci + 1), [codes[0]]),
                Lead(ch.text_of(codes[1]), make(buckets[codes[1]], ci + 1), [codes[1]]),
            ]
        head, tail = codes[0], codes[1:]
        return [
            Lead(ch.text_of(head), make(buckets[head], ci + 1), [head]),
            Lead(_merge_text(ch, tail, proj.config.get("merges", {})), chain(ch, tail, buckets, ci), tail),
        ]

    def chain(ch: Character, codes: list[str], buckets: dict[str, list[Taxon]], ci: int):
        if len(codes) == 1:
            return make(buckets[codes[0]], ci + 1)
        node = Couplet(char_id=ch.id)
        node.leads = split(ch, codes, buckets, ci)
        couplets.append(node)
        return node

    usable: list[Taxon] = []
    excluded: list[Taxon] = []
    for t in proj.taxa:
        if any(proj.cell(t.id, c.id) not in ("", UNKNOWN) for c in chars):
            usable.append(t)
        else:
            excluded.append(t)

    if not usable:
        raise BuildError("没有任何分类单元填入了有效状态")

    root = make(usable, 0)
    if not isinstance(root, Couplet):
        root = Couplet(char_id="", leads=[])
        couplets.append(root)

    if proj.config.get("ordering", "size") == "size":
        _order_leads(couplets)

    _number(root)
    couplets.sort(key=lambda c: c.number)
    unused = [sp for sp in proj.splits if sp.id not in used_splits]
    return Key(
        root=root,
        couplets=couplets,
        skipped=skipped,
        excluded=excluded,
        unresolved=unresolved,
        unused_splits=unused,
    )


def _count(target) -> int:
    """一条支路通向多少个分类单元。"""
    if isinstance(target, Taxon):
        return 1
    if isinstance(target, Group):
        return len(target.taxa)
    return sum(_count(lead.target) for lead in target.leads)


def _order_leads(couplets: list[Couplet]) -> None:
    """同一个对偶里，物种少的那条放前面（Zootaxa 惯例：先支走异类，主线在下面继续）。"""
    for c in couplets:
        if len(c.leads) == 2:
            c.leads.sort(key=lambda l: _count(l.target))


def _number(node: Couplet, counter: int = 1) -> int:
    node.number = counter
    counter += 1
    for lead in node.leads:
        if isinstance(lead.target, Couplet):
            counter = _number(lead.target, counter)
    return counter


def walk(key: Key):
    for c in key.couplets:
        yield c
