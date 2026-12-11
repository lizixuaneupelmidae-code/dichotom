"""本地 Web 界面：可编辑矩阵 + 实时检索表预览。

    python3 run.py ui examples/dryinidae [--port 8765]
"""
from __future__ import annotations

import json
import re
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import store
from .build import BuildError, Couplet, Group, build_key
from .model import Character, Project, Split, State, Taxon
from .validate import check

WEB = Path(__file__).parent / "web"
LOCK = threading.Lock()
PROJ: Project | None = None

UNDO: list[dict] = []
REDO: list[dict] = []
MAX_UNDO = 80


def snapshot(proj: Project) -> dict:
    return {
        "taxa": [dict(t.__dict__) for t in proj.taxa],
        "characters": [
            {"id": c.id, "name": c.name, "states": [dict(s.__dict__) for s in c.states]} for c in proj.characters
        ],
        "matrix": {k: dict(v) for k, v in proj.matrix.items()},
        "splits": [
            {
                "id": sp.id,
                "context": list(sp.context),
                "subset": list(sp.subset),
                "lead_subset": sp.lead_subset,
                "lead_rest": sp.lead_rest,
            }
            for sp in proj.splits
        ],
        "config": json.loads(json.dumps(proj.config)),
    }


def restore(proj: Project, snap: dict) -> None:
    proj.taxa = [Taxon(**t) for t in snap["taxa"]]
    proj.characters = [
        Character(id=c["id"], name=c["name"], states=[State(**s) for s in c["states"]]) for c in snap["characters"]
    ]
    proj.matrix = {k: dict(v) for k, v in snap["matrix"].items()}
    proj.splits = [Split(**sp) for sp in snap["splits"]]
    proj.config = json.loads(json.dumps(snap["config"]))


def _runs(t) -> list[dict]:
    """学名斜体、命名人正体，前端按 run 渲染，别整段斜体。"""
    runs: list[dict] = []
    if isinstance(t, Taxon):
        runs.append({"t": t.name, "i": True})
        if t.author:
            runs.append({"t": " " + t.author, "i": False})
    elif isinstance(t, Group):
        for k, x in enumerate(t.taxa):
            if k:
                runs.append({"t": "; ", "i": False})
            runs.append({"t": x.name, "i": True})
            if x.author:
                runs.append({"t": " " + x.author, "i": False})
    return runs


def _dist(t) -> str:
    return f"({t.distribution})" if getattr(t, "show_dist", False) and t.distribution else ""


def _target(t) -> dict:
    """把 lead 的目标序列化成前端能直接画树的结构。"""
    if isinstance(t, Taxon):
        return {
            "kind": "taxon",
            "label": t.label,
            "runs": _runs(t),
            "dist": _dist(t),
            "names": [t.name],
            "ids": [t.id],
            "n": None,
            "char": None,
        }
    if isinstance(t, Group):
        return {
            "kind": "group",
            "label": t.label,
            "runs": _runs(t),
            "names": t.names,
            "ids": [x.id for x in t.taxa],
            "n": None,
            "char": None,
        }
    return {"kind": "couplet", "label": str(t.number), "runs": [], "names": [], "ids": [], "n": t.number, "char": t.char_id}


class _Empty(Exception):
    """空工程：没有分类单元或性状时不算错误。"""


