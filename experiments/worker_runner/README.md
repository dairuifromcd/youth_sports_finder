# DeepSeek Worker Runner

Codex Lead 使用现有 `~/.local/bin/codex-deepseek`，一次执行一份明确授权的任务合同。依赖 macOS、Python 3.11+ 标准库和现有 Codex CLI。默认委派与独立验收见[项目工作流](../../.codex/WORKFLOW.md)，合同与任务交接见 [Worker Handoff](../../.codex/WORKER-HANDOFF.md)。

## 调用

从 Lead 工作树运行。Git 调用需要实际已批准的分支、完整 HEAD、任务合同及外部 API 传输授权。以下是工作区通过新任务预检之后的 Git 写入调用示例，变量由 Lead 按任务填写，结果文件为该轮独有的路径。

```bash
python3 -B experiments/worker_runner/worker_runner.py \
  --task-id "$worker_task_id" --mode git \
  --contract "$worker_contract" \
  --worktree "$worker_worktree" \
  --branch "$worker_branch" --baseline "$worker_head" \
  --sandbox workspace-write --allow-file "$worker_allowed_file" \
  --timeout "$worker_timeout" > "$worker_round_json"
```

| 参数 | 要求 |
| --- | --- |
| `--task-id` | Lead 指定的任务标识 |
| `--contract` | UTF-8 文本文件，最多 64 KiB。以标准输入原样传入 Git 模式 |
| `--mode` | `git` 默认。仅接受指定的 DeepSeek Worker worktree。`probe` 仅接受既有 connection-test 目录和配套合同 |
| `--worktree` | 对应模式的规范目录路径 |
| `--branch`、`--baseline` | Git 模式必填，分别为期望分支和完整的 40 位 HEAD SHA |
| `--sandbox` | 默认 `read-only`。`workspace-write` 仅供另行授权的 Git 任务使用 |
| `--allow-file` | `workspace-write` 必填且可重复填写。每项是一个相对工作树的具体文件路径 |
| `--repair-from` | Git 写入模式可用。由 Lead 指定并确认上一轮在实验目录内保存的 Runner JSON |
| `--timeout` | Worker 启动至退出的上限，单位为秒。默认 120，取值 1–3600。终止确认和前后检查耗时另计 |

将 `worker_worktree` 设为当前 macOS 环境中 Runner 指定的 `youth_sports_finder_v2_deepseek_smoke` Worktree 的规范绝对路径。变量仅替代示例中的路径填写，Runner 仍核对固定 Worktree、现有 Launcher、实际分支及完整 HEAD。初次申请写入时提供具体路径，可重复使用 `--allow-file` 为同一任务授权多个文件。工作区初始状态须符合 Runner 预检，上一任务的交付按 [Worker Handoff](../../.codex/WORKER-HANDOFF.md) 保全并交接。

## Repair Round

在已获授权的 Git 写入任务中，Lead 将第一轮 Runner 的 stdout 保存到 Lead 的 `experiments/worker_runner/` 下，并核对退出、范围和实际差异。Lead 确认后，在下一轮重复使用同一 Task ID、工作树、分支、HEAD 和文件清单，提供修复合同，并加上 `--repair-from experiments/worker_runner/round-1.json`。后续结果保存到不同的文件。审批文件应由 Lead 持有并审核，来源为 Runner 自己的结构化结果。

只有执行完成、退出确认且范围检查通过的 Git 写入轮次会提供 `repair_baseline`。Runner 在工作区锁内重新核对任务身份、文件清单、Git 状态与索引，并根据实际文件内容重新计算快照散列。中间有新文件、额外修改、暂存改动或 Phase 1 文件内容变化时，修复会在启动前停止。Lead 负责发起每一轮。

## 执行与结果

- Runner 使用参数列表启动 `codex exec`，以 `-` 从标准输入接收合同。它复用 `--json`、`--output-last-message`、`--model`、`--sandbox` 和 `-c`。只有探针使用 `--skip-git-repo-check`。当前显式设置为模型 `deepseek-flash`、Provider `deepseek`、推理强度 `low`，Sandbox 由任务传入。这些设置记录在结果中，模型和推理强度目前固定在 Runner 源码中。联网搜索、Agent 协作和 Hooks 在调用中关闭。
- stdout 默认输出一条 JSON。只有 `execution_status: completed` 且 `scope_check: pass` 时 Runner 返回 0。其它执行状态是 `failed`、`blocked`、`timed_out`、`scope_violation` 和 `not_verified`。`exit_code` 记录 Worker 子进程状态，负数表示信号。`token_usage` 保留一次已完成 turn 的输入、缓存输入和输出计数，缺失或无效时为 `null`。费用和独立 QA 由 Lead 另行判断。
- 探针要求完成的模型 turn、匹配的原生最终回复和模型事件，以及已完成的 Shell 工具事件证明读取了指定 `probe.txt`、退出码为 0、输出符合预期。支持 `cat`、`head`、`tail` 和简单的 `sed` 读取。Runner 输出脱敏、限长的实际回复，并以 `reply_review: lead_required` 交给 Lead 独立审核其含义。Markdown 和合理说明可由 Lead 接受。原始 stdout、stderr 仅在内存中有界收集。临时最终回复在调用结束后清理，正常 CLI 会话由现有 Launcher 留存。
- 主进程回收后，Runner 最多等待 2 秒复查组状态，只进行无信号探测，区分组已消失、仍存在及权限不足。超时仍只对 Runner 创建且身份可确认的进程组执行原有 TERM、宽限及必要时 KILL。退出未确认时，Runner 保留可取得的工具、回复和用量证据，返回 `blocked`，并跳过事后文件检查及修复基线。发起后续真实写入前，Lead 须核实上轮进程和实际工作树。

