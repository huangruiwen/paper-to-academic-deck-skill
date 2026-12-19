# 运行契约与 result.json

## 输入

- `/input/case.json`：case id、听众/时长/页数约束、`output_contract`，可能嵌套在
  `case` / `task` / `constraints` 里。键名可能是 `output_contract`、`outputContract`、
  `output`、`output_schema`、`outputSchema`、`contract`、`result_contract`。
- `/input/task.md` 与真实材料/模板/起始 deck：以 `find /input` 的实际路径为准。
- PDF 解析拿到的是**真实 PDF，没有预先抽好的答案层**；必须自己读文件。

## 输出位置

`/app/output` 放最终产物；`/app/work` 放中间文件。`result.json` 必须包含 `case_id`
和 `output_contract` 点名的**每一个字段**。`write_result.py`：

1. 读取 contract（dict 或 list，或 `{"fields":[...]}` / `{"required":[...]}` 形式），
   把 spec 原样回显在 `output_contract`；
2. 对每个字段名用 `infer()` 映射到已计算产物（deck / evidence map / PDF / previews /
   notes / pages / status / sources / uncertainty / change_records / limitations /
   presentation / verification / render …）；
3. 确实无法映射的字段置 `null`，写进 `null_reasons`，并在 `uncertainty` 里记
   `cannot_judge`，不猜值、不假装完成。

## 标准字段

`case_id`、`status`、`sources`、`uncertainty`、`change_records`、`deliverables`、
`presentation`（含 `pages` 页级证据映射）、`template`、`render`、`verification`、
`model_check`、`limitations`、`output_contract`、`null_reasons`，再加 contract 点名的字段。

`status`：`complete`（可编辑 deck + PDF + 预览 + 校验通过且无阻断限制）、
`partial`（已产出但有限制）、`failed`（无可编辑 deck）。

## 诚实规则

- 源里找不到的数字写「not found in source」，不用记忆估算。
- 无法忠实展示的图 `omit` 并写原因，不用编造的图替代。
- 模板没应用成功 → `limitations` 记录，不宣称模板合规。
- 导出失败保留 `.pptx`，标 `partial` 并写真实错误，不伪造 PDF。
- `run_all.py` 在 build 之后就写一次早期 `result.json`，预算耗尽也不会颗粒无收。

## 第三方复跑自查

1. `result.json.sources` 与实际读取的文件一致；
2. 每页 `claim_evidence.quote` 是 `paper.json.raw_text` 的逐字子串，`locator` 的图/表号存在；
3. 页面数字是 `paper.json.numbers` 的逐字串；
4. `slide_manifest.json` 的逐页文字与 `rendered/*.png` 一致；
5. `render_report.json` 的 PDF 页数 = 幻灯片数；
6. `change_records.json` 解释每次编辑与每条限制；
7. `verification.json` 证明模板 master/layout/theme 未被改动、占位符继承几何/字号。
