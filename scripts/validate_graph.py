#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_graph.py — 独立校验：证据是否真的逐字对得上，图谱是否自洽。

    python scripts/validate_graph.py --input <案例目录> --graph out/graph.json \
        [--out out/validation.json] [--quiet]

退出码：0 全部通过；1 有 error。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import kg_core as K


def main():
    ap = argparse.ArgumentParser(description="校验文献图谱的证据与结构")
    ap.add_argument("--input", required=True)
    ap.add_argument("--graph", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    corpus, notes = K.load_corpus(args.input)
    if corpus is None:
        print("FAIL 无法装载语料：%s" % "；".join(notes))
        return 1
    with open(args.graph, encoding="utf-8") as f:
        graph = json.load(f)

    ver = K.verify_against_corpus(graph, corpus)
    qc = K.quality_check(graph)

    node_ids = [n["node_id"] for n in graph["nodes"]]
    edge_ids = [e["edge_id"] for e in graph["edges"]]
    concept_ids = {c["concept_id"] for c in graph["concepts"]}

    checks = []
    checks.append(("evidence_verbatim", ver["mismatch"] == 0,
                   "%d/%d 条证据逐字相等" % (ver["checked"] - ver["mismatch"], ver["checked"])))
    checks.append(("node_id_unique", len(node_ids) == len(set(node_ids)),
                   "%d 个节点，去重后 %d" % (len(node_ids), len(set(node_ids)))))
    checks.append(("edge_id_unique", len(edge_ids) == len(set(edge_ids)),
                   "%d 条边，去重后 %d" % (len(edge_ids), len(set(edge_ids)))))

    bad_concept = [n["node_id"] for n in graph["nodes"]
                   if n.get("concept_id") and n["concept_id"] not in concept_ids]
    checks.append(("concept_ref_ok", not bad_concept, "悬空 concept 引用 %d 个" % len(bad_concept)))

    no_ev = [e["edge_id"] for e in graph["edges"]
             if e["type"] not in ("instance_of", "aligned_with", "distinct_from")
             and not (e.get("evidence") or [])]
    checks.append(("asserted_edge_has_evidence", not no_ev, "无证据的断言边 %d 条" % len(no_ev)))

    no_off = []
    for e in graph["edges"]:
        if e["type"] in ("instance_of", "aligned_with", "distinct_from"):
            continue
        if not any(ev.get("char_start") is not None for ev in (e.get("evidence") or [])):
            no_off.append(e["edge_id"])
    checks.append(("asserted_edge_locatable", not no_off, "缺字符偏移的断言边 %d 条" % len(no_off)))

    shared = {}
    for n in graph["nodes"]:
        if n.get("concept_id"):
            shared.setdefault(n["concept_id"], set()).add(n["source_id"])
    conflated = [n["node_id"] for n in graph["nodes"]
                 if n.get("concept_id") and len(shared.get(n["concept_id"], set())) > 1
                 and sum(1 for m in graph["nodes"] if m.get("concept_id") == n["concept_id"]
                         and m["source_id"] == n["source_id"]) > 1]
    checks.append(("instance_separation", not conflated,
                   "同篇同概念多实例 %d 处" % len(conflated)))

    no_reason = [m for m in graph.get("merges") or [] if not m.get("rationale")]
    checks.append(("merge_has_reason", not no_reason, "缺理由的合并记录 %d 条" % len(no_reason)))

    attr = sum(1 for e in graph["edges"]
               if (e.get("assertion") or {}).get("attribution") not in (None, "", "structural"))
    asserted = sum(1 for e in graph["edges"]
                   if e["type"] not in ("instance_of", "aligned_with", "distinct_from"))
    checks.append(("attribution_coverage", asserted == 0 or attr / max(1, asserted) > 0.5,
                   "%d/%d 条断言边带归因" % (attr, asserted)))

    checks.append(("qc_passed", qc["failure_count"] == 0,
                   "质控 error %d / warn %d" % (qc["failure_count"], qc["warning_count"])))

    ok = all(c[1] for c in checks)
    if not args.quiet:
        print("语料：%d 篇 / %d 段" % (len(corpus["sources"]), len(corpus["paragraphs"])))
        for name, passed, detail in checks:
            print("  %-26s %s  %s" % (name, "PASS" if passed else "FAIL", detail))
        print("结论：%s（逐字率 %.4f）" % ("通过" if ok else "未通过", ver["verbatim_rate"]))

    out = {
        "validated_at": K._now(),
        "graph_id": graph.get("graph_id"),
        "passed": ok,
        "checks": [{"name": n, "passed": p, "detail": d} for n, p, d in checks],
        "verbatim_rate": ver["verbatim_rate"],
        "evidence_checked": ver["checked"],
        "mismatches": ver["details"],
        "qc": qc,
        "corpus": {"sources": len(corpus["sources"]), "paragraphs": len(corpus["paragraphs"])},
    }
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
