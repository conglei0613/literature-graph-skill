# 字段字典

只列会被人和 Agent 直接读到、且容易搞混的字段。完整约束见 `assets/graph.schema.json`。

## 顶层

| 字段 | 含义 | 易错点 |
|---|---|---|
| `graph_id` | `kg-<hash>`，由语料与规模决定 | 同一输入重跑不变；改名材料会变 |
| `status` | `success`/`partial`/`refused` | `partial` 必须在 `status_reason` 里写清哪一项没过 |
| `sources[].role` | `primary`（原始论文）/`secondary`（新加入论文） | 与"研究论文/综述"不是一件事，后者看 `article_type` |
| `sources[].source_sha256` | 源文件哈希 | 用于证明"两篇是两篇"，不是同一篇的两种格式 |

## 概念层

| 字段 | 含义 |
|---|---|
| `concepts[].concept_id` | `c-<hash>`，跨篇唯一 |
| `concepts[].canonical_name` | 规范名，优先取最长的全称 |
| `concepts[].aliases` | 该概念在语料里的所有表面写法 |
| `concepts[].align_status` | `single_source` / `merged`（出现在 ≥2 篇） |
| `concepts[].variants` | 表面写法 → 次数，用于判断哪个写法是主流 |

## 实例层

| 字段 | 含义 | 易错点 |
|---|---|---|
| `nodes[].node_id` | `n-<hash(source_id, concept_id)>` | 跨篇绝不共用 |
| `nodes[].label` | 该篇里的写法 | 与 `concepts[].canonical_name` 可能不同 |
| `nodes[].attributes.values` | 指标数值（`value`/`unit`/`quote`） | 只在句内能绑定时才有 |
| `nodes[].evidence` | 最多 3 条，按出现顺序 | 不是"挑最好的一条" |

## 边

| 字段 | 含义 | 易错点 |
|---|---|---|
| `edges[].direction` | 一律 `subject->object` | 对 `outperforms` 尤其重要：主语是更好的那个 |
| `edges[].conditions` | 短语级条件（pH/浓度/时间/温度/体系/模型/剂量） | 是句子里的修饰，不是实验表格里的完整条件 |
| `edges[].assertion.attribution` | `author_own`/`author_synthesis`/`reported`/`structural` | 综述带引用句必须 `reported` |
| `edges[].assertion.strength` | 0–1，规则见 SKILL §10 | 不是概率，是证据等级的映射 |
| `edges[].cue` | 触发这条关系的线索词 | 复核时先看 cue 再看句子 |
| `edges[].symmetric` | `compares_with`/`aligned_with`/`distinct_from` 为 true | 存一条即可，不要补反向边 |

## 证据

| 字段 | 含义 |
|---|---|
| `evidence.quote` | 必须逐字等于 `段落[char_start:char_end]` |
| `evidence.locator.kind` | `text`（正文）/`metadata`（署名，无偏移） |
| `evidence.locator.jats_paragraph_id` | 材料给的段落 id，**不是 PDF 页码** |
| `evidence.locator.paragraph_id_origin` | `source`（材料自带）/`generated`（按顺序生成） |

## 对齐与不确定

| 字段 | 含义 |
|---|---|
| `merges[].decision` | `merged`（合并）/`distinct`（判为同名异物）/`candidate`（疑似但未合并） |
| `merges[].rationale` | 必填，写依据；`candidate` 要写"缺什么证据" |
| `undetermined[].kind` | `relation_endpoint_unresolved` 等 |
| `undetermined[].sentence` | 原始句子，供人工复核 |
| `undetermined[].resolved_side` | 已经落地的那一侧，说明另一侧缺什么 |
