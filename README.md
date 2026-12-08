# literature-graph · 文献图谱

把一批论文正文变成**可查询、可回查**的知识图谱：六类实体、十几类有方向的关系、每条边都带逐字证据与段落定位；跨篇只对齐概念，不共用样品；支持增量建图与 7 类查询。

- 纯 Python 标准库，**零模型调用**，同一输入重跑得到同一张图；
- 事件可复核：`quote` 必须逐字等于 `段落[char_start:char_end]`，由独立脚本复算；
- 面向 Agent 调用：`SKILL.md` 写清触发条件、调用步骤、输出合同与异常处理。

## 快速开始

```bash
# 建图（示例语料：两篇 CC BY 的 LNP mRNA 论文）
python scripts/build_graph.py --input examples/demo-corpus --out out --queries examples/queries.txt

# 校验（证据逐字复算 + 10 项结构检查）
python scripts/validate_graph.py --input examples/demo-corpus --graph out/graph.json

# 查询
python scripts/query_graph.py out/graph.json --q "compare:eLNP mRNA,cLNP mRNA" --md out/q.md

# 同输入对照（基线 vs 本管线，含金标 P/R）
python scripts/kg_eval.py --input examples/demo-corpus --graph out/graph.json \
        --gold assets/gold/demo-gold.json --out out/eval-report.md

# 增量：加入新论文，沿用旧节点编号
python scripts/build_graph.py --input <新论文目录> --out out2 --prev out/graph.json
```

Python 3.8+，无第三方依赖（`requirements.txt` 为空是有意的）。

## 目录

```
SKILL.md                 主文档：触发条件、调用、图谱模型、规则、自查
SUBMISSION.md            赛题要求的三段说明（好任务/好作品/好效果）
scripts/
  kg_core.py             内核：装载、抽取、归一、关系、证据、质控
  build_graph.py         入口：建图 + 导出 csv/dot/mmd + 查询 + 增量
  query_graph.py         7 类查询与 Markdown 报告
  validate_graph.py      独立校验：逐字复算 + 结构检查
  kg_eval.py             基线对照 + 金标 P/R
  dump_assets.py         词表导出（保证文档与实现同源）
references/              字段字典、实体关系细则、对齐、证据质控、查询、排错
assets/                  schema、实体/关系/质控词表、金标
examples/                demo 语料、查询清单、示意输出
```

## 实测（两篇论文，111 段，99,875 字符）

| 指标 | 基线（逐句共现） | 本管线 |
|---|---|---|
| 断言边 | 18,225 | 113 |
| 带类型关系 | 0.0 | 1.0 |
| 有字符偏移 | 0.0 | 1.0 |
| 证据逐字可核验 | 0.0 | 1.0 |
| 平均证据长度 | 1,166.9 字 | 203.6 字 |
| 归因覆盖 | 0.0 | 1.0 |
| 跨篇同名并成一个节点 | 239 | 0 |

金标（3 段，抽样）：实体 P/R/F1 = 0.394 / 1.000 / 0.565；关系 = 0.583 / 0.500 / 0.538。P 为下限（未标注的预测一律算 FP）。详见 `SUBMISSION.md`。

## 示例语料的来源与许可

`examples/demo-corpus/` 是两篇 **CC BY** 论文正文（经 Europe PMC JATS 接口取得），保留 DOI、作者、许可与源文件哈希：

- `PMC13755665` — Increasing Lipid Nanoparticle mRNA Copy Number Improves Transfection Potency, *Advanced Materials*, DOI 10.1002/adma.75174, CC BY；
- `PMC13808064` — Lipid Nanoparticle–mRNA Vaccines for Infectious Diseases, *Vaccines*, DOI 10.3390/vaccines14110998, CC BY。

仅用于演示与回归，版权归原作者，遵循 CC BY 署名要求。

## 已知边界

规则式抽取，召回有上限；英文正文；不解析图表里的数值；`conclusion` 是句内短命题而非逻辑式；位置用材料给的段落 id，不伪造 PDF 页码。详见 `SKILL.md §16`。
