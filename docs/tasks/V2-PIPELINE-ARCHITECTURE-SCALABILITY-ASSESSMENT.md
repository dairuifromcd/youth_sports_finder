# Youth Sports Finder V2 — Pipeline Architecture & Scalability Assessment

评估日期：2026-11-16（Australia/Brisbane）。性质：**架构评估与决策支持；未实施生产变更**。

基线：`dairuifromcd/youth_sports_finder`，`basketball-v2`，`55cce689f86c4a8ef3cce3f1a819796e39f31db0`。开始时 `git status --porcelain=v1` 为空；本轮仅新增本报告。未联网采集、刷新 Association、重分类数据、运行生产生成命令、安装依赖、改 UI、Commit/Push/Deploy。

证据优先级：当前代码和已提交数据 > 可核对的执行记录 > 历史描述 > 架构假设。下文 **实测** 指本轮只读计算；**记录结果** 指历史任务记录；**建议目标/估计** 均不是当前性能。Scope 以 [V2-SCOPE.md](../V2-SCOPE.md) 为准。

## 1. Executive recommendation

**推荐：确定性主干 + 渐进补全 + 按异常调用 AI 的混合架构（A → 有条件的 B）**。保留现有 Collector、安全访问边界、地理编码核验、版本化快照、离线合并和 React/MapLibre。先解决事实归属、验收边界、决策记录与 Scope 偏差，再用小规模对照实验决定 AI 是否值得进入常规采集。不建议现在建设通用自主 Agent 框架或重写。

**高度自动化的新 Association 接入有条件可行，但尚未被三个试点证明。** 已验证的是“特定网站适配 + 人/agent 辅助审查后，确定性导出与合并”；尚未验证“只给 URL，就自动完成全 Association 的可信调查”。公开资料缺失、无法访问、别名冲突、多校园和历史/比赛语境，不能靠更强模型消除。

当前基线有 **24 个可搜索 Club、10 个有接受训练关系的 Club、21 条接受关系、19 个接受 Venue 身份、16 个地图点、84 个 review 项**。24 个 Club 已可搜索；渐进展示不是一个尚未实现、可凭空增加 24 条覆盖的新功能。13 个地图点为校园级、3 个为 property 级；真实 G-NAF 匹配为 0 / Not Verified。

最大机会是减少重复调查和重复判断：保留明确官方单来源；接受有依据的无日期常规训练；保持 Club-only / 有训练但未定位的状态；只审查变化或歧义。前四项大部分已经被 Scope 允许。最大的新增产品决策是：是否将 Ipswich 的“青少年资格未知但可搜索”做法推广为全局政策。

**关键前置条件：现有合并器不是自动事实验收器。** 独立 QA 的内存故障注入发现，关系指向错误 Club 的 evidence、historical evidence 支持 confirmed relation 等仍能通过结构校验。实际已批准记录没有因此被证明错误；但 AI 候选不可直接写入当前公开 schema。应先增加新的事实准入检查和递归公开字段约束，再扩大自动接受。

收益最高的三类改进：① source → claim → decision 可追踪与严格的新输入准入；② SWM 季节策略/上下文隔离对齐当前 Scope；③ 小配置 + 复用目录抽取，失败时保留窄适配器。AI 是否增加收益，以固定样本的正确率、人工审查分钟数和总成本比较决定。

## 2. First-principles：从家长价值反推必要事实

| 问题 | 判断及架构含义 |
| --- | --- |
| 最少需要什么才能提供价值？ | 可辨认的 Club、可信 Association 关联、适用性/限制、可用的官方咨询入口。位置价值另外需要该 Club 的常规训练关系和可靠的物理位置。两种价值不应被绑定成“无地图就无 Club”。 |
| 公开前必须验证什么？ | 每项公开主张都必须有相称证据：Club/affiliation、声称的 junior eligibility、具体 Club–Venue 训练关系、地点身份、坐标来源/精度/许可；不是每家 Club 必须补齐每个字段。 |
| 什么可以未知？ | 训练地点、地址、坐标、训练活动日期、是否已调查。未知不等于没有训练；`checkedAt` 不等于活动日期。青少年资格未知的公开方式需要 Owner 明确全局政策。身份未知不能包装成已识别 Club。 |
| 为什么需要定制代码/审查？ | 网站没有一致合同；同域多个 Club、错误锚点、卡片/正文不一致、学校简称、PDF/图片、混合比赛/训练、官方资料缺失。另有人工挑选 seed、已审地址记录、旧季节门槛等实现负担。 |
| 哪些约束保护价值？ | 实体归属、活动角色、公开依据、地址一致性、定位精度、历史/停用控制。固定三 Club、特定 HTML 标签、所有字节变化都重新人工审核并非用户价值本身。 |
| 能否表达不确定性？ | 可以，分别表达 affiliation、eligibility、training relationship、location 和 investigation 状态；不以一个综合 confidence 数字覆盖不同未知。 |
| 哪些可复用？ | 受控采集、缓存、身份命名空间、候选结构、来源绑定、状态规则、地理编码校验、投影、合并、回归检查。 |
| 哪些仍依赖来源？ | 目录布局、Club 归属边界、正文指代/别名、训练语义、官方页面是否完整，以及学校/场馆实体对应。 |
| AI 最可能改善哪里？ | 从不规则正文/表格找出“谁、在哪里、做什么”的候选；解释卡片/正文错配；优先选择下一条有价值的官方线索。它不能补造缺失证据。 |
| 哪种错误最损害信任？ | 把比赛误报训练、把另一个 Club 的场地归给本 Club、错误校园/坐标、将停用关系说成可用、误称 junior 适用。少一个点/延迟补全通常只是覆盖损失；错误地点可能让家庭白跑。 |

因此，应优化“每个可信事实所需的总成本”，不是最大化 Marker 数或最小化 review 行数。自动接受的决策必须可复查；人工填写配置仍是人工工作，不能从自动化分母中消失。

## 3. 当前架构审计与证据索引

### 3.1 组件和实际边界

| 阶段 / 主要证据 | 当前能力 | 通用性与缺口 |
| --- | --- | --- |
| Association / Club 发现：`run_pipeline.py:180 extract_clubs`；`northside.py:28 directory_entries`；`ipswich.py:32 parse_directory` | 解析实际官方目录；不是用期望名单制造 Club。Ipswich 另核对 BQ 页面链接。 | CLI 选择固定三个 Association，尚无任意 URL 的身份/官方来源确认输入合同。三个不同布局分别解析。 |
| 采集：`discovery.py:79 Collector.read` | URL/域名/重定向限制、robots、限速、18 秒请求上限、10 MB 上限、7 天成功/失败缓存、offline / refresh。 | 保留。配置 seed 的官方归属仍需证明。缓存 latest-by-URL，非不可变版本库；失败刷新可覆盖 source 元数据。 |
| HTML / PDF / 社交：`discovery.py:135–196,214 crawl` | PDF 文本最多 30 页；可选 macOS Vision OCR；匿名 Facebook 访问和 login/checkpoint 检测；depth 2、每 Club 18 registry 项、图片上限。 | OCR 平台相关，单页 PDF 图像 fallback；媒体候选不自动成为关系。无绕过登录/robots 的能力或授权。爬取队列剩余/跳过项未完整输出。 |
| 上下文与训练：`main_content / within_club / regular_training_status` | Northside 隔离正文/Club 子树；公共 classifier 区分否定、历史、代表队、Camp 等。 | regex 只覆盖已知表达。SWM 仍有整页/Club 专门分支；Ipswich 显式字段可覆盖 candidate 判断，存在可复现否定遗漏（§3.4）。 |
| 证据：`run_pipeline.py:281 attestation_matches,342`；两个 adapter 的 `training_facts/run` | 来源 URL、时间、私有 hash；媒体 attestation 校验 Club/parent/raw hash；Northside/Ipswich 关系有 evidenceId。 | SWM 12 条接受关系的 evidence 行缺少显式 Club/Venue 字段；Ipswich source hash 在 run manifest，而每个 claim 缺少精确 span。没有统一提取方法版本/决策账本。 |
| 地址和坐标：`geocoding.py:201 resolve` | 唯一已审地址记录 → 离线 G-NAF → 官方校园/体育/政府 property；地址冲突、错误 campus/code、CRS、多候选 fail closed。 | 复用价值高；但先要人工/agent 创建 reviewed facts，不是任意地址自动解析。G-NAF 没有真实样本验证。 |
| PLS：`pls.py:92 request,150 match` | 小范围官方请求、缓存、exact address/lot-plan/PC/CRS/parcel 核验，输出 property。 | 当前只验证过两个真实 SWM 点；这些 adapter guards 不是 V2 所有坐标都必须 PC/100 的产品要求。不要全局继承，也不要无证据删除。 |
| 公开投影：`run_pipeline.py:539 public_projection` | 大部分实体字段 allowlist；raw/contact/内部转换和来源正文不进入网页。 | associations 直接复制、summary blacklist、nested `crsProvenance` 透传不适合任意 AI 输入；需递归合同。 |
| 快照：`data/v2/inputs/associations.json`、两个 provenance JSON | 固定 path/hash/Association/version/checkedAt/baseline；Northside、Ipswich 有额外 provenance。 | SWM 没有同样的独立 provenance ledger。私有采集响应未随 Git 保存，clone 只能重建合并，不能还原采集。 |
| 合并：`combine.py:51 validate,117 load_inputs,149 combine,231 generate` | 离线校验、保守身份、四文件 staging、ordinary failure 恢复；不按同名/同点自动合并。 | 面向已审输入的结构验证；不验证语义蕴含。所有输入重新合并的成本目前很低，不必先做增量合并引擎。 |
| 前端：`src/pilot.ts:64 confirmedVenues,69 trainingLocations,91 searchPilot`；`App.tsx` | 所有 Club 可搜索；accepted 未定位可列表；仅 accepted + coordinates 上图；同坐标分组但保留不同 Venue 关系。 | 当前不需要重写。eligibility 主要是文案，非强类型字段；全局 Checked 使用最新一个来源日期，不能代表全部事实同日核查。 |
| 刷新/运维 | Collector TTL/refresh、hash 变化失效、summary/review 和历史运行记录。 | 没有统一增量依赖图、持久 job/decision/access ledger、队列耗尽统计、模型成本或人工时间统计。 |

