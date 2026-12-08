#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""query_graph.py — 在图谱上执行真实查询，结果连同证据一起返回。

支持的查询（`类型:参数`）：
    neighbors:<词>        邻居子图（按关系类型分组，带证据）
    compare:<A>,<B>       两个对象之间的关系、共同邻居、各自条件与数值
    path:<A>..<B>         最短路径，逐边给证据
    evidence:<edge_id>    单条边的原文短引与偏移
    align:<词>            跨篇对齐情况：概念、两篇实例、合并理由、判为不同的记录
    undetermined          无法确定的关系（端点未落地 / 证据不足）
    ask:<自由问题>        关键词检索 + 命中节点之间的边
    stats                 图谱概览
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque

import kg_core as K


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _nodes(graph):
    return {n["node_id"]: n for n in graph["nodes"]}


def _concepts(graph):
    return {c["concept_id"]: c for c in graph["concepts"]}


def resolve(graph, term):
    """把用户写的词落到节点上：id → 标签精确 → 标签包含 → 概念别名包含。"""
    term = (term or "").strip()
    if not term:
        return []
    ids = []
    nodes = _nodes(graph)
    if term in nodes:
        return [term]
    if term in _concepts(graph):
        return [n["node_id"] for n in graph["nodes"] if n.get("concept_id") == term]
    low = K.norm_surface(term)
    key = K.norm_key(term)
    exact, partial = [], []
    for n in graph["nodes"]:
        lab = K.norm_surface(n["label"])
        if lab == low:
            exact.append(n["node_id"])
        elif low and low in lab:
            partial.append(n["node_id"])
    if not exact:
        for c in graph["concepts"]:
            if K.norm_key(c["canonical_name"]) == key or key in [K.norm_key(a) for a in c["aliases"]]:
                exact.extend(n["node_id"] for n in graph["nodes"] if n.get("concept_id") == c["concept_id"])
        if not exact:
            for c in graph["concepts"]:
                if key and key in K.norm_key(c["canonical_name"]):
                    exact.extend(n["node_id"] for n in graph["nodes"] if n.get("concept_id") == c["concept_id"])
    got = exact or partial
    # 同一概念只保留每个来源一个实例，避免把同义节点重复列出
    seen, out = set(), []
    for nid in got:
        n = nodes[nid]
        k = (n["source_id"], n.get("concept_id") or nid)
        if k in seen:
            continue
        seen.add(k)
        out.append(nid)
    return out[:8]


def _edges_of(graph, nid):
    return [e for e in graph["edges"] if e["subject"] == nid or e["object"] == nid]


def _label(graph, nid):
    n = _nodes(graph).get(nid)
    if n:
        return n["label"]
    c = _concepts(graph).get(nid)
    return ("[概念] " + c["canonical_name"]) if c else nid


def _ev(edge, limit=1):
    out = []
    for ev in (edge.get("evidence") or [])[:limit]:
        out.append({"source_id": ev["source_id"], "paragraph_id": ev["paragraph_id"],
                    "char_start": ev.get("char_start"), "char_end": ev.get("char_end"),
                    "quote": ev["quote"], "section": (ev.get("locator") or {}).get("section")})
    return out


def _edge_brief(graph, e):
    return {
        "edge_id": e["edge_id"], "type": e["type"],
        "subject": _label(graph, e["subject"]), "object": _label(graph, e["object"]),
        "conditions": e.get("conditions") or [],
        "assertion": e.get("assertion"),
        "evidence": _ev(e, 1),
    }


def q_neighbors(graph, term):
    ids = resolve(graph, term)
    if not ids:
        return {"query": "neighbors:%s" % term, "resolved": False, "answer": "图谱中没有匹配的节点",
                "nodes": [], "edges": [], "evidence": [], "undetermined": []}
    nodes, edges, ev = [], [], []
    for nid in ids:
        nodes.append({"node_id": nid, "type": _nodes(graph)[nid]["type"],
                      "label": _label(graph, nid),
                      "concept_id": _nodes(graph)[nid].get("concept_id")})
        for e in _edges_of(graph, nid):
            if e["type"] == "instance_of":
                continue
            edges.append(_edge_brief(graph, e))
            ev.extend(_ev(e, 1))
    by_type = {}
    for e in edges:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    return {"query": "neighbors:%s" % term, "resolved": True,
            "answer": "命中 %d 个节点、%d 条边（%s）" % (
                len(nodes), len(edges), "，".join("%s %d" % (k, v) for k, v in sorted(by_type.items())) or "无"),
            "nodes": nodes, "edges": edges, "evidence": ev[:12],
            "undetermined": []}


