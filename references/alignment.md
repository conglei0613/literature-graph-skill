# 实体对齐：合并 / 不合并的判定树

## 1. 决策树

```
同一个表面写法？
├─ 是 → 同一篇内？
│        ├─ 是 → 合并（大小写/单复数/英式美式）
│        └─ 否 → 类型相同？
│                 ├─ 是 → 合并到 concept 层；实例节点仍按篇隔离
│                 └─ 否 → 判同名异物（distinct + distinct_from 边）
└─ 否 → 有缩写定义 "Full (ACR)"？
         ├─ 有，且在两篇里展开到同一个全称 → 合并（cross_paper_expansion_match）
         ├─ 有，但两篇各自定义不同 → 不合并，记 conflict
         └─ 没有 → 表面相似度 ≥0.9？
                  ├─ 是 → candidate（只登记，不合并）
                  └─ 否 → 无记录，各自独立
```

## 2. 四条已实现的合并规则

| rule | 触发 | 例子 |
|---|---|---|
| `acronym_definition` | 篇内 `Full Name (ACR)`，字母是全称首字母子序列 | `convex lens-induced confinement (CLiC)` |
| `surface_normalization` | 归一后相同（大小写、连字符、单复数、ionisable↔ionizable） | `LNPs` = `LNP`，`ionisable lipid` = `ionizable lipid` |
| `head_elaboration` | 篇内短名是长名前缀，且多出的词只在 {mRNA, RNA}，短名出现 ≥2 次 | `cLNP` = `cLNP mRNA` |
| `cross_paper_same_alias_same_type` | 两篇共享同一别名键且类型相同 | `cholesterol`（两篇都有） |

## 3. 三种不合并

| 情形 | decision | 落地形态 | 为什么不能合并 |
|---|---|---|---|
| 同名不同类 | `distinct` | `distinct_from` 边 | 一个是材料一个是方法，合并后关系会串类型 |
| 表面相似但无共同别名 | `candidate` | 只写进 `merges` | 没有可复核的同一性依据，合并了就再也拆不开 |
| 缩写相同、定义不同 | `candidate` + `conflict` 记录 | 只写进 `merges` | 缩写只在篇内有约束力 |

## 4. 必须写清的两句话

1. **概念等价 ≠ 样品同一**。`aligned_with` 边的属性里固定写 `sample_identity: false`；两篇的 `LNP` 是同一个词，不是同一批颗粒。
2. **条件不合并**。A 篇在 pH 4 / 25% EtOH 下得到的数值，不能挪到 B 篇的条件里；数值挂在各自的实例节点上。

## 5. 人工复核看什么

- `merges` 里 `decision=merged` 的 `surfaces` 是否真是同一个东西；
- `decision=candidate` 的 `rationale` 是否说清了"缺什么证据"；
- `align:<词>` 查询返回的两条实例证据，是否在同一层级上（都是概念、都是配方），有没有把"某个具体配方"和"整个类别"对齐。
