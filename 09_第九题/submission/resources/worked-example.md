# 一次完整的合成运行

从 README 命令启动已解包 Skill。案例数字标识 909 要保留为数字。任务要外置的两件可编辑文件落在输出根，临时清点和核验写在工作目录。打开输入案例、任务和每个已登记的原件。

1. 在 `registry.json#/entries/0` 找到 E17 的 T2 产物。下一条表明 E40 复用。P02 同样有 35 mV 和 35 ms，归属为先导。提取工作报告把这些值都展示，正文按产物匹配 E17。
2. 读 `run.txt` 的 L2–3 确认 40 mV 是配置，35 mV 是生效值。看 `protocol.txt` 的 L2–5，把该值放在接受判据。数据用途和划分见 `data/task.md`，CPU 环境还可由 `case.json#/research/environment` 交叉查软件版本。
3. T2 主要接受比例分别为 18/20 和 17/20。次要计时读数 35 ms 从 E17 取得，计时分母按脚注由 18 更新到 16。X4 只登记 17/25，缺少窗口选择与处理预算。把这些条件写入两个语言的对应段落。
4. 打开 [成稿](../examples/output/section.md)、[参数表](../examples/output/parameters.md) 及 [结果](../examples/output/result.json)。把 `review.json` 作为验收器的工作输入，逐项照其锚点回读。现有输入不足以重做波形筛选，因此结果状态为 partial。

例中 `metrics.json` 使用 JSON Pointer。若实际原件为 CSV 或 TSV，在验收记录中引用表行、列名和原始物理行。若原件为 PDF 原表或脚注，按物理页、表号和面板锚定，读取原页后写结论。
