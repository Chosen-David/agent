# Project tasks

## 2026-11-28

- [ ] [ADAPTIVE-HARNESS] 受管准入、生产宿主检查与成本对照。 ([详情](task_details/ADAPTIVE-HARNESS.md))

- [ ] [TRAINING-ASSETS] 分级资产、跨项目登记、最长有效恢复与动态淘汰已接入，生产 Loss 研究验收进行中。 ([详情](task_details/TRAINING-ASSETS.md))

## 2026-10-26

- [x] [COPY-RESOURCE-01] 复制技能全阶段限额及卸载预检有限验收通过；双版本与独审已核，发布/原生CI另核，同属未完成SYSTEM-99。 ([详情](task_details/COPY-RESOURCE-01.md))

## 2026-10-25

- [x] [WORKER-FINAL-02] 停止自有 monitor 后补验 handler 产物并保留失败恢复；双版本回归及独立复核通过 ([详情](task_details/WORKER-FINAL-02.md))

- [x] [CI-PORTABLE-01] 文档清理旧 Python API、Windows 安装/规范路径测试及链接检出已修复；真实 Ubuntu/Windows × Python3.10/3.12 四矩阵全绿并回读。 ([详情](task_details/CI-PORTABLE-01.md))

- [x] [TRAVEL-CLOSURE-01] 旅行物化副本导航与越界/缺失/锚点负控通过，修正7个基址误判；双版本各42项及独审通过，原生宿主/质量仍未验收，同属SYSTEM-99。 ([详情](task_details/TRAVEL-CLOSURE-01.md))

- [x] [COPY-STAGE-01] 暂存技能与预检指纹一致后才替换旧副本；双版本各78项及独立旧源码5失败子场景复核通过，候选入口与发布回读另核，同属未完成SYSTEM-99。 ([详情](task_details/COPY-STAGE-01.md))

- [x] [COPY-DIRECTORY-01] 源码目录链接完整指纹与副本本地修改保护；双版本各77项及独审旧实现负控通过，并发/真实宿主仍未验收，同属未完成SYSTEM-99。 ([详情](task_details/COPY-DIRECTORY-01.md))

## 2026-10-24

- [x] [WORKER-FINAL-01] 最终拒绝保留旧报告并交接最新原因给存活维护；双版本各113项（1skip）及独审旧实现负控通过，真实宿主仍未验收，同属SYSTEM-99。 ([详情](task_details/WORKER-FINAL-01.md))

- [x] [WORKER-CANCEL-01] 完成复核保留已取消状态；双版本各109项（1skip）、独立旧实现负控通过，广义宿主清理未验收，同属SYSTEM-99。 ([详情](task_details/WORKER-CANCEL-01.md))

- [x] [INSTALL-ALIASES-01] 恢复Codex共享源码安装与轻量检出依赖；双版本各70项、独立135别名字节核验及负控通过，真实宿主仍未验收，同属SYSTEM-99。 ([详情](task_details/INSTALL-ALIASES-01.md))

- [x] [REFERENCE-ALIAS-01] 生成引用冲突写前拒绝，4处漂移恢复；双版本回归及独审负控通过，7个既有旅行导航子场景仍未决，同属SYSTEM-99。 ([详情](task_details/REFERENCE-ALIAS-01.md))

- [x] [SUPERVISOR-TERMINAL-01] 恢复终态重新验收并保留取消；修前误报已复现，双版本各79项（1skip）、-O及独审负控通过，发布回读另核，同属SYSTEM-99。 ([详情](task_details/SUPERVISOR-TERMINAL-01.md))

- [x] [CODEX-INSTRUCTION-TYPE-01] Codex全局指令非普通文件写前拒绝；双版本各36回归、-O专项及独审负控通过，发布回读另核，同属未完成SYSTEM-99。 ([详情](task_details/CODEX-INSTRUCTION-TYPE-01.md))

- [x] [KNOWLEDGE-HYDRATE-01] 修复交接中旧知识哈希/新正文混用；两解释器77项及补强专项通过，独立复核接受，发布回读另核，同属未完成SYSTEM-99。 ([详情](task_details/KNOWLEDGE-HYDRATE-01.md))

## 2026-10-23

- [x] [MEM-SNAPSHOT-01] reconcile原生读取共用事务，保留自定义list；独审接受有限范围，3.9既有DDL锁错误仍未决，同属未完成SYSTEM-99。 ([详情](task_details/MEM-SNAPSHOT-01.md))

- [x] [MEM-SCOPE-01] reconcile跨scope漏计修复，3.9/3.12各58项、-O专项通过；保留只读提示，同属未完成SYSTEM-99，发布回读另核。 ([详情](task_details/MEM-SCOPE-01.md))

- [x] [ITER-10ROUNDS-20261023] 手动触发10轮不间断优化：R3-R10已完成并推main (±2,500 lines, +7,467 chars dedup, tests fixed)。 ([详情](task_details/ITER-10ROUNDS-20261023.md))

- [x] [PY39-RESULT-01] 结果排名改兼容API，3.9/3.12各113项通过，既有历史检索失败恢复；同属未完成SYSTEM-99，发布回读另核。 ([详情](task_details/PY39-RESULT-01.md))

- [x] [REF-DEDUP-20261023] Agent库reference去重(224→97文件, -1.38MB) + agent-*.md条件加载修复(explain -83%, code-reading -77% input tokens)。 ([详情](task_details/REF-DEDUP-20261023.md))

- [x] [MEM-RECONCILE-20261023] MemoryLedger.reconcile()只读健康检查：dependency_staleness + newer_sibling_in_scope + contradictions信号。 ([详情](task_details/MEM-RECONCILE-20261023.md))

- [x] [STATE-UTF8-01] 检查点固定UTF-8，3.12相关47/-O2/监督16(1skip)、3.9专项5通过；3.9相邻既有失败保留，同属未完成SYSTEM-99，发布回读另核。 ([详情](task_details/STATE-UTF8-01.md))

- [x] [UNINSTALL-PREFLIGHT-01] 损坏所有权清单卸载前拒绝，避免先删受管文件后崩溃；3.9/3.12各39项及独立复核通过，同属未完成SYSTEM-99；发布回读另核。 ([详情](task_details/UNINSTALL-PREFLIGHT-01.md))

- [x] [PY39-INGEST-01] Python3.9知识导入newline接口修复；实际3.9/3.12各117项与独立隔离导入复核通过，发布回读另核，同属SYSTEM-99。 ([详情](task_details/PY39-INGEST-01.md))

## 2026-10-22

- [x] [DOCTOR-RESTART-01] 诊断重启提示按本次实际配置变化生成；8/16专项普通及-O、独立CLI/恢复/冲突复核通过，发布回读另核。 ([详情](task_details/DOCTOR-RESTART-01.md))

- [x] [GATEWAY-CONTRACT-01] 发现能力契约、请求错误脱敏及tmux诊断异常已修复；15/15+73独审通过，旧快照需宿主复核，发布回读另核。 ([详情](task_details/GATEWAY-CONTRACT-01.md))

- [x] [INSTALL-RECOVERY-01] 发现输出所有权、doctor模型清单/报告同步与非对象清单诊断已修复；16/16+57独审通过，发布回读另核。 ([详情](task_details/INSTALL-RECOVERY-01.md))

- [x] [SETUP-DOCTOR-01] doctor 条件导入崩溃已修复；修前失败、6/6+51回归和独审通过，发布回读另核。 ([详情](task_details/SETUP-DOCTOR-01.md))

- [x] [MODEL-DISCOVERY-02] 自动模型发现使用独占临时目录，保留用户文件并修复首次发现/超时回退；独审与7/7+40回归通过，发布回读另核。 ([详情](task_details/MODEL-DISCOVERY-02.md))

- [x] [PAPER-SKILLS-01] 论文Agent内置固定版本ARIS与nature-writing，离线安装/调用和独立试用通过；Skills已保存，main发布回读另核。 ([详情](task_details/PAPER-SKILLS-01.md))

## 2026-10-21

- [x] [ITER10-20261021B] Ten context/memory/cache/portability fixes verified and published; final scoped suite passed. ([detail](task_details/ITER10-20261021B.md))

- [x] [PRODUCT-20261021] UTF8 role execution, bounded memory output, lean installs and light task entry paths fixed; scoped independent checks passed. ([detail](task_details/PRODUCT-20261021.md))

- [x] [USABILITY-20261021] Portable onboarding and artifact hygiene fixed; independent fresh-clone lifecycle and scoped regressions passed. ([detail](task_details/USABILITY-20261021.md))

- [x] [REFLECT50-20261021] 50-round runtime/memory/Markdown fixes; audit and independent plan review. ([detail](task_details/REFLECT50-20261021.md))
- [x] [REFLECT50-VERIFY-20261021] Independent plan/data verification for the 50-round batch. ([detail](task_details/REFLECT50-VERIFY-20261021.md))

- [x] [TOK10-20261021] 10/10轮逐轮推main，最终源码整合复核通过。 ([详情](task_details/TOK10-20261021.md))
- [x] [TOK10-VERIFY-20261021] 10轮及最终源码整合独立六域验收通过。 ([详情](task_details/TOK10-VERIFY-20261021.md))

