# 文献图谱（literature-graph）· 提交说明

作品位置：本目录即 Skill 本体（`SKILL.md` + `scripts/` + `references/` + `assets/` + `examples/`），GitHub 链接见 `GITHUB_URL.txt`。

## 好任务：为什么值得做

读一批论文最难的不是"看懂一篇"，而是**把几篇放在一起还站得住**。同一个词在两篇里可能指不同样品，同一个结论在综述里只是转述别人的结果，两个名词一起出现也不代表作者说了它们有关系。人工做这件事，成本全花在来回翻原文、比对写法、核对"这句到底是谁说的"。

本题要的图谱正好把这四件事变成可检查的结构：

- 抽得准：实体必须是论文里真出现的科研对象，不是模型凭常识补全的概念；
- 连得对：关系有类型、有方向、有适用条件，不把共现/转述/推测当直接证据；
- 对得齐：别名、缩写、大小写、同名异物都要有处置记录；
- 查得到、回得去：每个节点每条边都能回到具体段落和原文片段。

## 好作品：怎么用、关键流程、输入输出

```bash
python scripts/build_graph.py --input <案例目录> --out out --queries examples/queries.txt
python scripts/validate_graph.py --input <案例目录> --graph out/graph.json
python scripts/query_graph.py out/graph.json --q "compare:eLNP mRNA,cLNP mRNA" --md out/q.md
python scripts/build_graph.py --input <新论文目录> --out out2 --prev out/graph.json   # 增量
```

只用标准库，无第三方依赖，**零模型调用**：同一输入重跑得到同一张图，评审可以离线复核。

关键设计（三点，都是为了让"跨篇"不出错）：

1. **两层图**：`concept` 层是词（可跨篇合并），`instance` 层是"这篇论文里的这个东西"（永不跨篇共用）。`aligned_with` 边的属性里写死 `sample_identity: false`，所以"两篇都提到 LNP"不会被读成"两篇用了同一批 LNP"。
2. **归因分级**：每条断言边带 `attribution`（`author_own` / `author_synthesis` / `reported`）与 `basis`。综述里带 `[45]` 的句子只能当"转述"（0.45），研究论文结果段无引用才是"作者自述"（0.90）。
3. **证据硬约束**：`quote` 必须逐字等于 `段落[char_start:char_end]`，由独立脚本复算，失配即判 `partial`；位置用材料给的 JATS 段落 id，不伪造 PDF 页码。

输出：`result.json`（权威结果）、`graph.json`、`nodes.csv`/`edges.csv`/`triples.tsv`、`graph.dot`/`graph.mmd`、`query-report.md`、`validation.json`、`run.log`。

## 好效果：同输入对照（真实跑出来的数字）

语料：两篇 CC BY 论文（研究论文 PMC13755665 + 综述 PMC13808064），111 段、99,875 字符。

| 指标 | 基线（逐句共现，不加载 Skill） | 本 Skill |
|---|---|---|
| 断言边数 | 18,225（共现爆炸） | **113**（有类型、有方向） |
| 带类型关系占比 | 0.0 | **1.0** |
| 有字符偏移的边占比 | 0.0 | **1.0** |
| 证据逐字可核验率 | 0.0 | **1.0**（943 条证据复算全对） |
| 平均证据长度 | 1,166.9 字（整段搬运） | **203.6 字**（最小充分句） |
| 归因标注覆盖率 | 0.0 | **1.0** |
| 跨篇同名被并成同一节点 | 239 | **0**（只做概念层对齐） |

金标核对（人工标注 3 段，抽样、非穷尽，未标预测一律算 FP，故 P 是下限）：

| 项 | P | R | F1 |
|---|---|---|---|
| 实体提及 | 0.394 | **1.000** | 0.565 |
| 关系 | 0.583 | 0.500 | 0.538 |

规模与状态：492 概念 / 566 节点 / 655 边（113 断言边 + 517 instance_of + 25 aligned_with）／26 条对齐记录（25 合并、1 候选不合并）／29 条 `undetermined`／质控 0 error／耗时 1.65 秒。

## 最小调用示例（示意输出，不是正式案例答案）

输入：`examples/demo-corpus/`（含 `corpus-manifest.json`、两篇 `*-material.json`、`material.json`）。
调用：`python scripts/build_graph.py --input examples/demo-corpus --out out --queries examples/queries.txt`。
示意输出：`examples/demo-output/`（`query-report.md`、`eval-report.md`、`graph.mmd`、`summary.json`、`run.log`）。完整 `graph.json` 约 1.4MB，作为运行产物在 `results/` 里，未进仓库以免塞大文件。

查询实跑 8 条，7 条有结果、1 条明确无解（`path:mRNA..transfection potency` 返回"两节点之间没有连通路径（说明图谱没有把共现当成关系）"）——负例也是结果。

## 适用条件与限制

- 适用：英文科研正文（JATS 优先，纯文本次之），2 篇以上才触发跨篇对齐；单篇也能建图，`notes` 会写明跨篇能力未触发。
- 不适用：扫描件/纯图片 PDF（直接 `refused`，不猜内容）、中文材料、只出现在图表里的数值。
- 规则式抽取，召回有上限：换话题会掉点，扩词方法见 `references/entity-and-relation.md §5`，回归用 `assets/gold/demo-gold.json`。
- `conclusion` 是句内截取的短命题，不是规范化逻辑式。
- 本语料未触发"同名异物"（`distinct` 记录 0 条），该分支由 `scripts/kg_core.py` 的 type 冲突与缩写各自定义两条规则覆盖，未在本语料上取得实例。

## 提交包内不含

- 三个正式案例的答案（案例由平台提供，参赛者不交答案）；
- 任何账号凭证或 API Key；
- 未声明的第三方依赖（`requirements.txt` 为空是有意的）。
