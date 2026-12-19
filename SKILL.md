---
name: paper-to-academic-deck
description: "Turn a research paper or research material into a template-compliant, editable academic PPTX with a verifiable evidence map. Extract the paper's own narrative (question, gap, method, decisive evidence, conclusion, limitation), assign one evidence-bound claim per slide, copy figure/table numbers and numeric strings verbatim, write speaker notes that do not repeat slide text, inherit the supplied master/layout placeholders/fonts/colours, and produce real PDF/PNG render checks plus result.json with the full output contract. Use when a case asks to convert a paper into an academic presentation, organize slide claims and figure citations, adapt a starting deck, or produce page-level evidence provenance. Not for writing the paper, drawing new scientific figures, or literature surveys."
---

# 论文转学术 PPT：主线重写 · 一页一证据 · 模板继承 · 可复核交付

**你的工作只有两件事：读真实材料、把 `deck-model.json` 逐项填实。**
脚本负责校验、生成可编辑 PPTX、回读、导出证据映射与渲染检查。
不要把论文段落切成页，不要照目录顺序搬运，不要凭标签猜内容，不要补造数值/图号/结论。

评测沙箱里**没有 python-pptx，也没有 pip**（社区已实测）；本 Skill 全部脚本只用
Python 3.9+ 标准库，直接改写 OOXML 包，因此不需要安装任何依赖。

## 0. 硬规则（违反即扣分）

1. **先主线后分页**：研究问题 → 缺口 → 方法 → 决定性证据（每个一条）→ 结论 → 局限/条件。
   主线必须与论文自身贡献一致，而不是摘要/章节顺序；区分主结论与支撑细节。
2. **一页一个主张**：每页唯一 `claim` + `evidence_strength`(strong/moderate/weak)
   + `claim_evidence`(`quote` 逐字引文 / `locator` 图、表、章节或页码 / `source`)。
   弱证据不得写成强结论；示意图不得冒充实验数据。
3. **事实逐字复制**：数字、单位、方法名、图注、图表编号从 `paper.json` 原样复制，
   不重打、不取整、不换算、不改单位。`Fig N` / `Table N` 必须在 `paper.json` 的图表清单里。
4. **只填模板占位符**：不改母版/版式/主题/页脚/配色。脚本只写 `<p:ph type/idx>`、
   **不写 `<a:xfrm>`**，让位置、字号、项目符号、颜色继承版式。槽位不足时才加普通文本框并记 limitation。
5. **备注与页面分离**：`notes` 写过渡、强调点、补充证据、被问到时的回答；不得复述标题/主张。
6. **诚实**：缺图、字体缺失、加密 PDF、页数超限、无渲染器分别写入 `status`、
   `uncertainty`（`material_missing` / `cannot_judge` / `run_failed` 三类）、`limitations`、
   `change_records`。禁止伪造 PDF、禁止假装模板合规。

## 1. 环境与输入发现

```bash
export SKILL=/skills/weekly-skill PYTHONUTF8=1
mkdir -p /app/work /app/output
find /input -maxdepth 4 -type f -print
python3 -c "import json;print(json.dumps(json.load(open('/input/case.json')),ensure_ascii=False)[:6000])"
python3 "$SKILL/scripts/selftest.py" --work /app/work/selftest   # 可选：22 项依赖自查，约 2 秒
```

**实际输入文件是唯一事实依据**。从 `/input` 里确认四类东西的真实路径：
- 论文/材料（PDF 或 md/txt），
- 模板 `*.pptx`（真正的母版/版式模板），
- 起始 deck `*.pptx`（当题面要求 edit/adapt 时），
- `/input/case.json` 里的 `output_contract`、听众、时长、页数上限、full-source 规则。

不要臆测 `/input/paper.pdf` 这类路径；用 `find` 的结果。`case.json` 的键可能是
`output_contract` / `outputContract` / `output` / `output_schema`，脚本会自动识别。

## 2. 解析材料，`paper.json` 成为事实源

```bash
python3 "$SKILL/scripts/parse_material.py" <真实材料路径> \
  -o /app/work/paper.json --images-dir /app/work/embedded_images
python3 -c "import json;d=json.load(open('/app/work/paper.json'));print('pages',d['n_pages']);print('figs',[(f['label'],f['page'],f['caption'][:90]) for f in d['figures']]);print('tabs',[(t['label'],t['page']) for t in d['tables']]);print('sections',d['sections']);print('numbers',d['numbers'][:60]);print('warnings',d['warnings'])"
```

`paper.json` 含逐页文本、章节、图/表编号+页码+图注、逐字数字串、可提取的内嵌图片。
优先 `pdftotext -layout`；无文本层时脚本用标准库解 PDF 流并明确标注页码近似，
此时按题面提供的 `pdf-render-tool` / `ocr-tool` 渲染 PDF 页面并 OCR 后再补 `paper.json`，
**不要靠记忆编造论文内容**。若题面给了现成的文本/解析层，也以实际文件为准。

## 3. 填 `deck-model.json`（唯一需要你思考的一步）

```bash
cp "$SKILL/assets/deck-model.template.json" /app/work/deck-model.json
```

按 `references/main_narrative.md` 定主线，按 `references/evidence_rules.md` 定引用，
按 `assets/deck-model.schema.json` 逐字段填实，**在模板骨架上改，不要从零手写**：
`title`/`goal`/`audience`/`duration_minutes`/`max_slides`/`narrative_arc` 与每页
`slides[]` 的 `id`/`role`/`title`/`claim`/`evidence_strength`/`claim_evidence`/
`claims[]`/`table`/`assets`/`qa`/`notes`。听众、时长、页数上限以 case/task.md 为准。

