![CRP-Agent 图不变量不等式的发现与检验](assets/cover.png)

[English](README.md) · **简体中文**　|　[课程报告 PDF](report/main.pdf) · [运行与迭代记录](report/iterations.pdf) · [期末汇报 PPT](report/CRP-Agent-final.pptx) · [候选索引](report/evidence/linear_candidates.md) · [实验复核说明](report/README.md)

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

这两轮解释了程序为何既要复查原反例，也要继续构造新图。[运行记录第 2 页](report/iterations.pdf#page=2) 给出了精确数值。

## 工作流程

![数据集构建、LangGraph 节点及反馈路径](report/figures/crp_architecture.png)

1. **提议**　[决策模块](crp_agent/agent_v2/planner.py)接收近期观测和[历史证据摘要](crp_agent/agent_v2/memory.py)。上一轮发现反例时，模型可保留目标与方向，修改解释项或符号。
2. **拟合**　[线性规划工具](crp_agent/core/forms.py)最小化平均松弛量。程序筛除重复形式、数值等价关系和在发现集上受基本界支配的公式。
3. **检验**　[图论工具](crp_agent/core/invariants.py)计算不变量。检验节点依次使用历史反例、主动构造图和验证集寻找违反情形。
4. **记录**　[LangGraph 工作流](crp_agent/agent_v2/inequalities.py)保存决策并更新记忆。连续两轮未得到可送检的新公式时，[探索模块](crp_agent/agent_v2/exploration.py)分批尝试覆盖较少的形式。
5. **复核**　探索结束后，程序在 24,129 条记录（3,933 张 12 阶抽样图和 20,196 张 9 至 24 阶构造图）上集中检验待定候选。

## 线性实验

DeepSeek-V4.1-Flash 完成 873 次决策，本地规则执行 1,033 个批次。智能体在 **1,906 轮中遍历了 10,368 种带符号的线性形式**。456 条公式进入检验，其中 361 条在探索阶段被推翻，332 条由历史反例直接推翻。构造图族在首次运行后选定。用扩展留出集重新检验全部 95 条待定公式，共排除 32 条（原有 4 条、新增 28 条），最终保留 **63 条**。本次复核不属于独立盲测。

| 63 条候选的证明状态 | 条数 |
| --- | ---: |
| 整理为精确关系后获得证明 | 32 |
| 本项目尚未判定 | 31 |

附录按运行结束后核定的证明状态列出不等式。部分结论相互蕴含，部分为已有数学关系。**目前尚未确认发现新的图不等式。** 本表仅统计线性实验，未计入可选的二次项实验。

[逐轮决策与事件](report/evidence/linear1906.json.gz) · [探索进度](report/evidence/linear_progress.csv) · [留出反例](report/evidence/linear_holdout_failures.json) · [统计结果](report/evidence/linear_stats.json)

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
| `python report/linear_review.py` | 重建统计表，复核扩展留出集与第 411 轮的有限计算 |
| `python report/linear_review.py --replay` | 额外按历史决策重新执行全部 1,906 轮，耗时较长 |

如需接入真实模型，请参阅[接口配置、预算和恢复方法](crp_agent/agent_v2/README.md)。真实请求可能产生费用。密钥与运行数据库应保存在本地。

## 项目文件结构

从[五个 LangGraph 节点](crp_agent/agent_v2/inequalities.py)可以追踪一条猜想从提出到复核的全过程。[运行记录第 2 页](report/iterations.pdf#page=2)展示了最初七轮的决策与反馈。

~~~text
CRP-Agent/
├── crp2.py                  # 命令行入口
├── crp_agent/
│   ├── agent_v2/            # 工作流、记忆、探索策略与检查点
│   ├── core/                # 图不变量计算、线性规划与公式筛选
│   └── data/                # 基础图数据和结构留出集
├── report/
│   ├── main.pdf             # 课程报告
│   ├── iterations.pdf       # 运行与迭代记录、候选清单
│   ├── CRP-Agent-final.pptx # 期末汇报
│   ├── evidence/            # 逐轮决策、统计结果、候选与反例
│   └── figures/             # 中英文架构图与探索进度曲线
├── scripts/                 # 离线探索与断点恢复测试
└── assets/                  # 项目封面
~~~

期末汇报分两步展示复核结果，首次通过 91 条，结构检验再排除 28 条。两份报告合并统计，最终保留的 63 条候选相同。
