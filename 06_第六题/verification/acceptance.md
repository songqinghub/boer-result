# 完整实现验收表

题号 product-arena-02-7051d92d。A、B、C 是独立从原件执行的自编案例。相对证据位置以本验收目录为起点。语义和引用支撑由编辑复核，程序检查已经提出的改动。

| 功能 | 实现文件 | 正例 | 反例 | 成品或运行结果 |
| --- | --- | --- | --- | --- |
| 读实际原件、任务、词表与底稿，保留原案标识 | SKILL.md 第 0 节、src/workflow.py | A 数字 ID，B 字符串 ID，C 有决策底稿 | 把数字 ID 写成字符串 | 运行/base/A–C/work/intake.json；完整行为/minimal/work/reject-result.log |
| 体裁与输入形态 | references/register-guide.md、src/prepare.py | A 期刊、B 会议稿与中英混排、C 审稿回复 | 目标体裁未定 | 完整行为/missing-and-unknown/output/result.json 交中性语体。学位论文与基金覆盖规则，未分别实跑 |
| 触发、语言方向、译与润留痕 | SKILL.md 第 0、2 节 | B 分记翻译及英文语法 | 仅内容问答 | 运行/base/B/output/sentence-review.md；路由反例.md |
| 动笔前冻结、术语优先级与首现 | references/terminology-template.md、src/revise.py | B 首现展开，C 保留单次关键概念 | CRT 和 CAR 冲突 | 运行/base/B、C/work/terminology-frozen.json；完整行为/term-conflict/work/audit.json |
| 最小编辑、完整对照与拆并句 | SKILL.md 第 2 节、src/prepare.py、src/revise.py | A 修一处主谓且保留其余五句，B 分记 6 句 | 正确 may 句保持，拆句仍找回术语 | 运行/base/A–C/output/sentence-review.md；完整行为/term-split/work/edits.json；源码教学例 |
| 逐句另审及五级框架 | references/hedge-strength.md、src/revise.py | 逐条保留证据强度 | only 移位、may→will、关联→因果、未检出→等效 | 完整行为中的四个反例及 restored 工件；运行/base/A–C/work/semantic-audit.md |
| 数值和指向、否定量词、因果、强度及措辞 | references/hedge-strength.md、SKILL.md 第 3、4 节 | A 各组 medians 与引用，B 阈值与区间 | 端点丢失、分组互换、阈值翻转和支撑句变化 | 完整行为/checks.json 留机械命中与漏报，人工稿保留实际保护项；小修逐项复跑 |
| 回读、事实裁决与补充证据 | SKILL.md 第 4 节、src/workflow.py | C 底稿区分已完成和计划 | 条件不同的底稿、缺图版 | 运行/base/C/work/semantic-audit.md；完整行为/missing-and-unknown/output/result.json；路由反例.md |
| 落草稿、长稿分段、乱码 | src/workflow.py、src/prepare.py、SKILL.md 异常 | 长稿盘点 880 个位置，交前两节；保留公式块 | 乱码第 2 行，整稿附件缺失 | 完整行为/long-progress/work/progress.json、output/partial.md、invalid-encoding/work/intake.json；formula 原字在 B 成稿 |
| 合同、可编辑稿和真预览 | SKILL.md 第 5 节、src/check_result.py | 默认合同 A/B，封闭合同 C，DOCX/PDF/PNG | 错误 ID；本地 Word COM、LibreOffice 不可用 | 运行/base/C/work/deliverable-check.json、Office/contract-check.json。Office 以 Aspose 实际渲染，已目视打开带评估水印的一页预览 |
| YAML、README、自检和五组例 | src/reproduce.py、SKILL.md、README.md、references、examples | 正常入口和清单 | 因缺体裁附件失败，YAML 无 description 失败 | 完整行为/{present,attachment-missing,yaml-invalid}/logs/run.log；源码教学示例 |
| 冻结、解包复跑及源码 ZIP 一致 | src/reproduce.py、run_checks.py | ZIP 根级入口、CRC 和逐文件哈希 | 解包后的缺附件和无效入口 | 完整实现的 ZIP 与 SHA‑256；完整解包/结果 下的实跑证据 |

完整包行为验收执行 64 次工作流命令和 3 次自检，三份独立稿件各 1 次。长稿在计划的第 2 节停止，验证实际局部交付和继续位置。四组语义反例使用编辑员逐项重读得到的命题注释。