- [x] [TOK10-01-20261021] 第01轮 automatic complete basis selection 已独立范围验收并推main。 ([详情](task_details/TOK10-01-20261021.md))
- [x] [TOK10-02-20261021] 第02轮 communication 已独立范围验收并推main。 ([详情](task_details/TOK10-02-20261021.md))
- [x] [TOK10-03-20261021] 第03轮 project_memory 已独立范围验收并推main。 ([详情](task_details/TOK10-03-20261021.md))
- [x] [TOK10-04-20261021] 第04轮 project_docs 已独立范围验收并推main。 ([详情](task_details/TOK10-04-20261021.md))
- [x] [TOK10-05-20261021] 第05轮 result_store 已独立范围验收并推main。 ([详情](task_details/TOK10-05-20261021.md))
- [x] [TOK10-06-20261021] 第06轮 validate_experiment_result 已独立范围验收并推main。 ([详情](task_details/TOK10-06-20261021.md))
- [x] [TOK10-07-20261021] 第07轮 core capabilities 已独立范围验收并推main。 ([详情](task_details/TOK10-07-20261021.md))
- [x] [TOK10-08-20261021] 第08轮 discover_backends 已独立范围验收并推main。 ([详情](task_details/TOK10-08-20261021.md))
- [x] [TOK10-09-20261021] 第09轮 role dry-run 已独立范围验收并推main。 ([详情](task_details/TOK10-09-20261021.md))
- [x] [TOK10-10-20261021] 第10轮 validation_context recovery 已独立范围验收并推main。 ([详情](task_details/TOK10-10-20261021.md))

- [x] [TOK-MEM-20261021] 可逆memory表格已推main并验远端；32短包3135→2523 payload tokens，v2独立验收通过。 ([详情](task_details/TOK-MEM-20261021.md))
- [x] [TOK-MEM-VERIFY-20261021] v1/v2独立六域验收通过，当前部署数据与复用桥接已核对。 ([详情](task_details/TOK-MEM-VERIFY-20261021.md))

- [x] [ROLE-MODELS-01] 18角色模型策略、安装/派发及默认回退通过独立验收；全库1522项（8skip）/Reader3项、同步后39项通过；发布回读另核。 ([详情](task_details/ROLE-MODELS-01.md))

- [ ] [NPU-ABSORB-100] 吸收 npu_kernel_agent 剩余可移植设计：后台任务进程身份判定、统一 artifact 索引、结构化 intake、next 尾注。 ([详情](task_details/NPU-ABSORB-100.md))

## 2026-10-20

- [ ] [SYSTEM-99] 系统级改进批次：单主串行与按需Skill；安装/恢复/通信/记忆/上下文全链，2026-11-26 工作区与产物生命周期阶段已接入，质量、成本和独立验收仍未完成。 ([详情](task_details/SYSTEM-99.md))

- [x] [MEM-INDEX-96] 分页目录/快照失效/存储观察已独立验收并发布；长文单条读取载荷54147→6116 tokens，全库未全绿，非总token收益。 ([详情](task_details/MEM-INDEX-96.md))

- [ ] [CONCISE-98] 精简Skill与CLAUDE入口修复通过范围验收；正文阅读2/10，批次未完成，发布回读另核。 ([详情](task_details/CONCISE-98.md))

- [x] [RESULT-TIME-97] 结果时间UTC越界隔离已由并发main实现；补齐API/CLI、写前拒绝、字节不变及非泛吞回归并独立验收。 ([详情](task_details/RESULT-TIME-97.md))

- [x] [RESULT-FD-95] 结果读取/哈希/登记fd释放：独立普通/-O各38场景泄漏12→0、专项各103通过，全库1339通过/8skip、Reader3通过；发布回读另核，不主张吞吐提速。 ([详情](task_details/RESULT-FD-95.md))

- [x] [SEARCH-DEPTH-93] 深层JSON单记录错误隔离：专项普通/-O各94项、全库1338项（8skip）及Reader3通过，独立基线对照验收；发布回读另核。 ([详情](task_details/SEARCH-DEPTH-93.md))

- [x] [VALIDATION-FD-87] 显示回执异常fd泄漏修复：独立20组配对泄漏12→0，专项/-O各32项、全库1331项（8skip）及Reader3通过；失败文件规则不变，发布回读另核。 ([详情](task_details/VALIDATION-FD-87.md))

- [x] [CHECK-HELPER-85] 公开记忆校验自定义读取器兼容：修前两项错误修复，专项/-O各62项、全库1323项（8skip）及Reader3通过；独立复核接受，发布回读另核。 ([详情](task_details/CHECK-HELPER-85.md))

- [x] [CONTEXT-SCHEMA-83] 保留自定义读取器兼容的事务内schema复用；256/512节点串行装配改善6.07%/7.62%，独立门槛及1321项回归（8skip）通过，发布另核。 ([详情](task_details/CONTEXT-SCHEMA-83.md))

- [x] [ARTIFACT-FD-77] 修复目录读取拒绝及构造失败的fd泄漏；独立22组13→0泄漏，专项45项、全库1318项（8skip）及Reader3通过；发布另核。 ([详情](task_details/ARTIFACT-FD-77.md))

- [x] [ARTIFACT-READ-76] 小文件派发Python分配峰值降低99.9368%；增长回退非退化、独立验收、全库1314项（8skip）/Reader3通过，发布另核；目录fd泄漏待单独修复。 ([详情](task_details/ARTIFACT-READ-76.md))

- [x] [PROMPT-SCAN-69] 精确行首匹配降低完整提示词装配CPU开销69.90%；全库1310项（8skip）/Reader3及独立差分/性能复测通过，发布另核。 ([详情](task_details/PROMPT-SCAN-69.md))

- [x] [PROMPT-READ-67] 提示词超限拒绝改为有界读取；独立兼容/分配检查、全库1307项（8跳过）及Reader3通过，发布另核。 ([详情](task_details/PROMPT-READ-67.md))

## 2026-10-19

- [x] [INGEST-SCOPE-58] 导入暂存仅复制entries，修复无关特殊文件导致失败；1297项回归/Reader3及独立验收通过，复制负载下降但不宣称wall提速，发布另核。 ([详情](task_details/INGEST-SCOPE-58.md))

- [x] [READ-BOUNDARY-56] 实际读取字节边界修复及独立验收完成：超限接受8/8→0/8，1290项回归（8skip）/Reader3通过，十篇正文阅读；发布回读另核。 ([详情](task_details/READ-BOUNDARY-56.md))

- [x] [CONTEXT-METADATA-35] 元数据路径集成及独立验收完成；生产目标CPU装配6.680→3.609ms，16场景门槛/1285项回归（8skip）/Reader3通过，发布回读单独确认，不外推端到端。 ([详情](task_details/CONTEXT-METADATA-35.md))


## 2026-10-10



- [x] [MATH-76] Original-system residual and adjoint observable identities reviewed; existing candidate v2 supplement only. ([detail](task_details/MATH-76.md))

- [x] [MATH-74] Gibbs menu raw-cost/proxy bounds and hard-feasibility refusals independently reviewed; document candidate. ([detail](task_details/MATH-74.md))


- [x] [MATH-75] Singular range/source compatibility and boundary fill-in independently reviewed; document candidate only. ([detail](task_details/MATH-75.md))


- [x] [MATH-73] Block softmax merge proof/identity and numerical/refusal boundaries reviewed; document candidate only. ([detail](task_details/MATH-73.md))



- [x] [MATH-72] Input-conditioned risk/oracle boundaries independently reviewed; document candidate only. ([detail](task_details/MATH-72.md))



- [x] [MATH-71] Fixed-set versus posterior-path gains reviewed; existing candidate v2, documentation only. ([detail](task_details/MATH-71.md))



- [x] [MATH-70] Conditional information gain/complementarity independently reviewed; document candidate only. ([detail](task_details/MATH-70.md))



- [x] [ADV-POLL-01] SGLang advice复盘、变更导航、监督器调用链及独立CPU检查已发布main；真实token收益待测，不计第10次。 ([detail](task_details/ADV-POLL-01.md))
- [x] [MATH-69] Fixed-vector log-det diversity and surrogate boundaries reviewed; document candidate only. ([detail](task_details/MATH-69.md))



- [x] [MATH-68] Independently reviewed submodular coverage/prerequisite document candidate; no runtime adoption. ([detail](task_details/MATH-68.md))



- [x] [MATH-67] Structured perturbations and subspace reuse: independently review document candidate, no runtime adoption. ([detail](task_details/MATH-67.md))



- [x] [MATH-66] Fixed-mask divisible allocation feasibility: document candidate and independent proof review; no runtime adoption. ([detail](task_details/MATH-66.md))



- [x] [TOK-007] Explicit skill exclusions passed exact native catalog/quality/usage and ordinary main verification; short pair -927 total tokens, upgrade7/100. ([detail](task_details/TOK-007.md))



- [x] [TOK-006] Character-splice short trial costs 246 more total tokens; negative preserved, not counted; line variant follows. ([detail](task_details/TOK-006.md))

- [x] [TOK-006-L] Complete-line comparison accepted and main verified; total -148 tokens in one short pair, upgrade 6/100; character-splice negative retained. ([detail](task_details/TOK-006-L.md))

- [x] [TOK-005] Explicit task-local inbox passed short real provider/quality checks and verified main; success target 5/100. ([detail](task_details/TOK-005.md))

- [x] [TOK-004] Recoverable validation display passed scoped provider/quality checks and verified main publication; success target 4/100. ([detail](task_details/TOK-004.md))



## 2026-10-09



- [x] [COMM-CONFIRM-01] 自适应收件箱固定31组配对复验，保留旧负结果与原阈值。 ([detail](task_details/COMM-CONFIRM-01.md))

- [x] [COMM20-01] 用户触发连续20轮通信优化，逐轮独立验收、有收益才采用。 ([detail](task_details/COMM20-01.md))



- [x] [COMM-ORDER-01] 保持通信顺序的有界待办查询，测量/独立验收后直接main。 ([detail](task_details/COMM-ORDER-01.md))