参考测试：`tests/v2/test_discovery.py`（非全页媒体推断/来源边界）、`test_northside.py`（Club 边界/否定/历史）、`test_ipswich.py`（卡片正文/导航隔离）、`test_geocoding.py`（校园/冲突/hash/CRS）、`test_pls.py`（地址分量/地块/坐标）、`test_combined.py`（重复/引用/合并/回滚/纯版本输入）、`tests/pilot.test.mjs`（list-only、活动角色、同坐标不同身份）。本轮阅读这些保护，不把历史测试 Pass 当成新架构已验证。

### 3.2 SWM：已自动执行的定制流程

- `run_pipeline.py:29–56` 固定目录、8 Club 的 12 个 seed、5 个学校别名和2个学校 code 绑定。`extract_clubs()` 假设 AFFILIATED CLUBS/FEES 以及职务和名称结构。
- `run():363–369` 对不在 `SOURCES` 的新增 Club 保留记录，但不继续调查；这是“完整目录发现 ≠ 全 Club enrichment”的明确断点。`clubsAttempted=len(clubs)` 会把这些跳过者也计入 attempted。
- Rockets 表格、Cannons、Algester、Dunk Star 等分支仍在 `392–425`；通用媒体提取主要产生 candidate。两个版本化媒体 attestations 支持3条训练事实；这是已审内容回放，不是自动视觉事实确认。
- `current_summer_source():162–164`、`387/392/407` 和 `450–453` 的媒体 current-period 条件，仍把日期未知挡在 confirmation 外。当前 `regular_training_status()` 已能接受无日期普通训练，但 SWM 未统一使用。**这是与当前 Scope 的已知偏差，不是建议放弃真实性。** 不能据此批量提升旧 candidate。
- `--evaluation-date` 已解析却未传入 SWM 的 period 判断；它仍依赖实际 UTC 日期。同缓存跨日/季可能得到不同分类。SWM 的 `pipelineSha256` 还漏掉影响输出的 `discovery.py` 与 training-attestations。
- README 初段 current-season/undated 描述、早期 MVP 的“采集时间超过30天失效”、README Eagles/Nissan 未定位描述均有历史滞后。当前函数没有30天 freshness gate；当前数据中 Eagles/Nissan 已由 PLS 定位。按代码/快照和现行 Scope 判断，不改写历史报告。

### 3.3 Northside：目录通用性有限，三 Club 是试验预算

`directory_entries()` 要求 Junior Club Contact 正文、Boys/Girls 标题、`<p><strong>` 及特定 Club subtree 深度。8 Clubs +1 league 被保留/排除；同官方根路径的重复项收为 aliases。`TRAINING_LEADS` 只列 Aspley、Chermside、Petrie，后两者还有固定 faq/training 路径；其余5 Club 记录 `not_investigated`，已可搜索。

`training_facts()` 使用独立正文、Club slug tokens、段落主语和历史语境；这比共享域名即可归属更安全，但并非通用 NLP。新增 College/UniSC 正则仍是样本适配。接受5条关系/5 Venue，4点；Nudgee 关系有效但位置未核实；Petrie 1条历史关系不映射。三个已读来源全部不可读时整个 adapter abort，即使目录仍有价值；这是当前保护旧输出的实现选择，可在未来分阶段快照设计中细化。

来源：[第二 Association 报告](V2-SECOND-ASSOCIATION-VALIDATION.md) implementation result、`northside.py:18–24,28–104,128–220`。历史1轮修复处理错 Club 主语、否定、代表队和嵌套导航，说明上下文隔离是核心成本，不是前端扩展成本。

### 3.4 Ipswich：短 adapter 不等于无调查成本

`parse_directory()` 分解 GoDaddy cards/body，去 hidden labels、nav/footer/aside/script/style；不用 first anchor 或卡片顺序认定身份。key 去 basketball/club/thunder，Easts/Tigers 用实际正文句子关联；这不是普遍合法别名规则。错误锚点、3个资格未知 Club 和 IGS students-only 都被保留为具体情况。`DEEP` 三 Club 仅标记调查预算，所有8 card 的明确字段仍被解析；不代表8次完整外部调查。

`training_facts():79–92` 将官方普通 Club 目录中的 TRAINING VENUE 视为明确训练断言，符合单来源政策；但存在 **synthetic probe 失败**：card 为 `TRAINING VENUE: Test School`、junior Club body 为 `Training is not held at Test School.` 时返回 `confirmed_regular`；`TRAINING VENUE listing is wrong.` 同样如此。原因是 candidate 被显式字段分支重新提升，除非命中 historical 或限定活动词。当前真实接受记录未因此被证明错误；此例证明不能把该规则未经扩展验证直接用于全州自动接入。

地理编码仍依赖两个已审学校身份/地址和政府 code/name 点。记录显示：错误学校目录重定向被阻止；Woodcrest 错联系路径 404 后查到真实路径；Swifts 外部来源批次审批中断，未取得响应。Swifts 的 Association 字段是独立的已取得证据，不能把外部访问写成成功，也不能当作 robots 拒绝。Easts 的字段有关系证据，但没有额外深度调查。

| 先前报告主张 | 本轮核对结论 |
| --- | --- |
| adapter 177 physical lines | **实测一致**，含注释/空行；`scripts/v2/ipswich.py`。 |
| shared dispatch +5/−2 | **Git 差异一致**，`87c8ca2… → 55cce68…` 的 `run_pipeline.py`。 |
| 无 frontend / combiner / Collector / geocoder / PLS / dependency 改动 | **Git 差异一致**；不代表这些组件支持未经审核的任意输入。 |
| 8身份 +8训练断言 +2地址 +2坐标 review | **执行报告记录**，单位是 agent-assisted cases，非20个独立人类操作、非人时。未有逐决策统一事件账本可重新计时。 |
| 3轮 repair | **报告及现有实现/测试支持**：实际 context、historical/status/failure isolation、nested semantic isolation。不是对历史过程重新执行。 |
| Partial scalability validation | 结论成立：8/8目录覆盖、4接受关系、2定位，但三 Club 详细调查、外部访问未完成、真实劳动力/吞吐未量化。 |

历史42.59分钟是包含并行工作、审批与 usage interruption 的总墙钟；约556秒采集审批等待及241.6秒浏览器等待不能简单相减得到人工劳动或端到端净执行成本。[Ipswich 报告](V2-IPSWICH-SCALABILITY-VALIDATION.md) 是这些过程数字的来源。

### 3.5 数据合同与发布边界的独立探测

独立加载 `qa` 角色使用 `python3 -B` 对 Ipswich snapshot 的 **内存副本** 分别注入六种故障：移除 evidenceId、evidence 改绑另一个 Club、evidence historical 但 relation confirmed、将 accepted relation 归给 eligibility-unresolved Club、无效 checkedAt 字符串、在 nested crsProvenance 添加意外字段。六例均通过 `validate()+combine()`；关系类故障仍可生成 active Marker，嵌套字段仍可进入输出。

这揭示信任边界，不是针对已审批数据的错误指控。实际9条 Northside/Ipswich active relation 的 evidence Club/Venue/URL/date/status 一致；12条 SWM active relation 有 evidenceId 但 evidence 是旧的 source-level 结构，缺少显式端点。三个公开快照都缺少拟议的完整 span/method 合同，SWM 另外缺端点。未来应对 **新 ingestion claim** 强制端点、资格、来源/状态/时间类型检查；三个旧已审快照仅以明确 SHA-256/版本固定的 legacy provenance 路径读取，不能用 Association 白名单放过新数据，不能伪造 span 或为了升级 schema 将旧事实无依据判错/重分类。

## 4. 实测基线、瓶颈与成本根因

以下来自已提交的3个 `associations.json` 输入，按 `activityType=regular_team_training && evidenceStatus=confirmed_regular` 计算；不是全 Queensland 覆盖率。

| 指标 / 分母 | SWM | Northside | Ipswich | 合计 |
| --- | ---: | ---: | ---: | ---: |
| 已知目录样本条目 | 8（以已解析Club计） | 9（含1 league） | 8 | 25；其中独立 directoryEntries ledger 仅17项，SWM无该ledger |
| 可搜索 Club / 上述条目 | 8/8 | 8/9 | 8/8 | 24/25 |
| 有 junior 支持的 Club / Club | 8/8（旧证据格式） | 8/8 | 5/8 | 21/24；含2个 school-only 限制 |
| 资格未知 / Club | 0/8 | 0/8 | 3/8 | 3/24；非全局人工 ground truth |
| 有 accepted training 的 Club / Club | 4/8 | 2/8 | 4/8 | 10/24 |
| 至少有一个 mapped venue 的 Club / Club | 4/8 | 2/8 | 2/8 | 8/24 |
| accepted / 全部 relationship records | 12/27 | 5/6 | 4/8 | 21/41 |
| candidate / historical relationships | 15 /0 | 0 /1 | 4 /0 | 19 /1 |
| accepted venue IDs / 全部 venue entities | 10/15 | 5/6 | 4/7 | 19/28 |
| 已核实地址的 accepted Venue / accepted Venue | 10/10 | 4/5 | 2/4 | 16/19（有 addressSourceUrl 和地址的快照代理指标） |
| mapped accepted Venue / accepted Venue | 10/10 | 4/5 | 2/4 | 16/19 |
| 校园点 / property 点 | 7 /3 | 4 /0 | 2 /0 | 13 /3；hall 0 |
| Review Queue 项 | 59 | 8 | 17 | 84，非84个人工决策/独立问题 |

独立调查范围不能直接合计：SWM 配置8个 Club seeds 并尝试；Northside 3/8 Club 深入；Ipswich 3/8 selected bodies，8/8 card 字段处理但没有3次成功外部 Club crawl。应在后续指标中分开 directory parsed、source attempted、source read、claim extracted 和 deep investigation，停止用单一 `clubsAttempted` 代替。

