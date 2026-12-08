# 查询记录（demo）

每条查询都带原文短引与段落定位；查不到就写查不到。

## Q1 `stats`

- 结论：2 篇 / 111 段 / 492 概念 / 566 节点 / 655 边（断言 113）

## Q2 `neighbors:eLNP mRNA`

- 结论：命中 1 个节点、7 条边（compares_with 3，has_value 1，outperforms 1，part_of 2）
- 边 `e-3b3a0fa36e`：eLNP —compares_with→ cLNP；条件：25% (v/v)
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0005（The eLNP mRNA formulation gave rise to somewhat larger systems than the cLNP mRNA as detected by dynamic light scattering (DLS; Figure 1B), increasing from a diameter of ∼50 nm for）
- 边 `e-7fe9535bbe`：eLNP —has_value→ loading；条件：83%，91%
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0008（As shown in Figure 2, the cLNP exhibited 83% loading as reported by the CLiC analysis whereas the eLNP exhibited 91% loading.）
- 边 `e-56f4d8c23b`：eLNP —part_of→ cLNP
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0008（Further, the cLNP only contained ∼2 copies of mRNA per LNP (Figure 2A) as opposed to the eLNP which contained an average of ∼6 copies of mRNA per LNP (Figure 2B).）
- 边 `e-4c2d32058e`：eLNP —compares_with→ one‐step buffer exchange
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0012（The eLNP mRNA systems using the two‐step buffer exchange method resulted in larger particles compared to formulations generated from the one‐step buffer exchange process (Figure 4A）
- 边 `e-bf0c34a3fc`：different ionizable cationic lipids —part_of→ eLNP
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0012（Despite examining different model organisms, these results indicate that the improvement in transfection potency for eLNP mRNA systems is potentially generalizable to systems that ）
- 边 `e-662409dc9f`：eLNP —outperforms→ cLNP；条件：24 h
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0013（As shown in Figure 5A,B, the eLNP mRNA systems resulted in improved transfection compared to the cLNP mRNA system at both 4 and 24 h post‐injection, with a 1.6‐fold and 3.1‐fold in）
- 边 `e-f175547180`：cLNP —compares_with→ eLNP
  - 归因：author_synthesis（研究论文非结果段、无引用标记，按作者判断对待）
  - 证据：`PMC13755665` p0017（This is in approximate agreement with DLS particle concentration measurements (Figure S17) where the cLNP formulation is 3.7‐fold more concentrated than eLNP particles.）

## Q3 `compare:eLNP mRNA,cLNP mRNA`

- 结论：直接关系 4 条，共同邻居 1 个
- 边 `e-3b3a0fa36e`：eLNP —compares_with→ cLNP；条件：25% (v/v)
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0005（The eLNP mRNA formulation gave rise to somewhat larger systems than the cLNP mRNA as detected by dynamic light scattering (DLS; Figure 1B), increasing from a diameter of ∼50 nm for）
- 边 `e-56f4d8c23b`：eLNP —part_of→ cLNP
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0008（Further, the cLNP only contained ∼2 copies of mRNA per LNP (Figure 2A) as opposed to the eLNP which contained an average of ∼6 copies of mRNA per LNP (Figure 2B).）
- 边 `e-662409dc9f`：eLNP —outperforms→ cLNP；条件：24 h
  - 归因：author_own（研究论文正文/结果段且无引用标记，按作者自述结果对待）
  - 证据：`PMC13755665` p0013（As shown in Figure 5A,B, the eLNP mRNA systems resulted in improved transfection compared to the cLNP mRNA system at both 4 and 24 h post‐injection, with a 1.6‐fold and 3.1‐fold in）
- 边 `e-f175547180`：cLNP —compares_with→ eLNP
  - 归因：author_synthesis（研究论文非结果段、无引用标记，按作者判断对待）
  - 证据：`PMC13755665` p0017（This is in approximate agreement with DLS particle concentration measurements (Figure S17) where the cLNP formulation is 3.7‐fold more concentrated than eLNP particles.）
- 对象：eLNP（PMC13755665）
- 对象：cLNP（PMC13755665）

## Q4 `path:mRNA..transfection potency`

- 结论：两节点之间没有连通路径（说明图谱没有把共现当成关系）

## Q5 `align:cholesterol`

- 结论：概念「cholesterol」出现在 2 篇，实例 2 个；对齐记录 1 条
- 概念：cholesterol（别名：Cholesterol、cholesterol；来源：PMC13755665、PMC13808064；状态：merged）
- 实例：cholesterol（PMC13755665）：, in combination with the “helper” lipids (e.g., distearoylphosphatidylcholine (DSPC) and cholesterol), form small positively charged bilaye
- 实例：cholesterol（PMC13808064）：LNPs contain four lipid species: an ionisable lipid, a zwitterionic phospholipid (usually DSPC), cholesterol and a PEG-lipid [45].
- 对齐：merged → 两篇论文都出现「cholesterol」（同为材料）且规范键完全一致 'cholesterol'；只在概念层合并，两篇各自的实例节点仍分开，不共用样品/条件。

## Q6 `align:LNP`

- 结论：概念「LNP mRNA」出现在 2 篇，实例 2 个；对齐记录 2 条
- 概念：LNP mRNA（别名：LNP、LNP RNA、LNP mRNA、LNPs；来源：PMC13755665、PMC13808064；状态：merged）
- 实例：LNPs（PMC13755665）：Lipid nanoparticles (LNPs) are increasingly the leading platform for in vivo delivery of nucleic acid cargo [1].
- 实例：LNPs（PMC13808064）：The COVID-19 pandemic showed that mRNA formulated in lipid nanoparticles (LNPs) could compress that timeline to under twelve months: the fir
- 对齐：merged → 两篇论文都出现「lnp」（同为材料）且规范键完全一致 'lnp'；只在概念层合并，两篇各自的实例节点仍分开，不共用样品/条件。
- 对齐：candidate → 表面相似度 0.94，但两篇论文都没有给出可复核的同一性依据（无缩写定义、无共同别名），按保守策略保留为两个概念，留给人工或后续证据决定。

## Q7 `undetermined`

- 结论：共 29 条无法确定的关系候选（relation_endpoint_unresolved 29）
- 未定：比较线索两侧只有一侧能落到词表实体，另一侧不在词表内（than）
- 未定：比较线索两侧只有一侧能落到词表实体，另一侧不在词表内（than）
- 未定：比较线索两侧只有一侧能落到词表实体，另一侧不在词表内（than）

## Q8 `ask:two-step buffer exchange transfection potency`

- 结论：命中 5 个节点、0 条它们之间的边
