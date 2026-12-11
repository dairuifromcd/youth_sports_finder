# Youth Sports Finder — Basketball V2 Scope

## Goal

Youth Sports Finder 是 **Community Basketball Club & Training Venue Locator**。
帮助澳大利亚家长找到附近有 Association 关联的青少年社区 Basketball Clubs、这些 Clubs 用于普通球队日常训练的实体场地，并通过官方链接咨询实际训练安排。
采用 Fast Delivery + Repeatable Automation + Practical Data Quality + Cost-efficient Execution。

本文件是 V2 权威、长期有效的产品范围依据。2026-11-16 Owner 批准的范围澄清适用于整个 V2，不限于 Northside 试点。旧任务文档与本范围冲突时须明确报告，按现行已批准范围处理。

## Required Product Data

- Association 与 Club 身份及关联证据。
- Club 官方网站、Facebook Page / Group，以及作为补充或替代入口的 Association 官方 Club 介绍页。入口需有可复核的 Club 归属依据。
- Training Venue 身份与实体位置，以及 Club–Venue 关系。
- 支持来源链接和核查日期；核查日期不等于训练活动日期。
- 坐标来源、精度与必要许可署名。

## Training Venue Evidence Policy

- **一条可信的官方来源即可**：官方 Association 网站、Club 网站或可访问且可明确归属的 Club 官方社交页面，只要明确说明特定 Club 在特定场地开展普通球队日常训练，就可支持 Club–Venue 关系。
- Association 已清楚建立关系时，不强制要求 Club 独立确认；不自动要求第二个官方来源或当前赛季训练表。
- 未注明日期的官方日常训练页面，在没有已知可靠矛盾或停用证据时，可以支持有来源的场地展示。不因无日期自动丢弃，也不将其描述为当前赛季已独立确认。
- 明确属于历史或已停用的训练关系不得作为现行日常训练展示；身份、活动类型或关系不清及来源冲突进入 Review Queue，不凭猜测补齐。
- Association 全体场地列表不能单独证明某个 Club 的训练关系；比赛、Camp、技能课程、一次性活动及办公/通讯地址不能自动推断为普通球队训练。
- 训练关系与地址/地理编码分别验证。已有可信训练来源不能替代实体地址核对；定位未解决的记录不输出 Marker，但可保留 Club 与有来源的场地信息及待定位状态。
- 明确、可信的证据采用简单处理，不引入无必要的复核或多阶段验证流程。必要的活动日期或期间可在内部保留，用于识别历史证据；不将时间表作为产品数据功能。

## Owner Verified（Local Admin）

- Owner 可在 Local Admin 核实并保存 Association、Club、官方入口、场地和训练关系。记录 Owner Verified 来源类型、核实日期及简短依据。公开投影只保留来源类型和日期，核实依据保留在本地。
- Owner Verified 可来自 Owner 的直接核实，无需公开网页证据或额外的独立证据审批。身份、Association 关联、青少年资格、普通球队日常训练、实体地址及坐标仍须通过各自适用的检查。青少年资格未知的 Club 可进入目录，新增训练关系仍须先确认其青少年资格。
- 手工核实的坐标须对应已核实的实体地址，并保留来源、精度、日期和适用的许可及归属。不得公开私人沟通、个人联系方式或儿童个人资料。
- 自动化来源继续遵循本文件的官方证据规则与下列自动验证和保存规则。手工新增、字段保护及可恢复删除标记独立保存，在生成正式数据前与已批准的自动化数据合并。

## Automation-first（Local Admin）

- Collector、Claim Gate、身份解析和定位检查共同构成数据准入。可重复的独立规则验证通过后，自动保存至本地批准快照。模型的自报置信度、原文引用和判断只能帮助发现候选。
- Auto Accepted 代表验证通过并已保存。Needs Review 代表证据不足、歧义或冲突需要独立判断。Failed / Blocked 记录处理失败的原因。Unchanged 代表无需数据更新。
- Owner 在 Review Queue 确认后，系统将合格结果直接保存。人工字段保护和删除标记继续生效。能独立证实的停用关系可改为历史。采集失败、来源缺失或目录不完整本身不构成删除证据。
- Owner 启动调查时选择运行范围和预算。适用处理依据允许时，可发送最小组织事实，并记录来源版本、输入范围、依据及 Context Hash。原文、表格、图片和 PDF 继续适用既有来源处理政策和传输依据检查。可疑或受限内容留在本地或进入审核。
- 本地自动保存与公网 Publish 各有独立边界。公网发布沿用正式授权。

## User-facing Principles

- Club 身份与 Association 关联已确认、青少年资格仍未知时，可列入可搜索目录，须明确标记“青少年资格尚未核实”，也不计为青少年资格已确认的 Club。Association 目录列名本身不足以接受训练关系或生成 Marker。青少年资格未解决的新训练候选保留在 Review Queue。
- 展示 Club、训练场地、关系、来源/核查日期与坐标精度。家长可通过 Club 官网、Facebook 或 Association 官方 Club 介绍页获取报名和咨询信息。
- Club 详情聚焦身份、Association、官方入口和资格限制。选中 Club 时在地图聚焦或高亮已定位的训练场地。学校运营的 Club 可链接学校官网，并明确标注其性质。
- 提醒用户：实际训练安排可能随球队或年龄组而异，请通过官方链接向 Club 咨询。
- 不承诺实时训练安排或当前赛季已独立确认；准确表达历史、未知、待定位等限制。

## Data and Coverage

`State Associations → Affiliated Clubs → Regular Training Venues → Training Addresses → Offline Geocoding → Static JSON/GeoJSON → Map`

- 默认采用 G-NAF 离线地址匹配。可使用有来源及许可的官方开放地址与场地数据，并独立标明实际坐标来源。本地处理支持可复用缓存及索引。
- Basketball Hall、School/Campus-level、Property-level Coordinates，正确表达精度。
- 地图驱动的静态搜索与目录，支持 Club、场地、共享 Marker 和列表联动。
- 未来 Cloudflare Pages Free 静态部署，发布前另获 Owner 授权。
- 批量处理、增量更新、重复运行和独立 Review Queue。

## Out of Scope

- 其他运动。
- 非 Association 关联 Clubs 的主动调查。
- 精确球馆入口测绘。
- 面向用户展示训练时间和星期，包括简单训练表。
- 将报名链接或独立咨询页面作为产品入口单独发现、核实、维护或展示。报名页面仍可作为身份、青少年资格与训练关系的内部来源，已有历史证据继续保留。
- 年龄组或球队专属时间表、Session 日历和训练预约。
- 实时训练安排追踪及维护各球队当前训练时间表。
- 用户账户。
- 后端数据库。
- 付费基础设施。

不继承 V1 Queensland Geocoder PC/100 或多阶段地理编码审批要求。
保留基本真实性、来源追踪、地址一致性、坐标精度及隐私/许可检查。

## 验收与扩展

以真实 Association 样本验证发现、证据准入、地址匹配、静态导出及地图展示。保留来源、原始名称与地址、转换与精度依据。核对必要字段、稳定 ID、重复记录、关联完整性和坐标范围。验收覆盖充分证据直接保存、歧义待审、局部失败隔离、模型截断安全处理、人工保护及生产数据隔离。系统错误须报告并保护已有可用输出。

扩展顺序为一个 Association → Greater Brisbane → QLD → 逐州扩展全国。当前状态见 [README](../README.md)，历史结果按需查阅。
