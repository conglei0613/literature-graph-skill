---
name: literature-graph
description: 把一批论文正文变成可查询、可回查的文献知识图谱。抽取研究者/材料/方法/任务/指标/结论六类实体与十余种有方向的关系，为每个节点和每条边绑定逐字证据与 JATS 段落定位，处理别名、缩写、大小写与同名异物，支持跨篇概念对齐、增量更新和 7 类查询。当任务涉及文献知识图谱、实体关系抽取、证据绑定、别名归一、跨篇对齐、关系查询或增量建图时使用。
---

# 文献图谱（literature-graph）

## 0. 一句话

**读一篇论文得到摘要，读一批论文得到图谱**：先把每篇正文切成带编号的段落，再把段落里的科研对象抽成实体、把有线索词支持的关系连成边，每条边都带原文短引与字符偏移，最后用查询把"这两篇是不是在说同一个东西"这类问题回答到原文。

## 1. 什么时候用 / 不用

用：

- 手上有一批（1 篇起，2 篇以上才触发跨篇能力）论文正文或 JATS 全文，需要结构化；
- 需要"这个结论出自哪一段哪一句"的可回查能力；
- 需要判断同一术语在两篇论文里是不是同一个对象；
- 需要在新增论文时保留已有节点编号，只追加/合并/报冲突；
- 需要按实体或关系做检索、路径、对比。

不用：

- 只有 PDF 扫描件、没有可解析文本 —— 不要凭图像猜内容，走 §13 的 `refused`；
- 任务本质是"给整篇写综述" —— 那是写作任务，不是图谱；
- 只要一句话答案、不需要证据 —— 直接读原文更快。

## 2. 输入

案例目录里通常有（缺哪个按顺序退化，见 `scripts/kg_core.py: load_corpus`）：

| 文件 | 作用 |
|---|---|
| `case.json` | 案例元信息，`case_id`、`task`、`output_contract` 原样带入结果 |
| `corpus-manifest.json` | 每篇的 DOI、作者、期刊、许可、来源哈希、篇数/段数 |
| `primary-material.json` / `secondary-material.json` | 逐篇正文段落：`paragraph_id`、`section`、`text` |
| `material.json` | 两篇段落的汇总索引（同上，跨篇一份） |
| `task.md` | 任务说明，可被读入 `task_excerpt` |

段落定位用**材料给的 JATS 段落 id**（`p0001`…）。没有 id 时按出现顺序生成，并在 `locator.paragraph_id_origin` 标 `generated`，**不得**把自建页码称作原 PDF 页码。

退化顺序：`corpus-manifest + *-material.json` → `material.json` → `*.xml/*.nxml`（JATS） → `*.txt/*.md`（按空行切段）。全都没有 → `refused`。

## 3. 一次完整调用

```bash
# 1) 建图（首次）
python scripts/build_graph.py --input <案例目录> --out out --queries examples/queries.txt

# 2) 独立校验：证据是否真的逐字对得上
python scripts/validate_graph.py --input <案例目录> --graph out/graph.json --out out/validation.json

# 3) 查询（可反复跑，不重建图）
python scripts/query_graph.py out/graph.json --q "neighbors:eLNP mRNA" --q "compare:eLNP mRNA,cLNP mRNA" --md out/q.md

# 4) 同输入对照（可选，用于证明增益）
python scripts/kg_eval.py --input <案例目录> --graph out/graph.json --gold assets/gold/demo-gold.json --out out/eval-report.md

# 5) 增量：新论文加入，沿用旧编号
python scripts/build_graph.py --input <新增论文目录> --out out2 --prev out/graph.json
```

纯标准库，无第三方依赖，无模型调用：同一输入重跑得到同一张图（`graph_id` 由输入内容哈希决定）。

## 4. 输出合同

`out/` 下固定产出：

