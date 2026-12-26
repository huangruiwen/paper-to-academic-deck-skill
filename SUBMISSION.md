# 论文转学术 PPT · 提交说明（paper-to-academic-deck）

## 好任务

论文是连续的叙述，学术 PPT 是页级的离散表达：一页一个可证伪的主张，主张背后挂着论文里确切的某张图、某张表或某段结论，还要在给定模板里排得下、讲得通、打开就能放映。把论文变成 PPT 不是「把摘要和正文切成行」，而是一次结构重写。

现有 Agent 的典型失败不在「生成不出幻灯片」，而在产出看似 PPT、却进不了真实科研流程的产物：按章节顺序搬运导致主线丢失；图表编号与正文引用错位；示意图被当成实验数据、数值与单位在搬运中被改写；长句溢出或被缩成看不清的字号；模板标题/页脚/配色被覆盖；讲解备注缺失或只是复述页面；导出 PDF 后字体替换、版面崩坏。

本课题聚焦「从论文提取主线 → 组织页结构 → 保留证据 → 形成可讲解演示」这条链路，判断做对与否只看三件事：主线是否与论文自身贡献一致；每页内容能否回溯到论文具体图/表/章节/数据；成品能否在指定模板与软件版本中打开、播放、编辑，并由他人按记录复跑出同一版式。这是科研汇报中反复发生、且需要可核验链条的真实问题。

## 好作品

本作品是 Skill `paper-to-academic-deck`，把「主线先于页面、证据绑定页面、模板约束排版、备注与页面分离、导出可复核」做成一条确定性、可复跑的流水线。Agent 负责读材料与写 `deck-model.json`，脚本负责校验与交付：

1. `discover.py`：从 `/input/case.json`、`task.md` 与实际文件列表发现 case_id、`output_contract`、页数/时长/听众、模板与起始 deck 路径；不假设文件名。
2. `parse_paper.py`：按 PyMuPDF → pdfplumber → pypdf → pdftotext 顺序解析 PDF（md/txt 直接读取），提取章节、Fig/Table 编号与逐字图注+页码、逐字数值与上下文、公式；支持加密检测与 OCR 兜底，失败如实记录。
3. `inspect_template.py`：只读勘查模板尺寸、layout 占位符几何与主题字体，供规划使用，不改母版。
4. `references/narrative.md`、`evidence.md`、`notes_and_qa.md`、`template_and_render.md`：规定主线骨架（问题→缺口→方法→决定性证据→结论→局限）、一页一主张与证据强度、逐字数值与图表编号核对、备注非复述与预判问答、模板/字号与渲染护栏。
5. `check_model.py`：构建前交叉校验——引文必须在 `paper.json` 原文中命中、Fig/Table 编号必须在图注清单中存在、示意图不得支撑 `strong` 证据、定量 `display` 逐字核对、页数上限与备注非复述检测。
6. `build_deck.py`：基于真实模板 `python-pptx` 只填占位符（标题/正文/原生表格/图片），证据来源条与讲稿/备注写入原生 speaker notes；缺 `python-pptx` 时自动安装，仍失败则退到纯标准库最小 OOXML PPTX（含 notesSlide）并如实记 limitation。
7. `verify_deck.py`：独立回读生成的 `.pptx`，检查页数、标题/主张存在性、备注含定位与逐字引文、问答写入与备注不复述。
8. `render_check.py`：调用真实 LibreOffice headless 导出 PDF，用 `pdfinfo`/`pypdf` 核对页数、`pdffonts` 检查字体嵌入，再用 `pdftoppm`/PyMuPDF + Pillow 生成**唯一一张 contact-sheet.png** 拼图预览；清理临时逐页 PNG，使每轮只产生 1 张图片，避免多轮评测的图片上限导致判分失败。无 LibreOffice 时记 limitation、`status: partial`，绝不伪造 PDF/PNG。
9. `export_evidence.py`、`write_result.py`、`check_result.py`：导出逐页金标准 `slide_manifest.json`、证据映射 `evidence-map.json/.md`、讲稿 `speaker-notes.md`；组装 `result.json`（`case_id` + `output_contract` 全字段回显/映射 + `status`/`sources`/三类 `uncertainty`/`change_records`），并校验契约覆盖率与工件路径存在性。
10. `edit_deck.py`：对需要「编辑/适配起始 deck」的案例执行源保留的局部编辑，逐条记录 before/after/reason 与未动元素清单。
11. `run_pipeline.py`：一条命令串联 check → build/edit → verify → evidence → render → write_result → check_result，先写诚实骨架 `result.json`，任一步失败降级 partial 而不留空目录。

**输入**：`/input/case.json`、`task.md`、实际论文 PDF/文本、可编辑模板或起始 deck。
**输出**：`/app/output/presentation.pptx`、PDF、contact-sheet.png、`slide_manifest.json`、`evidence-map.{json,md}`、`speaker-notes.md`、`verification.json`、`render_report.json`、`result.json`。
**适用条件**：论文/研究材料按主线组织成可讲、可核验、可编辑的学术 PPT，或编辑/适配已有 deck 并保留证据映射。不做论文精读结论的重新生成、不做科研绘图的美化、不做学术写作润色。
**异常处理**：加密 PDF、扫描件、图表无法提取、公式为图片、模板缺失、占位符不足、字体缺失、页数超限、导出失败，均被识别并写入 `status`/`uncertainty`/`change_records`，返回 partial 而非伪造成功。
**最小调用示例**：`assets/deck_model.example.json` 是明确标注的合成接口夹具（虚构论文与数值，非真实案例结果），按 `SKILL.md` 末尾三条命令即可复现 check → build → verify。

## 好效果

相对「基础 Agent 直接把段落贴进幻灯片」，本 Skill 把最易出错、最难复核的环节变成确定性、可复跑步骤：

- **主线先于页面**：先按 `narrative.md` 定论证骨架再映射页序，避免按章节搬运造成的主线丢失。
- **页级证据绑定**：每页唯一主张 + 证据强度 + 逐字引文/定位 + Fig/Table 编号与论文图注清单交叉核对，防止「引用不存在的图」与「示意图冒充实验数据」。
- **数值与单位逐字**：`parse_paper.py` 存原文数字串，`check_model.py` 校验 `display` 逐字命中，搬运不改写。
- **模板约束排版**：`inspect_template.py` 先读槽位，`build_deck.py` 只填占位符、不改母版，字号下限与溢出估算护栏，不静默缩字。
- **备注与页面分离**：`check_model.py` 与 `verify_deck.py` 双重校验非复述，备注写讲法、条件、过渡与预判问答。
- **导出可复核**：真实 PDF + 单张拼图 PNG + 回读校验 + 逐条变更记录，满足「他人按记录复跑出同一版式」；预览图片数量受控，降低评测链路因图片上限失败的风险。

上述每环都有独立产物可供第三方复核（定位索引、模板勘查、页面模型、逐页金标准、证据映射、导出件、回读报告与变更记录）。本提交未臆造平台对照分数；实际质量与增益以平台固定案例、基础 Agent/Skill Agent 同输入对照和可核验记录为准。

**创新边界**：通用 LLM 直接生成 PPT 能产出文本，但做不到主线先于页面与页级证据绑定；`python-pptx`/Quarto/Pandoc 解决排版层，不解决「哪些是主结论、每页挂哪张图表、怎么讲」；商业美化工具不可复跑、无法回到论文逐项核对。本 Skill 的增量是把主线骨架、证据映射、备注分离与模板/渲染护栏固化为可执行校验与可复核产物，面向需要向评审讲清「这个结论来自论文哪里」的科研汇报场景。
