# Mission-centric Agent Harness 2.0

Task-ID: MISSION-HARNESS-2
Date: 2026-11-29

## Plan


状态 IN_PROGRESS。基点 ecc3441b。用户要求按 Phase 0–7 实施，阶段分别独立验收。开发树 /home/wangyuanshuo/mission-harness-v2，生产训练保留原认领。源码与机器运行资料分开管理。

## 验收范围

先审计现有代码、完整阅读指定研究材料并记录旧上下文及能力基线。合同与状态统一后，验证主 AI 正常退出、意外退出、Supervisor 重启、重复通知、外部作业对账和新 Session 回执。研究图、合同、复核、资源和会话记录应支持同版本的 HTML 与结构化接力包。完成五组上下文消融、CPU 控制面与真实模型分层评测、Trace 到回归的改进案例、生产 V4/V5 无人值守验收。用户授权和独立验收约束持续有效。

## Progress

## 已核查

- 原有 resource_governor.research_missions 只持久化资源模式、授权和上限。复用该授权绑定和 core.Store 的 BEGIN IMMEDIATE，避免创建第二套预算。
- 旧 watchdog 以项目、事件和证据摘要去重，跨 Mission 同证据时只执行一次。独立只读复现还确认 idle 计时串用。06f9bc00 加入 Mission 作用域，保持既有无 Mission 事件键及项目级 critic 配额。测试覆盖两 Mission、重复事件、时间隔离、丢失回执。
- 20cf11b9 增加版本化合同存储和并发写入冲突、丢失确认重试、原始目标保留等检查。此入口仅供可信宿主使用。
- V5 历史 mission-usage.json 对 terminal-paired-review critic 有 154640 的已结算用量；主 AI 的 5000 是不确定估计。缺少同条件五组试验，不能据此计算上下文收益。

## 下一检查点

核查可信宿主合同修改来源及角色调用链，完成 Phase 0 调研与可重复基线。现有 Full SEA 由旧启动链运行，扫描使用 P0_controlled 的 step_1000。保留生产进程和检查点。后续跨 Session 验收必须有原进程退出和新进程实际消费回执。当前无发布或阶段验收结论。

## 原生 CPU 接力试验

登记只读原生模型 gpt-6.2-astra 的四次试验。001 成功完成两线程交接与等步数科研判断，未记录源主动退出；002、003 源选择继续，两次保留为失败。004 在任务契约区分 Mission 继续和物理 Session 退出之后，源选择退出，宿主在源 app-server 存活时写入许可，此后源进程退出，接替者使用新线程读取科研包，正确判断等步数对照。004 是单次开发场景，不计算跨版本通过率。所有模型运行均在 CPU 宿主、不开放工具。独立审核证据见结果索引。

## Critic 意见消费

在现有 ResearchHandoff 中启用按 Mission 的可选意见消费。失败只能找回原派发或通过受信宿主按同一 ID 原子认领；独立验收门禁保留。CPU 试验 001 拒绝了无法精确解析的证据键，002 通过原生结构化响应限制可引用的证据，恢复到原 intent，主 AI 驳回不公平结论。下一步 CPU 诊断在原任务键下具体绑定并执行。本轮由开发宿主绑定受控场景；V4/V5 独立 Critic 的生产常驻接力仍待验收。

## V5 上下文消融开发集

对一个真实 V5 归档决策点做 A–E 五组、每组三次恢复。D 使用同一只读原生线程的检索＋回答，E 在取证后使用新线程。15 份回答各通过 6 项冻结判据。A 完整证据包、B 显式模型摘要、C 复用既有接力产物的范围与历史生产成本差异见 protocol.md。没有从此单任务推断整体能力通过率或全 Mission 费用。通用 CLI 增加带快照摘要的按需取证；该入口的图节点作用域单独接受 CPU 回归测试。

- CPU 全量回归（安装策略修订 f3385ba8，独立 Python 3.12 环境，PyMuPDF 1.26.6）：2408 项、跳过 34 项、347.660 秒，退出成功。日志 SHA-256 0f9685c601f20443ab3df29ebd458a52d3404880e426ac7437e5da8e336b51bb。随后添加的训练退出观察器单独通过两项注册表回归及独立复核，并已在 V4 原 claim 上部署；主机重启恢复和终点消费待验。

