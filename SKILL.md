---
name: paper-to-academic-deck
description: Convert a research paper or scientific material into an editable, template-compliant academic presentation with a defensible main narrative, one claim per slide, verbatim figure/table/number evidence mapping, non-repetitive speaker notes, real PDF/PNG render checks, and an honest result.json. Use when asked to turn a paper into slides, organize an academic talk under a fixed audience/time/page budget, adapt an existing deck while preserving evidence, or produce a page-level evidence map. Not for literature surveys, rewriting the paper, or designing new scientific figures.
---

# 论文转学术 PPT：主线先于页面 · 一页一主张一证据 · 可编辑可复核

本 Skill 把「连续叙述的论文」重写为「页级离散、证据可回溯、套得上模板、打开就能放映」的学术汇报。
**Agent 的核心工作只有两件：读透实际输入，写出 `deck-model.json`；其余由确定性脚本完成校验、建稿、回读、渲染与结果组装。**
禁止把摘要/正文按段落切块贴页，禁止依据文件名或领域标签补造内容。

## 运行环境与硬规则

```bash
export SKILL=/skills/weekly-skill PYTHONUTF8=1
mkdir -p /app/work /app/output
```

1. **先读事实**：完整读取 `/input/case.json`、`task.md` 与 `/app/work`（或 `/input`）下全部真实材料；输出契约、页数/时长/听众、模板与起始 deck 路径一律以实际文件为准。
2. **先定主线再分页**：研究问题 → 缺口 → 方法 → 决定性证据 → 结论 → 局限；按论文自身贡献排序，不按论文章节顺序搬运。
3. **一页一个主张**：每页唯一 `claim` + `evidence_strength`（strong/moderate/weak）+ `claim_evidence`（逐字引文 + 定位 + 来源）。弱证据不写成强结论。
4. **数字与编号逐字**：数值、单位、图注、公式从 `paper.json` 原样复制；Fig N / Table N 必须在论文图/表清单中存在；示意图不得冒充实验数据。
5. **模板优先**：只填模板占位符，不改母版/配色/页脚；槽位不足时加普通文本框并在 `change_records` 记录原因；字号不低于 14pt，不缩到看不清。
6. **备注与页面分离**：备注写过渡、强调、条件/限制、补充证据与预判问答，不复述页面文字。
7. **诚实与图片预算**：缺图、加密 PDF、字体缺失、模板缺失、页数超限、导出失败均写入 `status` / `uncertainty` / `change_records`。**渲染预览只产出 1 张拼图 PNG（contact-sheet.png）+ 1 份 PDF，不输出逐页 PNG**，避免多轮评测的图片上限导致判分失败。
8. **早保存、渐进改进**：先跑通命令生成诚实的 `result.json`，再迭代内容质量。

## 工作流（按序执行）

### Step 0 — 发现输入与契约

```bash
python3 "$SKILL/scripts/discover.py" --case /input/case.json --task /input/task.md \
  --scan /input --out /app/work/brief.json
```

`brief.json` 汇总 case_id、output_contract（键名可能是 `output_contract`/`outputContract`/`output` 等）、
约束、实际材料/模板/起始 deck 路径。若 `task.md` 在别处，用 `find /input /app -maxdepth 3 -name task.md` 定位后传入。**不要假设 `/input/paper.pdf` 存在。**

### Step 1 — 解析材料

```bash
python3 "$SKILL/scripts/parse_paper.py" <材料路径> -o /app/work/paper.json \
  --images-dir /app/work/embedded_images
```

得到章节、Fig/Table 编号与逐字图注+页码、逐字数字与上下文、公式；PDF 加密/扫描件/无图注都会在 `paper.json["warnings"]` 中如实标记。
若文本层为空，按 `references/workflow.md` 走 `pdftotext` / OCR 兜底。

### Step 2 — 模板勘查与主线建模（Agent 核心工作）

```bash
python3 "$SKILL/scripts/inspect_template.py" <模板或起始deck.pptx> -o /app/work/template_report.json
cp "$SKILL/assets/deck_model.example.json" /app/work/deck-model.json
```