- [x] [TOK-001] Verified short token reduction and main publication; continuous target now 1/100. ([detail](task_details/TOK-001.md))

- [x] [TOK-002] Explicit external-tool scope passed independent short usage/quality checks and verified main publication; success target 2/100. ([detail](task_details/TOK-002.md))

- [x] [TOK-003] Lossless claim-table short pair and exact-input concurrent Mailbox revalidation passed; main verified, success target 3/100. ([detail](task_details/TOK-003.md))

- [x] [COMM-PERF-01] 独立通信索引研究与六场景复验完成；复用并发发布的等价索引实现，合入补充证据。 ([detail](task_details/COMM-PERF-01.md))



- [x] [COMM-INBOX-01] 完成待处理收件箱索引优化、配对测量及独立验收；发布检查点见详情。 ([detail](task_details/COMM-INBOX-01.md))



- [x] [WRITE-EVIDENCE-20261009-01] 接入全面取证与贡献导向写作规范，完成有范围的独立审阅和发布核对；不宣称运行时行为已验证。 ([detail](task_details/WRITE-EVIDENCE-20261009-01.md))



## 2026-10-08 代码 Agent 编译反馈



- [x] [KERNEL-FEEDBACK-01] 提取编译资源诊断、接通条件化优化参考与独立验收，核验 main 发布状态。 ([detail](task_details/KERNEL-FEEDBACK-01.md))



AI-maintained concise index; implementation and evidence live in linked details.



## 2026-10-08



- [x] [DOC-ROLES-01] 用各目录 README 明确建议、人工指南、任务与结果分工及逐项回应责任。 ([detail](task_details/DOC-ROLES-01.md))



- [x] [ORCH-PAR-01] 前置因果链拆分、有界资源并发、分片验收与完整汇合；同步主AI入口及原小时任务，验收后直接main。 ([detail](task_details/ORCH-PAR-01.md))



- [x] [DOC-SCOPE-01] 明确接入项目与 Agent 规则库的文档归属，同步入口与15份契约，保留程序及独立核验记录。 ([detail](task_details/DOC-SCOPE-01.md))



- [x] [CONT-20261008-01] 阅读 RL／有限时域检验原始论文及固定代码，补齐可检索结论和拒用条件。 ([detail](task_details/CONT-20261008-01.md))

- [x] [CONT-20261008-02] 修正轮转入口，验证新旧检索与决策边界，独立验收本轮数据。 ([detail](task_details/CONT-20261008-02.md))

- [x] [CONT-20261008-03] 整合 main、普通发布并远端核对，同步技能并恢复原小时 tmux 任务。 ([detail](task_details/CONT-20261008-03.md))



- [x] [MATH-33] 核验有限菜单同时校准与选择后风险/成本均值，保留泄漏和依赖反例，筛选最新LTT/ReCIRC研究。 ([detail](task_details/MATH-33.md))

- [x] [MATH-34] 独立验证、知识/插件与成本维护、相关回归；刷新main普通发布并远端核验。 ([detail](task_details/MATH-34.md))



- [x] [MATH-31] 补齐离散逐层预算分配、DP精确性/对偶缺口与跨域迁移，核查近期MCKP版本并独立验收。 ([detail](task_details/MATH-31.md))

- [x] [MATH-32] 同步知识/插件、相关回归与成本，刷新main普通发布并回读。 ([detail](task_details/MATH-32.md))



## 2026-10-07



- [x] [MATH-29] 补齐二阶矩加权双线性低秩、传感器迁移/拒用反例；核查RoLA/SALS并独立验收。 ([detail](task_details/MATH-29.md))

- [x] [MATH-30] 同步知识索引/插件，完成相关回归与成本记录，刷新main推送并核对远端。 ([detail](task_details/MATH-30.md))



- [x] [MATH-27] 核验输出Gram几何、局部敏感度与边界，筛选近期研究并独立检查。 ([detail](task_details/MATH-27.md))

- [x] [MATH-28] 同步按需知识、相关回归，刷新main直接发布并核对远端。 ([detail](task_details/MATH-28.md))



- [x] [DUAL-01] 实现 planner-main/review-main 的真实完整计划审核门禁、宿主身份认证和有界版本返修。 ([detail](task_details/DUAL-01.md))

- [x] [DUAL-02] 独立验证伪造/过期/降级/作用后撤销边界，运行真实独立主 AI 审核材料与有限 CPU 数据验收链。 ([detail](task_details/DUAL-02.md))

- [ ] [DUAL-03] 同步双主入口/现有角色/安装与插件引用，完成全量回归并交给主控审核后发布。 ([detail](task_details/DUAL-03.md))



- [x] [SELF-SYNC-01] 核对 Codex 角色技能与真实同步入口 ([detail](task_details/SELF-SYNC-01.md))

- [x] [SELF-SYNC-02] pull 后同步并检查技能，冲突阻止模型启动 ([detail](task_details/SELF-SYNC-02.md))

- [x] [SELF-SYNC-03] main 发布读回、本机同步与原小时任务恢复 ([detail](task_details/SELF-SYNC-03.md))

- [x] [MATH-25] 补齐有限softmax与value加权输出误差、迁移和反例，筛选最新研究并独立验收。 ([detail](task_details/MATH-25.md))

- [x] [MATH-26] 同步索引/插件与引用成本、相关回归，刷新main直接发布并核对远端。 ([detail](task_details/MATH-26.md))



- [x] [MATH-23] 核对经典固定PSD能量上尾，独立推导下尾/有限网矩阵转换；筛选近期二次型局部律与反集中研究，验证已知依赖模型及拒用反例。 ([detail](task_details/MATH-23.md))

- [x] [MATH-24] 保存实际引用/成本、双后端检索与回归，同步学科/结构索引和插件镜像；刷新main直接发布与远端读回后闭环。 ([detail](task_details/MATH-24.md))

- [x] [INDEX-04] 按用户FC融合新想法完善既有独立设计文档，区分post-RoPE残差压缩/有限距离频率分组，核验来源与数学反例并交付；不镜像私有论文材料或修改SGLang。 ([detail](task_details/INDEX-04.md))



- [x] [EK-172253-01] 查重、读原论文结果/方法及可访问附录、源码/许可，登记真实来源哈希、采用与拒用。 ([detail](task_details/EK-172253-01.md))

- [x] [EK-172253-02] 维护本轮知识/来源/历史，保留数学和其他队列；插件快照、派生索引、条件负例、工程与旧检索回归、相关单测与Reader通过。 ([detail](task_details/EK-172253-02.md))

- [x] [EK-172253-03] 写报告并读回整合main；expected_sha/force=false发布且独立核对完整远端树。 ([detail](task_details/EK-172253-03.md))



- [x] [MATH-19] 核对经典分块散布式，独立推导向量推广/中心化误差桥；筛选两篇2026研究，保存总体参考/依赖范数迁移的限制。 ([detail](task_details/MATH-19.md))

- [x] [MATH-20] 核验worker及传感器迁移、错误合并/浮点反例、结构检索和成本；同步索引/快照、回归及main发布读回后闭环。 ([detail](task_details/MATH-20.md))

- [x] [MATH-21] 核验固定n的真实协方差均值方差、负相关/平方目标区别与尾界条件；筛选2026原始研究，保存传感器迁移及独立性误用反例。 ([detail](task_details/MATH-21.md))

- [x] [MATH-22] 同步索引、按需引用与成本证据，完成检索及程序回归；刷新main直接提交并独立读回后更新续接状态。 ([detail](task_details/MATH-22.md))



- [x] [MATH-17] 核验有界独立向量二阶矩的谱概率界、中心化/方差推导与谱隙传播，筛选两篇2026研究；完成重复样本/选样反例和物理传感器迁移。 ([detail](task_details/MATH-17.md))

- [x] [MATH-18] 同步按学科/问题结构索引、插件快照与成本证据，执行检索及统一回归；发布前同步main并保留并发改动，直接推送及独立远端核对后收尾。 ([detail](task_details/MATH-18.md))



- [x] [EK-122522-01] 核查3–6来源、原文结果/方法与固定源码许可，登记候选和拒用边界。 ([detail](task_details/EK-122522-01.md))

- [x] [EK-122522-02] 维护来源/候选/对应历史，保留数学及RL/概率/工程队列；插件、索引、条件负例、旧检索非退化和相关单测/Reader验收。 ([detail](task_details/EK-122522-02.md))

- [x] [EK-122522-03] 报告真实检查；发布前读回并整合main，以expected_sha/force=false发布且独立核验完整树。 ([detail](task_details/EK-122522-03.md))



- [x] [EK-115246-01] 核查3–6来源、相关结果/方法/源码与许可，记录候选和拒用边界。 ([detail](task_details/EK-115246-01.md))

- [x] [EK-115246-02] 维护候选/来源/覆盖与对应历史，保留数学和其他队列；完成格式、插件快照、索引、条件负例、旧检索非退化、相关unittest和reader回归。 ([detail](task_details/EK-115246-02.md))

- [x] [EK-115246-03] 写本轮报告；读回并整合并发 main，按 expected_sha/force=false 发布维护成果并独立核对远端完整树。 ([detail](task_details/EK-115246-03.md))

- [x] [EK-112454-01] 查重并核查熊蜂社会学习原始结果、方法及补充材料；区分实验、解释博客与待验证AI假设，记录采用/拒绝和来源哈希。 ([detail](task_details/EK-112454-01.md))

- [x] [EK-112454-02] 写版本化知识与来源目录，保持数学游标和其他领域历史；轮转下一领域到RL，完成插件快照、索引、条件负例及检索/程序/reader回归。 ([detail](task_details/EK-112454-02.md))