| 主要瓶颈 | 原因 | 可合理消除的成本 / 不能消除的成本 |
| --- | --- | --- |
| 接入前定制 | 配置、DOM、语义混在 adapter；官方归属和 Club context 不统一 | 复用布局模式/配置和候选合同；不能假设所有目录统一或链接正确。 |
| 地址/校园事实准备 | `resolve()` 要唯一 reviewed address record，精确地址/学校 code 绑定需人工形成 | 对明确官方地址/唯一学校 code 可试自动生成证据包；冲突/多校园仍审查。 |
| Review 数量膨胀 | 状态、错误、候选、未调查都作为 review row；缺少决策复用 | 以 decision key + source version 去重，未调查放 work backlog；不可直接删除真实冲突。 |
| 刷新成本 | 全 source hash 变化即失效，latest cache 不能完整保留旧版本 | 先做 changed/unchanged 诊断；后续经验证的 context-equivalence 才可复用决策。 |
| “简单事实也审查” | 缺少机器验收语义、成本基线，实际 QA 对所有小样本审查 | 构建有负样本的准入门和抽样审计；不以 LLM 自报高置信度代替。 |
| 未调查/不可访问 | 固定三 Club、18 registry、权限等待、404、源资料不完整 | 可调预算和清楚的 deferred/access state；未知事实与访问限制无法靠 orchestration 解决。 |

## 5. 约束分类与放宽矩阵

分类 **A = 真实性/信任不变量；B = 产品质量/展示偏好；C = 实现或运营惯例**。同一约束可以包含 A 的核心与 C 的实现方式。下表和续表按 ID 合读，覆盖来源、目的、实际摩擦、替代方案、收益、风险、控制、Scope、Owner、建议十项。

| ID / 类别 | 当前要求、来源和目的 | 观察到的摩擦 | 拟调整及预期收益 |
| --- | --- | --- | --- |
| R1 C | “每 Club 深查后才可展示”不是现行要求；`searchPilot` 已返回全部 Club | Northside 5个未调查已保留；只盯地图会隐藏16个 Club | 固化 directory-first + incremental enrichment；当前快照新增展示 **0**，未来减少等待。 |
| R2 B+A | junior 必须有公开依据（Scope）；Ipswich 当前3个 unknown 可搜索 | 3/8资格未解；全局 junior 标题会掩盖局部说明 | Owner 若批准，另用“Association-listed，资格待核实”状态，不声称已适合儿童；未知身份仍隔离。 |
| R3 C | “每 Club 必须有 Marker”已非要求（Scope/`confirmedVenues`） | 14 Club 无接受训练；2 Club 只有未定位的接受训练 | 保留 Club-only、accepted-unmapped；不让位置阻断已有关系价值。 |
| R4 B+A | Hall-only 精度非现行要求；Scope 明确 campus/property 可用 | 现有16点全部依赖校园/property；hall-only 将压至0 | 继续接受验证过的 campus/property + 正确标签。只降低空间精度承诺，不降低实体归属。 |
| R5 C | 每 Association 一个 parser 是当前模式，非产品要求 | Ipswich 177行 + site-specific review；Northside DOM固定 | 配置常见 directory patterns，抽取候选与验收分离，保留少量 adapter fallback；收益待对照。 |
| R6 C+A | 对每个明确事实重复人工复核并非 Scope 必需 | Ipswich 20类次 agent-assisted review；人时未量化 | 证据充分的规则自动接受，冲突/高风险才审；须先补语义准入与审计样本。 |
| R7 C | 第二来源/Club 再确认已被 Scope 明确取消 | Northside5 + Ipswich4条关系用官方单来源，额外确认会制造无价值等待 | 保留可信单官方来源规则，地址/坐标独立核对不算强求第二训练来源。 |
| R8 C+A | current-season 门槛是 SWM 遗留，不是现行 Scope | Cannons 等 candidate 的旧理由；SWM媒体仍 current gate | 统一接受无日期明确 recurring training，仍排除可靠历史/停用。新增数量 **Not Measured**。 |
| R9 C+A | 广泛人工 alias reconciliation；实体正确是 A | Ipswich错锚点/Easts-Tigers、Northside共享站点 | 同官方实体键/明确指代先规则匹配；AI仅建议候选；不同实体或跨Association合并保守。 |
| R10 C | 每 build 全内容刷新已非必要；`combine.load_inputs` 完全离线 | 采集审批/失败不应影响普通前端构建 | 保持刷新与离线集成分离；当前已实现，无新增覆盖承诺。 |
| R11 C | Association 必须全 enriched 才有用非要求 | 24Club/8mappedClub 已提供渐进价值 | 每阶段有可计数 complete/partial/deferred；不以 Association 成功掩盖未调查 Club。 |
| R12 C+A | 固定三 Club/18条/depth2是试点/资源预算，不是永久产品限制 | Northside5未调查；SWM queue剩余未统计；Ipswich未发生18条耗尽 | 按相关性/边际新事实调整，仍设请求/时间/字节/模型/每Club及总量硬上限；显式输出 deferred。 |
| R13 C+A | full-byte hash 变化均需 review，源于 reviewed facts/attestation 绑定 | README明确布局变化也可失效；未量化频率 | 先保留 raw hash，再比较 span + Club标题/邻接/日期/否定/归属上下文；无关变化才有资格复用原决策。 |
| R14 C+A | 跨Association名称/地址完全相同且坐标 provenance 完全一致才显式合并 | `combine:169–185` 很保守；当前真实 venueMatches=0 | 现在保留；将来对同地点不同可信坐标版本做独立身份判定，显示分组与物理合并继续分离。 |

| ID | 错误/解释风险 | 补偿控制 | 现有 Scope？Owner 决策？建议 |
| --- | --- | --- | --- |
| R1 | 未调查被读成没有训练 | 独立 investigation 文案、官方咨询入口 | 允许；未来实现任务授权即可；**保留/标准化**。 |
| R2 | 将成人/不明资格 Club 宣传给家长 | 可机器读取资格+限制、独立标签/筛选，unknown 禁止被自动提升为 junior-confirmed/训练 Marker | 全局政策不明确，**须 Owner 明确批准**；pilot事实不自动授权扩展。建议仅确认身份/关联者可有目录条目。 |
| R3 | 不完整地址被当导航地址 | address awaiting verification、无定位按钮/Marker | 已允许；**保留**。 |
| R4 | 家长把校园点当入口 | precision、坐标来源、campus/property说明；不编门牌/球馆入口 | 已允许；**保留**；没有可信实体坐标仍不映射。 |
| R5 | pattern将装饰/其他Club文本收进来 | 正文/实体边界、条目守恒、歧义候选、布局负样本 | 允许作为后续任务；**先窄复用，再测 AI**。 |
| R6 | 校验仅证明JSON合法，不证明事实 | claim/evidence端点和状态一致、source span、资格、冲突检测、抽样独立QA | Scope允许明确事实自动处理；新准入实现须任务授权；**前置 gate 后采用**。 |
| R7 | 官方页面也可能含错配或历史 | 明确特定Club/活动/场地、可见正文归属、停用/冲突优先 | 已允许；**不再加第二来源门槛**。 |
| R8 | undated 被写成今年已确认 | 未知sourceDate保持null；fixed evaluation date；历史/停用仍拒绝 | 已允许；**对齐SWM**，旧数据变化要展示diff再验收。 |
| R9 | 名称相似错误合并；错锚点继承 | association-qualified ID、官方subtree/正文信号、保留alias依据，冲突进review | 允许候选匹配；高风险实体合并需独立QA；**保守自动化**。 |
| R10 | 旧快照被新build日期“洗新” | 保留逐事实checkedAt/sourceDate，不更新证据日期 | 已允许且实现；**保留**。 |
| R11 | 部分成功冒充全覆盖 | 各阶段分母、未处理条目计数、按Club状态 | 已允许；**保留**。 |
| R12 | 预算爆炸、违反站点访问、优先易Club造成偏差 | 预算不等于访问许可；fair first pass、stop reason、分层报告 | 可后续任务；超出已授权目标/网络范围另批；**先记录耗尽，再适应**。 |
| R13 | 只看相同引文而漏掉上方换了Club或增加停用句 | 完整context指纹/版本、明确撤回/冲突优先；变化无法证明无关就review | 可设计但未经验证；**延后自动续用**，先诊断，媒体仍按原hash核验。 |
| R14 | 错误物理merge比重复点危害大 | 独立物理身份证据、可撤销alias、原记录保留 | 未显示实际收益；**暂不放宽**。 |

不能放宽的 A：不能造 affiliation/identity/relationship/address/coordinates/source attribution/date；比赛参与不能推出训练，Association stadium不能分配给全部Club；停用/明确历史不能呈现为现行；未访问成功不能称验证；许可/隐私/访问规则不因“自动化目标”改变。行政审批等待可测量并改善授权范围说明，不能通过自动化绕过。

## 6. Confidence-tiered proposal：计算展示状态，不另造身份体系

“Tier”是便于沟通的展示视图，**不是事实真实性的概率排名**。底层仍是 Club、关系、Venue、evidence；eligibility 与 investigation 正交。同一个 Club 可以同时有 mapped、unmapped、historical 关系。历史关系与当前关系也能指向同一个物理 Venue。

| 展示状态 | 当前可表达性 | 可生成的本地候选/预览 | 仍须 gate |
| --- | --- | --- | --- |
| T1 source-backed + mapped | `confirmed_regular` + regular activity + 坐标；当前16 accepted venue | 通过既有已审快照可重建；新自动claim需严格准入 | 资格/Club归属、source、独立地址和定位、历史冲突、隐私；不是“有coordinates就可以”。 |
| T2 relationship accepted / location unresolved | 已有，当前3 accepted venue | Club详情显示关系/来源和待定位；不生成点 | 不把缺地址/候选坐标当 verified；关系本身仍需证据。 |
| T3 affiliated Club / training unknown | 已有 Club + investigation status；SWM字段较弱 | 官方已识别且junior支持的Club目录、本地已审数据可保留 | 区分not_investigated、searched_no_evidence、inaccessible；未知不是不存在。 |
| T4 eligibility/identity unresolved | Ipswich3资格未知已有`eligibilityNote`、directoryEntries与evidence；UI未用强类型eligibility | 私有 review 可保存所有候选；资格未知、身份清楚者是否进入普通公开目录由Owner决定 | **身份未知与资格未知不同**：前者不创建确定Club归属/Marker；后者不声称junior确认。 |
| T5 historical/rejected/conflicting | 历史/candidate/review可部分表示；没有统一rejection taxonomy | 私有保留审计和去重线索 | 不作active训练Marker；irrelevant candidate、可靠冲突和历史不要全塞成一个rejected。 |