# ---------------- 序列化 ----------------
def payload(proj: Project) -> dict:
    used: set[str] = set()
    usage: dict[str, int] = {}
    couplets: list[dict] = []
    key_obj = None
    error = None
    try:
        if not proj.taxa or not proj.characters:
            raise _Empty()
        key = build_key(proj)
        key_obj = key
        used = {c.char_id for c in key.couplets}
        for c in key.couplets:
            usage[c.char_id] = usage.get(c.char_id, 0) + 1
        taxa_of: dict[int, set[str]] = {}

        def walk(node, parent=None):
            got: set[str] = set()
            for lead in node.leads:
                t = lead.target
                if isinstance(t, Couplet):
                    got |= walk(t)
                elif isinstance(t, Taxon):
                    got.add(t.id)
                else:
                    got |= {x.id for x in t.taxa}
            taxa_of[node.number] = got
            return got

        walk(key.root)

        for c in key.couplets:
            couplets.append(
                {
                    "n": c.number,
                    "char": c.char_id,
                    "taxa": sorted(taxa_of.get(c.number, set())),
                    "manual": c.char_id.startswith("manual:"),
                    "split": c.char_id.split(":", 1)[1] if c.char_id.startswith("manual:") else None,
                    "leads": [
                        {"text": lead.text, "tag": lead.tag, "target": _target(lead.target)}
                        for lead in c.leads
                    ],
                }
            )
    except _Empty:
        pass
    except BuildError as exc:
        error = str(exc)

    issue_list = [i.__dict__ for i in check(proj)]
    if key_obj is not None:
        for g in key_obj.unresolved:
            issue_list.insert(
                0,
                {
                    "level": "错误",
                    "where": " · ".join(g.names),
                    "message": f"这 {len(g.taxa)} 个分类单元在现有性状下完全一致，检索表里只能并成一组挂在末端",
                },
            )
        for group, cid, why in key_obj.skipped:
            ch = proj.char(cid)
            issue_list.append(
                {"level": "提示", "where": ch.name if ch else cid, "message": f"{group}：{why}"}
            )
        for sp in key_obj.unused_splits:
            issue_list.append(
                {
                    "level": "警告",
                    "where": "手工分组 " + sp.id,
                    "message": "这条规则没有生效：它管的几个种已经被性状或别的分叉分开了，可以删掉",
                }
            )
        for t in key_obj.excluded:
            issue_list.append({"level": "提示", "where": t.name, "message": "还没有填任何状态，未进入检索表"})

    return {
        "title": proj.title,
        "path": str(proj.path),
        "config": proj.config,
        "taxa": [t.__dict__ for t in proj.taxa],
        "characters": [
            {
                "id": c.id,
                "name": c.name,
                "states": [s.__dict__ for s in c.states],
                "filled": sum(1 for t in proj.taxa if proj.codes_of(t.id, c.id)),
                "missing": [t.name for t in proj.taxa if not proj.codes_of(t.id, c.id)],
            }
            for c in proj.characters
        ],
        "matrix": proj.matrix,
        "couplets": couplets,
        "splits": [
            {
                "id": sp.id,
                "context": sp.context,
                "subset": sp.subset,
                "lead_subset": sp.lead_subset,
                "lead_rest": sp.lead_rest,
            }
            for sp in proj.splits
        ],
        "used": sorted(used),
        "usage": usage,
        "issues": issue_list,
        "unresolved": [g.names for g in key_obj.unresolved] if key_obj else [],
        "error": error,
        "saved": time.strftime("%H:%M:%S"),
        "can_undo": bool(UNDO),
        "can_redo": bool(REDO),
    }


# ---------------- 变更 ----------------
def _new_id(base: str, taken: set[str], prefix: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "", base.lower())[:14] or prefix
    if s[0].isdigit():
        s = prefix + s
    out, i = s, 2
    while out in taken:
        out = f"{s}{i}"
        i += 1
    return out


def _promote_split(proj: Project, sid: str) -> None:
    """把一条手工分叉提到"它所在那一组"的最前面，并把范围放宽到整组。

    效果：这一支从原来的位置升到本组第一问，其余各支顺次后移。
    """
    key = build_key(proj)
    taxa_of: dict[int, set[str]] = {}
    parent_of: dict[int, int] = {}

    def walk(node: Couplet, parent: int | None) -> set[str]:
        got: set[str] = set()
        for lead in node.leads:
            t = lead.target
            if isinstance(t, Couplet):
                parent_of[t.number] = node.number
                got |= walk(t, node.number)
            elif isinstance(t, Taxon):
                got.add(t.id)
            else:
                got |= {x.id for x in t.taxa}
        taxa_of[node.number] = got
        return got

    walk(key.root, None)
    target = next((c for c in key.couplets if c.char_id == f"manual:{sid}"), None)
    if target is None:
        raise ValueError("这条分叉现在没有生效；先让它在树里出现，再提")
    parent = parent_of.get(target.number)
    if parent is not None:
        sp = next((x for x in proj.splits if x.id == sid), None)
        if sp is None:
            raise ValueError("找不到这条分组")
        sp.context = list(taxa_of[parent])
    proj.splits.sort(key=lambda x: 0 if x.id == sid else 1)