| 文件 | 内容 |
|---|---|
| `result.json` | 权威结果：`case_id`、`status`、`sources`、`concepts`、`merges`、`nodes`、`edges`、`queries`、`uncertainty`、`change_records`、`qc`、`verification` |
| `graph.json` | 同一张图的独立文件（含 `stats`、`qc`、`change_records`） |
| `nodes.csv` / `edges.csv` | 人工抽查用；`edges.csv` 带 `quote`、`char_start/end`、`attribution`、`strength` |
| `triples.tsv` | 主语-关系-宾语-来源-段落-引文，可直接喂给图库或 Gephi |
| `graph.dot` / `graph.mmd` | Graphviz / Mermaid 可直接渲染 |
| `query-report.md` / `query-results.json` | 每条查询的结论、子图、证据、无法确定项 |
| `run.log` | 运行日志（装载、抽取、校验、状态） |

`status` 只有三种：`success`（证据全对且质控无 error）、`partial`（有失配/有 error/有节点无边）、`refused`（材料缺失，写出原因与可人工接管位置）。

## 5. 图谱模型：两层，不要混

```
concept 层    cholesterol（概念，可跨篇）      ← 只有"同名同类型"才合并
                    ▲ instance_of
instance 层   cholesterol@PMC13755665          ← 每篇一个，永不跨篇共用
              cholesterol@PMC13808064
```

- **概念**（`concepts[]`）是词，**实例**（`nodes[]`）是"这篇论文里的这个东西"。
- 跨篇只合并概念：`aligned_with` 边连接两篇的实例，属性里写死 `sample_identity: false`。
- 因此"两篇都提到 LNP"永远不会被读成"两篇用了同一批 LNP"。
- 同名异物（同一表面在不同篇/不同类型指不同对象）写 `distinct_from`，并给出理由。

## 6. 实体类型

| 类型 | 判定依据 | 例子 |
|---|---|---|
| `researcher` | `X et al.` 或 front-matter 署名 | `Yao Zhang`、`Zhang et al.` |
| `material` | 物质/体系/样品类头词 + 左侧修饰语 | `cLNP mRNA`、`DSPC`、`pH 4 163 mM NaOAc buffer` |
| `method` | 技术手段类头词 | `two-step buffer exchange`、`CLiC`、`dynamic light scattering` |
| `task` | 科研目标类头词 | `transfection`、`in vivo delivery` |
| `metric` | 可测量指标类头词 | `transfection potency`、`mRNA copy number` |
| `conclusion` | 含 claim 线索（show/indicate/consistent with…）的短命题 | `eLNP exhibited 91% loading` |

实体表面必须是**原文里能 `index` 到的连续片段**，长度 ≥2 字符；指标与方法会剥掉 `improved/higher/average/significant` 这类比较性前置修饰，避免同一指标裂成多个概念。

## 7. 关系类型与方向

| 关系 | 方向 | 线索（节选） | 语义约束 |
|---|---|---|---|
| `uses` | 方法/材料 → 材料/方法 | using / used / formulated with / consisting of / contain | 同小句，右侧 90 字内 |
| `applied_to` | 任务 → 材料 | `transfection of X`、`delivery to X` | 紧邻 |
| `measures` | 方法 → 指标 | measured / determined / assessed + `by|using|through` | 方法必须在介词右侧 |
| `improves` | 材料/方法/指标 → 指标 | improve / enhance / increase / boost（主动+被动） | 同小句，距离上限 |
| `reduces` | 同上 | reduce / decrease / lower / diminish | 同小句 |
| `outperforms` | 材料 → 材料 | 比较标记 + 优势线索，且属性属性能类 | 属性取自句内线索（potency/expression/copy number/loading） |
| `compares_with` | 双向 | compared to / than / versus | 跨逗号或跨小句不连 |
| `has_value` | 材料/方法 → 指标 | `83% loading`、`∼70 nm particle size` | 数值与指标 ≤25 字，同小句 |
| `part_of` | 材料 → 材料 | `A/B/C/D` 组成式、contains/consists of | 成员列表 ≤4 |
| `reports` | 研究者 → 结论 | `X et al. reported` 或 front-matter 署名 | 署名只连本篇结论 |
| `supports` / `contradicts` | 结论 → 结论 | consistent with / in contrast | 仅相邻 ≤2 句 |
| `instance_of` / `aligned_with` / `distinct_from` | 结构边 | — | 不对应原文断言，`attribution=structural` |

**方向写清楚**：`direction` 一律 `subject->object`；`compares_with`/`aligned_with`/`distinct_from` 标 `symmetric: true`。

