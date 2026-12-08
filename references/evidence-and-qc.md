# 证据与质控

## 1. 证据的三层信息

| 层 | 字段 | 作用 |
|---|---|---|
| 定位 | `source_id` + `paragraph_id` + `section` | 哪篇、哪段、哪一节 |
| 精确位置 | `char_start` / `char_end` / `sentence_index` | 段内字符区间与第几句 |
| 原文 | `quote` | 人可以读、机器可以比对的最小片段 |

硬约束：`quote == 段落文本[char_start:char_end]`。`validate_graph.py` 会独立重算一遍，失配就判 `partial`，不因为是自产数据就放行。

## 2. 引文取多长

- 默认取**所在句**（一次断言的最小语境），上限 240 字；
- 句子超长时以实体为中心取 ±110 字窗口，切在词边界；
- 不允许只截"关键词片段"：`83% loading` 本身不足以支撑 `has_value`，要带上 "the cLNP exhibited 83% loading"；
- 平均引文长度是精度指标：整段搬运（1000+ 字）说明没做定位。

## 3. 归因强度

| attribution | strength | 判定 |
|---|---|---|
| `author_own` | 0.90 | 研究论文结果段 + 无引用 + we/our |
| `author_synthesis` | 0.60 | 综述正文无引用，或研究论文非结果段 |
| `reported` | 0.45 | 句内有 `[n]` |
| `structural` | 1.00 | 结构边（instance_of / aligned_with / distinct_from），不代表原文断言 |

`hedged=true` 时乘 0.85。`basis` 必须写人话，例如"句内有引用标记 [29]，按他人转述对待"。

## 4. 质控规则与处理

| 规则 | 触发后怎么办 |
|---|---|
| KG001/002 证据缺失或长度不符 | 修提取逻辑，不要手改 `quote` |
| KG003 端点缺失 | 说明关系端点没落地，应降级为 `undetermined` |
| KG004 无边证据 | 结构边可豁免；断言边不可 |
| KG005/006 类型不合 | 先看是不是实体类型判错，再改词表 |
| KG007 别名冲突 | 说明两个概念抢同一个别名，合并或改规范名 |
| KG008 同篇重复实例 | 概念键不稳，检查归一函数 |
| KG011 孤立节点 | 正常现象（词表命中但没连上关系），只作 info |
| KG013 缺合并理由 | 一律补 `rationale`，禁止空合并 |

## 5. 校验命令

```bash
python scripts/validate_graph.py --input examples/demo-corpus --graph out/graph.json
```

输出 10 项检查 + 逐字率。任何一项 FAIL 都会让退出码为 1，可直接接 CI。

## 6. 常见"看起来对但其实错"的证据

- 引文跨了两句，实际只有后半句支持这个关系 → 缩短到该句；
- 引文里数值属于另一个对象（`0.5 µm 的 microwell` 被当成颗粒尺寸）→ 距离约束会挡掉大部分，剩下的进人工；
- 综述里的 `[45]` 被当成"本文数据" → 检查 `attribution` 是否 `reported`；
- 同一句里两个比较对象，引文只截了其中一个 → 关系方向要对得上 `cue` 的位置。
