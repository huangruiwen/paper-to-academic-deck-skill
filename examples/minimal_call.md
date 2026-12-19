# 最小调用示例（合成夹具 · 示意输出）

> 本页全部内容为**示意**：材料、模板、页数与输出都是合成接口夹具，不是真实论文、
> 不是平台固定案例、不是预先写好的答案。正式案例由平台在评测时提供。

## 输入（示意）

- `synthetic.txt`：`Synthetic fixture: this page is an interface example. / Fig. 1 A placeholder plot showing 12 % improvement (n = 3). / Conclusion: The pipeline is runnable.`
- `synthetic-template.pptx`：由 `make_minimal_template()` 用标准库生成，含 1 个 slideMaster、
  2 个 slideLayout（title / obj）、theme。
- `case.json`：`{"case_id":"SELFTEST-SYNTHETIC","max_slides":8,"output_contract":{...}}`
- `deck-model.json`：见 `assets/deck-model.example.json`（3 页骨架）。

## 调用

```bash
export SKILL=/skills/weekly-skill
python3 "$SKILL/scripts/selftest.py" --work /app/work/selftest
```

等价的分步调用（正式案例用真实路径替换夹具路径）：

```bash
python3 "$SKILL/scripts/parse_material.py" synthetic.txt -o work/paper.json
python3 "$SKILL/scripts/check_model.py" assets/deck-model.example.json \
  --paper work/paper.json --case case.json --out work/model-check.json
python3 "$SKILL/scripts/run_all.py" --case case.json \
  --model assets/deck-model.example.json --template synthetic-template.pptx \
  --material synthetic.txt --out output --work work --expected-slides 3
```

## 示意输出（示例，非评测结果）

```
{"status":"pass","n_checks":22,"failed":[]}
```

`output/` 下示意产物：`presentation.pptx`（3 页可编辑）、`slide_manifest.json`、
`evidence-map.json/.md`、`speaker-notes.md`、`verification.json`、`render_report.json`、
`change_records.json`、`result.json`。本地若无 soffice，`result.json.status` 会是
`partial`，`render_report.json.available=false`，并在 `uncertainty` 里记 `run_failed` —— 
这正是「诚实降级」的示意，不是假装导出成功。