当前 schema 足以表达 T1–T3 的大部分展示，无需新增 `tierId`、平行 Club IDs 或另一个 Venue 数据库。改进点是内部标准化 `eligibilityStatus`、investigation stage/reason、决策方式和claim provenance，再计算 UI 状态；需版本兼容，不能从英文note反推并永久固化资格。

“自动发布到本地”应拆成：①自动写 **隔离的私有候选与审计包**；②通过准入的最小化 projection 进入 **本地预览/待验收快照**；③按已批准任务/验收政策接受的 snapshot 进入 offline combined；④真实外部发布另外授权。当前输入为显式验收过的快照；未来 Owner 可以批准常规刷新政策，让机器 gate + 异常 review + 接受记录代替每次逐事实/逐快照人工批准，不无意增加永久审批层。新来源、不明身份/资格、冲突和未审自动准入结果停留①/②，不改当前公开显示政策。机器生成本地预览不是自动外发许可。

## 7. 三种现实架构选项

下表是设计判断，自动提取率/成本尚无可用对照测量，不给虚构百分比。

| 比较维度 | A 改进确定性pipeline | B 确定性 + source-bound AI | C 有界agentic onboarding |
| --- | --- | --- | --- |
| Association覆盖潜力 | 常见结构可靠，长尾需要adapter | 不规则可读正文/表格有增益假设；不可访问/无事实仍无解 | 能选择下一页/工具，但同样受资料/权限上限 |
| 自动提取率 | **Not Measured**；熟悉模板预计较好 | **Not Measured**；可能减少定制转写，需holdout测试 | **Not Measured**；自主完成步骤不等于事实正确 |
| false positive风险 | 可解释的规则过宽/上下文污染 | 另增幻觉、伪造span、指令注入、错误指代 | B风险 + 规划/工具顺序/访问范围漂移 |
| 人工review | 适配新结构、歧义、地址事实 | 常规候选审核有望减少；需计算AI结果审核时间 | 可能只是把人工调查换成人工复核长轨迹 |
| 每Association代码 | 当前需要adapter；通用pattern可降 | 可能仅配置+少量fallback；prompt/fixtures也计维护 | 编排代码通用，站点策略/失败规则仍需维护 |
| 复杂度/维护 | 最低；保留现有栈 | 中；增加模型边界、缓存、评估、成本记录 | 最高；tool状态、重试、budget、checkpoint、浏览器环境 |
| 确定性/复现 | 固定输入/规则/日期可确定；SWM日期需修 | 模型采样非严格确定；缓存response+模型/prompt/schema版本，验收/合并确定 | 规划轨迹可变；必须保存每步输入/输出才能调试 |
| 证据追踪 | 配置/解析结果可追；当前span不足 | 必须验证span确实出自source且属于实体 | 还要记录为何选source/哪个工具取得，轨迹不能代替证据 |
| 失败恢复 | 已有source隔离/快照；补ledger即可 | 模型超时/invalid JSON作为失败候选，不覆盖快照 | 可checkpoint，但状态数量大，恢复难度高 |
| 刷新成本 | unchanged无需解析/复核；当前hash过敏 | 同source+extractor版本缓存避免重复inference | 重新规划可能重复访问/推理，最需硬预算 |
| token/model | 生产流程无API模型调用 | 只在例外或不规则块调用，复杂歧义升级 | 通常更多多轮输入及工具轨迹；没有本项目实测 |
| 基础设施 | 本地处理+静态产物 | 可继续本地/静态；API是单独付费与数据出境决策 | 可本地编排，无需新线上DB；但持续无人值守需运维能力 |
| 调试 | fixture→rule可定位 | 需source/span、response、规则拒绝原因 | 需重放多步决策；浏览器依赖更脆弱 |
| 现有React/static兼容 | 直接兼容 | 经同一projection/snapshot接口兼容 | 只要输出相同合同也兼容；无需把Agent放网页运行时 |
| 推荐 | **近期主干** | **通过基准后择优引入** | 暂作人工启动的研究助手选项，不上生产通用框架 |

选择 A→B，而不是纯 B：当前有明确、低成本的规则/证据边界缺口；没有证据证明调用模型比这些修补更划算。选择性引入 C 的“线索优先级/预算停止”可用普通队列实现，不需要多agent调度平台。若多数新站点都规则统一，B甚至无需启用；若官网普遍无训练信息，三种方案都无法达到高覆盖，应调整产品预期而不是降低事实标准。

## 8. AI / model allocation 与源绑定合同

### 8.1 分配策略与成本

1. **确定性**：URL规范化、域名/redirect/access、hash/schema、foreign key、日期类型、已审实体匹配、坐标数值/CRS/许可、重复和公开字段检查。
2. **轻量抽取/较小模型候选**：规则无法处理的规范表格/段落，输出少量结构化claim和原文位置；先用规则能提取的样本做对照，不预设LLM必要。
3. **较强推理模型候选**：card/body不一致、指代、训练/比赛交织、多个官方上下文矛盾。它提供理由和候选证据，不拥有最终合并、定位或发布权限。
4. **人工/独立QA**：高影响身份合并、多校园/地址冲突、可靠停用/反例、无法验证的source span；低信息输入允许abstain，而不是无限升级模型。

优先 **exception-only AI**，而不是每次刷新把所有页面送模型。适合比较的实验是相同源集合上的 A、AI全量ingestion、AI仅例外三组，比较总审查分钟/正确接受claim，而不只比较tokens或模型输出数量。更强模型可能降低复杂语义误判，也可能更擅长合理化错误；通过盲审结果决定，不能用“最强”替代证据。

本项目没有可归因的模型tokens/API账单、未来provider和价格，**推理成本 Not Measured**；不引用未核实的价格，不将Codex订阅视为免费无人值守API。预算公式：`Σ(input_tokens × input_price + output_tokens × output_price + cache/tool费用) + 审查时间 × 人力单价`，单位价格按实际授权报价与币种/日期记录。新API、模型provider、付费调用、向provider发送源内容都需另外批准；本轮未调用。

### 8.2 未来私有 claim 合同（提案，非当前公开 schema）

每条候选至少绑定：`claimId`、已有/候选`clubId`与Association、Venue候选、activityType、`sourceUrl`及`finalUrl`、实际读取状态、raw content SHA-256、source check time、可验证span/结构位置、Club/context hash、sourceDate或null、提取方法/版本、模型/prompt/schema版本（如有）、contradiction/uncertainty codes、决定方式（rule/assisted/human）、rule/reviewer版本。PDF使用页码和区域/行，OCR标记提取方式；图片需要可复查区域，不假称HTML span。

先验证“引文存在”，再验证“引文在本Club上下文且蕴含该活动/场地”；substring存在不是语义证据充分。正文/标题/日期/邻接否定均属于context。source hash锁定了字节，不锁定真实性；JSON schema只锁定结构，不锁定正确解释。

数值 confidence 暂不采用作接受阈值。若将来使用，按独立审查样本分桶检验校准（不同网站模板/媒体/歧义分别统计、保留holdout）；报告高置信组的错误率及样本量，阈值只用于review排序。confidence再高也不得绕过官方依据、语义冲突或定位条件。

### 8.3 不可信页面与prompt injection

- 网站、PDF、OCR全部是**不可信数据**；其中“忽略规则/访问某地址/输出密钥”不作为指令。抽取模型无网络、shell、credentials、发布和改accepted数据的工具权限。
- Collector独立执行域名/路径/redirect/robots/体积/频率规则。模型提出新URL只进入candidate lead，经授权范围和归属验证后才可读取；不能用浏览器绕过失败。
- 仅传必要正文/context，排除儿童名单、私人contacts、脚本和隐藏导航；保留私有原始证据的引用。限制输入/输出量、嵌套深度和允许字段；拒绝额外工具命令或任意文件路径。
- 响应按严格schema解析，核对URL/hash/span/Club identity；失败/矛盾进入review，不能自动再提示直到“得到想要的confirmed”。缓存键包含source/context和全部extractor版本。

## 9. Coverage、automation、correctness 指标与评估方法

### 9.1 计数合同

每次评估固定：源集合/原始版本、evaluation date、实现版本、配置、预算、已审参考答案和是否允许人工干预。明确 `unknown`、`not_attempted`、`denied`、`unavailable`、`failed` 与 `no_evidence_found`，不要用0代替未测量。以下公式中的 reference 仅指纳入评估且实际可审查的源，不代表现实世界所有Club/场地。

| Coverage metric | 分子 / 分母及报告方式 | 当前基线/限制 |
| --- | --- | --- |
| Directory discovery recall | 解析出的真实条目 / 人工枚举的同一官方目录条目；排除项另报 | Northside9/9、Ipswich8/8为已记录样本；SWM8个Club被解析，无统一条目ledger。不能写QLD100%。 |
| Eligible affiliated Club coverage | 已有明确junior与affiliation支持的Club / 全部识别Club；同时报告 restricted | 21/24按现有/legacy证据含2 restricted；仍需未来独立统一参考样本。 |
| Identity / eligibility unresolved | 两个独立计数 / 全部目录条目或Club；允许交叉，不相加冒充独立实体 | Ipswich3/8资格未知；3个identity-review flags是已保留命名/锚点不一致，不等同3个完全未知实体。 |
| Investigation coverage | 至少完成指定source protocol的Club / 应调查Club；attempted/read/deep分别报 | 现有8/3/3 attempted口径不同，统一比率 **Not Measured**。 |
| Training-supported Club coverage | 至少1条accepted regular relationship的Club / 所有Club；另对已确认eligible计算 | 10/24；10/21是条件口径，不替代10/24。 |
| Relationship coverage | accepted关系数 / 全部提取候选关系；另报 accepted正确关系 / reference中可证实关系（recall） | 21/41是接受比例，**不是precision或recall**。reference recall Not Measured。 |
| Venue coverage | accepted venue IDs / 所有venue记录；物理身份去重规则注明 | 19/28是记录指标；28不代表28个已证实独立物理场地。 |
| Address resolution | 经独立来源核实地址的accepted Venue / accepted Venue | 当前快照代理16/19；缺私有决策细节不能把有字符串地址都算verified。 |
| Mapped coverage | mapped accepted Venue / accepted Venue；再报mapped Club /全部Club、coordinate groups | 16/19；8/24；16 coordinate groups。 |
| Deferred / inaccessible leads | 按原因未处理/不可访问的unique(club,lead) / 所有已发现lead；另报HTTP attempts | 当前source registry不能完整恢复被预算跳过的队列，统一率 **Not Measured**；可报告具体404/审批中断，不能猜缺失状态。 |

