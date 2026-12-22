# CRP-Agent 课程报告

[图不变量不等式的发现与检验](main.pdf) 共 25 页。第 1 页说明研究范围，第 2 至 13 页说明 LangGraph 工作流、状态字段、判定标签、记忆与数学工具，第 14 至 18 页分析完整的线性实验，第 19 至 24 页集中给出数学论证，第 25 页提供复核说明与参考文献。

## 线性实验的公开证据

|文件|内容|
|---|---|
|[linear1906.json.gz](evidence/linear1906.json.gz)|运行设置、决策与每轮工具观测。解压后为 JSON，略去本地记录时间|
|[linear_progress.csv](evidence/linear_progress.csv)|图 2 的逐轮原始计数，待复核数按进入留出节点之前的状态累计|
|[linear_stats.json](evidence/linear_stats.json)|分来源统计、批内筛选、反例库命中及修正效果|
|[linear_candidates.md](evidence/linear_candidates.md)|91 条保留记录的公式与取等数，以及事后分类|
|[linear_witnesses.json](evidence/linear_witnesses.json)|新增图族推翻的 28 条候选及反例边表|

在根目录安装[依赖](../crp_agent/agent_v2/requirements.txt)后，执行以下命令。两者都不调用模型。

~~~sh
python report/linear_review.py
python report/linear_review.py --replay
~~~

第一条按保存的事件重建统计表、核对全部形式键、执行附录 E 的有限计算并检验 20,196 个补充构造。第二条还会固定历史动作，重新求解所有形式并验证工作流记录，包含第一条的工作。复核程序不会将新的判定写回原始实验目录。重放验证保存的动作产生的计算后果，不能验证证明中的演绎推理或模型重复采样是否稳定。

## 源文件与编译

[主文件](main.tex)引用[结果分析](linear_results.tex)、[附录](linear_appendices.tex)、[整体架构图](figures/crp_architecture.pdf)和[累计曲线](figures/linear_curves.tex)。架构图另提供 [PNG](figures/crp_architecture.png)、[SVG](figures/crp_architecture.svg) 与 [TikZ 源码](figures/crp_architecture.tex)。在本目录运行 `.\build.ps1 -JobName main` 可生成 main.pdf。通用中文 TeX Live 环境可执行两次 `xelatex main.tex`。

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
