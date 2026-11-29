# 单轮 Native Critic 上下文核验

状态 usable-with-scope。生产者使用 agent_runtime.context_baseline，独立审查上下文 /root/review 直接解析 CLI terminal-critic-v1/codex-events.jsonl 和同线程 rollout，核对两个 SHA-256、线程 ID、五次推理及最终累计。独立报告确认首次输入 25593，累计输入 152781，其中缓存 134400，非缓存 18381；输出 1859，总计 154640。原始数据位于采集宿主，包含用户和工具内容，仓库保存摘要和哈希。

复算命令（采集宿主）：

```bash
python -m agent_runtime.context_baseline ~/v5-adaptive-diagnostic/terminal-critic-v1/codex-events.jsonl ~/.codex/sessions/2026/11/29/rollout-2026-11-29T09-53-02-01a22501-718b-7543-b790-846420c3d98c.jsonl
```

适用范围为已结算、带工具交互的一次 Critic turn。各推理的 input 有重复上下文，累计是服务端实际计数。对照协议、模型一致性、任务成功率和成本收益需另行验证。