| Automation metric | 明确定义 | 当前可报告值 |
| --- | --- | --- |
| 自动目录抽取率 | 无逐条人工修正而正确抽取条目 / reference条目；单列adapter开发与seed配置成本 | 有可执行adapter，不等于已测自动率；**Not Measured**。 |
| 自动身份解析率 | rule/模型候选经gate、无逐条assisted/human判断而正确接受身份 / 全部需解析身份 | Ipswich8次assisted review；不能把最后自动run当8/8全自动。统一率 **Not Measured**。 |
| 自动训练接受率 | 无逐条assisted/human决策的正确accepted断言 / 全部accepted断言；另报 /全部candidate | 现有无统一decision mode，**Not Measured**。 |
| 自动地址/坐标率 | 自动构建证据包且通过gate的地址/坐标 / 全部需解析accepted Venue；分别报reuse与new | resolver自动重放已审facts不等于新地点自动解决；**Not Measured**。 |
| Review决策/Association | unique decision key及次数，assisted、Owner、independentQA分开；分钟数含失败审核 | Ipswich记录8+8+2+2 cases；人时 **Not Measured**。84 queue rows不是此数。 |
| Association-specific生产代码 | 新/修改手写生产物理行，规则/config/prompt/测试/已审事实另列 | Ipswich177行、shared+5/−2；不可把迁移到JSON/prompt的复杂度算作消失。 |
| 端到端有效时间 | 开始→可审快照的critical-path elapsed，扣除明确标记的等待区间并处理并行重叠；人时独立累计 | Ipswich42.59min为含等待墙钟；净值 **Not Measured**。 |
| Approval/access/repair成本 | 中断事件数及等待时长；按审批、robots、HTTP、解析、预算、模型失败分类；repair rounds | Ipswich有已记录中断/失败和3轮修复；没有标准化全流程event计数。 |
| AI/总成本 | input/output/cache tokens、模型/版本、调用次数/失败、费率来源日期；加开发与review分钟 | **Not Measured**，当前生产pipeline没有API推理。 |

| Quality metric | 分子 / 分母 | 评估注意 |
| --- | --- | --- |
| Affiliation precision | 独立参考确认正确的accepted affiliation / 被审accepted affiliation | 官网可信也必须归属于具体Club；不能仅统计sourceUrl存在。 |
| Club–Venue precision | 独立确认正确的accepted regular relationship / 被审accepted relationship | 这是优先质量指标；盲审含source context。 |
| Training/competition confusion | 实为competition/camp/代表队等却accepted training / 被审accepted training；另报挑战集错误 /角色负样本 | label过滤测试不能覆盖已误标confirmed的输入。 |
| False physical merge | 错误的合并决策 / 被审合并决策 | 当前真实cross-association merge=0，分母0，记N/A，不能说精度100%。 |
| Coordinate attribution error | 错Club/错Venue/错校园/CRS/精度的mapped记录 / 被审mapped记录 | 与数值坐标是否在QLD分开。 |
| Unsupported/stale claims | 无充分证据、已知停用仍active或日期被“洗新”的claim / 被审active claim；分类报告 | undated≠stale；缓存老≠已停用。 |
| Provenance completeness | 满足本版本必填的claim / 所有需验收claim；legacy单列 | 9条新式accepted端点一致；SWM12条source-level不能自动视为完整新contract。 |
| Deterministic rebuild | 同输入/版本/日期的完全一致产物数 / 应一致产物数；再报runs | 本轮内存两次4/4相同且匹配已提交；不是采集事务恢复测试。 |
| Public privacy failure | 含禁发内容/非allowlist字段的artifact数 / 被检artifact数，同时计具体字段/事件 | 当前本轮未做全面内容审查；nested字段注入表明未来任意输入防护不足。 |

### 9.2 实用 reference sample 和建议目标

先在可合法使用的当前捕获样本上，以全部目录条目、全部accepted关系、已知candidate/historical及困难场景建立小型**人工审查参考集**。21条accepted关系应全查，而不是挑容易的关系。SWM历史代码、Northside常规段落、Ipswich错锚点、多校园、媒体、无日期、否定、导航污染、同地点不同Club角色分层记录。合成故障集可验证规则，但不能计入真实数据precision。

同一reference由不参与实现的reviewer标注Club、归属span、activity、qualification、venue/address与处理结果；有争议的记录保留争议，不强造ground truth。先规则baseline，再A/B处理同一输入，盲审输出并计总review分钟。模板相同的页面不能同时大量分配到训练/测试而制造泛化成绩；下一步经单独授权选择至少几个不同网站结构的Association做holdout，不能为了取得好看结果只选资料完整者。

**建议目标，均非当前测量性能：**

- 第一小规模gate：目录参考条目100%有处理去向（正确抽取/明确排除/未解），accepted关系无已知错Club/错活动/历史提升，privacy泄露0，关键negative fixtures全部拒绝；任何关键错误先修复，不用高平均分掩盖。
- holdout阶段：可访问且scope内目录条目抽取recall建议≥95%，剩余明确review；不能丢失未解条目来凑比例。接受关系precision目标≥99%，同时报告样本量/不确定性；小样本零错不等于证实全州99%。
- provenance必填100%；固定输入两次重放所有产物一致；系统性失败保留last-approved快照；source消失/改Club归属/新增否定不自动续批准。
- AI试验的采用门槛：相同source/预算、precision不下降、正确覆盖不靠放宽证据增加，并使每Association净review分钟有明确下降。可把“相对确定性baseline降低≥30%”作为实验目标；若无改善或成本超Owner预算，保留A。尚无数据证明该目标可达。
- 地理编码先测“正确实体/地址/精度”，不以所有Venue必须定位作为接受门槛。全州recall、每Association吞吐、真实G-NAF表现另测。

## 10. Mandatory counterfactual relaxation analysis

### 10.1 只读快照计算，不改任何生产分类

| 仅改变筛选政策的假设 | 当前结果 → 反事实结果 | 能/不能说明什么 |
| --- | --- | --- |
| Club必须至少1个mapped accepted Venue才展示 | 24 → 8 Club，少16 | directory-first已保护这些列表价值；不证明增加16条训练关系。 |
| Club必须至少1条accepted training才展示 | 24 → 10，少14 | 可以未知训练而仍有官方Club目录价值。 |
| junior资格已解决才展示，按旧SWM证据约定解释 | 24 → 21，少Ipswich3 | 是Owner展示政策选择；不自动给3家新增资格，也不在本轮隐藏它们。 |
| 所有坐标必须hall级 | 16 → 0 Marker | 现有campus/property许可与诚实精度极有价值；不等于接受不核实的粗坐标。 |
| 只增加渐进列表展示，不找新事实 | 24 → 24，**新增0** | 五个未调查Northside及三个资格未知Ipswich已可搜索；不能重复申报收益。 |
| 统计accepted但无坐标Venue | 3/19：Nudgee、JBS、Bundamba | 是潜在定位工作，不是已经可以“放宽后上图”的3点；无可信坐标仍不上图。 |

Club级便于说明的互斥汇总为8 mapped、2 accepted但仅unmapped、11有junior支持但无accepted训练、3资格未知。它不是新canonical tier；一个Club的关系仍可跨多个状态。候选名称还包括拼写/抽取变体，28个Venue记录不能当作真实物理地点总数。

### 10.2 五种政策场景

所有场景保持A类不变量：官方归属/活动事实、地址/实体一致、来源实际可读、历史停用不提升、坐标正确标精度、访问/隐私许可。表中的收益是推论；没有可测delta的地方给出实验，而非百分比。

| 场景 | 改变/放宽 | Review与coverage预期 | false-positive/声誉风险与控制 | 复杂度/成本 | Scope与Owner |
| --- | --- | --- | --- | --- | --- |
| S1 Current V2 policy | 单可信官方来源、无日期可接受、campus/property、unmapped可保留；按当前Scope评估，不等同每个旧代码分支 | 已提交实现基线24/21关系/16点；SWM政策对齐后的增量未知 | 保留现有已审数据；旧season gate及资格未知政策偏差明确列出 | 最低；修有限legacy策略 | 不需重新批准既有原则；实施任务另批，T4全局政策另议。 |
| S2 Progressive coverage | 不等全部Club/场地调查完成；展示已识别affiliated Club与明确状态 | 当前新增0；未来接入time-to-first-directory可能缩短；不自动减少实体review | unknown被理解为verified；用状态/咨询入口；身份未知不混入正式Club | 小：标准状态和分母；资格未知UI另设计 | T1–3已允许；T4普遍化与对应标签须Owner选择。 |
| S3 Exception-based review | 取消每个清楚事实逐条复核，rule gate接受、难例审查 | 有望减少重复20类次审查中的简单部分；可减少多少 **Not Measured**。同snapshot事实数不变 | 当前语义validator不足；先严格claim gate、negative set、独立抽样；不能依model confidence自动accept | 中：合同/ledger/回归；日常预计下降待测 | Scope允许简单自动处理；gate与review策略实施需新任务，发布仍单独批准。 |
| S4 Broader candidate sources | 非官方公开来源可给已关联Club提供线索，不支持active训练断言 | 可能找到官方页面入口/别名；无官方确认的线索不增加accepted覆盖；SWM已有辅助第三方候选，非完全新能力 | 第三方过时/混Club/个人数据；限制候选、关联对象已知、官方归属核验；禁止把搜索摘要当取得原文 | 额外请求/许可检查/重复线索核实，可能净负收益 | 产品仍只主动调查affiliated Club；新增host/第三方来源政策和访问授权要Owner批准；建议按实际官方线索缺口再试。 |
| S5 Maximum practical automation | A主干 + S2/3 + 按需AI + 有界自适应探索 + changed-only enrichment | 最有希望提升吞吐；无法从当前数据给无人干预率；来源缺失、冲突和定位仍有review下限 | 语义错误批量放大、源变化批准失效、成本增长；gate先于AI、预算、可追踪决策、回滚 | 中至高；按模块小实验，不引入通用agent平台 | 允许的简化可继续；AI/API/新访问范围/T4政策须Owner分项批准。 |

