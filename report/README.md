# CRP-Agent 课程报告

[图不变量不等式的发现与检验](main.pdf) 共 20 页。第 1 页说明研究范围，第 2 至 13 页说明 LangGraph 工作流、状态字段、判定标签、记忆与数学工具，第 14 至 18 页分析目标分布、取等记录、探索进度、反例复用与修正效果，并讨论实验局限和改进方向。第 19 至 20 页分别列出已有证明和待证明的关系。

[独立运行与迭代记录](iterations.pdf)共 7 页。第 1 页列出开发阶段与主实验，第 2 至 4 页追踪决策、阶段进度和修正，第 5 页记录最终复核，第 6 至 7 页列出候选。

[期末汇报 PPT](CRP-Agent-final.pptx)保留课堂汇报时的分步统计。原留出集通过 91 条，再排除 28 条。新版 PDF 将两步合并复核全部 95 条，最终保留的 63 条相同。

## 线性实验的公开证据

|文件|内容|
|---|---|
|[linear1906.json.gz](evidence/linear1906.json.gz)|原始运行记录，含原留出判定（91 条通过），不覆盖原日志|
|[linear_progress.csv](evidence/linear_progress.csv)|逐轮原始计数，待复核数按进入留出节点之前的状态累计|
|[linear_stats.json](evidence/linear_stats.json)|分来源统计、批内筛选、反例库命中及修正效果|
|[linear_candidates.md](evidence/linear_candidates.md)|扩展复核后 63 条候选的公式、取等数及证明状态|
|[linear_witnesses.json](evidence/linear_witnesses.json)|历史复核新增的 28 条反例|
|[linear_holdout_failures.json](evidence/linear_holdout_failures.json)|扩展留出集排除的 32 条公式、原状态和最大违反样本|

[结构留出表](../crp_agent/data/holdout_structural.csv.gz)由团的不交并、完全多部图和锥图构成。可在根目录运行 python -m crp_agent.agent_v2.holdout 重建。该表按用途单独加载，不按阶数重新分配到验证集。

在根目录安装[依赖](../crp_agent/agent_v2/requirements.txt)后，执行以下命令。两者都不调用模型。

~~~sh
python report/linear_review.py
python report/linear_review.py --replay
~~~

第一条核对全部形式键，执行第 411 轮的有限计算，并调用第五节点的复核函数重新检验 95 条公式。构造图族在首次运行后选定。扩展复核排除 32 条，保留 63 条。第二条还会固定历史动作，重新求解所有形式并验证工作流记录，包含第一条的工作。复核程序不会将新的判定写回原始实验目录。重放验证保存的动作产生的计算后果，不能验证证明中的演绎推理或模型重复采样是否稳定。

## 源文件与编译

[主文件](main.tex)引用[结果分析](linear_results.tex)、[附录](linear_appendices.tex)、[整体架构图](figures/crp_architecture.pdf)。架构图另提供 [PNG](figures/crp_architecture.png)、[SVG](figures/crp_architecture.svg) 与 [TikZ 源码](figures/crp_architecture.tex)。在本目录运行 `.\build.ps1 -JobName main` 可生成 main.pdf。[运行记录源码](iterations.tex)与主报告共用[目标分组表](target_table.tex)、[进度图](progress_chart.tex)与附录。在配有中文支持的 TeX Live 环境中，分别执行两次 `xelatex iterations.tex` 和 `xelatex main.tex`。

## 早期开发材料

[中期报告](midterm.pdf)与[中期源码](midterm.tex)独立保留。下列调试用于了解开发历史，均不进入本次 1,906 轮实验的统计。

|实验|记录用途|
|---|---|
|[运行 01](evidence/inequality_live01.json)|八轮调试，发现动作使用不当|
|[运行 02](evidence/inequality_live02.json)|六轮回归，第 4 轮得到色数上界|
|[运行 03](evidence/inequality_live03.json)|十二轮研究，在第 5 轮触发预算暂停后继续|
|[运行 04](evidence/inequality_live04.json)|十轮开发案例，第 5 至 6 轮与第 8 至 9 轮分别展示改进与失败|
|[64 轮运行](evidence/afternoon64.json)|常规模式下的 52 次模型提议与 12 次规则提议，正常触发停滞结束|

各文件均包含配置和事件。decision 记录模型或规则的选择及说明，outcome 记录程序实测结果。运行 03、04 另有 contexts 和 analysis，分别保存模型看到的部分上下文和运行分析。公开文件不含接口密钥、原始数据库或私人笔记。

### 早期实验离线复核

安装[项目依赖](../crp_agent/agent_v2/requirements.txt)后，在仓库根目录执行以下命令。

~~~sh
python report/replay.py --check-data
python crp2.py test
python scripts/check_inequality_run.py
python scripts/check_exploration.py report/evidence/afternoon64.json
~~~

第一条命令根据原始边表重算不变量，重放已保存的模型动作，并核对运行 03、04 的记忆摘要和修正效果。省略 --check-data 可以跳过全表重算。第二条运行单元及集成测试。第三条使用模拟模型回复，在两个进程之间恢复研究。第四条将 64 轮记录中的 52 条模型决策循环用作模拟回复，复现开发阶段的 150 轮测试。上述程序均无需付费请求。第一条还会执行[补充核验](check_afternoon.py)，复算第 23 轮的反例，并用有理数和整数运算检查第 43 轮显示式证明的有限步骤。程序不验证证明中的逻辑推导。真实模型的使用方法见[运行指南](../crp_agent/agent_v2/README.md)。
