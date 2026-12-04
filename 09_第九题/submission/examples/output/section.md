# 2 方法与实验

## 2.1 方法步骤

对 VibWindows v2.1 的每个窗口减去窗口内均值，计算以 mV 表示的 RMS。A 组采用正式运行 E17 的生效阈值，在 RMS 不超过 35 mV 时将窗口写入接受索引。固定门控 Fixed Gate v1.0 对同一批测试窗生成 B 组比较索引。

## 2.2 实验设置与划分

按仪器批次预先锁定 12 个校准窗、8 个验证窗和 20 个测试窗。用校准窗校正基线，在验证窗选择阈值，将固定阈值用于测试。T2 由 E17 生成，E40 复用了该结果。E17 使用 CPU、Python 3.11.7 和 VibGate 2.4.1，测试以固定排序执行一次，两组共用种子 19 和处理预算。

## 2.3 对照与评价

A、B 两组在同一批测试窗上分别接受 18/20 和 17/20。A 组报告计时 35 ms，该汇总来自 16 个含完整计时戳的测试窗（T2 脚注 a）。外部 X4 登记给出 17/25。其窗口选择和处理预算未提供，无法估计与本实验的差异。

## 2.4 复现条件与限制

现有汇总可复算接受比例。重做窗口筛选所记录的命令为 `python run_gate.py --manifest vibwindows-v2.1.json --split test --seed 19`，还需原始波形、该脚本和 B 组冻结实现。采样率变化时应重新核对阈值适用性。

# 2 Methods and experiments

## 2.1 Processing steps

We subtracted the within-window mean from each VibWindows v2.1 window and computed RMS in mV. Arm A used the effective threshold from the formal E17 run and added each window with RMS at or below 35 mV to the acceptance index. Fixed Gate v1.0 produced the Arm B comparison index for the same test windows.

## 2.2 Experimental setup and partitioning

We fixed the split by instrument batch in advance, with 12 calibration windows, 8 validation windows, and 20 test windows. We calibrated the baseline on the calibration windows, selected the threshold on the validation windows, and kept it fixed during testing. E17 produced T2, which E40 subsequently reused. E17 ran on CPU with Python 3.11.7 and VibGate 2.4.1. Testing used a fixed order and one run, with a shared seed of 19 and the same processing budget for both arms.

## 2.3 Comparators and evaluation

Arms A and B accepted 18/20 and 17/20 windows from the same test set, respectively. Arm A reported a timing of 35 ms over 16 test windows with complete timestamps (footnote a of T2). The external X4 record reports 17/25. Its window selection and processing budget were unavailable, so the difference from our experiment could not be estimated.

## 2.4 Reproduction and scope

The summaries support recalculation of acceptance fractions. The recorded window-selection command is `python run_gate.py --manifest vibwindows-v2.1.json --split test --seed 19`. Repeating the procedure requires the raw waveforms, that script, and the frozen Arm B implementation. The threshold should be rechecked if the sampling rate changes.