## 8. 证据规则（硬约束）

```json
{"source_id":"PMC13755665","paragraph_id":"p0008","char_start":1832,"char_end":2014,
 "quote":"the cLNP exhibited 83% loading as reported by the CLiC analysis",
 "locator":{"kind":"text","section":"Results / …","jats_paragraph_id":"p0008","sentence_index":0}}
```

1. `quote` 必须逐字等于 `原文段落[char_start:char_end]`，由 `validate_graph.py` 复核，失配即 `partial`。
2. 引文取**最小充分句**（≤240 字），不整段搬运；同一句内多个断言允许共用引文，但要在 `edges.csv` 各自成行。
3. 位置字段：`section`（章节路径）+ `jats_paragraph_id` + `char_start/char_end` + `sentence_index`。
4. 只有作者署名用 `locator.kind = "metadata"`，`quote` 为 `Author list: …`，不伪造字符偏移；此时该边仍必须带一条文本证据（结论句）。
5. 一条边最多保留 3 条证据，按出现顺序，不做挑选性删改。

## 9. 对齐规则：什么时候合并，什么时候不合并

| 情形 | 处理 | 记录 |
|---|---|---|
| 篇内 `Full Name (ACR)`，缩写字母是全称首字母子序列 | 合并，全称作规范名 | `rule: acronym_definition` |
| 篇内单复数/大小写/英式美式（ionisable↔ionizable） | 合并 | `rule: surface_normalization` |
| 篇内 `X` 与 `X mRNA`（短名出现 ≥2 次） | 合并 | `rule: head_elaboration` |
| 跨篇同别名、同类型 | 合并到 concept 层，实例仍分开 | `rule: cross_paper_same_alias_same_type` |
| 同表面、不同类型 | **不合并**，判同名异物 | `decision: distinct` + `distinct_from` 边 |
| 表面相似但不共享别名 | **不合并**，登记候选 | `decision: candidate` |
| 缩写相同但两篇各自定义不同 | 不合并（篇内定义不跨篇传播） | 写入 `merges` 供人工判 |

原则：**能证明的才合并，不能证明的留候选**。宁可两个节点加一条 `candidate`，也不要强行合并后再也拆不开。

## 10. 归因：作者自述 vs 他人转述

每条断言边都带 `assertion`：

| 情形 | `attribution` | `strength` |
|---|---|---|
| 研究论文结果段、无引用标记、含 we/our | `author_own` | 0.90 |
| 研究论文非结果段、无引用标记 | `author_synthesis` | 0.60 |
| 综述正文、无引用标记 | `author_synthesis` | 0.60 |
| 句内有 `[12]`、`[3,4]` 等引用标记 | `reported` | 0.45 |

含 `likely / may / suggest / at least in part` 等模糊限制语时 `hedged: true`，强度再乘 0.85。`basis` 写明判定理由（如"句内有引用标记 [29]，按他人转述对待"）。**综述里带引用的句子不能当作该综述作者的实验结果。**

## 11. 查询

```bash
python scripts/query_graph.py out/graph.json \
  --q "neighbors:eLNP mRNA" \
  --q "compare:eLNP mRNA,cLNP mRNA" \
  --q "path:mRNA..transfection potency" \
  --q "align:cholesterol" \
  --q "evidence:e-xxxxxxxxxx" \
  --q "undetermined" \
  --q "ask:two-step buffer exchange" \
  --md out/q.md
```

| 类型 | 回答什么 | 查不到时 |
|---|---|---|
| `neighbors` | 谁和它有关系，按关系类型分组 | `resolved: false` + 说明 |
| `compare` | 两个对象之间的直接关系、共同邻居、各自条件与数值 | 明说没有直接关系 |
| `path` | 最短路径，逐边证据 | 明说"没有连通路径，说明图谱没有把共现当关系" |
| `align` | 跨篇对齐：概念、两篇实例、合并理由 | 明说无该概念 |
| `evidence` | 单条边的引文与偏移 | 明说没有这条边 |
| `undetermined` | 有线索但端点没落地/证据不足的候选 | 空列表也算结论 |
| `ask` | 关键词检索 + 命中节点之间的边 | 命中 0 时不许编 |

