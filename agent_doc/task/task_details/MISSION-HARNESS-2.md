# Mission-centric Agent Harness 2.0

状态 IN_PROGRESS。基点 ecc3441b。用户要求按 Phase 0–7 实施，阶段分别独立验收。开发树 /home/wangyuanshuo/mission-harness-v2，生产训练保留原认领。源码与机器运行资料分开管理。

## 验收范围

先审计现有代码、完整阅读指定研究材料并记录旧上下文及能力基线。合同与状态统一后，验证主 AI 正常退出、意外退出、Supervisor 重启、重复通知、外部作业对账和新 Session 回执。研究图、合同、复核、资源和会话记录应支持同版本的 HTML 与结构化接力包。完成五组上下文消融、CPU 控制面与真实模型分层评测、Trace 到回归的改进案例、生产 V4/V5 无人值守验收。用户授权和独立验收约束持续有效。

## 已核查

- 原有 resource_governor.research_missions 只持久化资源模式、授权和上限。复用该授权绑定和 core.Store 的 BEGIN IMMEDIATE，避免创建第二套预算。
- 旧 watchdog 以项目、事件和证据摘要去重，跨 Mission 同证据时只执行一次。独立只读复现还确认 idle 计时串用。06f9bc00 加入 Mission 作用域，保持既有无 Mission 事件键及项目级 critic 配额。测试覆盖两 Mission、重复事件、时间隔离、丢失回执。
- 20cf11b9 增加版本化合同存储和并发写入冲突、丢失确认重试、原始目标保留等检查。此入口仅供可信宿主使用。
- V5 历史 mission-usage.json 对 terminal-paired-review critic 有 154640 的已结算用量；主 AI 的 5000 是不确定估计。缺少同条件五组试验，不能据此计算上下文收益。

## 下一检查点

核查可信宿主合同修改来源及角色调用链，完成 Phase 0 调研与可重复基线。现有 Full SEA 由旧启动链运行，扫描使用 P0_controlled 的 step_1000。保留生产进程和检查点。后续跨 Session 验收必须有原进程退出和新进程实际消费回执。当前无发布或阶段验收结论。
