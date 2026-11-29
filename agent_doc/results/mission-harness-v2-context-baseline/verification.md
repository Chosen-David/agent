# 单轮 Native Critic 上下文核验

状态 usable-with-scope。生产者使用 agent_runtime.context_baseline，独立审查上下文 /root/review 直接解析 CLI terminal-critic-v1/codex-events.jsonl 和同线程 rollout，核对两个 SHA-256、线程 ID、五次推理及最终累计。独立报告确认首次输入 25593，累计输入 152781，其中缓存 134400，非缓存 18381；输出 1859，总计 154640。原始数据位于采集宿主，包含用户和工具内容，仓库保存摘要和哈希。

复算命令（采集宿主）：

```bash
python -m agent_runtime.context_baseline ~/v5-adaptive-diagnostic/terminal-critic-v1/codex-events.jsonl ~/.codex/sessions/2026/11/29/rollout-2026-11-29T09-53-02-01a22501-718b-7543-b790-846420c3d98c.jsonl
```

适用范围为已结算、带工具交互的一次 Critic turn。各推理的 input 有重复上下文，累计是服务端实际计数。对照协议、模型一致性、任务成功率和成本收益需另行验证。

## 后续生产观测

方向与尺度 Critic 使用 gpt-6.2-astra，在 10 次推理中累计输入 342972，缓存输入 318848，非缓存输入 24124，输出 2349。首次输入 25595。9 个已完成命令的可见输出共 41228 UTF-8 字节，第 6 和第 9 个命令的输出摘要相同。各调用计数及工具输出哈希可从原件复算：

```bash
python -m agent_runtime.context_baseline --details ~/v5-adaptive-diagnostic/direction-scale-endpoint-review/codex-events.jsonl ~/.codex/sessions/2026/11/29/rollout-2026-11-29T13-19-39-01a225be-9c4d-7ad2-a0f9-5b22bf258c30.jsonl
```

此任务的原始 evidence SHA-256 为 `156b64b38644ee176c1bbb77d4e949004379a73cef396eb99af58bb31a8005d5`（CLI 事件）及 `8cc756d0de46b3e7596566d2445f67ad3126931c95fccc5b53481a975103b68e`（rollout）。任务范围与早期五次推理观测不同。两次生产观测只能用于成本归因；版本收益须由同任务对照衡量。
