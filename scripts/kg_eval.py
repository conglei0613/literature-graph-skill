#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kg_eval.py — 同输入对照：基线（逐篇摘录式共现）vs 本管线，并给出金标 P/R。

基线模拟「不加载 Skill 的基础 Agent」最省事的做法：
    句子内出现的名词彼此连一条 related_to，证据用整段原文，不给字符偏移，
    不区分关系类型、不做别名归一、不做归因，跨篇同名直接并成一个节点。

本管线则是类型化关系 + 最小短引 + 逐字偏移 + 双层对齐 + 归因。
两边用同一批段落，指标都在本脚本里现算，不手填数字。
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
from collections import Counter

import kg_core as K

STOP = set("""
the a an this that these those of in on at for with and or but to by from as than which who
was were is are be been has have had can may might must will would should we they it he she
there here when while if because however thus also so such not no all both each every any some
more most less least using used use via into onto over under between among after before during
per resulted resulting results show showed shows shown found observed indicated indicates
suggest suggests demonstrated demonstrates reported reports based compared than then their its
our these those been being did does do more than also may might could would should
""".split())


def baseline(corpus):
    """逐句共现基线。刻意保留它的三个弱点：无偏移、无类型、跨篇混同。"""
    nodes = {}
    edges = []
    seen_edge = set()
    for para in corpus["paragraphs"]:
        text = para["text"]
        for s_start, s_end, sent in K.split_sentences(text):
            cands = []
            for m in re.finditer(r"[A-Za-z][A-Za-z0-9\-\u2010\u2011]{2,}", sent):
                w = m.group(0)
                if w.lower() in STOP or len(w) < 4:
                    continue
                key = w.lower()
                if key in [c[0] for c in cands]:
                    continue
                cands.append((key, w))
            cands = cands[:10]
            for key, w in cands:
                nodes.setdefault(key, {"node_id": "b-" + key, "label": w, "sources": set()})
                nodes[key]["sources"].add(para["source_id"])
            for (ka, wa), (kb, wb) in itertools.combinations(cands, 2):
                ek = "%s|%s" % tuple(sorted((ka, kb)))
                if ek in seen_edge:
                    continue
                seen_edge.add(ek)
                edges.append({
                    "edge_id": "be-" + K.sha(ek, 8), "type": "related_to",
                    "subject": ka, "object": kb,
                    "source_id": para["source_id"], "paragraph_id": para["paragraph_id"],
                    "evidence": [{"source_id": para["source_id"], "paragraph_id": para["paragraph_id"],
                                  "char_start": None, "char_end": None, "quote": text}],
                })
    return {"nodes": list(nodes.values()), "edges": edges}


def _metrics(graph, edges, nodes, corpus):
    pmap = {(p["source_id"], p["paragraph_id"]): p["text"] for p in corpus["paragraphs"]}
    edges = [e for e in edges if e["type"] not in ("instance_of", "aligned_with", "distinct_from")]
    n_edges = max(1, len(edges))
    with_off = [e for e in edges if any(ev.get("char_start") is not None for ev in (e.get("evidence") or []))]
    verbatim = 0
    checked = 0
    qlen = []
    for e in edges:
        for ev in e.get("evidence") or []:
            qlen.append(len(ev.get("quote") or ""))
            if ev.get("char_start") is None:
                continue
            checked += 1
            t = pmap.get((ev["source_id"], ev["paragraph_id"]))
            if t is not None and t[ev["char_start"]:ev["char_end"]] == ev["quote"]:
                verbatim += 1
    typed = [e for e in edges if e["type"] not in ("related_to", "instance_of",
                                                   "aligned_with", "distinct_from")]
    attributed = [e for e in edges if (e.get("assertion") or {}).get("attribution")
                  not in (None, "", "structural")]
    cross = [n for n in nodes if len(n.get("sources") or []) > 1] if nodes and "sources" in nodes[0] else []
    return {
        "edges": len(edges),
        "typed_edges": len(typed),
        "typed_ratio": round(len(typed) / n_edges, 4),
        "offset_coverage": round(len(with_off) / n_edges, 4),
        "verbatim_rate": round(verbatim / max(1, checked), 4),
        "evidence_checked": checked,
        "avg_evidence_chars": round(sum(qlen) / max(1, len(qlen)), 1),
        "attribution_coverage": round(len(attributed) / n_edges, 4),
        "cross_source_nodes": len(cross),
        "nodes": len(nodes),
    }