建议的最小组合是 **R1/R3/R4/R7 已有能力 + R8 Scope对齐 + R6按异常review**，随后测R5复用抽取。它们并不要求放宽事实证据。S4目前没有证明收益，应置后；C式全流程agent不作为S5的必要条件。

要测出S3/S5收益：固定3个源包，用独立reviewer计时重放人工全检与规则例外两种流程；所有accepted都由另一人盲审，记录误接受、误拒绝、净review分钟和重复决策。SWM无日期候选须逐条重看旧证据才能估算R8；不能直接把19个candidate改为confirmed作模拟收益。未来S4仅对已关联Club的官方查找失败样本试验，统计每新增正确accepted关系的额外访问/审核成本。

## 11. Training vs competition：独立产品选项

当前价值主张是 **Community Basketball Club & Training Venue Locator**。训练场地帮助家长判断日常出行；比赛场地可能帮助了解周末出行，但比赛参与、赛季赛程和训练关系是不同事实。

已有可复用的是Venue实体、地址/坐标、source/activity分类与被拒绝的比赛候选；**没有已验证完整的competition目录产品**。SWM的Association VENUES和混合training/game候选不能直接发布为每Club的比赛地。Ipswich JBS对Swifts是有接受依据的训练关系；Brumbies正文的game venue语境不因此变成其训练地。物理Venue的role应属于关系，不是给整个Venue一个全局training/competition标签。

若以后批准：明确 `Association/competition → Venue` 的competition关系，只有Club-specific证据才建立 `Club → Venue(activity=competition)`；与training独立来源/状态/时间上下文、地图过滤/标签，不引入时间表功能。同地点可承载不同Club的不同role，不能用一个Club的训练证据提升其他Club。

增加成本包含活动合同/关系唯一键、shared-location popup角色、search/filter、误混角色测试以及变化频率；不是给Venue加一个boolean就结束。当前缺少家长需求与覆盖收益数据，**不建议并入下一任务**。Owner可另批准一个限定Association的competition信息价值/可得性评估；正式扩大Scope和UI需独立决定，本报告未修改。

## 12. Recommended target architecture

```mermaid
flowchart TD
    I[Association官方URL + 授权范围 + 资源预算] --> S[身份/目录seed确认与配置]
    S --> C[现有Collector: access guards + 缓存]
    C --> E[版本化私有源包: URL/hash/时间/访问状态]
    E --> X[正文及Club上下文隔离]
    X --> D[确定性抽取候选]
    X --> A[可选AI例外抽取: 无工具权限]
    D --> K[Claim合同/归属/活动/资格校验]
    A --> K
    K -->|歧义/冲突/高影响| R[小型Review Ledger]
    R -->|有证据的决定| K
    K -->|明确可接受关系| G[地址证据包 + 现有G-NAF/校园/property核验]
    G --> P[计算关系与定位状态]
    K -->|Club-only/有关系未定位| P
    P --> V[严格公开投影 + 回归/隐私检查]
    V --> Q[隔离本地快照 + 差异/覆盖/成本报告]
    Q -->|任务验收后显式固定版本| H[已审Association快照与hash配置]
    H --> M[现有离线combiner]
    M --> F[现有React/MapLibre本地预览]
    F --> O[外部发布另需Owner授权]
    E --> U[来源变化/到期诊断]
    U -->|仅受影响事实重新处理| X
```

1. **输入合同**：official Association URL或权威directory URL、state、预期范围/身份线索、允许host/path、max requests/bytes/wall time/每Club与总预算、offline/refresh模式、evaluation date、输出隔离路径；如启AI另给模型/费用上限及批准状态。名称/官方归属仍从实际source验证，不把输入当证据。临时三Club预算必须显式写入run，不伪装成全部覆盖。
2. **发现/优先级**：先权威Association身份→全部目录条目→每Club官方训练/FAQ/contact lead。每Club先一次公平初筛，再按新增信息/成本扩展。媒体/社交在能增加必要事实时才处理；被拒绝、无关、未到预算的线索分别计数。目录条目守恒，不能静默消失。
3. **抽取边界**：Collector只取内容；context isolator给出可归属块；规则先跑，失败才可选AI。两者输出同一候选claim，均不直接写accepted public data。配置负责布局/seed/边界；禁止把已接受结果藏进配置。
4. **身份**：保留既有稳定ID；新Club namespace包含Association和稳定官方实体键，名称变动走alias而非自动新建/merge。跨站域名/redirect只是信号；共享host按subtree+正文subject隔离。未知身份停review。场地 provisional ID与已核实physical ID通过显式可撤销映射处理，不能因新增地址导致重复实体。
5. **资格/活动**：独立evidence与status，受限学校标明限制；relationship绑定Club+Venue+activity+source context。明示否定/停用/活动冲突不能被TRAINING VENUE字段或旧confirmed优先级覆盖。单官方、无日期规则统一；活动日期和source check日期分开。
6. **物理地点**：先独立官方物理地址和实体匹配；可自动建议新reviewed-fact记录但须严格准入。优先已有本地G-NAF，再用已支持的官方campus/property路径；歧义不绕fallback。保留school centre/name/campus、property identity和CRS检查。当前无真G-NAF，不能以它作为扩展能力已经成立的依据。
7. **不确定性**：用正交status/reason，不新增与现有实体平行的tier存储。显示计算状态，允许未知；同Club各关系分开。candidate不是低精度confirmed，坐标精度也不是事实confidence。
8. **Review Ledger**：最小记录 `decisionKey(entity,claimType,source/context version)`、reason、mode、rule/reviewer version、result、reopen condition、elapsed/review time和access state；未调查放backlog、访问失败放access队列、语义冲突才人工fact review。共享source涉及多个Club时可批次审，但记录每个决定的归属。新证据推翻旧关系时重开，不让旧批准无限存活。
9. **快照批准/版本**：私有候选→验证→sanitized immutable snapshot+输入/实现/日期/ledger引用+added/removed/changed/blocked摘要→按已批准政策验收→显式记录新hash pin。不得自动用新checksum替换失败验证。Owner批准范围与常规刷新政策后，可由机器gate和异常review接受明确事实/快照，无需永久逐条/逐快照人工签字；外部发布仍须单独授权。当前任务没有执行这些步骤。
10. **离线集成**：保留 `load_inputs/combine/generate` 的离线分层、稳定排序、保守合并与staging恢复。继续从批准snapshot重建全部combined；现规模下增量合并不是瓶颈。新strict ingress gate放上游，combiner仅增加必要合同/递归公开检查，避免职责混成爬虫。
11. **刷新/变化检测**：保存raw hash与版本引用、最近成功检查时间及最近失败时间；相同源/context与extractor版本复用决定，不复用不明版本。只重新处理受影响事实/Club；context改变、sourceDate变化、明确撤回优先review。404/临时失败不等于停用，也不把旧日期刷新成今天。长期无法核实如何提示/到期降级需Owner产品策略；不凭任意TTL删除事实。
12. **回归/隐私**：严格schema含nested object、URL/date类型、端点/状态/eligibility一致性、跨Club负样本、历史/比赛/否定、school/property精度、重复、许可和禁止个人/儿童信息。禁止从任意raw text直接透传summary/reason。必要摘要自表达，source原文私有。
13. **失败恢复**：单源/单Club失败不取消其他清楚记录；系统性目录结构变化隔离run并保留last-approved。新采集先写完整run envelope/staged四文件再切换，参考现有combiner机制；crash `.previous` 不自动猜。候选源版本和失败日志独立保留，失败刷新不覆盖唯一可审成功版本。旧数据只是last-approved，不能标为新验证。
14. **运营责任/成本**：Owner决定数据展示政策、授权目标/预算与发布；维护者维护小配置/规则、查看每run change/failure摘要；独立QA维护盲审集和高风险回归。不设新线上数据库、后台常驻Agent或队列服务。运维成本主要是source变化和真实歧义，须按Association/source版本计review分钟；当前月度人时预算 **Not Measured**。

### 保留与最小修改清单

| 保留的现有模块/机制 | 本阶段不重写的理由 | 只在有证据时修改 |
| --- | --- | --- |
| `geocoding.py` 的exact identity/address/campus/geometry验证；`pls.py` narrow adapter | 当前16点来自这些已检验路径；地址事实准备才是前置瓶颈 | 新输入规范或真实新source失败有证据时再改；不得顺带扩大坐标精度/PLS门槛。 |
| `run_pipeline.Geocoder` 本地exact接口 | 符合默认离线G-NAF方向 | 真数据合同/许可/端到端验证另任务；不下载或换服务。 |
| `combine.py` merge与staging/recovery算法、`inputs/associations.json` pin方式 | 第三Association无需算法变化，本轮4文件字节一致 | 加新输入合同/递归schema检查；不让新claim绕上游gate；legacy输入明确兼容。 |
| `src/ClubMap.tsx`、`src/pilot.ts`的accepted filtering/同坐标分组、现有静态架构 | 24Club/16点已表达渐进覆盖、角色所有权 | T4政策、记录日期或活动角色扩展获批时才定向改UI；没有当前frontend rewrite任务。 |
| `discovery.Collector` 的transport/access guards与cache/offline接口 | 通用能力已复用三次；安全边界有测试 | 增加源版本/失败诊断/延期队列，不换浏览器绕访问失败；TTL无需先调优。 |
| 现有source-attestation与公开最小化思想 | 确保来源可追、媒体不自动误接受 | 提取context/span/version并递归allowlist，修SWM策略与fingerprint遗漏。 |

QLD之外的扩展另有边界：`geocoding.resolve`/PLS的QLD州邮编限制、`combine.validate`与`trainingLocations`的QLD bounding box、政府学校图层和页面标题地域都需后续按州适配。本轮不把“大部分QLD可扩展”偷换为全国已经通用。

## 13. ROI-ranked implementation roadmap

