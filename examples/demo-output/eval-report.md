# 同输入对照报告

同一批段落（2 篇 / 111 段），基线为「逐句共现 + 整段证据」，本管线为「类型化关系 + 最短引 + 偏移」。

| 指标 | 基线（不加载 Skill） | 本管线 |
|-|-|-|
| 断言边 / 三元组数 | 18225 | 113 |
| 带类型关系占比 | 0.0 | 1.0 |
| 有字符偏移的边占比 | 0.0 | 1.0 |
| 证据逐字可核验率 | 0.0 | 1.0 |
| 平均证据长度（字，短引更好） | 1166.9 | 203.6 |
| 归因标注覆盖率 | 0.0 | 1.0 |
| 跨篇同名被并成同一节点 | 239 | 0 |

## 金标核对（人工标注 3 段）

| 项 | P | R | F1 | TP / FP / FN |
|-|-|-|-|-|
| 实体提及 | 0.394 | 1.0 | 0.565 | 26 / 40 / 0 |
| 关系 | 0.583 | 0.5 | 0.538 | 7 / 5 / 7 |

漏掉的实体（前 12）：

漏掉的关系（前 12）：p0005:cLNP mRNA-uses->one-step dialysis；p0005:eLNP mRNA-uses->two-step formulation；p0005:dynamic light scattering-measures->diameter；p0005:cLNP mRNA-has_value->diameter；p0008:cLNP mRNA-has_value->copy number；p0008:eLNP mRNA-has_value->copy number；p0008:eLNP mRNA-compares_with->cLNP mRNA

多出来的关系（前 12）：p0008:mRNA-part_of->cLNP；p0008:LNPs-part_of->cLNP；p0008:eLNP-part_of->cLNP；p0008:eLNP mRNA formulation-improves->size；p0008:DLS-measures->size

> 金标由单人一遍标注、抽样复核，仅用于回归与对照，不作为学术评测数字。