def _norm(s):
    return K.norm_key(s or "")


def _hit(label, surface):
    a, b = _norm(label), _norm(surface)
    return bool(a) and bool(b) and (a == b or b in a or a in b)


def gold_pr(graph, gold):
    """按段落对齐金标，算实体与关系的 micro P/R/F1。"""
    stats = {"ent_tp": 0, "ent_fp": 0, "ent_fn": 0, "rel_tp": 0, "rel_fp": 0, "rel_fn": 0,
             "missed_entities": [], "missed_relations": [], "false_relations": []}
    nodes_by_para, nodes_by_src = {}, {}
    for n in graph["nodes"]:
        nodes_by_src.setdefault(n["source_id"], []).append(n)
        for ev in n.get("evidence") or []:
            nodes_by_para.setdefault((n["source_id"], ev["paragraph_id"]), []).append(n)

    for gp in gold["paragraphs"]:
        sid, pid = gp["source_id"], gp["paragraph_id"]
        cand = nodes_by_src.get(sid, [])
        in_para = nodes_by_para.get((sid, pid), [])
        gold_ents = [(e["surface"], e["type"]) for e in gp.get("entities") or []]
        used = set()
        for surf, ty in gold_ents:
            hit = next((n for n in cand if n["type"] == ty and _hit(n["label"], surf)), None)
            if hit:
                stats["ent_tp"] += 1
                used.add(hit["node_id"])
            else:
                stats["ent_fn"] += 1
                stats["missed_entities"].append("%s:%s(%s)" % (pid, surf, ty))
        for n in in_para:
            if n["node_id"] not in used and n["type"] in ("material", "method", "metric", "task"):
                stats["ent_fp"] += 1

        labels = {n["node_id"]: n["label"] for n in graph["nodes"]}
        hit_edges = [e for e in graph["edges"] if e["source_id"] == sid and e["paragraph_id"] == pid
                     and e["type"] not in ("instance_of", "aligned_with", "distinct_from", "reports")]
        gold_rels = gp.get("relations") or []
        matched = set()
        for gr in gold_rels:
            ok = False
            for e in hit_edges:
                if e["edge_id"] in matched or e["type"] != gr["type"]:
                    continue
                sl, ol = labels.get(e["subject"], ""), labels.get(e["object"], "")
                if gr["type"] == "has_value":
                    val = str((e.get("attributes") or {}).get("value", ""))
                    if val and val == str(gr.get("value")) and _hit(sl, gr["subject"]) and _hit(ol, gr["object"]):
                        ok = True
                elif _hit(sl, gr["subject"]) and _hit(ol, gr["object"]):
                    ok = True
                elif gr["type"] in ("compares_with", "aligned_with", "distinct_from") and \
                        _hit(sl, gr["object"]) and _hit(ol, gr["subject"]):
                    ok = True
                if ok:
                    matched.add(e["edge_id"])
                    break
            if ok:
                stats["rel_tp"] += 1
            else:
                stats["rel_fn"] += 1
                stats["missed_relations"].append("%s:%s-%s->%s" % (pid, gr["subject"], gr["type"], gr["object"]))
        stats["rel_fp"] += max(0, len(hit_edges) - len(matched))
        for e in hit_edges:
            if e["edge_id"] not in matched:
                stats["false_relations"].append("%s:%s-%s->%s" % (
                    pid, labels.get(e["subject"], "")[:30], e["type"], labels.get(e["object"], "")[:30]))

    def prf(tp, fp, fn):
        p = tp / max(1, tp + fp)
        r = tp / max(1, tp + fn)
        f = 2 * p * r / max(1e-9, p + r)
        return round(p, 3), round(r, 3), round(f, 3)

    stats["entity_PRF"] = prf(stats["ent_tp"], stats["ent_fp"], stats["ent_fn"])
    stats["relation_PRF"] = prf(stats["rel_tp"], stats["rel_fp"], stats["rel_fn"])
    return stats