def q_compare(graph, a, b):
    ia, ib = resolve(graph, a), resolve(graph, b)
    if not ia or not ib:
        return {"query": "compare:%s,%s" % (a, b), "resolved": False,
                "answer": "至少一侧没有匹配节点（A=%d, B=%d）" % (len(ia), len(ib)),
                "nodes": [], "edges": [], "evidence": [], "undetermined": []}
    na, nb = _nodes(graph), _nodes(graph)
    direct = [e for e in graph["edges"]
              if (e["subject"] in ia and e["object"] in ib) or (e["subject"] in ib and e["object"] in ia)]
    neigh_a = {e["object"] if e["subject"] in ia else e["subject"] for e in graph["edges"] if e["subject"] in ia or e["object"] in ia}
    neigh_b = {e["object"] if e["subject"] in ib else e["subject"] for e in graph["edges"] if e["subject"] in ib or e["object"] in ib}
    shared = [n for n in (neigh_a & neigh_b) if n in na]
    facts = []
    for nid in ia + ib:
        n = na[nid]
        facts.append({"node": n["label"], "source_id": n["source_id"], "type": n["type"],
                      "attributes": {k: v for k, v in (n.get("attributes") or {}).items() if k != "surfaces"},
                      "evidence": [{"quote": e["quote"], "paragraph_id": e["paragraph_id"],
                                    "section": (e.get("locator") or {}).get("section")}
                                   for e in (n.get("evidence") or [])[:1]]})
    und = [u for u in graph.get("undetermined") or []
           if K.norm_surface(a) in K.norm_surface(u.get("sentence", "")) or
              K.norm_surface(b) in K.norm_surface(u.get("sentence", ""))]
    return {"query": "compare:%s,%s" % (a, b), "resolved": True,
            "answer": "直接关系 %d 条，共同邻居 %d 个" % (len(direct), len(shared)),
            "nodes": [{"node_id": n, "label": na[n]["label"], "source_id": na[n]["source_id"],
                       "type": na[n]["type"]} for n in ia + ib],
            "edges": [_edge_brief(graph, e) for e in direct],
            "shared_neighbors": [{"node_id": n, "label": na[n]["label"],
                                  "type": na[n]["type"], "source_id": na[n]["source_id"]} for n in shared[:8]],
            "facts": facts,
            "evidence": [x for f in facts for x in f["evidence"]][:10],
            "undetermined": und[:5]}


def q_path(graph, a, b):
    ia, ib = resolve(graph, a), resolve(graph, b)
    if not ia or not ib:
        return {"query": "path:%s..%s" % (a, b), "resolved": False,
                "answer": "端点没有落到节点上", "edges": [], "nodes": [], "evidence": [],
                "undetermined": []}
    adj = {}
    for e in graph["edges"]:
        if e["type"] == "instance_of":
            continue
        adj.setdefault(e["subject"], []).append((e["object"], e))
        adj.setdefault(e["object"], []).append((e["subject"], e))
    src, dst = ia[0], None
    prev = {src: (None, None)}
    dq = deque([src])
    targets = set(ib)
    while dq:
        cur = dq.popleft()
        if cur in targets:
            dst = cur
            break
        for nxt, e in adj.get(cur, []):
            if nxt not in prev:
                prev[nxt] = (cur, e)
                dq.append(nxt)
    if dst is None:
        return {"query": "path:%s..%s" % (a, b), "resolved": False,
                "answer": "两节点之间没有连通路径（说明图谱没有把共现当成关系）",
                "edges": [], "nodes": [], "evidence": [], "undetermined": []}
    chain, node_chain = [], []
    cur = dst
    while prev[cur][0] is not None:
        p, e = prev[cur]
        chain.append(e)
        node_chain.append(cur)
        cur = p
    node_chain.append(cur)
    chain.reverse()
    node_chain.reverse()
    return {"query": "path:%s..%s" % (a, b), "resolved": True,
            "answer": "最短路径 %d 跳" % len(chain),
            "nodes": [{"node_id": n, "label": _label(graph, n)} for n in node_chain],
            "edges": [_edge_brief(graph, e) for e in chain],
            "path_text": " → ".join(_label(graph, n) for n in node_chain),
            "evidence": [x for e in chain for x in _ev(e, 1)][:10],
            "undetermined": []}


