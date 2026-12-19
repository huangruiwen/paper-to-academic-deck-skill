# 提交说明

## 好任务：解决什么真实问题，为什么值得做

把论文变成学术 PPT，本质是**结构重写**而不是把段落切块贴进页面。真实的科研汇报要求
「一页一个主张，主张背后挂着论文里具体的图、表、章节或数据」，还要在单位/会议给定的
母版版式里排得下、讲得通、打开就能放映，并且别人能按记录复跑出同一版式。

现有 Agent 最典型的失败不是做不出幻灯片，而是产出进不了科研流程：主线丢失、图号与正文
引用错位、示意图被当实验数据、数值单位在搬运中被改写、长句溢出或自动缩成看不清的字号、
模板标题页脚配色被覆盖、备注复述页面文字、导出 PDF 或换机后字体崩坏。这些错误让一份
「看起来像 PPT」的文件无法被核验，也无法在组会/会议里真正使用。

本题值得做，是因为它把「论文信息如何变成可讲、可核验、可编辑的页级表达」这条链路
变成了可测量、可复用的工程能力：主线是否吻合论文贡献、每页能否回溯到论文证据、
成品能否在指定模板与软件版本里打开编辑，三件事都有客观凭据。

本作品选择一个明确问题作为最小成果：**在固定模板与页数约束下，生成带逐页证据映射、
可编辑占位符、独立讲稿备注和真实渲染检查的学术 PPT**，并用一套能在评测镜像里真正跑通的
纯标准库引擎实现。

## 好作品：方案怎么用，关键流程、输入输出和适用条件

作品是 `SKILL.md` + `scripts/` + `assets/` + `references/` 的纯文本 Skill 包，安装到
`/skills/weekly-skill` 后由官方 Harness 在 3 个固定案例上调用。

**关键流程（六步）**

1. `parse_material.py` 读真实 PDF/材料 → `paper.json`：逐页文本、章节、图/表编号+页码+图注、
   逐字数字串、可提取内嵌图片。这是后续一切事实的唯一来源。
2. Agent 读 `/input/case.json`、`task.md` 与 `paper.json`，按论文贡献定主线
   （问题→缺口→方法→决定性证据→结论→局限），在 `deck-model.template.json` 骨架上
   逐项填实 `deck-model.json`：每页一个 `claim`、证据强度、逐字引文与 Fig/Table/章节/页码定位、
   短语化要点、表格/图片、与页面分离的讲稿备注。
3. `check_model.py` 构建前门禁：引文逐字命中、图号存在、数字逐字、备注不复述页面、
   要点密度、页数上限。
4. `build_deck.py`/`decklib.py` 生成可编辑 PPTX：**复制模板 ZIP 逐字节保留母版/版式/主题/
   页脚/配色**，只写 `<p:ph type/idx>`、不写 `<a:xfrm>`，让位置、字号、项目符号、颜色
   继承版式；每页生成真实 notesSlide（含 notesMaster 兜底）；表格为可编辑 `<a:tbl>`。
   题面要求编辑已有 deck 时走 `--start`/`--edits`，未指向的元素逐字节保留并列入变更记录。
5. `verify_deck.py` 回读比对逐页文字、备注、占位符继承、关系完整性和模板逐字节一致性；
   `export_evidence.py` 产出页级金标准 `slide_manifest.json`、证据映射表、讲稿与变更记录。
6. `render_check.py` 用真实 soffice/pdftoppm 生成 PDF/PNG 并记录字体；
   `write_result.py` 组装 `result.json`（`case_id` + `output_contract` 全部字段 + 三类
   `uncertainty` + `limitations` + `change_records`）。`run_all.py` 一条命令串起全链路，
   并在 build 之后先写一份诚实的部分结果，防止预算耗尽颗粒无收。

**输入输出**：输入是真实论文/材料、真实模板或起始 deck、case 的听众/时长/页数与契约；
输出是 `/app/output` 下的 `presentation.pptx`、`slide_manifest.json`、
`evidence-map.json/.md`、`speaker-notes.md`、`verification.json`、`render_report.json`、
`rendered/presentation.pdf` + PNG、`change_records.json`、`result.json`。

**适用条件与关键工程决策**：评测沙箱**没有 pip 与 python-pptx**（社区实测结论），
因此全部脚本只用 Python 3.9+ 标准库，直接改写 OOXML 包；可选工具
（pdftotext/soffice/pdftoppm/pdffonts/fc-list）存在才用，缺失时如实写
`available=false`、`status=partial`，绝不伪造 PDF 或假装模板合规。
`SKILL.md` 的 YAML frontmatter 严格合法（name/description、闭合 `---` 单独成行），
保证 Skill 能被容器加载。

**异常处理**：PDF 无文本层/加密 → 用题面 pdf-render/ocr 工具或标 `material_missing`；
模板缺占位符 → 加自由文本框并记 limitation；页数超限 → 删支撑页保留主线必需页；
图无法提取/公式为图片 → omit 并保留图注与编号；字体缺失/换机崩版 → 记录字体清单，
不擅改主题字体；契约字段无法计算 → 置 `null` + `cannot_judge` + `null_reasons`。

## 好效果：有无对比、效果如何

**平台对照**：本题的 3 个固定案例、基础 Agent/加载 Skill 的公平对照与白板由平台统一提供，
参赛者不提供隐藏测试或白板，也不自报平台分数。本提交不含预制答案、不含正式案例结果，
`assets/deck-model.example.json` 与 `examples/minimal_call.md` 均明确标注为合成接口夹具。

**本地可复核的运行证据**：`scripts/selftest.py` 用合成模板+合成材料跑完整链路，
22 项检查全部通过，包括：模板含 master/layout、模型门禁、生成可编辑 PPTX、
页数一致、无悬空关系、占位符无显式 xfrm（真正继承版式）、每页有备注、
`result.json` 含 `case_id` 与全契约字段、状态诚实、证据映射/讲稿/校验/渲染报告/变更记录齐备。
在无 office renderer 的机器上它如实给出 `partial` + `run_failed`，而不是假造 PDF。

**预期增益的机制（非平台分数）**：相对「直接用通用 PPT 生成工具或手工排版」，
本方案把主线提取、图表编号对齐、备注分离、模板占位符继承、渲染与字体核查固化为脚本门禁：
- 质量：图号/引文/数字逐字核对与页级金标准，直接针对「张冠李戴、数值改写、备注复述、
  模板被覆盖」这几类常见失分；
- 效率：一条 `run_all.py` 命令完成解析→校验→生成→回读→证据导出→渲染→结果组装，
  减少人工修改页数与端到端耗时；
- 可验证：模板 part 逐字节比对、渲染报告页数字数/字体、`change_records`、`uncertainty`
  三类，供第三方在相同模板与软件版本下复跑同一版式。

实际的质量增益、效率增益与创新增益以平台固定案例与基础 Agent 对照结果为准。
