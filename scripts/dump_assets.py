#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dump_assets.py — 把代码里的词表导出成 JSON，保证文档与实现同源。

    python scripts/dump_assets.py            # 写 assets/*.json
    python scripts/dump_assets.py --check    # 只检查是否与现有文件一致（CI 用）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import kg_core as K

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")


def build():
    heads = {}
    for words, ty, canon in K.HEAD_PHRASES:
        heads.setdefault(ty, []).append({"surface": " ".join(words), "key": canon})
    for ty in heads:
        heads[ty].sort(key=lambda x: (-len(x["surface"].split()), x["surface"]))
    return {
        "entity-types.json": {
            "version": K.VERSION,
            "types": [{"type": t, "zh": K.ENTITY_TYPE_ZH[t],
                       "head_phrases": heads.get(t, [])} for t in K.ENTITY_TYPES],
            "note": "头词表用于定位实体核心词；向左最多吞 3 个修饰词，遇到停用词/标点即停。",
        },
        "relation-types.json": {
            "version": K.VERSION,
            "relations": [{"type": k, "zh": v["zh"], "domain": v["domain"],
                           "range": v["range"], "symmetric": v["symmetric"]}
                          for k, v in K.RELATION_VOCAB.items()],
            "note": "domain/range 用于质控 KG006；symmetric 的关系只存一条边并标 symmetric。",
        },
        "quality-rules.json": {
            "version": K.VERSION,
            "rules": [
                {"code": "KG001", "level": "error", "check": "quote 长度与 char_start/char_end 区间不一致"},
                {"code": "KG002", "level": "error", "check": "证据缺字符偏移（metadata 除外）"},
                {"code": "KG003", "level": "error", "check": "边端点缺失 / 结构边端点类型不对 / 对齐边自指"},
                {"code": "KG004", "level": "error", "check": "节点或断言边没有证据"},
                {"code": "KG005", "level": "error", "check": "关系类型不在词表"},
                {"code": "KG006", "level": "warn", "check": "关系 domain/range 与端点类型不符"},
                {"code": "KG007", "level": "warn", "check": "同一别名指向两个概念"},
                {"code": "KG008", "level": "error", "check": "同篇同概念出现两个实例节点"},
                {"code": "KG011", "level": "info", "check": "节点没有任何边"},
                {"code": "KG012", "level": "error", "check": "source_id 不在语料清单"},
                {"code": "KG013", "level": "error", "check": "合并/拒绝合并没有写理由"},
            ],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    os.makedirs(ASSETS, exist_ok=True)
    bad = 0
    for name, payload in build().items():
        path = os.path.join(ASSETS, name)
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if old != text:
                print("DRIFT %s" % name)
                bad += 1
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            print("wrote assets/%s" % name)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