- [x] [EK-112454-03] 报告真实结果和未测项；发布前读回main、整合并发，GitHub expected_sha/force=false发布并独立核验远端完整树。 ([detail](task_details/EK-112454-03.md))



- [x] [INDEX-01] 以用户最新稿与现有知识入口为依据，区分主attention、MLA吸收表示与原生DSA score，完成NoPE-only、RoPE-only与混合设计和近期原始研究版本核对。 ([detail](task_details/INDEX-01.md))

- [x] [INDEX-02] 完成可复核误差/排序/输出推导、前提拒用反例、布局与量化有限检查；公开57项float64开发检查通过，未作为一般证明、未见模型测试或GPU收益。 ([detail](task_details/INDEX-02.md))

- [x] [INDEX-03] 交付用户指定《子空间设计改进建议_by_gpt.md》，包含数据结构/消费者、区域inclusive预算、增量维护、成本模型、最小实验链与停止规则；不改SGLang或生产行为。 ([detail](task_details/INDEX-03.md))



- [x] [NEURO-01] 核查多物种脑结构、神经计算与意识的原始研究及机构博客，记录实验、反例、来源定位与 AI 类比的证据边界。 ([detail](task_details/NEURO-01.md))

- [x] [NEURO-02] 发布可追溯知识卡与检索/决策检查，更新覆盖缺口及既有每小时维护队列，保留其他领域游标与历史。 ([detail](task_details/NEURO-02.md))

- [x] [NEURO-03] 必要回归与插件同步通过，发布前 fetch/整合、非强制发布、独立读回远端，更新本机技能并完成自有 tmux 督导收尾。 ([detail](task_details/NEURO-03.md))

- [x] [MATH-15] 补全高等代数最小多项式/循环子空间与线性代数Krylov精确降维，核验近期原始研究，验证线性传播及物理迁移和非正规/近似闭包反例。 ([detail](task_details/MATH-15.md))

- [x] [MATH-16] 更新学科/问题结构检索与插件快照，记录推导、公开验收及真实成本边界，执行回归；重新同步main后直接发布并独立读回。 ([detail](task_details/MATH-16.md))

- [x] [ALG-01] 冻结标准课程主题矩阵，逐项对照已有知识、权威经典出处与近期原始研究；本会话完成，不启动新的定时任务。 ([detail](task_details/ALG-01.md))

- [x] [ALG-02] 补全多项式、空间/对偶/商空间、矩阵等价/相似、行列式、特征结构、最小多项式、Jordan与有理标准形。 ([detail](task_details/ALG-02.md))

- [x] [ALG-03] 补全内积/QR、谱与Schur、伪逆、二次型/惯性、广义特征值、张量积、矩阵函数、Sylvester和Schur补扩展。 ([detail](task_details/ALG-03.md))

- [x] [ALG-04] 每主题核对假设/证明及有限验证；公开无定理名题、前提不成立的反例、跨领域迁移与token成本分别验收，未测模型收益和未见测试如实保留。 ([detail](task_details/ALG-04.md))

- [x] [ALG-05] 同步知识与插件索引、更新覆盖/状态，完成统一回归；每次发布前同步并保留并发改动，直接main提交与独立远端核对。 ([detail](task_details/ALG-05.md))



- [x] [REUSE-01] 统一登记和检索已有实验结果 ([detail](task_details/REUSE-01.md))

- [x] [REUSE-02] 新命令先查结果并判断复用或补测 ([detail](task_details/REUSE-02.md))

- [x] [REUSE-03] 验证去重、失效和强制复现边界 ([detail](task_details/REUSE-03.md))



- [x] [RLP-01] 将既有维护改为 3600 秒固定周期，迁移旧周历状态、保持重启恢复与单轮互斥，真实部署并读回活性和下次到期。 ([detail](task_details/RLP-01.md))

- [x] [RLP-02] 核对 2026 年已接收原论文，补充 RL 与概率论知识卡；提炼实验/消融/定理、负结果、条件与来源定位，保留本机未复现状态。 ([detail](task_details/RLP-02.md))

- [x] [RLP-03] 验证新旧检索、决策边界与程序回归，同步插件，发布前再 fetch/整合、非强制 push、独立读回，并同步本机技能与督导收尾。 ([detail](task_details/RLP-03.md))

- [x] [SYNC-01] 用隔离真实 Git/文件系统复现更新目标的文件与目录冲突，记录旧实现是否部分写入。 ([detail](task_details/SYNC-01.md))

- [x] [SYNC-02] 在技能更新写入前检查目标及父目录类型，冲突时保留完整旧安装、清单和本机目录；不自动转换或删除目录。 ([detail](task_details/SYNC-02.md))

- [x] [SYNC-03] 通过相关回归，刷新远端并非强制发布、读回完整树、同步本机技能；核验本轮督导收尾和既有 tmux 维护活性。 ([detail](task_details/SYNC-03.md))

- [x] [ADOPT-01] 安装 15 个 Codex 用户级技能及按需主调度入口，保留现有配置。 ([detail](task_details/ADOPT-01.md))

- [x] [ADOPT-02] 提供可检查、可恢复的本机技能同步，保护同名用户技能和用户修改；验证更新与冲突场景。 ([detail](task_details/ADOPT-02.md))

- [x] [ADOPT-03] 新启动的原生 Codex 实际发现并调用已安装知识工具，记录真实调用与限制。 ([detail](task_details/ADOPT-03.md))

- [x] [ADOPT-04] 更新接入/迭代文档，必要回归通过后刷新 main、发布并读回；核验自有监督收尾及原维护活性。 ([detail](task_details/ADOPT-04.md))

- [x] [T1] 实现 tmux 托管监督与同盘恢复 ([detail](task_details/T1.md))

- [x] [T2] 自动/手动任务编排接入根 TASK.md，逐任务核对结果和剩余工作 ([detail](task_details/T2.md))

- [x] [T3] 提供 Claude Code 快速 setup、主 AI、Skills 与子 Agent 接入 ([detail](task_details/T3.md))

- [x] [T4] 扩展文件管理 Agent 并核对跨 Agent 交接 ([detail](task_details/T4.md))

- [x] [T5] 完成回归并推送 main ([detail](task_details/T5.md))

- [x] [MATH-03] 补全非负测试鞅、停止误报界与端点；核验当前评测目录的适用前提，完成泄漏/依赖反例及传感器跨域迁移。 ([detail](task_details/MATH-03.md))

- [x] [MATH-04] 同步插件快照、回归并重新同步main发布，核对远端；保留接续主题与未执行测试。 ([detail](task_details/MATH-04.md))

- [x] [MATH-05] 核验收缩不动点、当前/返回点残差界与oracle误差平台；覆盖非正规矩阵、隐式物理积分及错误前提。证据：`docs/knowledge_learning/2026-10-07-contraction/`。无模型A/B或形式化证明，不接入生产停止。 ([detail](task_details/MATH-05.md))

- [x] [MATH-06] 同步知识入口与插件快照、验证回归、重新同步main发布并核对远端，保存信息论接续。 ([detail](task_details/MATH-06.md))

- [x] [MATH-07] 核验有限字母KL/MI数据处理、支撑及等号条件；完成同预算任务摘要、查询变化、侧信息和传感器迁移，保留近期soft压缩候选。证据：`docs/knowledge_learning/2026-10-07-information/`；无模型A/B、无形式化证明。 ([detail](task_details/MATH-07.md))

- [x] [MATH-08] 同步入口知识快照、检查检索/程序回归，刷新main发布与读回；保留优化/控制接续，不改生产摘要。 ([detail](task_details/MATH-08.md))

- [x] [MATH-09] 核验光滑下降、驻点及紧致不变性；完成动量扩展势和阻尼物理迁移、端点/停滞反例及近期非单调筛选。证据：`docs/knowledge_learning/2026-10-07-descent/`，不称形式化证明或Agent实测收益。 ([detail](task_details/MATH-09.md))

- [x] [MATH-10] 同步按需知识/插件快照、执行相关回归，刷新main发布并远端读回；保留子空间扰动接续，不修改生产停止。 ([detail](task_details/MATH-10.md))

- [x] [MATH-11] 核验对称矩阵子空间扰动、谱隙与基变换边界；阅读近期原文，完成投影打分及物理模态迁移，保留失效反例。证据：`docs/knowledge_learning/2026-10-07-subspace/`，不称形式化证明或模型收益。 ([detail](task_details/MATH-11.md))

- [x] [MATH-12] 同步现有知识入口快照、执行检索与程序回归；刷新main后直接发布并读回，保存数值条件性接续。 ([detail](task_details/MATH-12.md))

- [x] [KB-ACCESS-01] 为主 AI 和全部角色提供实际知识工具/语料入口、按需检索、前提检查和使用证据契约。 ([detail](task_details/KB-ACCESS-01.md))

- [x] [KB-ACCESS-02] 通信消费检查独立消费者知识依赖，验证正常交接、漏报、过期、缺库、路径逃逸和兼容行为。 ([detail](task_details/KB-ACCESS-02.md))

- [x] [KB-ACCESS-03] 实际模型使用与程序回归，更新每小时任务要求，普通发布 main 并回读；不把仓库更新当旧宿主安装已生效。 ([detail](task_details/KB-ACCESS-03.md))

- [x] [KB-CROSS-01] 将09:08用户补充的跨学科建模纳入同一接入工作：问题结构检索、候选比较、对象/假设/单位映射、可证伪验证及错误迁移拒用，完成一个真实模型跨领域使用案例。 ([detail](task_details/KB-CROSS-01.md))

- [x] [BASIS-01] 复用最新知识消费门禁，加入消费者控制的必需声明、项目记忆检查及明确结论/前提依赖。旧无依据任务兼容，生产者不能决定知识根或绕过必需依据。 ([detail](task_details/BASIS-01.md))

