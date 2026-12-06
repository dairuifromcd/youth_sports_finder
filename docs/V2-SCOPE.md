# Youth Sports Finder — Basketball V2 Scope

## Goal

Youth Sports Finder 是 **Community Basketball Club & Training Venue Locator**。
帮助澳大利亚家长找到附近有 Association 关联的青少年社区 Basketball Clubs、这些 Clubs 用于普通球队日常训练的实体场地，并通过官方链接咨询实际训练安排。
采用 Fast Delivery + Repeatable Automation + Practical Data Quality，先打通真实数据流程，再扩展覆盖。

本文件是 V2 权威、长期有效的产品范围依据。2026-11-16 Owner 批准的范围澄清适用于整个 V2，不限于 Northside 试点。旧任务文档与本范围冲突时须明确报告，按现行已批准范围处理；本文档不表示相关代码或测试已完成调整。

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

## User-facing Principles

- Club 身份与 Association 关联已确认、青少年资格仍未知时，可列入可搜索目录，须明确标记“青少年资格尚未核实”，也不计为青少年资格已确认的 Club。Association 目录列名本身不足以接受训练关系或生成 Marker。青少年资格未解决的新训练候选保留在 Review Queue。
- 展示 Club、训练场地、关系、来源/核查日期与坐标精度。家长可通过 Club 官网、Facebook 或 Association 官方 Club 介绍页获取报名和咨询信息。
- Club 详情聚焦身份、Association、官方入口和资格限制。选中 Club 时在地图聚焦或高亮已定位的训练场地。学校运营的 Club 可链接学校官网，并明确标注其性质。
- 提醒用户：实际训练安排可能随球队或年龄组而异，请通过官方链接向 Club 咨询。
- 不承诺实时训练安排或当前赛季已独立确认；准确表达历史、未知、待定位等限制。

## Core Pipeline

`State Associations → Affiliated Clubs → Regular Training Venues → Training Addresses → G-NAF Coordinates → Static JSON/GeoJSON → Map`

## In Scope

- 官方 Basketball Associations 与有明确关联证据的 Affiliated Clubs。
- 有公开来源支持的青少年项目与 Regular Training Venues，及其 Training Addresses。
- G-NAF Offline Geocoding，本地数据处理与可复用缓存/索引。
- Basketball Hall、School/Campus-level、Property-level Coordinates，正确表达精度。
- Static Search and Map，复用 React、TypeScript、Vite、MapLibre。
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

比赛场地、假期 Camp、一次性活动或办公地址不能自动当成普通球队训练场地。
不继承 V1 Queensland Geocoder PC/100 或多阶段地理编码审批要求。
保留基本真实性、来源追踪、地址一致性、坐标精度及隐私/许可检查。

## MVP Success Criteria

从一个真实 Association 自动发现其 Clubs，提取有公开来源支持的常规训练地点，
完成可接受的坐标匹配，生成静态 JSON/GeoJSON，并在现有地图上展示。

- 能追溯 Association affiliation、青少年适用性、Club–Venue 关系与地址来源。
- 明确普通球队训练关系的一条可信官方来源可被接受；无日期不是自动拒绝条件，历史/停用关系不得作为现行训练展示。
- 提供有归属依据的官方 Club 信息入口，提示实际安排可能因球队或年龄组而异。入口覆盖核查限于官网、Facebook Page / Group 和 Association 官方 Club 介绍页。
- 明确标记 Hall、School/Campus 或 Property 级精度，不声称入口级精确定位。
- 支持重复运行、缓存复用和异常记录输出；冲突/缺失进入 Review Queue，不阻塞其他明确记录。
- 无可靠训练关系或未解决定位的记录不作为已定位训练场地 Marker 展示。
- 用真实样本和基本数据 QA 验证，不能以模拟数据声称 MVP 完成。

扩展顺序：**一个 Association → Greater Brisbane → QLD → 逐州扩展全国**。

## Implementation History and Policy Follow-up

历史 MVP 记录：已在 Owner 批准的 SWM Pirates MVP 任务中实现首条 Association-first Pipeline，并接入现有 React/MapLibre。
2026-11-14 实测发现 8 家 Clubs、3 家具有确认训练关系、8 个独立训练场地；2 个官方校园 fallback 点上图。
该次交付为 Partial Pass，真实 G-NAF 为 Not Verified。以上是历史结果，不作为当前覆盖统计；后续已提交定位结果见 [QLD PLS Integration Result](QLD-PLS-INTEGRATION-RESULT.md)，当前基线以已提交实现和数据为准。
详情亦见 [SWM MVP Result](SWM-PIRATES-MVP-RESULT.md)。本范围文档不授权后续 Association 扩展、数据下载或部署。

本次仅持久化产品决策，未修改或运行实现。后续获批任务须检查 `scripts/v2/run_pipeline.py` 的 `current_summer_source()`、媒体确认的 current-period 条件及“Only confirmed current”文案，避免将缺少日期当作训练关系不成立。`scripts/v2/discovery.py` 的 `period_status()` 可继续返回日期未知，但不应独自决定训练关系有效性。`tests/v2/test_discovery.py` 的无日期期间判断、Pipeline 的季节门槛 fixtures 与 `confirmed_regular` 消费方应区分“来源支持普通训练”与“当前赛季已确认”，补充单一 Association 来源、无日期可接受、可靠停用/历史证据仍拒绝的行为验证。保留地址/坐标和误归属防护。UI/公开导出还需后续核对官方联系链接、安排差异提示和文案；不得把必要内部期间信息扩展成面向用户的训练时间表。