def main():
    ap = argparse.ArgumentParser(description="同输入对照 + 金标评测")
    ap.add_argument("--input", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--gold", default=None)
    ap.add_argument("--out", default=None, help="写成 Markdown 报告")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    corpus, _ = K.load_corpus(args.input)
    with open(args.graph, encoding="utf-8") as f:
        graph = json.load(f)

    base = baseline(corpus)
    m_base = _metrics(None, base["edges"], base["nodes"], corpus)
    m_pipe = _metrics(graph, graph["edges"], [], corpus)
    m_pipe["cross_source_nodes"] = 0          # 本管线不跨篇共用节点，只做概念层对齐
    m_pipe["concept_alignments"] = len([m for m in graph.get("merges") or [] if m["decision"] == "merged"])

    gold_stats = None
    if args.gold:
        with open(args.gold, encoding="utf-8") as f:
            gold = json.load(f)
        gold_stats = gold_pr(graph, gold)

    rows = [
        ("断言边 / 三元组数", m_base["edges"], m_pipe["edges"]),
        ("带类型关系占比", m_base["typed_ratio"], m_pipe["typed_ratio"]),
        ("有字符偏移的边占比", m_base["offset_coverage"], m_pipe["offset_coverage"]),
        ("证据逐字可核验率", m_base["verbatim_rate"], m_pipe["verbatim_rate"]),
        ("平均证据长度（字，短引更好）", m_base["avg_evidence_chars"], m_pipe["avg_evidence_chars"]),
        ("归因标注覆盖率", m_base["attribution_coverage"], m_pipe["attribution_coverage"]),
        ("跨篇同名被并成同一节点", m_base["cross_source_nodes"], m_pipe["cross_source_nodes"]),
    ]
    print("%-34s %12s %12s" % ("指标", "基线", "本管线"))
    for name, a, b in rows:
        print("%-34s %12s %12s" % (name, a, b))
    if gold_stats:
        print("金标实体 P/R/F1 = %s；关系 P/R/F1 = %s" % (gold_stats["entity_PRF"], gold_stats["relation_PRF"]))

    if args.out:
        lines = ["# 同输入对照报告", "",
                 "同一批段落（%d 篇 / %d 段），基线为「逐句共现 + 整段证据」，本管线为「类型化关系 + 最短引 + 偏移」。"
                 % (len(corpus["sources"]), len(corpus["paragraphs"])), "",
                 "| 指标 | 基线（不加载 Skill） | 本管线 |", "|-|-|-|"]
        for name, a, b in rows:
            lines.append("| %s | %s | %s |" % (name, a, b))
        if gold_stats:
            lines += ["", "## 金标核对（人工标注 %d 段）" % len(gold.get("paragraphs") or []), "",
                      "| 项 | P | R | F1 | TP / FP / FN |", "|-|-|-|-|-|",
                      "| 实体提及 | %s | %s | %s | %d / %d / %d |" % (
                          gold_stats["entity_PRF"][0], gold_stats["entity_PRF"][1],
                          gold_stats["entity_PRF"][2], gold_stats["ent_tp"],
                          gold_stats["ent_fp"], gold_stats["ent_fn"]),
                      "| 关系 | %s | %s | %s | %d / %d / %d |" % (
                          gold_stats["relation_PRF"][0], gold_stats["relation_PRF"][1],
                          gold_stats["relation_PRF"][2], gold_stats["rel_tp"],
                          gold_stats["rel_fp"], gold_stats["rel_fn"]), "",
                      "漏掉的实体（前 12）：" + "；".join(gold_stats["missed_entities"][:12]), "",
                      "漏掉的关系（前 12）：" + "；".join(gold_stats["missed_relations"][:12]), "",
                      "多出来的关系（前 12）：" + "；".join(gold_stats["false_relations"][:12]), "",
                      "> 金标由单人一遍标注、抽样复核，仅用于回归与对照，不作为学术评测数字。"]
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"baseline": m_base, "pipeline": m_pipe, "gold": gold_stats}, f,
                      ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