- [x] [BASIS-02] 持久登记已消费依据，定位受更正影响的结论和真实消费者；提供完整依赖、按需缓存复用及字符/实际 tokenizer 预算接口，不把字符当 token。 ([detail](task_details/BASIS-02.md))

- [x] [BASIS-03] 跨层失效和成本验收、全仓回归、插件引用同步；刷新 main 后直接发布并核对远端。无同模型 A/B 时不声称质量或 token 收益。 ([detail](task_details/BASIS-03.md))

- [x] [EFF-01] 继续原始研究调研，比较结论依据选择、压缩及拓扑路线；固定条件/风险/未验证项，不把少消息当省 token 或模型效果。 ([detail](task_details/EFF-01.md))

- [x] [EFF-02] 基于已发布依据契约，由消费者选择完整结论依赖，保留必需依据与候选/拒用/前提；接入可选实际 tokenizer，不放宽旧验收门禁。 ([detail](task_details/EFF-02.md))

- [x] [EFF-03] 同输入冷/复用场景测量真实编码 token、上下文结构和确定性消费者结果；必要回归、插件同步、main直接发布及远端读回。真实模型质量/收费 A/B 未执行时准确标明。 ([detail](task_details/EFF-03.md))

- [x] [REV-01] 复现回执与返修投递的中断/预算边界，精读10篇新增论文并完成综合和相关上游源码核查。原始诊断保留；通信14/14、12项程序控制，新增全文10/10及机制综合完成；owned adapter子进程中断/重放及真实返修复验完成，候选门禁待续。 ([detail](task_details/REV-01.md))

- [x] [REV-02] 比较先投递后回执、宿主日志与兼容组合操作；仅采用有判别证据且值得维护的方案，不新增调度器或科学done状态。W8选择已有publish-first恢复合同的最小文档澄清，生产workflow及生成引用已修改；运行时不变，完整候选门禁待续。 ([detail](task_details/REV-02.md))

- [x] [REV-03] 冻结最终候选，完成针对性真实通信、全部当前角色/交接和非退化门禁，再普通push main及远端核验。W8历史检查点保留于下文；最终W9完成全部门禁并普通发布读回，见本节收尾与publication.json。 ([detail](task_details/REV-03.md))

- [x] [MATH-13] 核验线性求解残差/后向误差/前向误差的条件与推导；筛选近期低秩更新研究，完成排名及物理网络迁移，保留反例和实际验证等级。 ([detail](task_details/MATH-13.md))

- [x] [MATH-14] 更新按学科/结构检索、学习状态与插件快照，执行必要验收及回归；重新同步main后直接发布并读回，保存下一主题及未见测试缺口。 ([detail](task_details/MATH-14.md))

- [x] [AIK-01] 核对推测采样分布保持与成本边界的原论文/官方版本，形成带精确前提的知识候选与反例，保留新旧工作隔离。 ([detail](task_details/AIK-01.md))

- [x] [AIK-02] 独立来源与条件检查、CPU有理数/短序列验证、冻结新任务及旧检索回归；不把理论简式当GPU加速实测。 ([detail](task_details/AIK-02.md))

- [x] [AIK-03] 同步知识插件、整合最新main、测试后直接发布并核对远端；不捎带旧会话未发布的大批runtime修改。 ([detail](task_details/AIK-03.md))

- [x] [VEX-01] 接通知识解释与作图角色的真实交接，按需生成与讲解步骤对应的教学图，保持网页会话与安装状态边界。 ([detail](task_details/VEX-01.md))

- [x] [VEX-02] 实际角色问答、图像查看及正反例验证，测试图文对应、错误修复和能力不足时的诚实交付。 ([detail](task_details/VEX-02.md))

- [x] [VEX-03] 同步相关插件、回归、整合并发main后发布核对；不把仓库更新说成当前网页宿主已自动安装。 ([detail](task_details/VEX-03.md))

- [x] [DOC-01] 实现 canonical doc/task/TASK.md 与按日期摘要、逐任务 task_details，保留旧任务ID及证据，迁移可恢复且重复执行不覆盖。 ([detail](task_details/DOC-01.md))

- [x] [DOC-02] 接入人工 guide 优先级与受控只读保护、版本变化重编排，以及 advice 的评估/采纳/拒绝和任务关联。 ([detail](task_details/DOC-02.md))

- [x] [DOC-03] 适配主AI、全部角色、监督恢复、任务/发布/记忆校验、安装器与模板；不把目录改名当运行时升级。 ([detail](task_details/DOC-03.md))

- [x] [DOC-04] 完成独立正反例、实际架构链和全量回归，合并本轮AIK/VEX后刷新main统一发布与远端核验。 ([detail](task_details/DOC-04.md))

- [x] [DATA-01] 在测试/实验产出数据后安排独立代码与数据校验节点，绑定输入、代码、配置、原始数据及产物版本，前置于结果消费和结论验收。 ([detail](task_details/DATA-01.md))

- [x] [DATA-02] 实际运行必要的参考/边界、数值/单位/计时/异常与复现检查，失败或证据不足返回修复与重测；不得仅凭自填pass放行或承诺绝对无bug。 ([detail](task_details/DATA-02.md))

- [x] [DATA-03] 验证伪造通过、代码/数据过期、错误实验和正确负结果场景，接通真实任务运行时/消费者并纳入本轮统一发布。 ([detail](task_details/DATA-03.md))



## 2026-10-06



- [x] [T6] 精读至少10篇新增论文，形成跨论文机制比较和采用/待测/拒绝记录。 ([detail](task_details/T6.md))

- [x] [T7] 实现可追溯项目记忆、意图纠错及下游证据失效门禁；保留原始记录。 ([detail](task_details/T7.md))

- [x] [T8] 完善参数化脚本复用、不可变运行报告与稳定结果入口、文件管理交接。 ([detail](task_details/T8.md))

- [x] [T9] 完善科研/图表/推理的独立验收与先TASK基线后 agent/ 分支探索。 ([detail](task_details/T9.md))

- [x] [T10] 实际执行全部当前角色代表任务与跨角色交接，保留独立验收、程序回归及未验证边界。 ([detail](task_details/T10.md))

- [x] [T11] 更新持续优化记录和原有定时任务，核验后直接提交main。 ([detail](task_details/T11.md))

- [x] [T12] 复现漏报必做任务的错误完成，并固定消费者验收契约与旧新版比较案例。 ([detail](task_details/T12.md))

- [x] [T13] 实现消费者任务清单绑定，拒绝漏项、越界任务和未经允许的跳过，保留完整性检查模式。 ([detail](task_details/T13.md))

- [x] [T14] 完成针对性及全仓回归、记录兼容迁移与限制，拉取并发布 main 后核对。 ([detail](task_details/T14.md))

- [x] [T15] 精读10篇未读论文、读取相关开源Skill和接口，形成机制对照与取舍。 ([detail](task_details/T15.md))

- [x] [T16] 复现大产物/长任务链验收成本，固定正确性与资源基线，验证少量有收益改进。 ([detail](task_details/T16.md))

- [x] [T17] 在冻结候选上实际执行全部当前角色、主AI路由与跨角色交接，独立验收并保留失败。 ([detail](task_details/T17.md))

- [x] [T18] 完成程序回归、研究/模型/程序证据记录，发布main前刷新并读回核对。 ([detail](task_details/T18.md))

- [x] [T19] 建立文件优先的知识格式、检索/读取/关联/版本核对接口与示例语料。 ([detail](task_details/T19.md))

- [x] [T20] 接入建模 Skill、主 AI 路由与独立插件分发，保留现有角色和记忆机制。 ([detail](task_details/T20.md))

- [x] [T21] 编写数学基础学科持续学习定时任务 prompt，验证调用、负例和回归。 ([detail](task_details/T21.md))

- [x] [T22] 刷新 main、直接提交推送并核对远端。 ([detail](task_details/T22.md))

- [x] [T23] 扩充高级基础知识并以新增任务进行检索/建模迭代，完成最终发布与边界说明。 ([detail](task_details/T23.md))

- [x] [COMM-01] 核查现有入口、近期原始论文与工程文档，记录采用/待测及迁移边界。 ([detail](task_details/COMM-01.md))

- [x] [COMM-02] 实现可恢复的定向收件箱并复用消费者交接验收；完成实际文件/SQLite/CLI测试及回归。 ([detail](task_details/COMM-02.md))

- [x] [COMM-03] 接入主 AI和科研入口，扩展现有每3小时任务的通信研究方向，发布 main 并读回。 ([detail](task_details/COMM-03.md))

- [x] [COMM-04] 将原任务改为每1小时并请求一次立即运行，回读schedule/启用/Prompt一致。 ([detail](task_details/COMM-04.md))

- [x] [COMM-05] 用3个独立模型上下文实际执行Mailbox科研交接和返修，主AI复核产物。 ([detail](task_details/COMM-05.md))

- [ ] [COMM-06] 获得云端手动触发的真实执行/交付证据；当前只返回请求受理，没有run ID，新last_run_time未观察到，不能记为已执行。 ([detail](task_details/COMM-06.md))

- [x] [MATH-01] 完成有界均值与逐次错误预算知识、跨域数值迁移、反例和检索验证；复用建模入口。 ([detail](task_details/MATH-01.md))

- [x] [MATH-02] 同步独立插件知识快照、完成相关回归、刷新main发布并核对远端提交。 ([detail](task_details/MATH-02.md))

- [x] [COH-T19] 保存 CO-020 的未改动基线、事实错配复现及预先验收：两份旧错误材料与两份修正版均可准备，字节完整性错误0；程序测试40/40。复现不是模型执行。 ([detail](task_details/COH-T19.md))

