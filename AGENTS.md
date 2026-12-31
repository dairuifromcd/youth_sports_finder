# Youth Sports Finder — Basketball V2

采用 **Fast Delivery + Repeatable Automation + Practical Data Quality + Cost-efficient Execution**。

- 新会话先读 [Project Status](PROJECT-STATUS.md)，核对实际 Git 状态，按 Owner 批准的任务、基线和验收范围继续。作出产品、数据或 UI 决策前，阅读唯一产品政策来源 [V2 Scope](docs/V2-SCOPE.md)。如旧任务与现行 Scope 冲突，报告冲突并按 Scope 执行。
- 默认由 Codex 直接讨论需求、实施和验证。普通开发建议 Sol Medium，明确的小任务用 Low，复杂问题按需提高。确定性批量处理交给 Python，获准来源的批量语义分析使用 DeepSeek Flash Thinking High（简单结构化事实可以禁用 thinking）。DeepSeek Coding Worker 仅在任务边界明确、可独立验收、预期节省总成本时使用，仍需授权。此委派和 Effort 原则取代旧工作流中的默认策略。风险验收见 [Workflow](.codex/WORKFLOW.md)。
- 仅在授权项目及任务范围内操作。保护 V1、其他项目、个人/工作资料、全局配置和服务。影响项目外文件、进程、网络或外部传输前确认明确授权及运行时审批。需新增授权时说明操作、资源、项目外影响、风险、恢复方法和更安全的替代方案。不得绕过拒绝、降低保护或自动安装全局工具。
- 不采集儿童个人资料。密钥、环境文件、原始来源、私有证据及地址数据/索引不得进入公开产物。公开来源仍需检查许可与隐私，已跟踪文件须实际审查。
- 未经明确授权不得 Commit、Merge、Push、Deploy、对外发布或调用付费服务。保留真实结果与必要证据，报告 Pass / Fail / Not Verified。若当前任务已有 Implementation Result，更新它。完成后停止，等待 Owner 验收。
- 一个可独立验收的功能或里程碑尽量在同一会话内完成。阶段交接或切换会话前更新 Project Status，记录最新基线、批准范围、实际验收、未完成事项和下一步。用现有文档和测试结果作证据，避免重复审计、重复交接及新增协调工具。

## 按需阅读

- 启动、正式数据状态和常用检查见 [README](README.md)。
- 委派时阅读 [Worker Handoff](.codex/WORKER-HANDOFF.md)。
- 处理采集、坐标或静态产物时阅读 [Data Operations](data/v2/README.md)。
- 处理模型候选、证据复核或回放时阅读 [Semantic Shadow](docs/V2-SEMANTIC-SHADOW.md)。
- 历史结果与 V1 任务保留在仓库和 Git 历史中。仅按当前问题查阅相关记录。
