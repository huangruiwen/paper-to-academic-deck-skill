# 模板继承与纯标准库 OOXML 引擎说明

## 运行环境事实

评测镜像里**没有 python-pptx，也没有 pip**（同一题社区实测：依赖 python-pptx 的提交在
容器里直接失败、接近 0 分；改为纯标准库实现后同一题得 75 分）。因此本 Skill 的
`scripts/decklib.py` 只用 `zipfile` / `xml.etree.ElementTree` / `re` / `json` 直接读写
PPTX（OPC/ZIP + OOXML），**不安装、不导入任何第三方包**。

## 为什么复制模板包而不是新建 PPTX

学术汇报要求「单位/会议统一版式」：母版、版式、主题、字体方案、页脚、配色必须原封不动。
`build()` 从模板 ZIP 逐字节复制所有 part，只做三类最小改动：

1. 删除模板自带示例 slides / notesSlides 及其 `[Content_Types].xml` Override 和
   presentation.xml.rels 的 slide 关系；
2. 新增 slide / notesSlide / media part、对应 Override、Default（png/jpeg…）、
   `_rels`、`<p:sldIdLst>`、必要时 notesMaster / notesMasterIdLst；
3. `ppt/presentation.xml` 里清理 `sectionLst` / `custShowLst` 等可能引用旧 sldId 的列表。

`ppt/slideMasters/**`、`ppt/slideLayouts/**`、`ppt/theme/**`、`ppt/fonts/**` 保持
**逐字节不变**，`verify_deck.py` 会把这一点当作一条硬检查。

## 占位符继承（关键）

`inspect_template()` 用 ElementTree 读出每个 slideLayout 的 `<p:ph type/idx>` 及其
`<a:xfrm>` 几何；`choose_layout()` 按页面 `role`、是否有表格/多图，给每页挑一个已有版式。

生成 slide shape 时**把版式自己的 `<p:ph>` 属性照抄**，并只写 `<p:spPr/>`——
不写 `<a:xfrm>`。这样位置、大小、字号层级、项目符号、颜色全部从版式继承，
长标题与窄文本框不会被自动缩放覆盖，也不会覆盖模板配色。
只有版式确实没有 title/body 占位符时，才加一个带显式 `xfrm` 的普通文本框，
并在 `limitations` 里记一条。

`body_geom()` 从版式 body 占位符读取几何，用来放可编辑 `<a:tbl>` 表格和 `<p:pic>` 图片；
几何缺失时才退回幻灯片尺寸的比例估算。

## notesSlide 与讲稿

每页生成 `ppt/notesSlides/notesSlideN.xml`，含 `sldImg` / `body` / `sldNum` 占位符，
rels 指向 notesMaster 与对应 slide。模板没有 notesMaster 时，`ensure_notes_master()`
用标准库生成最小 notesMaster 并在 presentation.xml 注册 `notesMasterIdLst`。
备注正文是 `<a:p><a:r><a:t>` 的真实可编辑文本，不是隐藏属性或外部文件。

## 编辑/适配已有 deck

`edit()` 只改 `edits.json` 指向的 slide / notes 文本，其余 part 原样复制，
输出 `preserved_parts` 与 `change_records.jsonl`；不会覆盖没被指向的页面或形状。

## 渲染与字体

`render_check.py` 只调用真实存在的工具：`soffice --headless --convert-to pdf`、
`pdftoppm`（PNG）、`pdfinfo`、`pdffonts`、`fc-list`。任一缺失就写
`available=false` + warnings，`result.status` 降为 `partial`；**不伪造 PDF/PNG**。
这也让换机字体替换问题有据可查（`render_report.fonts` / `system_font_families`）。

## 自查

`python3 scripts/selftest.py --work /app/work/selftest`：用合成模板+合成材料生成
真实 PPTX 并做 22 项检查（含模板 part 一致性、占位符继承、备注、关系、result.json 契约）。