def q_evidence(graph, eid):
    for e in graph["edges"]:
        if e["edge_id"] == eid:
            return {"query": "evidence:%s" % eid, "resolved": True,
                    "answer": "%s(%s → %s)" % (e["type"], _label(graph, e["subject"]),
                                               _label(graph, e["object"])),
                    "edges": [_edge_brief(graph, e)], "nodes": [], "evidence": _ev(e, 3),
                    "undetermined": []}
    return {"query": "evidence:%s" % eid, "resolved": False, "answer": "没有这条边",
            "edges": [], "nodes": [], "evidence": [], "undetermined": []}


def q_align(graph, term):
    key = K.norm_key(term)
    cs = [c for c in graph["concepts"]
          if K.norm_key(c["canonical_name"]) == key or key in [K.norm_key(a) for a in c["aliases"]]]
    if not cs:
        return {"query": "align:%s" % term, "resolved": False, "answer": "没有该概念",
                "edges": [], "nodes": [], "evidence": [], "undetermined": []}
    c = cs[0]
    insts = [n for n in graph["nodes"] if n.get("concept_id") == c["concept_id"]]
    related = [m for m in graph["merges"]
               if m.get("concept_id") == c["concept_id"] or c["concept_id"] in (m.get("pair") or [])]
    return {"query": "align:%s" % term, "resolved": True,
            "answer": "概念「%s」出现在 %d 篇，实例 %d 个；对齐记录 %d 条" % (
                c["canonical_name"], len(c["sources"]), len(insts), len(related)),
            "concept": {"concept_id": c["concept_id"], "canonical_name": c["canonical_name"],
                        "aliases": c["aliases"], "sources": c["sources"],
                        "align_status": c["align_status"]},
            "instances": [{"node_id": n["node_id"], "source_id": n["source_id"],
                           "label": n["label"], "evidence": _ev(n, 1)} for n in insts],
            "merges": related,
            "nodes": [{"node_id": n["node_id"], "label": n["label"]} for n in insts],
            "edges": [], "evidence": [x for n in insts for x in _ev(n, 1)][:6],
            "undetermined": []}


def q_undetermined(graph):
    und = graph.get("undetermined") or []
    by_kind = {}
    for u in und:
        by_kind[u["kind"]] = by_kind.get(u["kind"], 0) + 1
    return {"query": "undetermined", "resolved": True,
            "answer": "共 %d 条无法确定的关系候选（%s）" % (
                len(und), "，".join("%s %d" % (k, v) for k, v in by_kind.items()) or "无"),
            "items": und[:20], "edges": [], "nodes": [], "evidence": [], "undetermined": und[:20]}


def q_ask(graph, text):
    toks = [t for t in K.norm_surface(text).split() if len(t) > 2]
    scored = []
    for n in graph["nodes"]:
        lab = K.norm_surface(n["label"])
        s = sum(1 for t in toks if t in lab)
        if s:
            scored.append((s, n))
    scored.sort(key=lambda x: (-x[0], x[1]["type"]))
    hits = [n for _, n in scored[:5]]
    ids = {n["node_id"] for n in hits}
    edges = [e for e in graph["edges"] if e["subject"] in ids and e["object"] in ids
             and e["type"] != "instance_of"]
    return {"query": "ask:%s" % text, "resolved": bool(hits),
            "answer": "命中 %d 个节点、%d 条它们之间的边" % (len(hits), len(edges)),
            "nodes": [{"node_id": n["node_id"], "label": n["label"], "type": n["type"],
                       "source_id": n["source_id"]} for n in hits],
            "edges": [_edge_brief(graph, e) for e in edges],
            "evidence": [x for n in hits for x in _ev(n, 1)][:6],
            "undetermined": []}


def q_stats(graph):
    s = graph.get("stats") or {}
    return {"query": "stats", "resolved": True,
            "answer": "%d 篇 / %d 段 / %d 概念 / %d 节点 / %d 边（断言 %d）" % (
                s.get("sources", 0), s.get("paragraphs", 0), s.get("concepts", 0),
                s.get("nodes", 0), s.get("edges", 0), s.get("asserted_edges", 0)),
            "stats": s, "nodes": [], "edges": [], "evidence": [], "undetermined": []}


