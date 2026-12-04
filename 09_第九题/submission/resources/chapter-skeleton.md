# 中英文骨架与步骤句式

按原稿编号与语言组织，先交可用段落。段内先交代该步输入和条件，之后是操作、判据和输出。参数落在实际执行的动作附近。

| 中文章节 | English counterpart | 已填合成句 |
|---|---|---|
| 2.1 方法步骤 | 2.1 Processing steps | 对去均值的振动窗计算 RMS。仅将 RMS 不超过 35 mV 的窗口写入候选集。 / We computed RMS for each mean-centered vibration window and retained windows with RMS at or below 35 mV. |
| 2.2 实验设置及数据 | 2.2 Experimental setup and data | 在验证集选阈值，并锁定后用于测试集。 / We selected the threshold on the validation subset and kept it fixed during testing. |
| 2.3 对照和评价 | 2.3 Comparators and evaluation | 在两组共同的 20 个测试窗上计算接受比例。 / We computed the acceptance fraction over the 20 test windows shared by the two arms. |
| 2.4 复现与限制 | 2.4 Reproduction and limits | 现有登记可复算计数。重做窗口筛选还需原始波形。 / The registry supports recalculation of counts. Repeating window selection requires the raw waveforms. |

一个编号覆盖相邻多步时可拆成两个句子。合成示例的英文逐项保留阈值不等号、固定阶段、两个分母及外部比较的限制。