- [x] [COH-T20] 完成10篇新增原始全文精读与同表综合。w1的2篇加w3的8篇；逐篇阅读范围、未读附录和方法/实验/局限证据保留，不计领域图示来源论文凑数。 ([detail](task_details/COH-T20.md))

- [x] [COH-T21] 根据完整证据选择最小修复，冻结候选，完成针对性检查、全部当前角色真实任务、实际交接和必要非退化验收，刷新main后按最终候选发布并读回。 ([detail](task_details/COH-T21.md))

- [x] [COH-T22] 复现并在本地修补正常等待耗尽重试、公平调度与诊断状态边界；程序测试375项中367通过、8跳过，reader3/3。只代表程序验证，不代表部署、自主加速闭环或发布完成。 ([detail](task_details/COH-T22.md))

- [x] [COH-T23] 补齐逐改动TASK归属与 tested/committed/pushed/remote-verified 可恢复状态；发布授权仅限本仓库且须满足门禁。 ([detail](task_details/COH-T23.md))

- [x] [COH-T24] 下一轮优先诊断科研稿像技术报告及措辞问题：延续全文研究和Skill源码阅读，至少3个不同题目实际写稿，完整审读、证据忠实检查、旧新版对照及必要PDF查看。私人样稿不提交仓库。 ([detail](task_details/COH-T24.md))

- [x] [COH-T25] 真实顶会架构图至少3例实际生成、原图对照、独立语义/视觉验收及图文交接；保留失败和修复，最终尺寸查看，通过前不报合格。 ([detail](task_details/COH-T25.md))

- [x] [COH-T26] 纳入2026-10-06 21:33新增要求：经典图仅作基础回归；在同一批次补充近期CCF A会议及期刊复杂架构真实生成测试，核验正式发表与原文版本、关键结构和最终视觉效果，独立验收及图文交接通过后才发布。初选CVPR2026、ICML2026、TPAMI2026各一例；维护跨场所轮换覆盖，不把三个样本说成所有CCF A论文覆盖。 ([detail](task_details/COH-T26.md))

- [x] [COH-T27] 在已发布通信层执行真实独立发现→责任方返修→独立复验；保存旧失败、消息与产物版本，区分ACK和发现关闭，检查旧版本拒收、幂等及恢复。不将本地人工宿主适配计为后台模型调度或通信质量A/B。 ([detail](task_details/COH-T27.md))

- [x] [T24] 核查既有知识，补充三个领域的有来源、条件和限制的可检索种子卡。 ([detail](task_details/T24.md))

- [x] [T25] 接通主 AI 实验前反思和代码 Agent 实现复用，保留版本引用和必要迁移验证。 ([detail](task_details/T25.md))

- [x] [T26] 配置定时发现、核查、整合、提炼和发布的真实执行入口，记录实际部署/活性。 ([detail](task_details/T26.md))

- [x] [T27] 安装本机 WSL/tmux，核验持久任务；需要重启时准确保留恢复步骤与未完成状态。 ([detail](task_details/T27.md))

- [x] [T28] 验证检索、适用性负例、旧知识兼容和全部必要回归，刷新 main 后发布并读回。 ([detail](task_details/T28.md))



## 2026-10-08 局部扰动传播



- [x] [MATH-35] 补齐有条件的跨层扰动传播界、拒用反例与近期研究筛选。 ([detail](task_details/MATH-35.md))

- [x] [MATH-36] 独立代码/数据验收、检索成本、回归与普通main发布核对。 ([detail](task_details/MATH-36.md))



## 2026-10-08 序列分布误差



- [x] [MATH-37] 补齐有限序列全变差/耦合界与解码反例，筛选近期原文。 ([detail](task_details/MATH-37.md))

- [x] [MATH-38] 独立验收、检索成本、回归及main发布读回。 ([detail](task_details/MATH-38.md))



## 2026-10-08 softmax KL几何



- [x] [MATH-39] 补齐有限softmax的KL/Fisher与饱和反例，筛选近期原文。 ([detail](task_details/MATH-39.md))

- [x] [MATH-40] 独立代码/数据验收、检索成本、回归与main发布核对。 ([detail](task_details/MATH-40.md))



## 2026-10-08 RoPE交织结构



- [x] [MATH-41] 补齐旋转交织/频率融合前提，筛选近期等变研究。 ([detail](task_details/MATH-41.md))

- [x] [MATH-42] 独立验收、检索成本、回归与main发布读回。 ([detail](task_details/MATH-42.md))



## 2026-10-08 接入项目文档归属



- [x] [SCOPE-01] 明确当前项目根，新增显式目标初始化并修正入口 ([detail](task_details/SCOPE-01.md))

- [x] [SCOPE-02] 验证项目隔离、保留与拒绝边界并独立复验 ([detail](task_details/SCOPE-02.md))

- [x] [SCOPE-03] 整合 main 后发布核验并同步本机技能 ([detail](task_details/SCOPE-03.md))



## 2026-10-08 agent_doc 命名空间



- [x] [NS-01] 迁移工作流专属文档目录及根和路径契约 ([detail](task_details/NS-01.md))

- [x] [NS-02] 验证普通 doc 保留、历史映射、指南保护与回归 ([detail](task_details/NS-02.md))

- [x] [NS-03] 整合 main 后直接发布并同步本机技能 ([detail](task_details/NS-03.md))

## 2026-10-08 正交残差安全筛除



- [x] [MATH-43] 补齐逐项残差包络与候选安全筛除，核查近期选择研究。 ([detail](task_details/MATH-43.md))

- [x] [MATH-44] 独立代码/数据验证、有限检索和回归，main发布读回。 ([detail](task_details/MATH-44.md))



## 2026-10-08 首页展示



- [x] [README-01] 重构总 README 与准确架构图，核验阅读体验、链接和能力边界后发布 main。 ([detail](task_details/README-01.md))



## 2026-10-08 支持条件化与质量归一化



- [x] [MATH-45] 补齐条件化、散度方向与质量不可识别推导，筛选近期原文。 ([detail](task_details/MATH-45.md))

- [x] [MATH-46] 独立代码/数据验收、有限检索、回归与main发布核对。 ([detail](task_details/MATH-46.md))



## 2026-10-08 多机多卡任务编排



- [x] [CLUSTER-01] 多机异构 GPU 放置、数据交接与主 AI 入口升级，独立验证后发布。 ([detail](task_details/CLUSTER-01.md))



## 2026-10-08 绘图验收绑定



- [x] [FIG-QA-01] 绑定图资产、用途与最终载体，补充分项验收及负例契约；独立复核、回归并普通发布 main。仅规范与分发验证，非视觉质量提升实测。 ([detail](task_details/FIG-QA-01.md))



## 2026-10-08 浮点外包区间



- [x] [MATH-47] 核验浮点点积包络、严格筛除与传感器迁移；筛选近期误差研究，独立验收后main发布。 ([detail](task_details/MATH-47.md))



## 2026-10-08 标量方差预算



- [ ] [EK-20261008-0915] Freedman与直接别名检索修复已验收并推送main；GitHub CI查询Forbidden待核实，旧候选阻塞保留。 ([detail](task_details/EK-20261008-0915.md))



## 2026-10-08 奇异支持与分数压缩



- [x] [MATH-48] 补齐奇异二阶矩下低秩分数最优解、边界与迁移；独立验收后main发布。 ([detail](task_details/MATH-48.md))



## 2026-10-08 成对风险与低秩代理



- [x] [MATH-49] 核验成对双线性四阶风险、独立代理适用证书和反例；独立验收后main发布。 ([detail](task_details/MATH-49.md))



## 2026-10-08 保留分量与预测残差



- [x] [MATH-50] 核验保留坐标线性预测、残差分数风险及旋转边界；独立验收后main发布。 ([detail](task_details/MATH-50.md))



- [x] [MATH-51] 核查GPU算术前提，形成分数目标与证书迁移候选设计。 ([detail](task_details/MATH-51.md))



## 2026-10-08 正态混合时间一致边界



- [ ] [RP-T-20261008-1515] 正态混合界已独立验收并推送main；远端CI查询Forbidden待核实。 ([detail](task_details/RP-T-20261008-1515.md))



## 2026-10-09 凸输出表示



- [x] [MATH-52] 核验固定加权输出的有限支持约简、重赋权与全query边界。 ([detail](task_details/MATH-52.md))



## 2026-10-09 受限输出投影



- [x] [MATH-53] 核验选定value凸包最小输出误差、可行性及上下界证书。 ([detail](task_details/MATH-53.md))



## 2026-10-09 轻量凸输出求解



- [x] [MATH-54] 核验逐步非负重赋权、迭代误差及停止证书，筛选近期attention动力学研究。 ([detail](task_details/MATH-54.md))



## 2026-10-09 有限随机打分



- [x] [MATH-55] 核验有限随机投影内积分数、排名间隔与自适应/求逆边界；筛选近期研究，独立验收后main发布。 ([detail](task_details/MATH-55.md))



## 2026-10-09 低秩逆更新



- [x] [MATH-56] 核验低秩逆更新、正定删除边界与浮点相消，筛选最新数值稳定性研究；独立验收后main发布。 ([detail](task_details/MATH-56.md))



## 2026-10-09 全局质量区间



- [x] [MATH-57] 推导分数盒上的保留质量极值与逐层near/far证书接口；筛选近期softmax验证研究，独立文档审核后发布。 ([detail](task_details/MATH-57.md))



## 2026-10-09 论文技能链接兼容



