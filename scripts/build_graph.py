#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_graph.py — 从一批论文文本构建带证据的文献知识图谱。

用法：
    python scripts/build_graph.py --input <案例目录> --out <输出目录>
    python scripts/build_graph.py --input <新论文目录> --out <输出> --prev <旧 graph.json>

输入识别顺序（都支持，缺哪个就退到下一个）：
    corpus-manifest.json + primary/secondary-material.json  → 官方案例格式
    material.json                                            → 段落汇总索引
    *.xml / *.nxml                                           → JATS 全文
    *.txt / *.md                                             → 按空行切段

输出：
    graph.json  result.json  nodes.csv  edges.csv  triples.tsv
    graph.dot   graph.mmd    run.log    query-report.md/query-results.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

import kg_core as K
import query_graph as Q

DEFAULT_QUERIES = [
    "stats",
    "undetermined",
]


def write_csv(path, rows, fields):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def to_dot(graph, max_edges=140):
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    lines = ["digraph literature_kg {", '  rankdir=LR;', '  node [shape=box, fontsize=10];']
    used = set()
    n = 0
    for e in graph["edges"]:
        if e["type"] in ("instance_of", "aligned_with", "distinct_from"):
            continue
        if n >= max_edges:
            break
        n += 1
        for nid in (e["subject"], e["object"]):
            if nid in used:
                continue
            used.add(nid)
            nd = nodes[nid]
            lines.append('  "%s" [label="%s\\n(%s)"];' % (nid, nd["label"][:40].replace('"', "'"), nd["type"]))
        lines.append('  "%s" -> "%s" [label="%s"];' % (e["subject"], e["object"], e["type"]))
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_mermaid(graph, max_edges=60):
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    alias = {}
    lines = ["graph LR"]
    n = 0
    for e in graph["edges"]:
        if e["type"] in ("instance_of", "aligned_with", "distinct_from"):
            continue
        if n >= max_edges:
            break
        n += 1
        for nid in (e["subject"], e["object"]):
            if nid not in alias:
                alias[nid] = "N%d" % (len(alias) + 1)
                label = nodes[nid]["label"][:32].replace('"', "'")
                lines.append('  %s["%s<br/><i>%s</i>"]' % (alias[nid], label, nodes[nid]["type"]))
        lines.append("  %s -->|%s| %s" % (alias[e["subject"]], e["type"], alias[e["object"]]))
    return "\n".join(lines) + "\n"


def change_records(graph, prev_graph):
    if not prev_graph:
        return {"mode": "first_build", "kept": 0, "added": len(graph["nodes"]),
                "removed": 0, "id_reuse": "首次构建，全部节点为新分配编号"}
    prev_nodes = {n["node_id"]: n for n in prev_graph.get("nodes") or []}
    cur_nodes = {n["node_id"]: n for n in graph["nodes"]}
    kept = sorted(set(prev_nodes) & set(cur_nodes))
    added = sorted(set(cur_nodes) - set(prev_nodes))
    removed = sorted(set(prev_nodes) - set(cur_nodes))
    prev_edges = {e["edge_id"] for e in prev_graph.get("edges") or []}
    new_edges = [e for e in graph["edges"] if e["edge_id"] not in prev_edges]
    changed_attrs = []
    for nid in kept[:200]:
        a = prev_nodes[nid].get("attributes") or {}
        b = cur_nodes[nid].get("attributes") or {}
        if a.get("surfaces") != b.get("surfaces") or \
                json.dumps(a.get("values"), ensure_ascii=False) != json.dumps(b.get("values"), ensure_ascii=False):
            changed_attrs.append({"node_id": nid, "label": cur_nodes[nid]["label"],
                                  "before": a.get("surfaces"), "after": b.get("surfaces"),
                                  "values_before": a.get("values"), "values_after": b.get("values")})
    return {
        "mode": "incremental",
        "prev_graph": prev_graph.get("graph_id"),
        "kept": len(kept), "added": len(added), "removed": len(removed),
        "added_nodes": [{"node_id": n, "label": cur_nodes[n]["label"],
                         "source_id": cur_nodes[n]["source_id"]} for n in added[:40]],
        "removed_nodes": removed[:20],
        "new_edges": len(new_edges),
        "attribute_changes": changed_attrs[:20],
        "id_reuse": "已存在节点沿用原 node_id（按 source_id + concept_id 匹配），新节点按内容哈希追加",
    }


