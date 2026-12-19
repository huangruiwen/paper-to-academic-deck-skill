# 图表引用、证据保留与不确定性记录

## 一页一证据

每页的 `claim_evidence` 必须同时给出：

- `quote`：能在 `paper.json.raw_text`（归一化空白后）**逐字命中**的原句或图注；
- `locator`：`Fig N` / `Table N` / `Sec N` / `p.N` 之一或多个，编号必须出现在
  `paper.json.figures` / `paper.json.tables` 的清单里；
- `source`：实际材料文件名。

`check_model.py` 会在构建前拦截：引文非逐字、图号不存在、数字串不在 `numbers` 里、
备注复述页面、要点超 7 条。警告（如长要点、术语密度）应人工看一眼再决定是否改。

## 不改写事实

- 数字、单位、±、百分比、p 值、n、方法名称、图注：从 `paper.json.numbers` / 图注逐字复制。
  不换算（`mg` ↔ `g`）、不取整、不加「约」、不补正负号。
- 图注里的条件（温度、样本量、误差棒含义、统计检验）放到 `notes.emphasis` 或页内要点，
  不能丢——丢了就是把示意图当实验数据或把他人结果当本文结果。
- `assets[].kind`：图注含 schematic / illustration / workflow / overview 等判为 `schematic`，
  若被用作强量化证据，`check_model.py` 会给警告；示意图不得承载数值结论。
- 图中数值若无法从文字层取得，明确写 `cannot_judge`，不做目测估算。

## 讲稿备注与页面分离

`compose_notes()` 生成的备注包含：transition / prose / emphasis / supplement / Q&A /
逐字证据引文 / 主定位。前四项是讲解内容；末两项是证据留痕，不算复述页面。
`check_model.py` 只拿叙述部分与标题+主张算词重叠，超过 0.75 判错。

## 页级金标准与可复核性

- `slide_manifest.json` 记录每页**实际写入的文本**、占位符 `<p:ph>`、使用的版式、
  表格数据、图片路径与备注——这是页级金标准，第三方可据此逐页比对。
- `evidence-map.json` / `evidence-map.md` 把 claim ↔ quote ↔ locator ↔ strength ↔ layout 列成表。
- `verification.json` 回读 PPTX 比对文字、占位符继承、备注、关系完整性，以及模板
  master/layout/theme 是否逐字节未变。
- `render_report.json` 记录 PDF 页数、PNG 预览、字体嵌入/系统字体；缺渲染器时写
  `available=false`，绝不生成假 PDF。

## 三类不确定性（题面要求分别说明）

`result.json.uncertainty` 是对象数组，每条带 `category`：

- `material_missing`：材料缺页、无文本层、无图注、内嵌图无法提取、字体缺失等；
- `cannot_judge`：契约字段无法映射、图意无法判断、数字无来源；
- `run_failed`：渲染/校验/导出失败、无 office renderer、无 PDF 产出。

`limitations` 记录构建与渲染限制，`change_records` 记录每次编辑（op、页号、
before/after、reason）与限制项；`status` 取 `complete` / `partial` / `failed`。
**宁可 partial，也不要把失败写成成功。**