- [ ] [PAPER-LINK-20261009-01] 七处章节链接修复已独立验收并推送main；CI查询Forbidden待核实。 ([detail](task_details/PAPER-LINK-20261009-01.md))



- [x] [MATH-58] 突发服务包络与任务队列边界（文档限定） ([详情](task_details/MATH-58.md))



## 2026-10-09 离散完成边界



- [x] [MATH-59] 完成量、packetizer 与分块安全边界（文档限定） ([详情](task_details/MATH-59.md))



- [x] [MATH-60] FIFO完成量知识入口与前提边界 ([详情](task_details/MATH-60.md))



- [x] [MATH-61] 离散二次稳定性证书与非正规瞬态；独立核验并已推送main ([详情](task_details/MATH-61.md))



## 2026-10-09 通信运行时性能



- [x] [COMM-PERF-20261009-01] 通信增量计账、旧库兼容、对照测量及独立核验通过，直接main发布。 ([详情](task_details/COMM-PERF-20261009-01.md))



- [x] [CTX-20261009-01] advice 上下文重复修复与多 AI 记忆治理设计 ([详情](task_details/CTX-20261009-01.md))



- [x] [MATH-62] 切换更新的共同度量与驻留边界 ([详情](task_details/MATH-62.md))



- [x] [MATH-63] 有限消息容量与条件分类错误下界 ([详情](task_details/MATH-63.md))



- [x] [COMM-ACK-CONFIRM-01] ACK重试免写单次确认已独立验收并发布负结果；未达门槛，运行时保留基线。 ([详情](task_details/COMM-ACK-CONFIRM-01.md))



- [x] [MATH-64] value运输耦合、输出误差与度量误用边界 ([详情](task_details/MATH-64.md))



- [x] [COMM-ROUTE-BIND-01] 路由字段绑定双对照已独立验收并发布负结果；单路由保护项未达门槛，保留运行时基线。 ([详情](task_details/COMM-ROUTE-BIND-01.md))



## 2026-10-10



- [x] [COMM-BATCH-01] 有界原子批量发布：保留逐条校验，仅经强基线、收益和安全验收后采用。 ([详情](task_details/COMM-BATCH-01.md))



- [ ] [MATH-65] 近似耦合的边际修正与保守证书；T6纠错已审，复测待可信宿主恢复 ([详情](task_details/MATH-65.md))



- [x] [TOK-008] Complete child dispatch passed native history/settings/quality/usage, independent gate and ordinary main verification; short pair -199 total tokens, upgrade8/100. ([detail](task_details/TOK-008.md))



- [x] [TOK-009] Exact symbol source passed seven boundaries, native quality/usage and independent gate; ordinary main verified, short pair -357 total tokens, upgrade9/100. ([detail](task_details/TOK-009.md))

- [x] [EXPL-BLOG-01] 从优秀技术博客提炼概念讲解与教学作图方法，升级 skill 并验证。 ([详情](task_details/EXPL-BLOG-01.md))

- [x] [MATH-77] Whitened factor positivity/inverse certificates and original-system refusals reviewed; existing candidate v3 supplement only. ([detail](task_details/MATH-77.md))

- [x] [MATH-78] State-summary predictive aggregation and finite-time TV/refusal boundaries reviewed; document candidate only. ([detail](task_details/MATH-78.md))

- [x] [MATH-79] Marginal contraction and stationary/path distinction reviewed; existing candidate v2 supplement only. ([detail](task_details/MATH-79.md))

## 2026-10-11

- [ ] [TOK-TEN] Ten consecutive independently checked token optimizations; existing hourly admission held during manual ownership. ([detail](task_details/TOK-TEN.md))
- [x] [TOK-MAILBOX-PAGE] Complete bounded pending-mailbox pagination without premature ACK; local coverage/recovery evidence, no provider savings claim. ([detail](task_details/TOK-MAILBOX-PAGE.md))

- [x] [TOK-HOURLY-REPAIR] Published verified bounded/resumable hourly runtime and durable supervisor crash gate; actual optimization accounting remains separate. ([detail](task_details/TOK-HOURLY-REPAIR.md))

- [x] [TOK-FIVE] Five short native token optimization rounds, then one hourly optimizer; per-round evidence in details. ([detail](task_details/TOK-FIVE.md))


- [x] [TOK-010] Fresh native maintenance trace independently accepted and main-verified, -18152 total tokens; original quota-stop record preserved. ([detail](task_details/TOK-010.md))

- [x] [MATH-80] Existing aggregation documents registered as unknown-validation history; public discovery/refusal checks only. ([detail](task_details/MATH-80.md))

- [x] [MATH-81] First-failure conditional risk/spending bounds and average-risk refusals; ordinary document scope only. ([detail](task_details/MATH-81.md))

- [x] [MATH-82] Calibration-certificate confidence and selection/time scope composition; ordinary document checks passed. ([detail](task_details/MATH-82.md))

- [x] [MATH-83] 固定线性系统残差下界与近期非正规诊断筛选：文档复核完成，生产迁移待验证 ([详情](task_details/MATH-83.md))

- [x] [MATH-84] 有限窗口线性放大残差见证：文档复核通过，生产迁移待验证 ([详情](task_details/MATH-84.md))

- [x] [EXP-CONTAM-01] 污染处置与发布依赖已验证并普通推main；远端源码读回一致，无必需CI配置。 ([详情](task_details/EXP-CONTAM-01.md))

- [x] [MATH-85] 有限时域输入能量与终端输出：普通文档复核通过，生产迁移待验证 ([详情](task_details/MATH-85.md))

- [x] [MATH-86] 局部误差包络与管域闭合：普通文档复核通过，真实Agent迁移待验证 ([详情](task_details/MATH-86.md))

- [x] [MATH-87] Finite-error document discovery bridge; fixed-query structure checks, no model acceptance. ([detail](task_details/MATH-87.md))

## 2026-10-12

- [x] [MATH-88] Finite representation averaging and heterogeneous-role refusals; document-only, production deferred. ([detail](task_details/MATH-88.md))

- [x] [MATH-89] Exact generator checks and word-length defect bounds; document-only, production deferred. ([detail](task_details/MATH-89.md))

- [x] [MATH-90] Chinese symmetry candidate discovery routing; fixed-query checks only, real model acceptance deferred. ([detail](task_details/MATH-90.md))

- [x] [MATH-91] Correlated unbiased scalar aggregation and singular covariance refusals; document-only, production deferred. ([detail](task_details/MATH-91.md))

- [x] [MATH-92] Covariance uncertainty and conditional robust weights; document-only, real certificate/production deferred. ([detail](task_details/MATH-92.md))

## 2026-10-12

- [x] [ART-BOUND-01] 文本比较大小下界剪枝，精确输出与独立CPU验收完成；main发布回读收尾。 ([详情](task_details/ART-BOUND-01.md))

- [ ] [TOK-FIFTY] Fifty distinct token/cost improvements; independent savings and main readback per round. ([detail](task_details/TOK-FIFTY.md))

- [x] [MATH-93] Frozen logdet candidate historical registration repaired; fixed-query discovery only, production deferred. ([detail](task_details/MATH-93.md))

- [x] [OPT-INPLACE] 验收后的优化原地整合、冗余实现清理及保留例外；规范与镜像回归/独审。 ([detail](task_details/OPT-INPLACE.md))

- [x] [ART-EQUAL-01] Identical artifact CPU fast path independently verified and main source/tree readback confirmed; scoped synthetic CPU gain. ([detail](task_details/ART-EQUAL-01.md))

- [x] [ART-LOCAL-01] Unique single-line artifact splice fast path independently verified; exact packet parity and scoped synthetic CPU gain. ([detail](task_details/ART-LOCAL-01.md))

- [x] [MATH-94] Frozen coverage/prerequisite candidate historical registration repaired; fixed-query discovery only. ([detail](task_details/MATH-94.md))

- [ ] [MATH-95] 局部加速与整体耗时条件界：串行固定工作/额外开销推导及重叠、工作量变化反例；四个公开手算，仅文档检查，实际模型/性能未测。 ([详情](task_details/MATH-95.md))

- [ ] [MATH-96] 固定依赖图单节点加速：最长路径归纳、路径切换与并列瓶颈反例；四个公开手算，资源/模型收益未验证。 ([详情](task_details/MATH-96.md))

- [x] [KNOW-MIRROR-01] 修复独立Skill知识状态副本漂移，独立安装与回归验证。 ([详情](task_details/KNOW-MIRROR-01.md))

- [ ] [MATH-97] 既有耗时知识复核：三条公开问题已找到MATH95/96，记录前提路由与检索成本；本轮没有值得采用的新改进，模型验收仍待验证。 ([详情](task_details/MATH-97.md))

- [ ] [MATH-98] 观测后信息增益候选历史登记：保留平均/后验路径的拒用边界，核对固定查询发现；模型与生产验收仍待验证。 ([详情](task_details/MATH-98.md))

- [ ] [MATH-99] 固定集合信息候选历史版本绑定：v1导航改用哈希匹配快照，旧文件/v2记录保留；固定查询发现与身份检查，模型验收待验证。 ([详情](task_details/MATH-99.md))

## 2026-10-13

- [ ] [MATH-100] 中心化残差协方差与条件不确定性：一般律仅给平均界，联合高斯为固定条件协方差的充分条件；四个公开手算案例，模型验收待验证。 ([详情](task_details/MATH-100.md))

- [ ] [MATH-101] 代理协方差与真实误差：正态边缘/合法协方差不足以保证条件校准；四个公开解析例，已有候选的检索缺口保留，模型收益未测。 ([详情](task_details/MATH-101.md))

- [ ] [MATH-102] 复用已有二阶矩尾界：补充真实MSE、偏差与条件风险的阈值应用/拒用，四个公开手算；无生产或模型收益结论。 ([详情](task_details/MATH-102.md))

