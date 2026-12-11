"""命令行入口。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .build import BuildError, Couplet, Group, build_key, walk
from .docx_out import ZootaxaRenderer
from .model import Project, Taxon
from .validate import check


def _text_key(proj: Project, key) -> str:
    lines = [proj.title, ""]
    for c in walk(key):
        for i, lead in enumerate(c.leads):
            prefix = f"{c.number}." if i == 0 else proj.config.get("numbering", {}).get("alternative", "-")
            text = lead.text
            if isinstance(lead.target, Taxon) and lead.target.show_dist and lead.target.distribution:
                text = f"{text} ({lead.target.distribution})"
            if isinstance(lead.target, Taxon):
                name = lead.target.label
            elif isinstance(lead.target, Group):
                name = "[" + "; ".join(t.label for t in lead.target.taxa) + "]"
            else:
                name = str(lead.target.number)
            lines.append(f"{prefix:<4}{text} …… {name}")
        lines.append("")
    return "\n".join(lines)


def cmd_check(args) -> int:
    proj = Project.load(args.project)
    issues = check(proj)
    if not issues:
        print("矩阵检查通过。")
    for level in ("错误", "警告", "提示"):
        for it in [i for i in issues if i.level == level]:
            print(f"[{level}] {it.where}: {it.message}")
    return 1 if any(i.level == "错误" for i in issues) else 0


def cmd_build(args) -> int:
    proj = Project.load(args.project)
    issues = check(proj)
    for it in issues:
        if it.level == "错误":
            print(f"[错误] {it.where}: {it.message}")

    try:
        key = build_key(proj)
    except BuildError as exc:
        print(f"构建失败：{exc}")
        return 1

    for g in key.unresolved:
        print(f"[未分开] {'; '.join(t.label for t in g.taxa)}：现有性状下完全一致，已并成一组挂在末端")
    for t in key.excluded:
        print(f"[未纳入] {t.name}：没有任何有效状态")
    for group, cid, reason in key.skipped:
        print(f"[跳过] {reason} → 在 {group} 上跳过性状 {cid}")

    out_dir = Path(args.out) if args.out else proj.path / "输出"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = proj.config.get("slug") or proj.path.name

    renderer = ZootaxaRenderer(proj, key)
    docx_path = renderer.render(out_dir / f"{stem}.docx")
    if renderer.warning:
        print(f"[提示] {renderer.warning}")
    txt_path = out_dir / f"{stem}.md"
    txt_path.write_text(_text_key(proj, key), encoding="utf-8")

    print(f"检索表：{len(key.couplets)} 个对偶，{len(proj.taxa)} 个分类单元")
    print(f"输出：{docx_path}")
    print(f"输出：{txt_path}")
    return 0


def cmd_new(args) -> int:
    from .scaffold import create

    path = create(args.path, title=args.title, slug=args.slug)
    print(f"已创建工程：{path}")
    if args.open:
        from .server import serve

        serve(path, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_ui(args) -> int:
    from .server import serve

    serve(args.project, port=args.port, open_browser=not args.no_browser)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="dichotom", description="特征矩阵 → Zootaxa 检索表")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("build", help="生成 Word 检索表")
    p1.add_argument("project")
    p1.add_argument("--out")
    p1.set_defaults(func=cmd_build)

    p2 = sub.add_parser("check", help="检查矩阵")
    p2.add_argument("project")
    p2.set_defaults(func=cmd_check)

    p4 = sub.add_parser("new", help="新建空白工程")
    p4.add_argument("path")
    p4.add_argument("--title", default="")
    p4.add_argument("--slug", default=None)
    p4.add_argument("--port", type=int, default=8765)
    p4.add_argument("--open", action="store_true", help="创建后立刻打开界面")
    p4.add_argument("--no-browser", action="store_true")
    p4.set_defaults(func=cmd_new)

    p3 = sub.add_parser("ui", help="打开表格界面")
    p3.add_argument("project")
    p3.add_argument("--port", type=int, default=8765)
    p3.add_argument("--no-browser", action="store_true")
    p3.set_defaults(func=cmd_ui)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