DISPATCH = {
    "neighbors": q_neighbors,
    "compare": lambda g, a: q_compare(g, *([x.strip() for x in a.split(",")] + [""])[:2]),
    "path": lambda g, a: q_path(g, *([x.strip() for x in a.split("..", 1)] + [""])[:2]),
    "evidence": q_evidence,
    "align": q_align,
    "undetermined": lambda g, a: q_undetermined(g),
    "ask": q_ask,
    "stats": lambda g, a: q_stats(g),
}


def run_query(graph, spec):
    spec = spec.strip()
    if spec in ("stats", "undetermined"):
        return q_stats(graph) if spec == "stats" else q_undetermined(graph)
    if ":" in spec:
        kind, arg = spec.split(":", 1)
    else:
        kind, arg = "ask", spec
    fn = DISPATCH.get(kind.strip().lower())
    if not fn:
        return {"query": spec, "resolved": False, "answer": "不支持的查询类型：%s" % kind,
                "edges": [], "nodes": [], "evidence": [], "undetermined": []}
    try:
        return fn(graph, arg.strip())
    except Exception as exc:                                  # 查询不应拖垮整条管线
        return {"query": spec, "resolved": False, "answer": "查询执行失败：%s" % exc,
                "edges": [], "nodes": [], "evidence": [], "undetermined": []}


def to_markdown(results, title="查询记录"):
    lines = ["# %s" % title, "",
             "每条查询都带原文短引与段落定位；查不到就写查不到。", ""]
    for i, r in enumerate(results, 1):
        lines.append("## Q%d `%s`" % (i, r["query"]))
        lines.append("")
        lines.append("- 结论：%s" % r.get("answer", ""))
        if r.get("path_text"):
            lines.append("- 路径：%s" % r["path_text"])
        if r.get("concept"):
            c = r["concept"]
            lines.append("- 概念：%s（别名：%s；来源：%s；状态：%s）" % (
                c["canonical_name"], "、".join(c["aliases"]), "、".join(c["sources"]), c["align_status"]))
        for e in (r.get("edges") or [])[:8]:
            lines.append("- 边 `%s`：%s —%s→ %s%s" % (
                e["edge_id"], e["subject"], e["type"], e["object"],
                ("；条件：" + "，".join(c["value"] for c in e["conditions"])) if e.get("conditions") else ""))
            a = e.get("assertion") or {}
            lines.append("  - 归因：%s（%s）" % (a.get("attribution", "?"), a.get("basis", "")))
            for ev in e.get("evidence") or []:
                lines.append("  - 证据：`%s` %s（%s）" % (ev["source_id"], ev["paragraph_id"], ev["quote"][:180]))
        for f in (r.get("facts") or [])[:4]:
            lines.append("- 对象：%s（%s）%s" % (f["node"], f["source_id"],
                                                ("；数值：" + json.dumps(f["attributes"].get("values"), ensure_ascii=False))
                                                if f["attributes"].get("values") else ""))
        for n in (r.get("instances") or [])[:4]:
            lines.append("- 实例：%s（%s）%s" % (n["label"], n["source_id"],
                                              ("：" + n["evidence"][0]["quote"][:140]) if n["evidence"] else ""))
        for m in (r.get("merges") or [])[:3]:
            lines.append("- 对齐：%s → %s" % (m["decision"], m["rationale"]))
        for u in (r.get("undetermined") or [])[:3]:
            if isinstance(u, dict) and u.get("reason"):
                lines.append("- 未定：%s（%s）" % (u["reason"], (u.get("cue") or "")[:40]))
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="在文献图谱上执行查询")
    ap.add_argument("graph")
    ap.add_argument("--q", action="append", default=[], help="查询，如 neighbors:eLNP")
    ap.add_argument("--md", default=None, help="把结果写成 Markdown")
    ap.add_argument("--json", default=None, help="把结果写成 JSON")
    args = ap.parse_args()
    g = load(args.graph)
    specs = args.q or ["stats", "undetermined"]
    results = [run_query(g, s) for s in specs]
    for r in results:
        print("%-40s %s" % (r["query"], r.get("answer")))
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(to_markdown(results))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
