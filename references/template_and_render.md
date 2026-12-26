# 模板约束、版面适配与导出渲染

## 1. 只填占位符，不改母版

1. 运行 `inspect_template.py` 读取模板的幻灯片尺寸、layout 列表、各 layout 占位符（idx/type/坐标/尺寸）、主题字体与颜色，以及起始 deck 的现有页。
2. 按 `role` 选 layout：`title` → Title Slide / 封面；`evidence` → Title and Content / 两栏（含图）；`method` → 含图或两栏；`closing` → 结尾 layout。使用 `prs.slides.add_slide(layout)` 后**只写占位符文本/图片**。
3. 绝不修改 slide master、主题颜色、母版页脚与页码；若占位符本身含页脚/日期/编号，保留其继承文本。
4. 槽位不足（例如需要额外证据来源条）时，用 `add_textbox` 添加**普通文本框**，位置放在占位符下方空白区，并在 `slide_manifest.json` 与 `change_records` 记录 `added_textbox` 及原因。
5. 若起始 deck 要求局部编辑：用 `edit_deck.py` 按 `edits.json` 的 `ops`（`retitle` / `set_text` / `set_notes` / `add_evidence_footer` / `replace_image`）逐条修改，每条带 `reason`，输出 `preserved` 未动元素清单，不覆盖源文件。

## 2. 版面与字号护栏

- 正文字号 ≥ 14pt；标题 ≥ 22pt；证据来源条 ≥ 10pt。低于下限或内容过长时优先拆点/拆页，**不自动缩到看不清**。
- `build_deck.py` 用保守字符宽度估算（CJK ≈ 1.0em，Latin ≈ 0.55em）检查每个文本框的估算行数与高度；超出则在 `layout_warnings` 报告，不静默截断。
- 证据来源块统一放在页面底部：`Source: <locator>`，避免与正文占位符重叠。
- 图片按占位符或可用区域等比缩放居中，不拉伸变形；裁剪与来源记录在 `slide_manifest.json`。

## 3. 导出与渲染检查

`render_check.py` 使用真实 LibreOffice headless 导出 PDF：

```
soffice --headless --convert-to pdf --outdir <rendered> presentation.pptx
```

- 用 `pdfinfo` / `pypdf` 核对 PDF 页数 = 幻灯片数；用 `pdffonts` 检查字体嵌入情况；非嵌入字体记为 warning。
- 需要 PNG 预览时，把 PDF 页渲染到 `/app/work/render_tmp`（pdftoppm 或 PyMuPDF），用 Pillow 拼成 **1 张 `contact-sheet.png`** 放入 `/app/output/rendered/`，然后清理临时逐页 PNG。这样每轮只留 1 张图片，9 轮评测共 9 张，远低于评测器图片上限。
- 若 `soffice` 不存在：尝试 `SOFFICE_PATH` 及常见安装路径；仍无则记 limitation、`status: partial`，**绝不伪造 PDF 或 PNG**。

## 4. 字体与换机一致性

- 优先使用模板主题字体；自行添加文本时不指定模板中不存在的字体名。
- 若系统缺少模板字体，在 `render_report.json["fonts"]` 与 `limitations` 记录替换风险；不要静默改主题字体。
- 所有可编辑内容留在 `.pptx` 原生文本框/表格/备注中，不把整页栅格化为图片。

## 5. 变更记录格式

`change_records` 每条：`{"page": 3, "action": "...", "before": "...", "after": "...", "reason": "..."}`。
记录范围：删页/合并、证据强度下调、图表省略、槽位不足加文本框、换布局、渲染告警处置。