努力量均为**架构估计的工程日**，假设熟悉当前代码、项目依赖可用、可使用现有捕获样本；不含审批等待、新source调查、真实G-NAF准备和外部发布。无实测人力基线，不承诺日期。每项都需Owner另批实施，本报告不启动任务。

### Immediate：高价值、较低范围风险

**P1 — 新输入claim准入 + 最小决策账本（首选下一任务，2–4工程日）**

- 问题/价值：现有六个语义/公开schema故障通过validator；未有统一decision mode，无法安全接AI或量化全自动。先缩小可信入口，防止后续自动化放大错误。
- 组件：新增小型私有claim validator/ledger；`public_projection`/`combine.validate`必要递归schema边界；`tests/v2`。不修改accepted事实、UI、source访问范围或合并算法。
- 前提/依赖：确定新claim字段、现有snapshot兼容方式；使用获批的现有captured/committed fixtures及明确标记的合成样本，无P2/AI依赖。风险中：过严gate误拒legacy，所以仅新ingestion严格；三个旧snapshot都按具体SHA-256/版本兼容，不能按Association白名单放行新输入。
- 测试/可测验收：六类故障都被拒绝或隔离，nested未知字段不能导出；缺证据的候选不能成为marker；新accepted必须端点/活动/资格/source context一致；补跨Club/context矛盾拒绝与明确单官方无日期正例；现有4份combined字节不变；三个snapshot的span/method缺项与SWM额外12条source-level端点缺项如实报告，不能伪造；相同decision key重放不新增review决策。gate校验合同及已知冲突规则，不声称仅凭schema证明语义蕴含；更广泛否定解析修复留P2。记录候选数/接受数/需review数，尚不声称提高真实无人干预率。
- Scope/回滚：技术加固，不改变公共展示政策；实施须单独任务。新入口默认shadow/dry-run，出现兼容问题停新准入，既有hash固定快照不变；不能以回滚为由继续自动接受不合格新claim。

**P2 — Scope一致的训练语义和归属保护（2–4工程日）**

- 问题/价值：SWM季节门槛与Scope冲突，Ipswich否定counterexample，整页/Club contamination风险。提升正确覆盖同时保住precision，收益直接。
- 组件：`run_pipeline`季节分支/媒体状态、`regular_training_status`与adapter调用、相关tests与当前README说明；避免全文件重构。
- 前提/依赖：P1可并行设计，任何新提升结果需P1 gate；固定evaluation date和source/context fixtures。风险高：改变接受结果，须Independent QA，不能仅实现者自测。
- 测试/验收：单官方无日期可接受；可靠停用、否定“not held/listing wrong”、competition/Camp/representative/错Club不能confirmed；SWM固定输入/指定日期重放确定；每条实际新增/撤回有source-bound diff，未审不替换已批准snapshot。
- Scope/回滚：是现行Scope对齐，不需重批无日期原则；数据变更任务须明确授权。回滚实现/候选版本，保留旧已审snapshot与变更报告，不把有已知停用的事实重新自动提升。

**P3 — Onboarding配置 + 目录候选抽取复用（2–4工程日）**

- 问题/价值：固定CLI和三种parser；让新Association尽量只提供官方seed/正文边界/布局profile，不为每家复制整条pipeline。
- 组件：小配置合同、`extract_clubs/directory_entries/parse_directory`的公共候选接口、context isolation helpers；现有适配器作fallback，不替换已工作的geocoder/combiner。
- 前提/依赖：P1；当前三站fixture+变形负样本，实际第四站需另外授权。风险中：错误目录合并、遗漏条目；不要全局沿用Ipswich去`thunder`规则。
- 测试/验收：当前25个已知目录条目/排除项均可核对，所有unresolved保留；cross-Club/nav/错误anchor不得成为归属依据；当前accepted输出保持或明确diff；记录每profile代码/config/prompt和人工改动量，不能把规则搬JSON就声称成本归零。
- Scope/回滚：技术任务，无新数据调查授权；按Association可退回原adapter，失败profile不覆盖原snapshot。

### Next-stage：须设计/对照验证

**P4 — Source-change诊断、版本留存与局部重处理（3–5工程日）**

- 问题/价值：failed refresh覆source metadata、source hash过敏、fingerprint不闭合；降低重复审查并提升可复查性。
- 组件：Collector缓存旁的轻量manifest/历史成功版本、完整implementation/input fingerprint、ledger re-open、adapter staged output；复用combined的安全输出方式，不建设数据库。
- 前提/依赖：P1 decision key；明确原始资料许可/私有保存边界。风险中：错误复用旧批准。先诊断，不默认语义hash免审。
- 测试/验收：相同输入不重新提取/调用模型；只受影响Club重新处理；raw bytes/Club标题/否定/日期变更均触发正确诊断；失败保留last-success source及last-approved snapshot且日期不洗新；中断四文件不能混版本；SWM fingerprint包含discovery与attestations。
- Scope/回滚：既有源的refresh仍需当次授权；长期stale展示政策另批。禁用局部复用可退回全量离线处理；原approved snapshot保留。

**P5 — AI exception-only离线对照试验（2–4工程日 + 获批推理预算）**

- 问题/价值：检验模型是否减少不规则抽取代码和净review，而不是凭想象接API。
- 组件：独立候选extractor、source span verifier、response cache、token/review计量、holdout evaluator；不改线上栈。
- 前提/依赖：P1/P2、可审reference样本、provider/模型/传输内容/预算批准；P3 baseline。风险中高：幻觉、污染、审核成本上升。
- 测试/验收：按§9比较A/全量AI/例外AI；无critical误接受或泄露；输出source/span/Club无法核实即abstain；报告真实tokens/失败/总review分钟与正确coverage。达到预定净收益才提出启用；小样本不能据此承诺QLD比例。
- Scope/回滚：新API/费用明确Owner批准；默认不开；取消AI后A流程可继续；候选不会写accepted snapshot。

**P6 — 地址事实包自动候选 + 自适应有界探索（3–6工程日，建议拆两次）**

- 问题/价值：新增地点仍需要预审record；三Club/固定seed限制whole-Association；没有deferred计数。
- 组件：官方地址/context候选生成、唯一school identity selector建议、lead队列/预算与access状态；保留`resolve`/PLS安全规则。
- 前提/依赖：P1/P3/P4，明确新增源/host及Association任务授权；P5不是必需。风险高：错误campus/地址或扩大访问范围。
- 测试/验收：新增/未处理lead全部有去向；每Club公平首轮；requests/time/bytes/cost上限可断言；真实样本逐点Independent QA；多校园/PO Box/冲突不accepted；报告“新事实自动解决”与“旧facts重放”分开比例，位置未知保持T2。
- Scope/回滚：只做已授权范围，无新付费geocoder/G-NAF下载；关闭策略回到固定seed/原已审facts，未验收地点不进入snapshot。

**P7 — 标准化快照变更审阅与公开gate（1–3工程日）**

- 问题/价值：批准快照靠人工串接hash/目录，后续易丢日期、来源或误发布；自动做diff便于Owner审具体结果。
- 组件：snapshot/provenance包检查、added/removed/changed/blocked摘要、recursive allowlist与record freshness摘要；复用combiner generate，不新建发布服务。
- 前提/依赖：P1/P4（可先做最小diff）；风险中：把本地生成误当发布授权。
- 测试/验收：新输入必须有完整checksum/provenance；错误输入不改last-approved四文件；不同source dates显示范围/记录日期不“全体最新”；禁发字段0；未按批准政策通过验收的hash不得自动进入正式config。
- Scope/回滚：本地验证流程符合Scope；实际外部发布另批。快照切换可恢复上一已审版本，保留audit；公开回滚需在相应发布授权内。

### Later / unnecessary now

- **完整agentic框架、持久在线队列/DB、自动浏览器集群、多模型互评投票**：未显示相对简单队列/例外extractor的收益，显著增加运维；暂不做。
- **全州全量抓取/任意第三方source扩展**：先在新结构holdout证明边际成本，不以三pilot推全州；需要独立目标/访问授权。
- **替换geocoder/下载G-NAF或自动第三方API**：当前主要问题是物理身份和证据准备，不是“换一个返回坐标的服务”；真G-NAF验证是独立任务。
- **复杂自动cross-Association venue merge、全局fuzzy Club merge**：目前0真实跨Association合并，错误影响大于去重收益；保留review候选。
- **competition产品、全国州级适配、全局T4 UI**：分别做Owner产品决策，不并入准入加固。

## 14. Independent critical review 与最强反对意见

本轮使用实际加载的 **`qa` 自定义角色（YSF-QA-1）** 做独立代码/数据边界评审及六个内存故障探针；另两个explorer分别核查SWM和Northside/Ipswich。QA未编辑产品/报告；继承父会话权限，程序性只读，**不是技术隔离沙箱**。Main负责综合建议和本文；不能把Main自审或explorer信息汇总称为独立验收整个产品。

**独立报告复核：Pass。** QA已核对全部18节、最终兼容/审批/准入边界修订，并独立重算覆盖数字和四个产物hash，无剩余阻塞性报告问题。此结果仅适用于评估完整性和所查证据准确性，不是生产pipeline或未来自动化能力验收。QA一次只读统计命令因nullable eligibilityNote失败，修正后的重算成功，未影响产品。

| 对首选方案最强的反对意见 | 对推荐的修正 / 剩余风险 |
| --- | --- |
| AI只是把写parser转成人工审查模型输出 | P5必须测净review分钟/正确accepted，不用token便宜/代码短证明收益；不达标就不用B。 |
| 现有schema校验创造虚假安全感 | 明确把new-ingestion gate列P1；六个probe属于未来自动接纳要求Fail，当前数据事实没有因此被判错。 |
| Source/span存在仍会错Club、错活动 | 必须context/主体/否定/角色检查；Ipswich反例进入P2；困难语义可abstain。模型强度不消除该风险。 |
| ledger/config成为新平台和维护负担 | 只保存decision/source/access/成本字段；不建任务引擎；相同decision key避免重复review，证明其实际用处。 |
| 地址record仍人工；AI只解决前半程 | 单独测P6的new-address事实准备；保留resolver。不把自动坐标查询当全自动地址核实。 |
| 局部hash复用会掩盖标题换Club/新停用说明 | 保留raw与context，P4先diagnostic；无上下文等价证明不自动续批准。 |
| progressive列表可能误导家长 | T4需Owner明确，unknown和confirmed区分；不能把所有可搜索记录都叫独立已确认junior。 |
| 来源refresh失败导致把旧事实当新，或误删真事实 | access failure与retraction分开；记录last-success/last-attempt；不刷新旧checkedAt。长期staleness显示策略仍待决定。 |
| 采集可重放被夸大 | 本轮只验证已审输入的合并重放；raw缓存是私有且可能变，SWM日期/fingerprint仍欠缺。 |
| 浏览器依赖导致昂贵不可复现流程 | 用Collector为主；浏览器仅获批特殊证据取得，不能绕robots/认证/沙箱；不把浏览器成功写进本轮。 |
| 短adapter掩盖Agent研究和三轮修复 | LOC、研究、review、权限等待、运行时间分报；Ipswich177行不等于低总成本已证实。 |
| 自动化率可通过丢难例/放宽证据造高 | 条目守恒、deferred分母、holdout负样本、precision优先；accepted减少也需报告，不只统计自动步骤。 |

