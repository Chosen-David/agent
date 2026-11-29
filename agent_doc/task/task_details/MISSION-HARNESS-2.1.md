# Mission-centric Agent Harness 2.1

Task-ID: MISSION-HARNESS-2.1
Date: 2026-11-29

## Plan

当前轮次验收后核验同一版本的远端推送，再接力开发 2.1。原始中文授权由宿主研究账本保存，请求 ID 为 `msg_01a22539-0b78-7db1-b590-44468148a2b5`。开发内容覆盖 Context Efficiency、Durable Autonomy、Self-Evolving Harness、Intent-aware Orchestration、TASK 治理与分级进度汇报。V4/V5 科研作业按原授权继续。启用下一轮时从受管请求读取完整验收要求。

## Progress

已登记 AFTER。依赖项为 `MISSION-HARNESS-2.acceptance_passed` 和 `MISSION-HARNESS-2.accepted_revision_remote_push_verified`。宿主通过以下只读命令返回当前状态、请求摘要与生效条件。

```sh
python -m agent_runtime.mission_intake ~/.local/share/chosen-agent-experiments/research.sqlite chosen-agent msg_01a22539-0b78-7db1-b590-44468148a2b5 --status
```
