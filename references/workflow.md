# 工作流、输入发现与输出契约

## 1. 事实来源优先级

1. `/input/case.json`（或 `$CASE_JSON`）：case_id、output_contract、约束、文件路径。
2. `task.md`（可能在 `/input/task.md` 或 `/app/work/task.md`）：任务书、听众、时长、页数上限、模板规则。
3. 实际论文/研究材料文件（PDF / md / txt / docx）与模板/起始 deck（pptx/potx）。
4. `environment/resources.yaml`（若存在）：可用工具清单。

文件名、领域标签、题面泛化描述都不可信：必须打开真实文件核对内容。若发现材料与标签矛盾，以材料为准并在 `uncertainty` 记录。

## 2. 发现命令

```bash
find /input /app/work -maxdepth 3 -type f -print 2>/dev/null | head -100
python3 "$SKILL/scripts/discover.py" --case /input/case.json --task /input/task.md \
  --scan /input --out /app/work/brief.json
```

`discover.py` 会尝试从 case.json 与 task.md 抽取：
- `case_id`：`case_id` / `caseId` / `id` / `case.id`
- `output_contract`：键名 `output_contract` / `outputContract` / `output` / `output_schema` / `outputSchema`，可能是 dict 或字段名列表
- 约束：页数上限（`max_slides` / `slide_limit` / `N pages`）、时长（`duration_minutes` / `N minutes`）、听众（`audience`）、模板路径（`template` / `template_path`）、起始 deck（`starting_deck` / `start_deck` / `input_deck`）
- 实际材料路径（按扩展名与内容识别，不按名称猜测）

## 3. result.json 契约对齐

`write_result.py` 生成 `/app/output/result.json`，必须包含：
- 基线字段：`case_id`、`status`（complete/partial/failed）、`sources`、`uncertainty`、`change_records`
- **output_contract 中出现的每一个顶层字段**（原样回显在 `output_contract` 下，并尽力映射到已计算产物；无法映射的填 null 并在 `null_reasons` 写明原因）
- `presentation`（含 `title`/`goal`/`audience`/`duration_minutes`/`narrative_arc`/`pages`）
- `deliverables`（可编辑 deck、PDF、拼图 PNG、证据映射、模型、校验与渲染报告的路径与页数）
- `uncertainty` 按三类分别列出：`material_missing`（源材料缺失）、`cannot_judge`（无法判断）、`run_failed`（运行失败），不做扁平字符串。

`check_result.py` 在提交前验证：基线字段齐全、contract 字段覆盖率 100%、所有声明的工件路径真实存在。

## 4. 渲染预览图片预算（重要）

评测器一次汇总多轮运行的图片，存在图片数量上限（约 32 张）。因此：
- `/app/output/rendered/` 下**只保留一份 PDF + 一张 contact-sheet.png**（全部幻灯片拼图）。
- 不要把逐页 `slide-*.png` 写进 `/app/output`；若需要逐页视觉核对，把临时 PNG 放在 `/app/work/render_tmp` 并在生成拼图后清理。
- `render_report.json` 中 `previews` 只列 contact-sheet.png，`rendered_pages` 记录逐页文字/字体/版面检查结果。

## 5. PDF 文本层兜底顺序

1. `parse_paper.py` 依次尝试 PyMuPDF (`fitz`) → pdfplumber → pypdf → `pdftotext -layout`。
2. 若文本层为空（扫描件）：尝试 `pdftoppm -r 200` + `tesseract <lang>` OCR；OCR 可用时写入 `paper.json["ocr"]` 与 `warnings`。
3. 若 PDF 加密：尝试空口令解锁；失败则写 `encrypted: true` 与 `material_missing`，不得猜测内容。
4. 若材料为 md/txt：按标题行切分章节，仍用同一套图/表/数字正则提取。

## 6. 时间与预算

执行预算：64 次模型请求、900 秒、单次响应 16384 tokens。**优先一次把 deck-model.json 写完整再跑 `run_pipeline.py`**；内容迭代最多 2 轮，避免把预算耗在反复试错上。