先读 `references/narrative.md` 定主线骨架，再读 `references/evidence.md`、`references/notes_and_qa.md`、
`references/template_and_render.md`，在 `deck-model.json` 骨架上逐项填实：
`title`、`goal`、`audience`、`duration_minutes`、`narrative_arc`、`slides[]`
（每页 `role`/`title`/`claim`/`evidence_strength`/`claim_evidence`/`claims[]`/`table`/`assets`/`qa[]`/`notes`）。
若要求「编辑/适配已有 deck」，把起始 deck 作为 `--start` 传入，并写 `/app/work/edits.json` 操作清单；不覆盖源文件。

### Step 3 — 校验并一条命令出稿

```bash
python3 "$SKILL/scripts/check_model.py" /app/work/deck-model.json \
  --paper /app/work/paper.json --brief /app/work/brief.json --out /app/work/model-check.json

python3 "$SKILL/scripts/run_pipeline.py" --model /app/work/deck-model.json \
  --case /input/case.json --paper /app/work/paper.json --brief /app/work/brief.json \
  --template <模板或起始deck路径> --out /app/output --work /app/work
```

`run_pipeline.py` 依次执行 check → build/edit → verify → evidence → render → write_result → check_result，任一步失败都降级为诚实的 `partial` 而**始终写出 `result.json`**。
输出：`presentation.pptx`、`slide_manifest.json`（逐页金标准）、`evidence-map.json/.md`、`speaker-notes.md`、`verification.json`、`render_report.json`、`rendered/presentation.pdf`、`rendered/contact-sheet.png`、`result.json`。

### Step 4 — 复核与修正

检查 `result.json` 的 `status`；若为 `partial` 按 `uncertainty`/`limitations` 补缺后重跑 Step 3。
抽查至少 3 页：引文在 `paper.json` 命中、Fig/Table 编号存在、数值逐字一致、备注不复述页面、PDF 页数等于幻灯片数。

## 异常处理

| 情况 | 处置 |
|---|---|
| PDF 加密 / 扫描件 | `parse_paper.py` 标记 `encrypted`/`empty_text_layer`；尝试 `pdftotext`/OCR，仍不可读则标 `material_missing`，不编造 |
| 图表无法提取 / 公式为图片 | 按图注与所在页引用，记录 `cannot_judge`；不重绘、不伪造数据 |
| 找不到模板或起始 deck | 用无模板最小 PPTX 路径，记 `limitations`，不宣称模板合规 |
| 缺 python-pptx | 自动尝试安装；仍缺则用纯标准库最小 PPTX 并记 limitation |
| 缺 LibreOffice（无法导出 PDF） | 记 limitation、`status: partial`，仍交付可编辑 PPTX + result.json；不伪造 PDF |
| 占位符不足 / 长标题 / 大表格 | 优先复用母版版式；必要时加普通文本框或拆页，记录 `change_records`；不把字号缩到 14pt 以下 |
| 页数超限 | 删非决定性支撑页并保留主线必需页，记录删除原因，不压缩字号 |
| 引文/数值无来源、Fig 引用不存在 | 回源补引文或改页；`check_model.py` 报错，不猜测 |

## 最小调用示例（合成夹具，非真实案例）

`assets/deck_model.example.json` 是明确标注的合成接口夹具（虚构论文、非正式案例输出）。三条命令演示接口：

```bash
python3 "$SKILL/scripts/check_model.py" "$SKILL/assets/deck_model.example.json" --out /app/work/example-check.json
python3 "$SKILL/scripts/build_deck.py" "$SKILL/assets/deck_model.example.json" \
  -o /app/work/example.pptx --manifest /app/work/example-manifest.json
python3 "$SKILL/scripts/verify_deck.py" "$SKILL/assets/deck_model.example.json" \
  /app/work/example.pptx --out /app/work/example-verify.json
```

依赖与版本、契约字段映射、备注/Q&A、模板渲染细则见 `references/`。
