"""Zootaxa 版式渲染（文本式检索表）。

版式参数取自 2023-Wu-Xenanastatus.pdf（Zootaxa 5374）实测：
    正文字体 Times New Roman 9 pt，行距固定 11 pt
    编号顶格，正文缩进 28 pt（悬挂），Tab 停在 28 pt
    对偶标记 "-"（半角连字符）+ Tab
    点线：点间距 9 pt（点宽 2.25 pt）
    终止名右端齐版心，属种粗斜体、命名人粗正体
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import ImageFont

from .build import Couplet, Group, Key, Lead, walk
from .model import Project, Taxon

import os
import sys

# Times New Roman 的等宽度量。找不到就退回制表位点线（不需要量宽）。
_FONT_NAMES = {
    "regular": ["Times New Roman.ttf", "times.ttf", "LiberationSerif-Regular.ttf", "Tinos-Regular.ttf"],
    "bold": ["Times New Roman Bold.ttf", "timesbd.ttf", "LiberationSerif-Bold.ttf", "Tinos-Bold.ttf"],
    "italic": ["Times New Roman Italic.ttf", "timesi.ttf", "LiberationSerif-Italic.ttf", "Tinos-Italic.ttf"],
    "bolditalic": [
        "Times New Roman Bold Italic.ttf",
        "timesbi.ttf",
        "LiberationSerif-BoldItalic.ttf",
        "Tinos-BoldItalic.ttf",
    ],
}


def _font_dirs() -> list[str]:
    dirs: list[str] = []
    if sys.platform == "darwin":
        dirs.append("/System/Library/Fonts/Supplemental")
        dirs.append("/Library/Fonts")
    elif sys.platform.startswith("win"):
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(os.path.join(windir, "Fonts"))
        dirs.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"))
    else:
        dirs += [
            "/usr/share/fonts/truetype/liberation",
            "/usr/share/fonts/truetype/msttcorefonts",
            "/usr/share/fonts/TTF",
            os.path.expanduser("~/.local/share/fonts"),
        ]
    return [d for d in dirs if d and os.path.isdir(d)]


def _resolve_fonts() -> dict[str, str]:
    out: dict[str, str] = {}
    dirs = _font_dirs()
    for style, names in _FONT_NAMES.items():
        for name in names:
            for d in dirs:
                path = os.path.join(d, name)
                if os.path.exists(path):
                    out[style] = path
                    break
            if style in out:
                break
    return out


FONT_FILES = _resolve_fonts()
FONTS_OK = len(FONT_FILES) == 4
MEASURE_PX = 400
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

TOKEN = re.compile(r"(\*\*.+?\*\*|\*[^*]+?\*)")


def rich(text: str) -> list[tuple[str, str]]:
    """把 *斜体* / **粗体** 标记拆成 (文本, 样式) 片段。"""
    out: list[tuple[str, str]] = []
    for part in TOKEN.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append((part[2:-2], "bold"))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append((part[1:-1], "italic"))
        else:
            out.append((part, "regular"))
    return out


CJK = re.compile(
    r"[\u2e80-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]"
)


def _raw_width(s: str, style: str, size: float) -> float:
    if not s:
        return 0.0
    key = (style, MEASURE_PX)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_FILES[style], MEASURE_PX)
    return _font_cache[key].getlength(s) * size / MEASURE_PX


def text_width(s: str, style: str, size: float) -> float:
    """Times 里没有中日韩字形，直接量会偏窄；全角字按 1 em 计。"""
    if not s:
        return 0.0
    total = 0.0
    buf = ""
    for ch in s:
        if CJK.match(ch):
            if buf:
                total += _raw_width(buf, style, size)
                buf = ""
            total += size * 1.03  # 略放宽：宁可点线短一点，也不能让行尾挤到换行
        else:
            buf += ch
    if buf:
        total += _raw_width(buf, style, size)
    return total


class ZootaxaRenderer:
    def __init__(self, project: Project, key: Key):
        cfg = project.config
        self.project = project
        self.key = key
        self.body_size = float(cfg.get("body_size", 9))
        self.line = float(cfg.get("line_spacing", 11))
        self.indent = float(cfg.get("indent", 28))
        self.title_size = float(cfg.get("title_size", 11))
        self.pitch = float(cfg.get("dot_pitch", 9))
        self.safety = float(cfg.get("dot_safety", 3.0))
        self.leader = cfg.get("leader", "spaced")  # spaced | tab | none
        self.warning = ""
        if self.leader == "spaced" and not FONTS_OK:
            self.leader = "tab"
            self.warning = "没找到 Times New Roman 字体文件，已改用制表位点线；观感会略密。"
        self.period = bool(cfg.get("numbering", {}).get("period", True))
        self.alt = cfg.get("numbering", {}).get("alternative", "-")
        self.abbrev = bool(cfg.get("terminal", {}).get("abbreviate_genus", False))
        self.author_in_key = bool(cfg.get("terminal", {}).get("author", True))
        self.text_width = 0.0

    # ---------- 基础 ----------
    def _run(self, p, text: str, style: str = "regular", size: float | None = None, spacing_twips: int | None = None):
        run = p.add_run(text)
        run.font.name = "Times New Roman"
        run.font.size = Pt(size or self.body_size)
        run.bold = style in ("bold", "bolditalic")
        run.italic = style in ("italic", "bolditalic")
        if spacing_twips:
            rPr = run._element.get_or_add_rPr()
            el = rPr.makeelement(qn("w:spacing"), {qn("w:val"): str(spacing_twips)})
            anchor = rPr.find(qn("w:sz"))
            if anchor is not None:
                anchor.addprevious(el)
            else:
                rPr.append(el)
        return run

    def _width(self, chunks: list[tuple[str, str]], size: float | None = None) -> float:
        return sum(text_width(t, s, size or self.body_size) for t, s in chunks)

    def _group(self, group: Group) -> list[tuple[str, str]]:
        chunks: list[tuple[str, str]] = []
        for i, taxon in enumerate(group.taxa):
            if i:
                chunks.append(("; ", "regular"))
            chunks.extend(self._terminal(taxon))
        return chunks

    def _terminal(self, taxon: Taxon) -> list[tuple[str, str]]:
        name = taxon.name
        if self.abbrev and taxon.rank == "species" and " " in name:
            genus, rest = name.split(" ", 1)
            name = f"{genus[0]}. {rest}"
        chunks = [(name, "bolditalic")]
        if self.author_in_key and taxon.author:
            chunks.append((f" {taxon.author}", "bold"))
        return chunks

    # ---------- 主流程 ----------
    def render(self, path: str | Path) -> Path:
        doc = Document()
        sec = doc.sections[0]
        sec.page_width = Cm(21)
        sec.page_height = Cm(29.7)
        sec.left_margin = Cm(2)
        sec.right_margin = Cm(2)
        sec.top_margin = Cm(2.5)
        sec.bottom_margin = Cm(2.5)
        self.text_width = (sec.page_width - sec.left_margin - sec.right_margin) / 12700  # EMU → pt

        normal = doc.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(10.5)
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(0)

        if self.project.title:
            self._title(doc, self.project.title)

        for couplet in walk(self.key):
            for i, lead in enumerate(couplet.leads):
                prefix = f"{couplet.number}." if i == 0 else self.alt
                if not self.period and i == 0:
                    prefix = str(couplet.number)
                self._lead(doc, prefix, lead)

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(path))
        return path

    def _title(self, doc, title: str) -> None:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(12)
        pf.space_after = Pt(15)
        pf.line_spacing = Pt(self.line)
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        for chunk, style in rich(title):
            self._run(p, chunk, style, size=self.title_size)

    def _lead(self, doc, prefix: str, lead: Lead) -> None:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Pt(self.indent)
        pf.first_line_indent = Pt(-self.indent)
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = Pt(self.line)
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf.tab_stops.add_tab_stop(Pt(self.indent))

        self._run(p, prefix, size=self.body_size)
        self._run(p, "\t", size=self.body_size)

        body = rich(lead.text)
        if isinstance(lead.target, Taxon) and lead.target.show_dist and lead.target.distribution:
            body = body + [(f" ({lead.target.distribution})", "regular")]
        for chunk, style in body:
            self._run(p, chunk, style)

        if isinstance(lead.target, Taxon):
            target = self._terminal(lead.target)
        elif isinstance(lead.target, Group):
            target = self._group(lead.target)
        else:
            target = [(str(lead.target.number), "regular")]

        if self.leader == "tab":
            pf.tab_stops.add_tab_stop(Pt(self.text_width), WD_TAB_ALIGNMENT.RIGHT)
            p.add_run("\t")
        elif self.leader == "spaced":
            grp = lead.target if isinstance(lead.target, Group) else None
            self._leader(
                p,
                body,
                target,
                force_break=grp is not None,
                plain=grp is not None and len(grp.taxa) > 2,
            )

        for chunk, style in target:
            self._run(p, chunk, style)

    # ---------- 点线排版 ----------
    def _tokens(self, chunks: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """断行单位：西文按词，中日韩逐字（汉字之间本来就可以断行）。"""
        toks: list[tuple[str, str]] = []
        for text, style in chunks:
            buf = ""
            for ch in text:
                if ch == " ":
                    if buf:
                        toks.append((buf, style))
                        buf = ""
                    toks.append((" ", "regular"))
                elif CJK.match(ch):
                    if buf:
                        toks.append((buf, style))
                        buf = ""
                    toks.append((ch, style))
                else:
                    buf += ch
            if buf:
                toks.append((buf, style))
        return toks

    def _wrap_last_line(self, chunks: list[tuple[str, str]]) -> float:
        """按版心宽度贪心断行，返回末行已占宽度。"""
        avail = self.text_width - self.indent
        line = 0.0
        for tok, style in self._tokens(chunks):
            w = text_width(tok, style, self.body_size)
            if line > 0 and line + w > avail:
                line = 0.0 if tok == " " else w
            else:
                line += w
        return min(line, avail)

    def _emit_dots(self, p, length: float) -> None:
        dot_w = text_width(".", "regular", self.body_size)
        if length <= 2 * dot_w:
            return
        n = max(1, int(round(length / self.pitch)))
        pitch = length / n
        self._run(p, "." * n, spacing_twips=int(round((pitch - dot_w) * 20)))

    def _leader(
        self,
        p,
        body: list[tuple[str, str]],
        target: list[tuple[str, str]],
        force_break: bool = False,
        plain: bool = False,
    ) -> None:
        avail = self.text_width - self.indent
        space = text_width(" ", "regular", self.body_size)
        tgt_w = self._width(target)
        last = self._wrap_last_line(body)
        fill = avail - last - tgt_w - 2 * space - self.safety

        if fill >= 2 * self.pitch and not force_break:
            self._run(p, " ")
            self._emit_dots(p, fill)
            self._run(p, " ")
            return

        # 末行容不下终止名：当前行用点填满，另起一行
        rest = avail - last - self.safety
        if rest > 3:
            self._emit_dots(p, rest)
        self._run(p, "\n")
        if plain:
            return
        if tgt_w + 2 * space <= avail:
            self._emit_dots(p, avail - tgt_w - 2 * space - self.safety)
            self._run(p, " ")
        # 名称本身比一行还宽（一整组未分开的种）：直接排，让它自然折行
