# DeepSeek Worker 交接

风险验收见 [Workflow](WORKFLOW.md)，命令和结果字段见 [Runner README](../experiments/worker_runner/README.md)。

## 简短任务合同

- **任务与基线**：稳定 Task ID、目标、批准分支及完整 HEAD。
- **预期行为**：入口、交付结果、需保留的行为与关键反例。
- **边界**：相关读取范围、具体可写路径及 allowlist、联网和外传授权、超时与修复上限。
- **验收**：可独立复核的条件、检查命令及必要样本。
- **停止与交付**：基线、范围或权限不符，执行失败或退出不可确认时停止并报告。交付实际差异、检查结果和未验证项。

调用前确认工作树和前一任务退出，保护未交接改动。新 Task ID 在目录锁内用 Runner 预检和快照。保留各轮 JSON，修复沿用 ID 和已审核的 `--repair-from`。集成前复核两侧差异及 Owner 授权。

Worker 可读取 Sandbox 可见内容，外部 API 可能接收所见上下文。Lead 调用前核准必要的非敏感读取和传输范围。Runner allowlist 是事后差异检查，独立 worktree 和 `CODEX_HOME` 是本地隔离措施。默认关闭 Worker 搜索。强读取隔离、敏感内容或特殊权限需要单独获批方案。合同始终受运行时权限和审批约束。

Phase 2.3 成本观察和 Phase 3 交接结论可按需查看 Git 基线 `3d384e2b25e8ea0b296041ca292d15f5b05f9063:.codex/WORKER-HANDOFF.md`。
