# 实体与关系：判定细则、误连清单、扩词方法

## 1. 实体判定顺序

1. 先在句子上匹配**头词**（`assets/entity-types.json` 里每类的 `head_phrases`，长匹配优先、互不重叠）；
2. 从头部向左吞修饰语，最多 3 个词，遇到停用词（介词/连词/动词/单位）即停 —— 这一步决定 `cLNP mRNA` 而不是 `the cLNP mRNA`，也避免把 `mM` 吞进 `NaOAc`；
3. 指标/方法剥掉比较性前置修饰（improved / higher / average / significant…），否则同一指标会裂成多个概念；
4. 结论不靠词表：含 claim 线索的句子，从句内截取 ≤120 字的短命题，遇到逗号/分号/whereas/indicating 就截断。

## 2. 六类各自的边界

| 类型 | 收 | 不收 | 理由 |
|---|---|---|---|
| material | 配方组分、载体、缓冲液、细胞/血小板、荧光标记 | `buffer`（无修饰）、`system`、`sample` | 太泛的词会把整段变成"材料" |
| method | 有专名的技术：two-step buffer exchange、CLiC、DLS、flow cytometry | `formulation`（单独出现） | 单独出现时多指"做出来的东西"，不是手段 |
| task | 科研目标：transfection、delivery、vaccination | `expression` | expression 是可测指标，归 metric |
| metric | 可量化：potency、size、copy number、encapsulation efficiency、pKa | `value`、`level`（无修饰） | 无修饰时指代不明 |
| conclusion | show/indicate/suggest/consistent with 引导的短命题 | 论文结构句（This review…/Section 2…） | 结构句不是结论 |
| researcher | `X et al.`、front-matter 第一作者 | 泛指的 "some assume" | 没名字不是实体 |

## 3. 关系的线索与方向

| 关系 | 强线索（高置信） | 弱线索（易误连，已加约束） |
|---|---|---|
| `improves` | `enhanced transfection potency`、`improved X by Y`（被动+by） | `increasing the overall ... potency`（主语在另一小句 → 丢） |
| `reduces` | `reduced proportion of empty LNP`、`lower N/P` | `widely lower`（跨逗号 → 丢） |
| `outperforms` | `improved transfection compared to X`、`more copies than X` | 只有 `than` 没有优劣线索 → 降级为 `compares_with` 或丢弃 |
| `compares_with` | `larger systems than`、`versus` | 跨小句、跨逗号、`rather than` → 丢 |
| `uses` | `formulated with`、`consisting of`、`used the standard one-step dialysis` | `via` 后接抽象名词 → 只收材料/方法 |
| `measures` | `determined through DLS`、`measured by CLiC` | `as detected by` 但句内没有指标 → 丢 |
| `has_value` | `83% loading`、`∼70 nm particle size` | 数值与指标 >25 字、跨小句 → 丢 |
| `part_of` | `A/B/C/D (mol%)`、`contains four lipid species` | 成员超过 4 个只取前 4 并记 warn |
| `reports` | `Zhang et al. reported`、front-matter 署名 | 只连本篇结论，不连别篇 |

方向规则：`outperforms` 的主语是"更好的那个"；原文若是降向表述（`reduced X compared to Y`），会把主语宾语对调并在 `note` 里写明"方向按谁更好翻正"。

## 4. 误连清单（这些是设计上刻意不做的）

- **共现不算关系**：同句出现 ≠ 有关系，没有线索词就不连（基线版本正是这么做的，见 `eval-report.md` 的 18225 条 `related_to`）。
- **综述转述不算直接证据**：带 `[29]` 的句子只能当 `reported`，不能当"本文证明了"。
- **同义不强行归一**：`potency` 与 `transfection potency` 不自动合并（前者在综述里常指疫苗效力），走 `candidate`。
- **不跨篇传播缩写**：A 篇定义 `CLiC = convex lens-induced confinement`，不能让 B 篇的 `CLiC` 也自动展开。

## 5. 扩词方法（换话题时）

1. 用 `nodes.csv` 按 `type` 分组，看高频但类型错的词；
2. 在 `scripts/kg_core.py` 的 `_HEAD_RAW` 增删一行 `("短语", "类型")`；
3. 跑 `python scripts/dump_assets.py` 同步 `assets/entity-types.json`；
4. 跑 `examples/demo-corpus` 回归，确认 `eval-report.md` 的 P/R 没掉；
5. 词表扩充不改判定顺序：仍是长匹配优先 → 左扩 → 去修饰。