## 文件与数据边界

- 目录锁只协调此 Runner 的实例。Git 模式拒绝冲突的初始工作状态，并保留 Phase 1 的两个未跟踪文件。前后比较 Branch、HEAD、Git 索引、状态及 tracked、非 ignored 的 untracked 和明确列出的文件散列。符号链接以链接目标文字记录且不跟随，允许写入的路径必须指向普通文件或尚未存在的文件。探针散列 `probe.txt`，并检查同目录其他条目的元数据。事后差异保留供 Lead 检查。
- 独立 CODEX_HOME 和 Git worktree 仍允许 Worker 读取其 Sandbox 可见的文件。CLI 的 `workspace-write` 作用于工作区，逐文件 allowlist 用于事后检查。外部 API 可能接收 Worker 可见的任务上下文。事后散列无法阻止已发生的读取、传输或随后被还原的改动。普通 ignored 文件、其他工作区、外部资源、子模块内部和 Git 元数据的全部内容均超出本次常规检查范围。
- Launcher 负责 Keychain。Runner 仅传必要环境，工具 Shell 只继承指定的系统 PATH。原始 CLI 日志不进入报告。合同仍需由 Lead 在授权范围内审查，已知凭据格式的遮盖只处理可识别模式。外层 Sandbox 和工具审批仍适用。

## 离线测试

```bash
python3 -B -m unittest discover -s experiments/worker_runner -v
```

测试使用项目内临时合成目录、测试 Git 仓库和 Mock Launcher。真实 Provider 探针见下方历史摘要。Phase 2.3 的 Git 写入验收与归档散列见 [Worker Handoff](../../.codex/WORKER-HANDOFF.md)。

## Phase 2.2 验证记录

当时在 Codex CLI 0.170.0 上核对了本机参数。[DeepSeek 官方 Codex 接入文档](https://api-docs.deepseek.com/zh-cn/quick_start/agent_integrations/codex/)

实际 Worker 分支 `agent/deepseek-smoke-20261119` 和完整 HEAD `55cce689f86c4a8ef3cce3f1a819796e39f31db0` 通过无模型 Git 预检。最终离线套件包含 18 项原有测试和 9 项新增回归测试，覆盖连续修复及真实回复格式。

首次真实探针的启动器退出码为 `44`。检查确认启动器用 `USER` 选择 Keychain 账户，Runner 已改用本地进程账户名。原始结果 `probe-attempt.json` 为本地归档，未纳入仓库。

Owner 授权的单次复测获得 API 响应，Shell 工具输出 `worker-check=PASS`，Worker 以 `0` 退出，文件范围检查通过。CLI 会话记录确认运行身份和 Sandbox，并显示模型以单行 Markdown 代码块回复了正确内容。实时 Runner 对该格式返回 `not_verified`，自身退出码为 `1`。解析修正后，离线回放以该次实际观察到的回复、工具结果和用量重建输入，结果为 `completed`。该阶段尚未验证修正后的实时 Runner 退出。复测与回放记录 `probe-retry.json` 为本地归档，未纳入仓库。

后续探针因进程组退出未确认而阻断。该次未记录组 ID，无法回溯确认是短暂残留还是其他原因。历史记录 `probe-final.json` 为本地归档，未纳入仓库。

稳定性修复后，28 项离线测试通过。唯一一次真实只读验收通过。Worker 和 Runner 均以 `0` 退出，进程组已消失，文件范围检查通过。Lead 审核了实际 Shell 输出和带说明文字的 Markdown 回复，均确认结果为 `worker-check=PASS`。`probe-stabilization.json` 为本地归档，未纳入仓库，SHA-256 为 `c47f54b6ebeb16551ed2509051b5c098cc751178459f08e43728351681ca8bb6`。
