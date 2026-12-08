# 异常与排错

## 1. 按现象查

| 现象 | 最可能的原因 | 处理 |
|---|---|---|
| `status: refused`，`run.log` 写"未找到可用材料" | 目录里没有 `material.json` / JATS / 纯文本 | 确认案例目录挂载路径；扫描版 PDF 先 OCR |
| 节点很多但断言边个位数 | 材料是纯方法学或词表覆盖不到该领域 | 跑 `undetermined` 看缺哪类线索；按 `entity-and-relation.md §5` 扩词 |
| `逐字校验失配 >0` | 上游改写了原文（去空白、换引号、翻译） | 不要修 `quote`，回到 `load_corpus` 用原始文本 |
| `KG007 同一别名指向两个概念` | 词表里同一写法被两类头词同时命中 | 检查 `_HEAD_RAW` 是否有重复短语 |
| `KG008 同篇同概念两个实例` | 归一函数没把大小写/连字符统一 | 检查 `norm_surface` 与 `norm_key` |
| 查询全 `resolved:false` | 词表与材料语言不一致，或标签写法差异大 | 先 `neighbors` 用更短的词试，再 `ask` 模糊检索 |
| 图在 Gephi 里糊成一团 | 用了全量 `graph.dot`（含结构边） | `graph.dot` 默认只画断言边，最多 140 条；需要全量请从 `edges.csv` 导入 |
| 中文材料抽不出来 | 当前词表是英文 | 明确告知不支持，别硬跑出空图当成功 |

## 2. 状态码

| 退出码 | 含义 | 交付时怎么写 |
|---|---|---|
| 0 | success | 正常交付 |
| 2 | partial | 在 `status_reason` 与 `uncertainty.notes` 写明缺什么 |
| 3 | refused | 写 `status_reason` + 可人工接管位置（缺哪个文件） |
| 1 | validate 失败 | 说明哪项检查没过，附 `validation.json` |

## 3. 复现性检查

```bash
# 同一输入跑两次，graph_id 与节点数应完全一致
python scripts/build_graph.py --input examples/demo-corpus --out /tmp/a
python scripts/build_graph.py --input examples/demo-corpus --out /tmp/b
diff <(jq -S '.nodes|length' /tmp/a/graph.json) <(jq -S '.nodes|length' /tmp/b/graph.json)
```

不一致通常来自：输入文件被改写（换行符 CRLF）、Python 版本导致的排序差异、随机数（本实现不用随机）。

## 4. 增量更新的坑

- `--prev` 必须是同一 `corpus_id` 的上一版，否则节点会大面积"新增"，`change_records` 会失真；
- 新论文改了旧论文的段落文本，会被当成"同一节点、证据变了"，此时 `attribute_changes` 会列 before/after；
- 增量只追加，不删除历史断言：冲突用 `contradicts` 表达，不要静默覆盖。

## 5. 什么时候该停下来问人

- 材料里同一缩写在两篇里定义不同，且都影响结论；
- 数值断言与正文叙述矛盾（例如正文说"更大"，表格数值更小）；
- 关键实体只出现在图表里，正文没提（本包不解析图像，不要凭图注推断数值）。