## 2026-11-29 生产接力检查点

Mission 为 IN_PROGRESS。V5 旧 Full SEA 的主 Session 正常退出，但原 Critic 回执缺少内容摘要。另一次恢复的核验结果保留独立身份。终点方向扫描随后通过原生 Critic、新主 Session 和任务账本完成意见交接；后续 CPU 残差分析由开发会话执行，独立复算了 32 条记录。此路径尚欠自动执行验收。

当前生产验收使用新注册的四卡步长扩展扫描 `pion-terminal-length-extension-b6f2fefc943a`。它保留原 Pion step-1000 checkpoint 和长度 4 锚点。原主 Session `01a225c7-8adb-71b3-bdb5-b0684c26ef2a` 取得 Supervisor 许可后退出，作业独立完成并产出 120 条记录。接力 intent 为 `32c6b6fcfa2d7f2ebfedcd10cb387ee047ef9fa6f0b41f6807b5a2f3f02b2dd4`。恢复时应查询该 intent、原作业和 Critic 认领，下一次审查受滚动配额约束。V5 正式 Mission 为 `chosen-agent/V5-loss-and-research-continuation-20261129`；早期 44 条 inventory 有独立归档用途。

V4 正式 Mission 为 `forge-universal/V4-Muon-performance`。200 步配对只支持单次配置比较；单步八卡 trace 的四个长间隙均已对齐到各 rank 的首个设备活动，32 条均为四字节清零。上层 CPU 调用栈仍未知。

两个 Mission 的权威图均在宿主 `~/.local/share/chosen-agent-experiments/research.sqlite`，作业与消费后的提案在同目录 `catalog.sqlite`。V4/V5 人类投影和独立科研证据归 Forge 项目所有，分别由项目结果索引的 V4 性能 Mission 与 V5 自动接力条目导航。Harness 2.1 继续等待本阶段验收及验收版本的远端核验。

开发版本 `8022aa57` 的 Python 3.12 全套测试运行 2441 项，跳过 34 项，其余通过，耗时 329.879 秒。原日志 SHA-256 为 `bc31e237d1c3408a5365f321e63d4ac14220af7e772ffd69eac862f98349801c`。独立审查确认 CPU 后续执行器的提交门禁覆盖授权中途发生的合同修订。有界监督期间可复查 pending 任务，监督进程死亡后仍需宿主恢复责任。生产自动执行尚待验证。

固定提交 `60a4246a5299d0934a0c2b8fe8a6ae9e6eb12846` 全量 CPU 回归执行 2448 项，跳过 34 项，耗时 325.957 秒，运行前后工作树干净。8 个预设变体全部检出。全量日志 SHA-256 为 `d0afccf60be7356e0247ee65b94295a99d03380ada01fcf0d25ee71d04f7947d`，变体日志 SHA-256 为 `3294d55ce95ab4a84cf468901ed3d49f0fb4a2c39fdb417846c7b4c8a0ab134b`。此结果用于控制面回归；真实无人值守的审查消费与下一项科研任务执行仍待验收。

截至 2026-11-29，提交 `13206517` 的全量 CPU 回归运行 2455 项，2421 项通过，34 项跳过。提交 `5c402dc9` 的定向变体测试检出 12/12。验收时按测试对应提交核对。真实 V5 后继 Session 的同条件对照每组 3 次，累计输入中位数从 28777 降至 27149，降幅 5.66%，四项事实检查均通过。[逐次原始结果](../../results/mission-context-v5-pilot/successor-contract-ablation/summary.json)

V5 步长扩展作业已结束，仍须从原 intent 核对新 Session 消费 Critic 和实际执行下一项科研工作的回执。历史提案的已授权 CPU 复算已复现既有结果，只覆盖该提案。2.1 后续请求 `msg_01a22539-0b78-7db1-b590-44468148a2b5` 需同时满足 2.0 验收与验收版本远端核验；详见[后续任务](MISSION-HARNESS-2.1.md)。