查询结果必须同时给 `answer`（自然语言结论）、`edges`（子图）、`evidence`（引文）、`undetermined`（无法确定项）。

## 12. 增量更新

```bash
python scripts/build_graph.py --input <新一批> --out out2 --prev out/graph.json
```

- 节点编号按 `(source_id, concept_id)` 复用，已存在的不改号；
- `change_records` 记录 `kept / added / removed / new_edges / attribute_changes`（含 before/after）；
- 新增论文里的同名概念只走概念层对齐，不覆盖旧实例；
- 数据库式的"改"不存在：冲突写成两条边 + `contradicts`，或写成 `distinct_from`，不改历史。

## 13. 异常与状态

| 情况 | 行为 | 退出码 |
|---|---|---|
| 材料缺失 / 目录里没有可读文本 | `status: refused`，写 `status_reason` | 3 |
| PDF 扫描件无文本层 | 不猜内容，`refused` 并建议先 OCR | 3 |
| 单篇材料 | 正常建图，`notes` 说明跨篇能力未被触发 | 0 |
| 抽到节点但一条关系都没连上 | `status: partial`，说明只交付节点与证据 | 2 |
| 证据失配 / 质控 error | `status: partial`，`verification.details` 列出 | 2 |
| 查询无结果 | `resolved: false` + 原因，不编答案 | 0 |

## 14. 质控规则

| 规则 | 级别 | 检查 |
|---|---|---|
| KG001 | error | quote 长度与字符区间不一致 |
| KG002 | error | 证据缺字符偏移（`kind != metadata`） |
| KG003 | error | 边端点不存在 / 结构边端点类型不对 / 对齐边自指 |
| KG004 | error | 节点或断言边没有证据 |
| KG005 | error | 关系类型不在词表 |
| KG006 | warn | 关系的 domain/range 与端点类型不符 |
| KG007 | warn | 同一别名指向两个概念 |
| KG008 | error | 同篇同概念出现两个实例节点 |
| KG011 | info | 节点没有任何边 |
| KG012 | error | `source_id` 不在语料清单 |
| KG013 | error | 合并/拒绝合并没有写理由 |

`validate_graph.py` 另外检查：id 唯一、concept 引用不悬空、每条断言边可定位、同篇实例不混、归因覆盖率 > 50%。

## 15. 自查清单（交付前逐条过）

- [ ] `validate_graph.py` 退出码 0，逐字率 1.0；
- [ ] 每条断言边都有 `quote` + `char_start/char_end` + `paragraph_id`；
- [ ] 没有跨篇共用的 `node_id`（概念层对齐用 `aligned_with`）；
- [ ] `merges` 里每条 `merged`/`distinct`/`candidate` 都有 `rationale`；
- [ ] 综述类文献的断言多数是 `reported`，不是 `author_own`；
- [ ] 至少 3 条查询实跑过，含 1 条"查不到"的负例；
- [ ] `undetermined` 非空且写得具体（哪句、哪一侧没落地）；
- [ ] `status` 与实际情况一致，`partial` 的地方写清原因。

## 16. 已知边界（不要夸大）

- 规则式抽取，**召回有上限**：换话题、换写作风格会掉点，靠词表与 `references/` 里的扩充方法补；
- 只处理英文正文；表格/图注里的数值不解析（材料未给图像像素时不推断）；
- `conclusion` 是句内截取的短命题，不是规范化逻辑式；
- 同名异物的自动判定只覆盖"同表面不同类型"和"缩写各自定义"两类，其余靠 `candidate` 交人工；
- 段落 id 来自材料，**没有 PDF 页码**，不要伪造页码。

## 17. 版本与维护

- 版本：1.0.0（见 `scripts/kg_core.py: VERSION`）。
- 词表在 `scripts/kg_core.py` 顶部与 `assets/*.json`；增词只加词条，不改判定顺序。
- 改判定逻辑必须同步 `assets/quality-rules.json` 与本文档 §7/§9。
- 回归：`examples/demo-corpus` + `assets/gold/demo-gold.json`，指标不得低于当前基线（见 `examples/demo-output/eval-report.md`）。