def apply(proj: Project, op: str, d: dict) -> None:
    if op == "set_cell":
        proj.matrix.setdefault(d["taxon"], {})[d["char"]] = d.get("value", "")
        return

    if op == "add_taxon":
        name = (d.get("name") or "").strip() or "New genus"
        tid = _new_id(name, {t.id for t in proj.taxa}, "t")
        proj.taxa.append(Taxon(id=tid, name=name, author=(d.get("author") or "").strip(), rank=d.get("rank", "genus")))
        proj.matrix[tid] = {}
        return

    if op == "save_taxon":
        t = next((x for x in proj.taxa if x.id == d["id"]), None)
        if t is None:
            raise ValueError("找不到该分类单元")
        t.name = (d.get("name") or t.name).strip()
        t.author = (d.get("author") or "").strip()
        if "distribution" in d:
            t.distribution = (d.get("distribution") or "").strip()
        if "show_dist" in d:
            t.show_dist = bool(d.get("show_dist"))
        return

    if op == "del_taxon":
        proj.taxa = [t for t in proj.taxa if t.id != d["id"]]
        proj.matrix.pop(d["id"], None)
        return

    if op == "add_char":
        name = (d.get("name") or "").strip() or "New character"
        cid = _new_id(name, {c.id for c in proj.characters}, "c")
        proj.characters.append(Character(id=cid, name=name, states=[State("0", "State 1"), State("1", "State 2")]))
        return

    if op == "save_char":
        c = next((x for x in proj.characters if x.id == d["id"]), None)
        if c is None:
            raise ValueError("找不到该性状")
        c.name = (d.get("name") or c.name).strip()
        states = [State(str(s["code"]).strip(), (s.get("text") or "").strip()) for s in d.get("states", [])]
        if not states:
            raise ValueError("性状至少要有一个状态")
        kept = {s.code for s in states}
        c.states = states
        for row in proj.matrix.values():
            v = row.get(c.id, "")
            if v and v not in ("?",) and v.split("/")[0] not in kept:
                row[c.id] = ""
        return

    if op == "del_char":
        proj.characters = [c for c in proj.characters if c.id != d["id"]]
        for row in proj.matrix.values():
            row.pop(d["id"], None)
        return

    if op == "add_split":
        sid = _new_id("s", {sp.id for sp in proj.splits}, "s")
        proj.splits.append(
            Split(
                id=sid,
                context=list(d.get("context", [])),
                subset=list(d.get("subset", [])),
                lead_subset=(d.get("lead_subset") or "").strip(),
                lead_rest=(d.get("lead_rest") or "").strip(),
            )
        )
        return

    if op == "update_split":
        sp = next((x for x in proj.splits if x.id == d["id"]), None)
        if sp is None:
            raise ValueError("找不到这条分组规则")
        sp.context = list(d.get("context", sp.context))
        sp.subset = list(d.get("subset", sp.subset))
        sp.lead_subset = (d.get("lead_subset") or "").strip()
        sp.lead_rest = (d.get("lead_rest") or "").strip()
        return

    if op == "promote_split":
        _promote_split(proj, d["id"])
        return

    if op == "del_split":
        proj.splits = [x for x in proj.splits if x.id != d["id"]]
        return

    if op == "move_char":
        ids = [c.id for c in proj.characters]
        i = ids.index(d["id"])
        item = proj.characters.pop(i)
        proj.characters.insert(max(0, min(int(d["to"]), len(proj.characters))), item)
        return

    if op == "move_taxon":
        ids = [t.id for t in proj.taxa]
        i = ids.index(d["id"])
        item = proj.taxa.pop(i)
        proj.taxa.insert(max(0, min(int(d["to"]), len(proj.taxa))), item)
        return

    if op == "set_title":
        proj.config["title"] = (d.get("title") or "").strip()
        return

    raise ValueError(f"未知操作 {op}")


# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    server_version = "dichotom"

    def log_message(self, *args):  # 静音
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p == "/app.js":
            return self._send(200, (WEB / "app.js").read_bytes(), "application/javascript; charset=utf-8")
        if p == "/style.css":
            return self._send(200, (WEB / "style.css").read_bytes(), "text/css; charset=utf-8")
        if p == "/api/state":
            with LOCK:
                return self._json(payload(PROJ))
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        route = self.path.split("?")[0]
        if route in ("/api/undo", "/api/redo"):
            with LOCK:
                if route == "/api/undo" and UNDO:
                    REDO.append(snapshot(PROJ))
                    restore(PROJ, UNDO.pop())
                    store.save(PROJ)
                elif route == "/api/redo" and REDO:
                    UNDO.append(snapshot(PROJ))
                    restore(PROJ, REDO.pop())
                    store.save(PROJ)
                return self._json(payload(PROJ))
        if route == "/api/export":
            with LOCK:
                try:
                    from .docx_out import ZootaxaRenderer

                    key = build_key(PROJ)
                    out = PROJ.path / "输出"
                    stem = PROJ.config.get("slug") or PROJ.path.name
                    renderer = ZootaxaRenderer(PROJ, key)
                    path = renderer.render(out / f"{stem}.docx")
                    return self._json({"path": str(path), "warning": renderer.warning})
                except Exception as exc:  # noqa: BLE001
                    return self._json({"error": str(exc)})
        if route != "/api/mutate":
            return self._send(404, b"not found", "text/plain")
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        with LOCK:
            before = snapshot(PROJ)
            try:
                apply(PROJ, body.get("op", ""), body)
                store.save(PROJ)
                UNDO.append(before)
                if len(UNDO) > MAX_UNDO:
                    UNDO.pop(0)
                REDO.clear()
            except Exception as exc:  # noqa: BLE001
                data = payload(PROJ)
                data["error"] = str(exc)
                return self._json(data)
            return self._json(payload(PROJ))


def _free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 40):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("没有可用端口")


def serve(project: str | Path, port: int = 8765, open_browser: bool = True) -> None:
    global PROJ
    PROJ = Project.load(project)
    port = _free_port(port)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"检索表生成器 · {PROJ.title}")
    print(f"工程目录：{PROJ.path}")
    print(f"打开：{url}")
    if open_browser:
        threading.Thread(target=lambda: (time.sleep(0.6), webbrowser.open(url)), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