页序建议（不是照抄目录，而是讲得通的叙事）：封面/问题 → 缺口 → 方法（一页）→
2–4 页决定性证据（每页一个 Fig/Table 或一个数据结论）→ 结论 → 局限/条件 → 可选 Q&A 附录。
单页正文要点 ≤ 6 条，短语化，长句拆掉；`notes` 与页面文字不重复。

`assets[].file` 只能指向真实存在的图片（`paper.json.extracted_images` 或渲染出的页面图），
并填 `caption`/`locator`/`kind`；找不到可靠图源就留空数组并在 `notes`/`limitations` 说明，
不要用占位图冒充论文图表。

## 4. 一条命令出全部产物

```bash
python3 "$SKILL/scripts/run_all.py" \
  --case /input/case.json --model /app/work/deck-model.json \
  --template <真实模板路径> --material <真实材料路径> \
  --out /app/output --work /app/work --expected-slides <页数>
```

`run_all.py` 依次完成：解析 → 模型校验 → 建/改 deck → **提前写一份诚实的 result.json**
（防止预算耗尽颗粒无收）→ 回读校验 → 证据映射/讲稿/金标准导出 → 真实渲染 → 最终 result.json。

`/app/output` 交付：
`presentation.pptx`（可编辑）、`slide_manifest.json`（逐页金标准：实际写入的文字/占位符/版式）、
`evidence-map.json` + `evidence-map.md`（页级证据映射）、`speaker-notes.md`、`deck-model.json`、
`verification.json`、`render_report.json`、`rendered/presentation.pdf` + `rendered/slide-*.png`、
`change_records.json`、`result.json`（含 `case_id` 与 output_contract 全部字段）。

### 题面要求「编辑/适配已有 deck」时

不要从零重建：把起始 deck 传给 `--start`，并写 `/app/work/edits.json`：

```bash
python3 "$SKILL/scripts/run_all.py" --case /input/case.json --model /app/work/deck-model.json \
  --start <起始deck路径> --edits /app/work/edits.json --paper /app/work/paper.json \
  --out /app/output --work /app/work
```

`edits.json` 形如 `{"ops":[{"op":"retitle","slide":2,"old":"...","new":"...","reason":"Fig. 3 shows ..."},
{"op":"set_notes","slide":2,"text":"..."},{"op":"add_evidence_footer","slide":2,"text":"Source: Fig. 3 / p.7"}]}`；
每条带 `reason`，未指向的页面/元素逐字节保留并列入 `preserved_parts`。

## 5. 复核与迭代

```bash
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'],d['uncertainty'],d['limitations'])"
python3 "$SKILL/scripts/verify_deck.py" /app/work/deck-model.json /app/output/presentation.pptx \
  --out /app/output/verification.json --manifest /app/output/slide_manifest.json --template <模板路径>
```

- `status=partial` 时读 `uncertainty`/`limitations` 定位缺口，改模型后重跑第 4 步。
- `verification.json` 检查页数、逐页文字、占位符继承、备注、关系完整性、
  模板母版/版式/主题是否**逐字节未变**。
- 抽查 ≥3 页：引文能在 `paper.json.raw_text` 命中、图/表编号存在、备注不复述页面。
- 渲染报告若 `available=false`，如实保留 `partial`，不要生成假 PDF。

## 6. 失败处理表

| 情况 | 处置 |
|-|-|
| PDF 无文本层 / 加密 | 用题面的 pdf-render/ocr 工具取得真实文本；仍失败则标 `material_missing`，只用可读部分，不编造 |
| 找不到模板或起始 deck | `build` 生成标准库最小模板并在 limitations 说明「模板未应用」，不宣称模板合规 |
| 模板缺母版/版式 | `inspect_template` 会暴露；换用于 case 指定的真实模板 |
| 占位符不足 / 长标题 | 脚本加普通文本框并记 limitation；优先删支撑性要点而非缩字号 |
| 页数超限 | 删非决定性支撑页，保留主线必需页 |
| 缺 soffice/pdftoppm | 写 `render_report.json: available=false`，`status=partial`，PPTX 与 result.json 照常交付 |
| 字体缺失 / 换机崩版 | `render_report.fonts` / `system_font_families` 记录，不擅自改主题字体 |
| 图无法提取 / 公式为图片 | asset 记 `omit` 原因，图注与编号仍保留在正文和证据映射中 |
| 契约字段无法计算 | 置 `null`，写 `null_reasons` 与 `cannot_judge`，不猜值 |

## 7. 最小调用示例（合成夹具，非真实论文、非正式案例结果）

`assets/deck-model.example.json` 与 `examples/minimal_call.md` 是**明确标注的接口夹具**：

```bash
python3 "$SKILL/scripts/selftest.py" --work /app/work/selftest
```

它用合成材料+合成模板跑完整链路，输出 22 项检查报告，用来自查依赖与接口，
**不得当作正式案例结果提交**。

## 8. 依赖与版本

- 必需：Python 3.9+ 标准库（`zipfile`, `xml.etree`, `re`, `json`, `subprocess`）。
  引擎 `stdlib-ooxml-template-inheritance/2.0`。**不需要 pip / python-pptx / lxml / Pillow**。
- 可选（有则用、无则诚实降级）：`pdftotext`、`soffice`/`libreoffice --headless`、
  `pdftoppm`、`pdfinfo`、`pdffonts`、`fc-list`，以及题面列出的 pdf-render/ocr 工具。
- 资源边界：全部为 UTF-8 文本；无符号链接、无二进制答案、无预生成正式结果。
