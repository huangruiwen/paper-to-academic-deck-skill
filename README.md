# paper-to-academic-deck（论文转学术 PPT Skill）

把论文/科研材料重写成「主线成立、一页一证据、模板合规、可编辑、可复核」的学术汇报。
本目录是一个**纯文本 Skill 包**：Skill 本体 + 运行必需脚本 + 模板/夹具 + 使用与方法说明。
平台会把 `SKILL.md` 安装到 `/skills/weekly-skill`，再用官方 Harness 跑 3 个固定案例。

## 文件清单

| 路径 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：用途、触发条件、硬规则、完整调用流程、输入输出、异常处理 |
| `assets/deck-model.template.json` | 页级大纲骨架（Agent 在骨架上逐项填实） |
| `assets/deck-model.schema.json` | deck-model 字段说明与不变式 |
| `assets/deck-model.example.json` | **合成接口夹具**（明确标注示例，非真实论文/正式结果） |
| `assets/edits.example.json` | 编辑已有 deck 的 ops 夹具 |
| `scripts/decklib.py` | 纯标准库 OOXML 引擎：模板继承、占位符、notes、表格、图片、回读 |
| `scripts/parse_material.py` | PDF/文本 → `paper.json`（章节、图表编号+页码+图注、逐字数字） |
| `scripts/check_model.py` | 构建前门禁：逐字引文、图号、数字、备注不重复、密度、页数上限 |
| `scripts/build_deck.py` | 生成/编辑 PPTX 的 CLI |
| `scripts/verify_deck.py` | 回读校验（文字、备注、占位符继承、关系、模板逐字节一致） |
| `scripts/export_evidence.py` | 证据映射表、讲稿、页级金标准、变更记录 |
| `scripts/render_check.py` | 真实 soffice PDF + pdftoppm PNG + 字体记录；缺工具则诚实降级 |
| `scripts/write_result.py` | `result.json`：`case_id` + 全部 `output_contract` 字段 + 诚实状态 |
| `scripts/run_all.py` | 一条命令串起全链路，并提前保存部分成果 |
| `scripts/selftest.py` | 22 项依赖/接口自查（合成夹具） |
| `references/*.md` | 主线提取、证据规则、OOXML 模板继承、运行契约四份方法说明 |
| `examples/minimal_call.md` | 最小调用示例（示意输出明确标注为示例） |
| `SUBMISSION.md` | 提交说明（好任务 / 好作品 / 好效果） |
| `GITHUB_URL.txt` | 本题作品的 GitHub 公开链接 |

## 依赖、版本与路径

- Python 3.9+ **仅标准库**。引擎版本 `stdlib-ooxml-template-inheritance/2.0`。
  不需要 pip、python-pptx、lxml、Pillow（评测镜像没有 pip 与 python-pptx）。
- 可选外部工具，存在才用、缺失则诚实记录：`pdftotext`、
  `soffice`/`libreoffice --headless`、`pdftoppm`、`pdfinfo`、`pdffonts`、`fc-list`，
  以及题面 `environment/resources.yaml` 提供的 pdf-render / ocr 工具。
- 约定路径：`/skills/weekly-skill`（Skill）、`/input/case.json` 与 `/input/task.md`（输入）、
  `/app/work`（中间文件）、`/app/output`（最终产物）。
- 资源边界：≤50 个 UTF-8 文本文件，单文件 ≤500KB，合计 ≤2MB，无符号链接。
  运行时产物可以是二进制（PPTX/PDF/PNG），与本提交包分开保留。

## 完整调用步骤

```bash
export SKILL=/skills/weekly-skill PYTHONUTF8=1
mkdir -p /app/work /app/output
find /input -maxdepth 4 -type f -print
python3 "$SKILL/scripts/selftest.py" --work /app/work/selftest       # 可选自查
python3 "$SKILL/scripts/parse_material.py" <真实材料> -o /app/work/paper.json \
  --images-dir /app/work/embedded_images
cp "$SKILL/assets/deck-model.template.json" /app/work/deck-model.json
# 由 Agent 读 case.json/task.md/paper.json 后逐项填实 deck-model.json
python3 "$SKILL/scripts/run_all.py" --case /input/case.json \
  --model /app/work/deck-model.json --template <真实模板> --material <真实材料> \
  --out /app/output --work /app/work --expected-slides <页数>
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'],d['uncertainty'])"
```

编辑/适配已有 deck：把 `--template` 换成 `--start <起始deck>` 且传 `--edits /app/work/edits.json`。

## 输入/输出解释

- 输入：真实论文/材料（PDF 或文本）、真实母版/版式模板或起始 deck、
  `case.json` 的契约与听众/时长/页数约束。
- 中间：`paper.json`（事实源）、`deck-model.json`（主线与证据计划）、`model-check.json`。
- 输出：`presentation.pptx`、`slide_manifest.json`（页级金标准）、
  `evidence-map.json/.md`、`speaker-notes.md`、`deck-model.json`、`verification.json`、
  `render_report.json`、`rendered/presentation.pdf` + `rendered/slide-*.png`、
  `change_records.json`、`result.json`。

## 方法要点

1. 主线提取按论文贡献（问题→缺口→方法→决定性证据→结论→局限），不按章节顺序；
2. 一页一主张 + 逐字引文 + 图/表/章节/页码定位 + 证据强度；
3. 备注只写过渡/强调/补充证据/Q&A，与页面文字分离；
4. 复制模板 ZIP，只写 `<p:ph>` 不写 `<a:xfrm>`，几何与字号真正继承版式；
5. 真实渲染 + 字体记录 + 模板逐字节比对，供第三方复跑。

## 适用范围、限制与维护

- 适用：单篇论文/研究材料 → 固定听众、时长、页数与模板的学术汇报；编辑/适配已有 deck。
- 不适用：论文写作、科研绘图本身的设计美化、文献综述、学术润色。
- 已知限制：无文本层 PDF 需题面 OCR 工具；无 office renderer 时 PNG/PDF 预览缺失并标 `partial`；
  模板若无 title/body 占位符会加自由文本框并记 limitation；`pdftotext` 缺失时
  PDF 流解码的页码边界是近似的（会明确标注）。
- 自查：`selftest.py`（22 项）、`check_model.py`（构建前）、`verify_deck.py`（构建后）、
  `result.json.uncertainty/limitations`（诚实状态）。
- 维护：改引擎后先跑 `selftest.py`；新增版式类型只需调整 `choose_layout()` 的打分；
  契约键名新增别名在 `write_result.py:find_contract()` 中登记。

本包不含账号凭证、API Key、正式测试案例、白板或预先生成的正式答案。
