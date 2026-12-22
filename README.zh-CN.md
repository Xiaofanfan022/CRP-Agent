![CRP-Agent 图不变量不等式的发现与检验](assets/cover.png)

[English](README.md) · **简体中文**　|　[课程报告 PDF](report/main.pdf) · [候选索引](report/evidence/linear_candidates.md) · [实验复核说明](report/README.md)

# CRP-Agent

一张推翻猜想的图，能否帮助智能体提出更好的猜想？CRP-Agent 在九个图不变量之间寻找线性不等式。语言模型选择变量及其符号，线性规划确定系数，图论算法寻找反例。程序逐轮保存决策和计算结果，支持离线重放。

## 一次连续两轮的研究

第 2 轮，智能体尝试用独立数 $\alpha$ 和匹配数 $\nu$ 估计边数 $m$ 的上界。拟合得到的关系在发现集的 13,598 张图上均成立。

$$m \leq -2\alpha + 3\nu + 19$$

星图 $K_{1,8}$ 有 8 条边，但上式右端只有 6。第 3 轮，智能体根据反例引入顶点数 $n$。修正后的上界在原星图上成立，却被完全二部图 $K_{2,8}$ 推翻。

| 检验图 | 实际边数 | 第 2 轮上界 | 第 3 轮上界（近似） |
| --- | ---: | ---: | ---: |
| $K_{1,8}$ | 8 | 6 | 10.86 |
| $K_{2,8}$ | 16 | 9 | 15.71 |

这两轮解释了程序为何既要复查原反例，也要继续构造新图。[报告图 3](report/main.pdf#page=15) 给出了精确数值。

## 工作流程

![数据集构建、LangGraph 节点及反馈路径](report/figures/crp_architecture.png)

1. **提议**　[决策模块](crp_agent/agent_v2/planner.py)接收近期观测和[历史证据摘要](crp_agent/agent_v2/memory.py)。上一轮发现反例时，模型可保留目标与方向，修改解释项或符号。
2. **拟合**　[线性规划工具](crp_agent/core/forms.py)最小化平均松弛量。程序筛除重复形式、数值等价关系和在发现集上受基本界支配的公式。
3. **检验**　[图论工具](crp_agent/core/invariants.py)计算不变量。检验节点依次使用历史反例、主动构造图和验证集寻找违反情形。
4. **记录**　[LangGraph 工作流](crp_agent/agent_v2/inequalities.py)保存决策并更新记忆。连续两轮未得到可送检的新公式时，[探索模块](crp_agent/agent_v2/exploration.py)分批尝试覆盖较少的形式。
5. **复核**　探索结束后，程序在 3,933 张留出的 12 阶图上集中检验待定候选。

## 线性实验

DeepSeek-V4.1-Flash 完成 873 次决策，本地规则执行 1,033 个批次。智能体在 **1,906 轮中遍历了 10,368 种带符号的线性形式**。456 条公式进入检验，其中 361 条在探索阶段被推翻，332 条由历史反例直接推翻。留出复核又推翻了 4 条。

| 对余下 91 条候选的后续分析 | 条数 |
| --- | ---: |
| 在 20,196 张补充构造图上发现反例 | 28 |
| 整理为精确关系后获得证明 | 32 |
| 本项目尚未判定 | 31 |

附录中的证明均在运行结束后完成。部分结论相互蕴含，部分为已有数学关系。**目前尚未确认发现新的图不等式。** 本表仅统计线性实验，未计入可选的二次项实验。

[逐轮决策与事件](report/evidence/linear1906.json.gz) · [探索进度](report/evidence/linear_progress.csv) · [补充反例](report/evidence/linear_witnesses.json) · [统计结果](report/evidence/linear_stats.json)

## 离线运行

建议使用 Python 3.12 和独立虚拟环境。在仓库根目录执行以下命令，无需 API 密钥。

~~~sh
python -m pip install -r crp_agent/agent_v2/requirements.txt
python crp2.py demo first_demo --steps 6
python crp2.py verify first_demo
~~~

演示使用预设动作。打开 `crp_agent/runs/v2/first_demo/summary.md` 可查看六轮记录。再次运行演示时请使用新的任务名。

| 命令 | 用途 |
| --- | --- |
| `python crp2.py test` | 执行单元测试与集成测试 |
| `python report/linear_review.py` | 重建统计表，检验补充图族，复核附录 E 的有限计算 |
| `python report/linear_review.py --replay` | 额外按历史决策重新执行全部 1,906 轮，耗时较长 |
| `python report/replay.py --check-data` | 从边表复算 27,810 张图的九项不变量，重放早期开发实验 |

如需接入真实模型，请参阅[接口配置、预算和恢复方法](crp_agent/agent_v2/README.md)。真实请求可能产生费用。密钥与运行数据库应保存在本地。

## 项目资料

- [课程报告](report/main.pdf)与 [XeLaTeX 源码](report/main.tex)涵盖研究问题、智能体、实验分析与数学证明。
- [数据集](crp_agent/data/dataset_all.csv)与[构建程序](crp_agent/build_dataset.py)包含 1 至 8 阶非同构图及 9 至 12 阶抽样图。
- [中期报告](report/midterm.pdf)与[中期智能体](crp_agent/agent/)保留了早期实现。