def main():
    ap = argparse.ArgumentParser(description="构建带证据的文献知识图谱")
    ap.add_argument("--input", required=True, help="案例目录或 material.json")
    ap.add_argument("--out", default="output", help="输出目录")
    ap.add_argument("--prev", default=None, help="上一版 graph.json（增量更新）")
    ap.add_argument("--case-id", default=None)
    ap.add_argument("--queries", default=None, help="查询清单（每行一个，或 JSON 数组）")
    args = ap.parse_args()

    t0 = time.time()
    os.makedirs(args.out, exist_ok=True)
    log_lines = []

    def log(msg):
        log_lines.append("[%s] %s" % (time.strftime("%H:%M:%S"), msg))
        print(msg)

    corpus, notes = K.load_corpus(args.input)
    if corpus is None:
        result = {
            "case_id": args.case_id, "status": "refused",
            "status_reason": "输入材料缺失或无法解析：" + "；".join(notes),
            "skill": {"name": "literature-graph", "version": K.VERSION},
            "sources": [], "nodes": [], "edges": [], "concepts": [], "merges": [],
            "queries": [], "uncertainty": {"undetermined": [], "count": 0},
            "qc": {"passed": False, "failure_count": 0, "failures": []},
        }
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        log("拒答：没有可用材料")
        with open(os.path.join(args.out, "run.log"), "w", encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")
        return 3

    if args.case_id:
        corpus["case_id"] = corpus.get("case_id") or args.case_id
    log("装载 %d 篇 / %d 段 / %d 字" % (len(corpus["sources"]), len(corpus["paragraphs"]),
                                    sum(len(p["text"]) for p in corpus["paragraphs"])))
    for s in corpus["sources"]:
        log("  - %s（%s，%s 段，%s）" % (s["source_id"], s.get("article_type"), s["paragraph_count"],
                                     (s.get("license") or "许可未声明")[:36]))

    prev = None
    if args.prev:
        with open(args.prev, encoding="utf-8") as f:
            prev = json.load(f)
        log("增量模式：沿用 %s 的节点编号" % prev.get("graph_id"))

    graph = K.build_graph(corpus, prev_graph=prev)
    ver = K.verify_against_corpus(graph, corpus)
    log("抽取完成：%d 概念 / %d 节点 / %d 边（断言 %d）" % (
        graph["stats"]["concepts"], graph["stats"]["nodes"], graph["stats"]["edges"],
        graph["stats"]["asserted_edges"]))
    log("逐字校验：%d 条证据，失配 %d，逐字率 %.4f" % (ver["checked"], ver["mismatch"], ver["verbatim_rate"]))
    log("质控：%s（error %d / warn %d）" % (graph["qc"]["passed"], graph["qc"]["failure_count"],
                                        graph["qc"]["warning_count"]))

    changes = change_records(graph, prev)
    graph["change_records"] = changes
    graph["verification"] = ver
    graph["input_notes"] = notes

    # 查询
    specs = list(DEFAULT_QUERIES)
    if args.queries:
        with open(args.queries, encoding="utf-8") as f:
            raw = f.read().strip()
        if raw.startswith("["):
            specs = json.loads(raw)
        else:
            specs = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.startswith("#")]
    results = [Q.run_query(graph, s) for s in specs]
    unresolved = [r["query"] for r in results if not r.get("resolved")]
    log("执行查询 %d 条，未命中 %d 条" % (len(results), len(unresolved)))

    status = "success"
    reason = "全部证据可逐字回查，质控无 error"
    if ver["mismatch"] > 0 or graph["qc"]["failure_count"] > 0:
        status = "partial"
        reason = "存在证据失配或质控 error，已如实保留并列出"
    elif not graph["edges"]:
        status = "partial"
        reason = "材料可读但没有抽到任何关系，只能交付节点与证据"
    if len(corpus["sources"]) < 2:
        notes.append("只提供了 1 篇材料：跨篇对齐与增量更新能力未被触发，相关字段为空属预期。")

    with open(os.path.join(args.out, "graph.json"), "w", encoding="utf-8") as f:
        json.dump(graph, f, ensure_ascii=False, indent=2)

    nodes_csv = [{
        "node_id": n["node_id"], "type": n["type"], "label": n["label"],
        "concept_id": n.get("concept_id") or "", "source_id": n["source_id"],
        "paragraph_id": n.get("paragraph_id") or "",
        "evidence_count": len(n.get("evidence") or []),
        "values": json.dumps((n.get("attributes") or {}).get("values") or [], ensure_ascii=False),
    } for n in graph["nodes"]]
    write_csv(os.path.join(args.out, "nodes.csv"), nodes_csv,
              ["node_id", "type", "label", "concept_id", "source_id", "paragraph_id",
               "evidence_count", "values"])

    label = {n["node_id"]: n["label"] for n in graph["nodes"]}
    edges_csv = []
    for e in graph["edges"]:
        ev = (e.get("evidence") or [{}])[0]
        edges_csv.append({
            "edge_id": e["edge_id"], "type": e["type"],
            "subject": label.get(e["subject"], e["subject"]),
            "object": label.get(e["object"], e["object"]),
            "source_id": e.get("source_id") or "",
            "paragraph_id": e.get("paragraph_id") or "",
            "conditions": "；".join(c["value"] for c in (e.get("conditions") or [])),
            "attribution": (e.get("assertion") or {}).get("attribution", ""),
            "strength": (e.get("assertion") or {}).get("strength", ""),
            "quote": (ev.get("quote") or "")[:400],
            "char_start": ev.get("char_start") if ev.get("char_start") is not None else "",
            "char_end": ev.get("char_end") if ev.get("char_end") is not None else "",
        })
    write_csv(os.path.join(args.out, "edges.csv"), edges_csv,
              ["edge_id", "type", "subject", "object", "source_id", "paragraph_id",
               "conditions", "attribution", "strength", "quote", "char_start", "char_end"])

    with open(os.path.join(args.out, "triples.tsv"), "w", encoding="utf-8") as f:
        f.write("subject\trelation\tobject\tsource_id\tparagraph_id\tquote\n")
        for e in graph["edges"]:
            if e["type"] in ("instance_of",):
                continue
            ev = (e.get("evidence") or [{}])[0]
            f.write("%s\t%s\t%s\t%s\t%s\t%s\n" % (
                label.get(e["subject"], e["subject"]), e["type"],
                label.get(e["object"], e["object"]), e.get("source_id") or "",
                e.get("paragraph_id") or "", (ev.get("quote") or "").replace("\t", " ")[:300]))

    with open(os.path.join(args.out, "graph.dot"), "w", encoding="utf-8") as f:
        f.write(to_dot(graph))
    with open(os.path.join(args.out, "graph.mmd"), "w", encoding="utf-8") as f:
        f.write(to_mermaid(graph))
    with open(os.path.join(args.out, "query-report.md"), "w", encoding="utf-8") as f:
        f.write(Q.to_markdown(results, title="查询记录（%s）" % (corpus.get("case_id") or "demo")))
    with open(os.path.join(args.out, "query-results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    result = {
        "case_id": corpus.get("case_id") or args.case_id,
        "skill": {"name": "literature-graph", "version": K.VERSION},
        "status": status, "status_reason": reason,
        "task_excerpt": (corpus.get("task") or "")[:1200],
        "sources": [{k: v for k, v in s.items()} for s in corpus["sources"]],
        "stats": graph["stats"],
        "qc": graph["qc"],
        "verification": ver,
        "concepts": graph["concepts"],
        "merges": graph["merges"],
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "queries": results,
        "uncertainty": {
            "undetermined_count": len(graph["undetermined"]),
            "undetermined": graph["undetermined"][:60],
            "unresolved_queries": unresolved,
            "notes": notes + [
                "节点位置是材料给的 JATS 段落 id，不是 PDF 页码；本包不含 PDF，未推断页码。",
                "跨篇同名词只合并到概念层，实例节点始终按论文隔离，不表示同一样品/同一实验条件。",
            ],
        },
        "change_records": changes,
        "artifacts": {
            "graph": "graph.json", "nodes": "nodes.csv", "edges": "edges.csv",
            "triples": "triples.tsv", "dot": "graph.dot", "mermaid": "graph.mmd",
            "queries": "query-report.md", "query_json": "query-results.json",
        },
    }
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    log("写出：graph.json / result.json / nodes.csv / edges.csv / triples.tsv / graph.dot / graph.mmd")
    log("状态：%s（%s），耗时 %.2fs" % (status, reason, time.time() - t0))
    with open(os.path.join(args.out, "run.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log_lines) + "\n")
    return 0 if status == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
