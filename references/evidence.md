# 证据绑定、逐字数值与图表编号

## 1. 证据对象结构

每页 `claim_evidence` 与 `claims[].evidence` 均使用：

```json
{
  "locator": "Fig. 3, p.5 / §4.2",
  "source": "paper.pdf",
  "quote": "原文逐字片段（含数字与单位）",
  "kind": "figure|table|section|number|equation"
}
```

`locator` 必须能被第三方按 `paper.json` 回查；`quote` 必须是原文子串（允许大小写/空白归一，不允许改写数值）。

## 2. 图表与数值硬规则

1. `paper.json["figures"]` 收集所有 `Fig. N` / `Figure N` 图注（含编号、页码、逐字 caption、类型标记 `schematic` 若 caption 含 schematic/illustration/conceptual）。`tables` 同理。
2. 页面引用 `Fig. N` 或 `Table N` 前，`check_model.py` 会与上述清单交叉验证；不存在即报错，禁止凭记忆补编号。
3. 数字、单位、百分号、置信区间、样本量一律从 `paper.json["numbers"]` 原样复制（`display` 字段），**不重打、不取整、不换算、不改单位**；正文要点里写 `X: 12.3%` 时，`display` 必须是原文字符串 `12.3%`。
4. 示意图（schematic / conceptual illustration / pipeline diagram）只能标为 `schematic`，不得作为实验数据页的证据强度 `strong`；若需要展示该图，caption 中必须注明「示意图，非实验数据」。
5. 他人结果 / 基线数据必须写明来源（如 `Table 1, baseline row`），不得表述为本文方法结果。
6. 若论文没有图或图无法提取，宁可只用表格/原文定位，不得伪造图表或补造数据；在 `uncertainty` 标 `material_missing` / `cannot_judge`。

## 3. 页级证据映射产物

- `slide_manifest.json`：逐页实际放入 PPTX 的标题、主张、要点、表格、图片来源、备注与证据定位（逐页金标准）。
- `evidence-map.json` / `evidence-map.md`：每页 → locator / quote / source / evidence_strength 的对照表，供审稿人回溯。
- `verification.json`：独立回读 `.pptx` 的校验结果（页数、标题/主张存在性、备注含引用、数值逐字）。

## 4. 常见错误（自检清单）

- 把 Fig. 2 的 caption 写到引用 Fig. 3 的页上 → 编号交叉核对可拦。
- 把 `±0.4` 写成 `0.4`、把 `95% CI` 写成 `95%` → 逐字 `display` 校验可拦。
- 把方法流程示意图当成性能提升证据 → `kind: schematic` + 证据强度上限可拦。
- 引用不存在的 Table 4 / 凭印象写「提升 20%」 → `quote` 命中原文校验可拦。
