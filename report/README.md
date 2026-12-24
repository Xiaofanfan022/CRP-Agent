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
