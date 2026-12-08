# 查询模板与结果解读

## 1. 六类查询

```bash
G=out/graph.json
python scripts/query_graph.py $G --q "stats"
python scripts/query_graph.py $G --q "neighbors:eLNP mRNA"
python scripts/query_graph.py $G --q "compare:eLNP mRNA,cLNP mRNA"
python scripts/query_graph.py $G --q "path:mRNA..transfection potency"
python scripts/query_graph.py $G --q "align:cholesterol"
python scripts/query_graph.py $G --q "evidence:e-3b3a0fa36e"
python scripts/query_graph.py $G --q "undetermined"
python scripts/query_graph.py $G --q "ask:two-step buffer exchange"
```

参数里的词可以是节点 id、概念 id、标签，或别名的一部分；解析顺序为 id → 标签精确 → 标签包含 → 概念别名 → 概念包含。

## 2. 结果怎么读

| 字段 | 读法 |
|---|---|
| `answer` | 一句话结论，先看这个 |
| `edges[].assertion.attribution` | 这条关系的断言是谁说的（自述/综述/转述） |
| `edges[].conditions` | 该断言成立的条件（pH、浓度、时间、体系） |
| `edges[].evidence[].quote` | 回到原文的那一句 |
| `facts[].attributes.values` | 数值断言，`unit` 别丢 |
| `instances[]` | 跨篇对齐时两篇各自的实例，**不是同一个样品** |
| `merges[].rationale` | 合并/不合并的依据 |
| `undetermined[]` | 明确承认"没连上"的候选 |

## 3. 典型问法与对应查询

| 用户问 | 用哪个 | 期望输出 |
|---|---|---|
| "eLNP 比 cLNP 好在哪里？" | `compare:eLNP mRNA,cLNP mRNA` | 直接边（outperforms/compares_with）+ 属性 + 条件 |
| "两篇都提到 cholesterol，是同一个东西吗？" | `align:cholesterol` | 概念、两篇实例、合并理由、`sample_identity:false` |
| "mRNA 载量怎么影响效力？" | `path:mRNA..transfection potency` | 逐跳路径，每跳带引文；没路径就明说 |
| "这条断言出自哪句？" | `evidence:<edge_id>` | 引文 + 偏移 + 章节 |
| "哪些关系不确定？" | `undetermined` | 句子 + 缺哪一侧 |
| "有没有把共现当关系？" | 看 `stats.asserted_edges` 与 `undetermined` 的比例 | 断言边远少于句子数 |

## 4. 负例也是结果

- `resolved: false` + `answer: "两节点之间没有连通路径（说明图谱没有把共现当成关系）"` —— 这是正确行为，不要为了"有结果"去补边；
- `neighbors` 命中 0 时，先确认词表是否覆盖该领域的说法，再决定是扩词还是承认缺失；
- `align` 返回 `candidate` 时，回答里必须写"未合并，缺同一性依据"，不能说成"已确认同一"。

## 5. 批量查询与报告

```bash
python scripts/query_graph.py $G --q "..." --q "..." --md out/q.md --json out/q.json
```

`--md` 生成的报告可直接进交付包；`--json` 适合喂给下游程序或做回归对比。
