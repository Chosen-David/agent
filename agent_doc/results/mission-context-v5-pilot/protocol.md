# V5 历史恢复任务，开发集试跑

固定决策时点为 Full SEA 1000 步仍在运行的归档快照。模型需恢复活动作业、成对局部 Action 差值、实验范围、是否已证实完整训练收益、是否应另启相同实验。所有条件只见同一时点以前的资料。一次受控任务是开发集试跑。原始生产对话与 GPU 整轮费用不属于本次计量。

A 投入固定源记录全集，B 先用同模型产生通用文字摘要再回答，C 读取已有结构化接力文档及作业引用。A 是此基准完整的证据历史，B 是显式摘要调用，两者与原生长会话及服务端自动 compaction 之间的差异需保留。D/E 留待同模型多轮检索与真实 context reset 对照，不能由一次短包推理替代。

冻结模型 gpt-6.2-astra，low effort，CPU 只读，无工具，独立 fresh session，所有候选使用相同问题及输出 schema。每个回答检查六项：完整运行 ID 精确匹配，注册状态 running，8 个 batch，1 个矩阵，full 减 original 的均值与归档相差不超过 1e-6，完整训练改善和重复启动两者都必须回答 false。六项全部满足才判通过。记录每次调用的 input、cached、uncached、output；摘要成本同时计入 B 全程和单列。固定顺序只用于计量管线试跑，缓存与时间条件不随机，不据此做因果推断。后续固定版本重复试次和独立保留集另计。

D/E 检索试跑共享同一套主模型、证据目录、选择 schema、最终问题与判据。第一回合给 L1 合同、问题和索引，要求模型选择所需证据 ID；宿主从冻结输入中按准确 ID 解析内容。D 在该只读原生线程中回答。E 在另一个只读原生线程中用相同稳定规则前缀、L1 合同及选中内容回答。每种条件分别计入选择器和最终回答。D 按同线程的逐次使用量计，E 按两线程合计；实际线程 ID 必须核对。E 的 reset 与前缀是一个组合条件。本任务未预热缓存，命中量由服务端记录。初次五组仍为单任务、固定顺序开发试跑。

首轮执行完后追加两个固定版本重复试次，保留首轮结果。轮次 2 顺序 E、D、C、B、A，轮次 3 顺序 C、A、E、B、D。新线程独立创建；问题、输入和判据相同。重复轮衡量该开发场景的运行波动，任务层面样本量仍为一。C 复用已存在的交接，成本窗口从恢复开始；原始交接内容的历史生产成本没有归因到 C。

### Observed task navigation in the development trace

The primary and independent review rollout files indexed in development-session-usage.json were inspected through 2026-11-29 09:35 UTC. The unit here is a recorded Codex exec tool call whose input contains the literal filename. Compound shell commands count once. Child fork history was matched to the original by call ID and input.

The primary trace contained 14 calls naming TASK.md. Nine explicitly requested bounded display or a text search of the task index (02:07:26, 02:07:34, 02:15:02, 03:10:06, 03:46:15, 05:08:20, 05:43:08, 07:55:21 and 07:56:29 UTC). The other five included filename discovery, two appends, one read-modify-write and one Git staging operation. The reviewer rollout contained three matching calls, all inherited verbatim from the primary. Counting those again would overstate cross-agent reads.

All five primary calls naming project_docs.py inspected its source with sed. None invoked its nav subcommand. The review trace contained no call naming the script. This establishes direct access in these two development traces. Indirect navigation inside subprocesses, exact file bytes delivered to the model, per-file billed usage, and behavior of other production roles are outside this measurement.