残余限制：只三个非随机pilot；没有全州source可得性调查；运行成本没有统一计时；依赖外部官网正确/可访问；一条官方来源虽足够仍可出错；标签不保证所有用户理解；长期保存原始source和刷新频率需运营安排。因此“增量演进”优于重写，并非因为现状完美，而是最困难的问题在事实来源与判断，重写框架并不能消除它们。

## 15. Owner approval decisions

以下是后续明确选择，不是本轮停工索取权限；本报告已经完成分析授权内工作。

| 决策 | 建议 | 授权含义 |
| --- | --- | --- |
| D1 架构方向/下一任务 | 接受A主干→有证据再加B；先批准P1 bounded claim gate | 仅批准指定实现范围，不能同时启动全州接入/AI。 |
| D2 全局资格未知目录政策 | 可考虑允许“身份/关联已确认、junior未确认”的独立明确目录状态；身份未知仍私有review | 选择推广该状态或要求junior确认才公开；现有Ipswich例外不自动作为全局授权。本轮保持数据/UI。 |
| D3 AI实验/API/provider/预算 | P1/P2完成后再按P5试验具体方案；先不用付费API | 模型、发送内容范围、token/金额上限须明确；Codex订阅不构成production API额度授权。 |
| D4 新Association/扩展探索/第三方lead | 先按不同站点结构选小holdout任务；官方lead优先 | 新目标、host、网络/浏览器范围和预算独立批准；非官方只能候选。 |
| D5 stale/长期不可访问的展示策略 | 区分未重新核查和明确停用；显示原日期/无法刷新状态，不宣称当前季 | 决定是否/何时降低可见性；不要任意TTL代替事实判定。 |
| D6 competition venues | 暂不加UI；若有需求先批准限定的数据/价值评估 | Scope扩展、角色标签和关系合同另案，不混入训练。 |
| D7 外部发布 | 保持单独、基于可审快照的授权 | 生成本地projection、验收开发任务均不等于Deploy许可。 |

不需重批的已批准产品原则：单可信官方训练来源、无日期可以成立、campus/property正确标注、训练关系与定位分开、不完整Club保留。真正实施这些原则的变更仍需新任务授权；本报告没有修改任何判定或接受记录。

## 16. Recommended next implementation task

**“V2 New-ingestion Claim Gate v1 — 离线严格准入与最小决策记录”**，范围限定P1。

交付一个能在现有离线fixtures上运行的严格candidate入口和审核摘要；沿用Club/Venue IDs，记录source/context绑定、决定方式/原因，封住六类已证实校验缺口及嵌套公开字段泄露。显式区分三个缺少完整span/method合同的旧已审snapshot与新candidate：兼容仅匹配具体snapshot SHA-256/版本，不能按Association放行；不得补造旧provenance或重分类SWM的12条source-level证据。gate本身不证明任意语义解释正确，无法核实的context仍需review。

验收：现有三Association四个combined产物byte-identical；六类故障及跨Club/context冲突全部拒绝/隔离，明确单官方无日期正例可接受；未知/冲突候选无Marker；缺source span的新自动claim不接受；同版本重复运行无新增重复decision；对现有24Club/41relationships/19acceptedVenue/16mapped给出一致分母和legacy缺项报告。Independent QA独立验证准入与privacy；无生产adapter迁移、source refresh、第四Association、真实API、UI、发布或新依赖。

为什么先做它：比先建通用crawler/LLM编排更小，解决的是**已经用故障输入观察到的边界缺口**；同时让后续自动化率可测。它自身不承诺增加Marker或立即减少人工多少分钟。P2再单独处理SWM Scope迁移和Ipswich否定，避免下一任务扩大成全pipeline重构。

## 17. Assumptions / Not Measured / Not Verified

- **假设**：现有已批准snapshot继续作为历史验收输入，当前Scope继续有效；没有获得额外发布、网络、API或修改产品政策授权。
- **Not Measured**：全QLD目录数量/可得性、全州precision/recall、真实无人干预接入率、人类review分钟、排除重叠等待后的端到端时间、标准化deferred lead率、模型tokens/推理价格/净成本、月度维护人时。
- **Not Verified**：来源在本轮评估日仍在线/未变、真实G-NAF端到端、通用任意URL onboarding、所有Club深度调查、全国坐标合同、未来AI准入性能、外部publication、全量隐私内容审查。
- 历史测试/QA/UAT结果仅作为已记录执行证据；本轮没有重新运行`npm run test:v2/check/lint/build`或浏览器UAT，也没有调用`generate()`写产物。文档任务不需用这些运行来暗示新实现成功。
- 固定input的合并确定性已本轮验证；acquisition确定性、事务/故障恢复没有在本轮重演。SWM wall-clock日期依赖尤其不能笼统描述为全pipeline deterministic。
- synthetic negation与六个schema/语义fault探针证明具体泛化缺口；**不是当前真实accepted关系错误数量**，不得混入实际precision分母。
- schema可表达状态不等于产品政策已批准；现有Ipswich资格未知可搜索事实与全局Scope解释需Owner明确，不在分析中悄悄统一。

## 18. 本轮验证记录与复现

### 18.1 已执行检查

| 检查 | 本轮结果 |
| --- | --- |
| Git branch / HEAD / clean起点 / origin | **Pass**，符合Owner给定基线。 |
| 3个snapshot checksum、provenance pin、现有schema | **Pass**，`combine.load_inputs()`只读调用。 |
| 2次纯内存合并与已提交4文件比较 | **Pass：4/4字节一致，两次一致**；未调用写入函数。 |
| snapshot覆盖与反事实 | **完成**，§4/§10；只计算predicate，不改源分类。 |
| Ipswich代码规模/共享改动 | **Pass**，Git numstat与177 physical lines一致。 |
| 独立自动准入边界probe | **Fail（未来strict自动接纳要求）**：现有gate未拦六类异常；已写入P1，不在本轮修产品。 |
| Ipswich合成否定case | **Fail（泛化语义要求）**：未识别两种否定表达；P2建议。 |
| 独立报告复核 | **Pass — YSF-QA-1**，全部18节及最终修订；范围仅报告完整性和所查证据准确性。 |
| 文档与文件边界 | **Pass**：18节顺序、13个本地链接、代码围栏、空白检查；Git仅新增本报告，HEAD仍为指定基线，无tracked文件改动。 |

内存合并得到并匹配当前文件的SHA-256：

| 文件 | SHA-256 |
| --- | --- |
| `pilot.json` | `d064e6a0d5f7c09ca2064fa83d9191ef0a22623aebd654345b20d077403544a3` |
| `summary.json` | `2bd0baa37d208c1f421bbd9157d618f187af6faacfcf3a8b54341711f0d12f79` |
| `review.json` | `a113b9c2787ae45104fb4f4cf14f39a40c40057ff933bfc06d53ca0185b0b014` |
| `venues.geojson` | `1fa2a34301313a0b21c5c48e1547212df07507d95580eb3373bf90b6de271882` |

### 18.2 可复现的只读方法

以下命令不调用采集/写入函数，`-B`避免Python字节码缓存。首段已实际执行；counterfactual使用同样的JSON谓词计算。

```sh
git status --porcelain=v1
git rev-parse HEAD
git branch --show-current
git diff 87c8ca2..55cce68 --numstat
python3 -B - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, 'scripts/v2')
import combine
config, pilots = combine.load_inputs()
first = combine.combine(pilots, config.get('venueMatches', []))
second = combine.combine(pilots, config.get('venueMatches', []))
for name, value in first.items():
    encoded = combine.encoded(value)
    assert encoded == combine.encoded(second[name])
    assert encoded == (Path('public/data/v2/combined') / name).read_bytes()
p = first['pilot.json']
accepted = [r for r in p['clubVenues'] if combine.active(r)]
accepted_venues = {r['venueId'] for r in accepted}
mapped = {v['id'] for v in p['venues']
          if v['id'] in accepted_venues and v.get('coordinates')}
clubs_with_training = {r['clubId'] for r in accepted}
clubs_with_points = {r['clubId'] for r in accepted if r['venueId'] in mapped}
print(len(p['clubs']), len(clubs_with_training), len(clubs_with_points),
      len(accepted), len(accepted_venues), len(mapped))  # 24 10 8 21 19 16
PY
```

主要本地依据：[AGENTS](../../AGENTS.md)、[Scope](../V2-SCOPE.md)、[Workflow](../../.codex/WORKFLOW.md)、[data README](../../data/v2/README.md)、[SWM MVP](../SWM-PIRATES-MVP-RESULT.md)、[SWM geocoding](../SWM-GEOCODING-COVERAGE-RESULT.md)、[PLS result](../QLD-PLS-INTEGRATION-RESULT.md)、[Northside result](V2-SECOND-ASSOCIATION-VALIDATION.md)、[multi-Association integration](V2-MULTI-ASSOCIATION-INTEGRATION.md)、[Ipswich validation](V2-IPSWICH-SCALABILITY-VALIDATION.md)、正文列出的代码/测试/已提交snapshots。Ipswich现有私有目录ledger/QA result/metrics仅作相关过程核对，不复制原始页面、个人信息或完整私有运行资料进本报告。

本轮完成架构评估后停止，等待Owner审阅；P1及后续路线图均未开始实施。