- [ ] [MATH-103] 既有阈值风险应用复核：三条公开查询两条首位、一条前三未命中；前提拒用与成本保存。本轮没有值得采用的新改进，模型/生产待验证。 ([详情](task_details/MATH-103.md))

- [ ] [MATH-104] 离散稳定性中英文导航：复用非正规瞬态/切换/完整状态知识，保留历史记录，核对公开中文查询发现；模型与生产收益未测。 ([详情](task_details/MATH-104.md))

- [ ] [MATH-105] 名义收缩与算子误差余量：共同范数充分界、非正规小扰动反例及加性偏移区别；四个公开解析例，真实误差证书/模型收益未测。 ([详情](task_details/MATH-105.md))

- [ ] [MATH-106] 既有稳定余量应用复核：三条公开查询两条前三未命中、一条第三；有限样本/原参考/持续偏移拒用保存，本轮没有值得采用的新改进。 ([详情](task_details/MATH-106.md))

- [ ] [MATH-107] 历史条件风险与可求和预算：可预测选择仍需真实条件证书，保存固定边际低风险但选中必败反例；四个公开解析例，Agent迁移待验证。 ([详情](task_details/MATH-107.md))

- [ ] [MATH-108] 既有校准证书组合复核：MATH82已覆盖外层置信与内层风险，保存四个公开解析核对及检索缺口；本轮没有值得采用的新改进。 ([详情](task_details/MATH-108.md))

- [ ] [MATH-109] 补齐有限菜单候选历史检索登记：三条相同公开查询找到原记录首位，旧证明和实验保留；仅词法结构检查，模型与生产待验证。 ([详情](task_details/MATH-109.md))

- [ ] [MATH-110] 周期移位与线性卷积应用：第一列核/Fourier谱展开，零填充与非线性拒用，环形差分解析核对；真实Agent迁移待验证。 ([详情](task_details/MATH-110.md))

- [ ] [MATH-111] 已有周期滤波前提审计：近似交换/单样本拒用、环形守恒及单槽边界，三条公开问题仅一条首位；没有值得采用的新改进，模型/生产待验证。 ([详情](task_details/MATH-111.md))

## 2026-10-14

- [ ] [MATH-112] 环形扩散离散更新：守恒、非负、谱稳定和端点振荡分开核验，专门时间误差界与四个公开解析例；真实数值/Agent迁移待验证。 ([详情](task_details/MATH-112.md))

- [ ] [MATH-113] 非均匀扩散度量：加权质量守恒、非负步长与广义谱稳定，普通和/欧氏范数/不连通平均反例；四个公开解析例，真实消费者待验证。 ([详情](task_details/MATH-113.md))
- [x] [RESULT-SEARCH-INVARIANT] 普通context资格缓存通过局部CPU收益、独立边界和集成回归验收；main代码提交056030d及28个交付文件已逐字节回读核验。持续优化任务保留。 ([详情](task_details/RESULT-SEARCH-INVARIANT.md))

- [ ] [MATH-114] 定常平均与可逆性边界：加权非扩张、详细平衡/自伴分别核对，四个公开拒用例；并发检索升级保留，真实Agent核/π证书待验证。 ([详情](task_details/MATH-114.md))

- [ ] [MATH-115] 定常平均发现与拒用复核：三条公开查询目标第二/第二/第三，四例核对概率方向、加权量与不收敛；没有值得采用的新改进，模型/生产待验证。 ([详情](task_details/MATH-115.md))

- [x] [KNOWLEDGE-FENCE] 知识索引fence合法性修正：固定案例11/16→16/16，115条语料输出不变，旧engine重建；独立验收通过、main代码1767f4a及29文件逐字节读回核验。 ([详情](task_details/KNOWLEDGE-FENCE.md))

- [ ] [MATH-116] 近似定常权重的放大与均值偏差界：低权重槽位的小绝对偏差反例，四个公开解析例；真实核/误差认证及模型验证待完成。 ([详情](task_details/MATH-116.md))

## 2026-10-15

- [ ] [MEM-STORAGE-01] Agent 记忆与 KV 存储优化：12 篇论文方法/实验核对；首阶段 SQLite 历史检索延迟装配通过局部独立验收，真实模型 KV 接入和任务质量仍待验证。 ([详情](task_details/MEM-STORAGE-01.md))

- [x] [MEM-STORAGE-REG] 补齐已发布记忆实验的历史检索登记，两条具体查询可发现；保留unknown验收及宽泛查询负结果，不新增推理性能主张。 ([详情](task_details/MEM-STORAGE-REG.md))

## 2026-10-16

- [x] [MEM-SCOPE-02] 历史记忆按scope延迟装配：两场景耗时下降60.94%/67.35%，独立复测与1366差分通过；控制退化在预定门槛内。真实模型KV未验。 ([详情](task_details/MEM-SCOPE-02.md))

- [x] [MEM-CHECK-03] 同事务复用已校验请求根：两场景CPU耗时下降44.79%/36.06%，独立4306差分与复测通过；发布回读单独闭环，非模型KV收益。 ([详情](task_details/MEM-CHECK-03.md))

- [x] [MEM-CHECK-04] 迭代依赖校验释放祖先内容：合成深链Python峰值下降97.35%，独立7733差分和复测通过，解除1200层递归失败；非模型KV收益。 ([详情](task_details/MEM-CHECK-04.md))

- [x] [MEM-SCOPE-05] 全active异scope延迟装配：主测耗时下降74.69%/65.75%，独立10098项检查和同协议复测通过；保留首版负结果，仅本地记忆收益，发布单独回读。 ([详情](task_details/MEM-SCOPE-05.md))

- [x] [MEM-CHECK-SCHEMA-06] 续接纠正跨环境Row回调测试（生产未改、两环境139回归/独审通过）；单次遍历复用schema判定：长链主测下降15.01%/12.16%，独立329差分及复测通过；保留两版兼容性负结果，模型KV未验。 ([详情](task_details/MEM-CHECK-SCHEMA-06.md))

## 2026-10-18

- [x] [TOKEN-TOTAL-18] app-server累计token计数严格整数校验：修前14个非法子场景接受、修后拒绝；合法完整输出不变，独立复核及全库1256/8跳过、Reader3通过，无推理性能结论。 ([详情](task_details/TOKEN-TOTAL-18.md))

- [x] [MEM-DISPATCH-DOC-19] 宿主current回调后的文档新鲜性核验：修前5项失效文档仍启动，修后专项/独立检查及全库1264项（8跳过）、Reader3通过。无推理性能结论。 ([详情](task_details/MEM-DISPATCH-DOC-19.md))


## 2026-10-18 telemetry follow-up

- [x] [TOKEN-IDENTITY-20] Reject unidentifiable app-server usage; independent boundary checks passed, publication subject to final regression. ([detail](task_details/TOKEN-IDENTITY-20.md))
- [x] [FTS-BATCH-21] Exact batched knowledge-index updates: 33 paired cases and independent verification passed; 1271 tests (8 skipped), Reader 3 passed. ([detail](task_details/FTS-BATCH-21.md))

## 2026-10-19

- [x] [FTS-SECTION-22] Exact excerpt selection: scoped long-section latency gain independently reproduced; 1273 tests (8 skipped), Reader 3 passed; publication/readback main-owned. ([detail](task_details/FTS-SECTION-22.md))

- [x] [LEXICAL-EMPTY-23] 空词查询跳过扫描；独立复测及144差分通过，全库1276/8跳过、Reader3通过，发布回读由主控闭环。 ([详情](task_details/LEXICAL-EMPTY-23.md))
- [x] [TERMS-CLASS-27] Exact query-class projection: independent hot-search latency -27.76%; 1277 tests (8 skipped), Reader3 passed; publication/readback main-owned. ([detail](task_details/TERMS-CLASS-27.md))

- [x] [CONTEXT-BUDGET-28] 完整依赖包预算前置判断：独立复测16门槛通过，全库1281（8跳过）/Reader3通过；766e56e7已发布main并回读同tree，原始大日志仅留本地。 ([详情](task_details/CONTEXT-BUDGET-28.md))
- [x] [CONTENT-COPY-60] 正文复用减少JSON编解码：主场景CPU装配耗时下降16.77%，全库1301项（8跳过）/Reader3及独立验收通过；发布回读另核。 ([详情](task_details/CONTENT-COPY-60.md))

## 2026-10-20

- [x] [ATX-BOUNDARY-62] 原始标题边界33/72→72/72，独立37212边界/115语料及真实旧缓存迁移通过；全库1304（8跳过）/Reader3，发布回读另核，无模型/速度主张。 ([详情](task_details/ATX-BOUNDARY-62.md))

## 2026-11-17

- [x] [WSL-SETUP-01] Windows WSL 安装脚本及可检索指南：Windows18/Linux68回归、7负控通过；本机仅只读，独审/发布门禁由主控核验。 ([详情](task_details/WSL-SETUP-01.md))

- [x] [COLLAB-01] v7 默认模型动态选型、真实双模型内置后端闭环及故障门禁验收通过；旧配对与预算保留，独立复核通过。 ([详情](task_details/COLLAB-01.md))

## 2026-11-29

- [ ] [MISSION-HARNESS-2] Mission 合同、跨 Session 接力、科研状态与能力评测。 ([进度和验收记录](task_details/MISSION-HARNESS-2.md))

- [ ] [MISSION-HARNESS-2.1] 等待 Harness 2.0 验收及对应版本远端核验，随后推进上下文效率、自动编排与自演进。 ([任务与依赖](task_details/MISSION-HARNESS-2.1.md))
