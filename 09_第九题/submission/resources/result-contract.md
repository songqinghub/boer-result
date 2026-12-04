# 原始交付契约与示例

优先逐项读 `case.json/output_contract` 和任务原文。保留原 `case_id` 的类型和值。任务明示为正文内嵌时写足完整文本，明示外置时将实际文件放进输出根并填其相对路径。需要两者时同时交付。改稿、证据、状态和作者待核分别放在原契约字段，契约有额外字段的限制时避免增设键。

合成示例中的以下 JSON 只是填好的模板。正式任务使用其原始字段和名称。

```json
{
  "case_id": 909,
  "status": "partial",
  "deliverables": {"chapter": "section.md", "parameter_table": "parameters.md"},
  "notes": {"primary_n": 20, "secondary_n": 16, "threshold": "35 mV"},
  "evidence": ["registry.json#/entries/0", "run.txt:L3", "errata.txt:L1-L2"],
  "uncertainty": [{"type": "missing_material", "at": "protocol.txt:L9", "detail": "Raw waveforms unavailable."}],
  "changes": ["Use the corrected denominator for the timing metric only."]
}
```

验收命令读取原始契约。它支持常用 JSON Schema 结构 `type`、`properties`、`required`、`items`、`enum`、`const`、`additionalProperties`、内部引用、部分范围规则，以及顶层 `result_schema` 或 `required_fields` 等明确声明。`required_artifacts` 可列文件，或用对象的 `path` 与 `result_pointer` 对应一个路径字段。字段也可标 `format: relative-path` 或 `x-output-file: true`。复杂 Schema 关键词、说明文字或未识别契约要回原件人工核对。避免把任务示例当固定值。

工作回读 JSON 的八项键在示例 `review.json` 中可直接查阅。每条记录可有 `sources` 和 `outputs` 数组，以 `{"file":"chapter.md","from":"output","at":{"kind":"line","line":6}}` 定位文件。内嵌正文可用 `{"file":"result.json","from":"output","at":{"kind":"json_pointer","pointer":"/chapter"}}`。源文件默认从输入根查找。记录显示为人工回读目标，执行者须亲自比对科学含义。
