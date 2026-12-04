# DeepSeek Worker 交接

项目风险和验收流程见 [WORKFLOW.md](WORKFLOW.md)，Runner 参数和结果字段见 [Runner README](../experiments/worker_runner/README.md)。

## 任务合同

按任务规模填写下列项目。Worker 可在已授权读取范围内自行寻找相关源码、文档和测试。

| 字段 | 填写内容 |
| --- | --- |
| Task ID | 独立任务使用新的稳定 ID；修复沿用原 ID |
| Objective | 要解决的问题和交付结果 |
| Expected behavior | 入口、预期结果以及必须保留的行为 |
| Relevant context | 批准分支和完整 HEAD、关联规则、已知依赖 |
| 主要失败模式及反例 | 易误判的输入、范围外情形和需防止的回归 |
| Read scope | 任务所需的已授权非敏感项目上下文，注明访问和外传限制 |
| Write scope | 可修改的具体相对路径，与 Runner allowlist 一致 |
| Acceptance criteria | Lead 可以独立复核的通过条件 |
| Required tests | 实际运行的命令、必要样本和预期结果 |
| Execution limits | Sandbox、超时、联网授权和修复上限 |
| Stop conditions | 基线不符、范围或权限冲突、执行失败、无法确认退出等需要停止的情况 |
| Expected delivery summary | 实际差异、检查命令和结果、限制与未验证项 |

## 执行边界

- 合同约定行为授权。Sandbox 和外层运行时审批限制工具执行。Runner 的逐文件 allowlist 用于事后检查，可核对可见差异，无法撤回已发生的读取、外传或被还原的修改。
- 独立 `CODEX_HOME` 管理 Worker 的本地配置与会话，Git worktree 提供独立检出。Worker 可读取其 Sandbox 可见的文件，外部 API 可能收到 Worker 可见上下文。Lead 在调用前核准项目读取及传输范围，禁止将敏感资料交给未经授权的外部服务。
- Runner 默认禁用联网搜索。额外联网能力须按任务单独授权并验证。强读取隔离、敏感资料或特殊权限须先批准专门执行方案。Git 提交、合并、推送和部署须经 Owner 明确授权。

## 任务交接

Lead 在调用前核对工作树、批准分支和完整 HEAD、前一任务退出及未交接文件。对新 Task ID，先在目录锁内复用 Runner 的 `preflight()` 和 `before_snapshot()` 检查。真实调用按 README 保存各轮 JSON；合法修复使用同一任务和上一轮审核通过的 `--repair-from`。集成前复核 Lead 的现有差异。

## Phase 3 任务成本观察

Phase 2.3 任务记录为 2 次 `deepseek-flash` Worker 调用，输入 246,175 tokens，其中缓存输入 225,024 tokens（约 91.4%），输出 11,571 tokens，Worker 执行 59.791 秒，Owner 手动协调 0 次。Phase 2.3 单任务实际费用及 Codex 节省比例为 Not Available。原始账户观察和交接证据为本地归档，未纳入仓库。

## Phase 3 交接状态

2026-12-04 最终交接结果为 **PASS**。Owner 确认历史 DeepSeek 实验已验收并授权结束下列后台进程。发出信号前重新核对了启动时间、程序、父子关系、固定 Worker 工作目录和四个文件的状态。

相关父子 `codex app-server` 后台进程均在有界等待内退出。归档前及预检后复查均未发现新的冲突进程。关闭前后，Worker 的 Git 状态、索引及文件散列一致。进程标识、时间和原始记录为本地归档，未纳入仓库。

本轮在 `experiments/agent_collab_smoke/` 核对的文件 SHA-256 如下。

| 文件 | SHA-256 |
| --- | --- |
| `source_classifier.py` | `ae0aab14f81465c537d8891016fc95ab2ba2e1a5e0e0b7f42e64a892aa9f666e` |
| `test_source_classifier.py` | `ab44701c2f4908630bc7c52629e2e686894ad79a3268f0433890acb29602cb95` |
| `source_access_summary.py` | `e6c3ed38b4c8145dd96a3f38c39ab247a9b5ed95e0f9cdc7b34a5c6f8b19760d` |
| `test_source_access_summary.py` | `298821df040eca4010e32f85e78c74dd6c3cbb6222ddada6da8471ea941b2df6` |

- **Phase 2.3 归档**：本地提交 `998b3adc5176f0ff3aac36bc2728c1328c7404a0` 保留在 `agent/deepseek-smoke-20261119`，包含 `source_access_summary.py` 和 `test_source_access_summary.py`。最终轮次正常退出且范围检查通过，两份归档文件与验收快照一致。`phase-2.3-round-2.json` 为本地归档，未纳入仓库，SHA-256 为 `56ca19c8c810efbacfd8d46c5e4560cd94f73f59793cbf83deb6d07489de21ff`。
- **历史 Worker 基线**：Phase 3 验收时 `agent/deepseek-worker-v2` 的完整 HEAD 为 `55cce689f86c4a8ef3cce3f1a819796e39f31db0`。当时两个 Phase 1 文件保持原内容和未跟踪状态，索引与该基线一致。后续任务以 Owner 批准且实际检出的分支及完整 HEAD 为准。
- **离线预检**：新 Task ID `phase-3-final-offline-admission` 在目录锁内调用现有 Runner 的 `preflight()` 和 `before_snapshot()`，`read-only` 和 `workspace-write` 均通过。预检使用合成合同，Worker 进程未启动。真实跨 Task ID 调用为 **Not Verified**，留给下一项获批开发任务。
- **文件保护**：Lead 和 V1 的快照及其他 Git 引用比对通过，覆盖正式 Pipeline、数据、Discovery Pilot、Runner 源码和测试。本轮 Lead 文档修改仅限本节。
