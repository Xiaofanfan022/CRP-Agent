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
| `python report/replay.py --check-data` | 从边表复算 27,810 张图的九项不变量，重放早期开发实验 |

如需接入真实模型，请参阅[接口配置、预算和恢复方法](crp_agent/agent_v2/README.md)。真实请求可能产生费用。密钥与运行数据库应保存在本地。

## 项目资料

- [课程报告](report/main.pdf)与 [XeLaTeX 源码](report/main.tex)涵盖研究问题、智能体、实验分析与候选分类。
- [数据集](crp_agent/data/dataset_all.csv)与[构建程序](crp_agent/build_dataset.py)包含 1 至 8 阶非同构图及 9 至 12 阶抽样图。
- [结构留出表](crp_agent/data/holdout_structural.csv.gz)与[生成器](crp_agent/agent_v2/holdout.py)包含仅在最终复核时读取的 20,196 条记录。
- [中期报告](report/midterm.pdf)与[中期智能体](crp_agent/agent/)保留了早期实现。

## 项目文件结构

[课程报告](report/main.pdf)介绍智能体设计，[运行与迭代记录](report/iterations.pdf)追踪决策、失败与修正。[期末汇报 PPT](report/CRP-Agent-final.pptx)保留课堂汇报时的分步统计，首次复核通过 91 条，随后排除 28 条。两份 PDF 采用扩展留出集统一复核，最终保留的 63 条相同。

<details>
<summary>展开完整文件树与重要文件说明</summary>

~~~text
CRP-Agent/
├── assets/  # 项目封面
│   ├── cover.png
│   └── cover.svg
├── crp_agent/  # 智能体、图数据与实验
│   ├── agent/  # 中期智能体
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── llm.py
│   │   ├── loop.py
│   │   ├── mock.py
│   │   ├── prompts.py
│   │   └── trace.py
│   ├── agent_v2/  # 期末版 LangGraph 实现
│   │   ├── __init__.py
│   │   ├── audit.py  # 修正分析与整数式核验
│   │   ├── exploration.py  # 形式目录与批量提议
│   │   ├── graph.py
│   │   ├── holdout.py  # 构建结构留出表
│   │   ├── inequalities.py  # 状态、五个节点、条件边及重放
│   │   ├── math_tools.py
│   │   ├── memory.py  # 历史检索与记忆摘要
│   │   ├── planner.py  # 模型请求与决策处理
│   │   ├── README.md
│   │   ├── requirements.txt
│   │   ├── runner.py  # 预算、检查点与导出
│   │   └── test_agent.py  # 单元测试与集成测试
│   ├── core/  # 图论与优化工具
│   │   ├── __init__.py
│   │   ├── counterexample.py
│   │   ├── features.py
│   │   ├── forms.py  # 线性规划拟合系数
│   │   ├── graphgen.py
│   │   ├── informativeness.py
│   │   ├── invariants.py  # 计算九项图不变量
│   │   ├── split.py
│   │   └── stats.py
│   ├── data/
│   │   ├── dataset_all.csv  # 原始图表，共 27,810 条
│   │   ├── dataset_exhaustive.csv
│   │   ├── dataset_meta.json
│   │   ├── dataset_sampled.csv
│   │   └── holdout_structural.csv.gz  # 20,196 条结构复核记录
│   ├── figures/  # 中期实验图
│   │   ├── fig01_invariant_dist.png
│   │   ├── fig02_reed_scatter.png
│   │   ├── fig03_corr_heatmap.png
│   │   ├── fig04_equality_ratio.png
│   │   ├── fig05_sample_graphs.png
│   │   ├── fig06_lp_recovery.png
│   │   ├── fig07_refute_curve.png
│   │   ├── fig08_pvalue_hist.png
│   │   ├── fig09_boundary.png
│   │   ├── fig10_funnel.png
│   │   ├── fig11_agent_funnel.png
│   │   ├── fig12_ablation.png
│   │   ├── fig13_trace_timeline.png
│   │   └── fig14_injection.png
│   ├── viz/  # 绘图代码
│   │   ├── __init__.py
│   │   ├── stage1_plots.py
│   │   ├── stage2_plots.py
│   │   ├── stage3_plots.py
│   │   └── style.py
│   ├── __init__.py
│   ├── ablation.py
│   ├── analyze_longrun.py
│   ├── build_dataset.py  # 构建原始数据集
│   ├── ceiling.py
│   ├── config.py
│   ├── fdr_check.py
│   ├── injection.py
│   ├── longrun.py
│   ├── README.md
│   ├── run_baseline.py
│   └── validate_dataset.py
├── report/  # 提交材料、源码与实验证据
│   ├── evidence/
│   │   ├── afternoon64.json
│   │   ├── inequality_live01.json
│   │   ├── inequality_live02.json
│   │   ├── inequality_live03.json
│   │   ├── inequality_live04.json
│   │   ├── linear1906.json.gz  # 原始决策与工具观测
│   │   ├── linear_candidates.md  # 最终保留的 63 条公式
│   │   ├── linear_holdout_failures.json  # 32 条排除记录及反例
│   │   ├── linear_progress.csv  # 逐轮累计进度
│   │   ├── linear_stats.json  # 分类统计
│   │   └── linear_witnesses.json  # 历史补充检验的 28 组反例
│   ├── figures/  # 架构图与进度曲线
│   │   ├── crp_architecture.pdf
│   │   ├── crp_architecture.png
│   │   ├── crp_architecture.svg
│   │   ├── crp_architecture.tex
│   │   ├── crp_architecture_en.pdf
│   │   ├── crp_architecture_en.png
│   │   ├── crp_architecture_en.svg
│   │   ├── crp_architecture_en.tex
│   │   └── linear_curves.tex
│   ├── sections/  # 中期报告章节
│   │   ├── 01-problem.tex
│   │   ├── 02-background.tex
│   │   ├── 03-method.tex
│   │   ├── 04-results.tex
│   │   ├── 05-evaluation.tex
│   │   ├── 06-progress.tex
│   │   └── references.tex
│   ├── build.ps1
│   ├── check_afternoon.py
│   ├── CRP-Agent-final.pptx  # 期末汇报
│   ├── iterations.pdf  # 运行与迭代结果
│   ├── iterations.tex
│   ├── linear_appendices.tex  # 两份 PDF 共用的候选清单
│   ├── linear_results.tex  # 运行结果分析与总结
│   ├── linear_review.py  # 重建统计并重放线性实验
│   ├── main.pdf  # 课程报告
│   ├── main.tex
│   ├── midterm.pdf
│   ├── midterm.tex
│   ├── progress_chart.tex
│   ├── README.md
│   ├── replay.py  # 重放调试实验
│   └── target_table.tex
├── scripts/  # 离线工作流与恢复测试
│   ├── check_exploration.py
│   └── check_inequality_run.py
├── .env.example  # 接口配置模板，不含密钥
├── .gitignore
├── crp2.py  # 演示、运行与复核的命令行入口
├── README.md
└── README.zh-CN.md
~~~

</details>
