# Youth Sports Finder V2 — Multi-Source Discovery Recall & Recovery Pilot

**Implementation Result：Partial — 已执行真实九 Club 实验并恢复事实；尚未证明完整自动提取或 Facebook 内容召回。**

仓库保留 Recovery 研究原型及其离线回放能力。历史在线采集是当时获批的实验，Recovery 未接入生产数据接受流程，P1 Claim Gate 在该实验中尚未实施。

日期：Brisbane 2026-11-16–17。基线：`basketball-v2` / `55cce689f86c4a8ef3cce3f1a819796e39f31db0`，仓库 `dairuifromcd/youth_sports_finder`。多次配额中断后按 Owner 要求恢复，未把中断计作成功。开始时已有未跟踪的架构评估报告，保持不变。

## 1. 结论、授权与实验口径

- 最终 A3 从官方 Association 目录，经 Ripley 官网与 Register to Play，**实际发现并读取 held-out Majestri 注册页**，没有手工插入该 URL。
- 自动结果仍有误判：注册页标题被误标身份冲突；Training 标题与正文分离导致主要训练段漏抽。随后对真实 source/hash/span 做明确标注的 agent-assisted 核验，恢复 **1 家 junior 资格、2 条训练关系候选、1 个相对基线新增场地候选**。
- Algester 自动发现的是官方关联 **Group**，不是已验证 Page；robots 阻止内容读取。未恢复可接受的 Facebook 训练事实，独立网站也仍未验证。
- 九 Club 均完成 website/registration 和 Facebook 首轮发现或具体阻塞记录。按实际可读的 Club 官方渠道：website-only 4、Facebook-only 0、both 0、Association-only 5、neither 0。
- 生产接受新增事实 **0**，新增坐标/Marker **0**。41 个保护文件 SHA-256 不变；无既有快照、combined、UI、Scope 修改，无 Commit/Push/Merge/Deploy。

Main 已读 Owner 参考 URL/预期场地；Developer 以无历史上下文会话实现，未收到这些参考输入。A/A2/A3 均无 assisted-leads 注入；A2/A3 包含基于实测缺陷的代码修订，**整个实验不是严格盲测**。这里的“自动发现”只表示 URL 沿真实目录链接图产生，不等于未受评估反馈影响的模型泛化。后续 agent-assisted 身份/语义决定不计为自动提取或生产接受。

## 2. 基线与具体漏发现原因

| Club | Junior 基线 | Accepted 训练关系 | 其他基线 candidate |
| --- | --- | --- | --- |
| Brothers | 支持 | Bremer State High School | 无 |
| Swifts Comets | 支持 | JBS Arena (IBA) | 无 |
| Springfield Brumbies | 支持 | Woodcrest State College | 无 |
| Ripley Valley Thunder | unresolved | 无 | Ripley Valley State Secondary College |
| Easts Basketball | 支持 | Bundamba State Secondary College | 无 |
| Mount Crosby | unresolved | 无 | Mt Crosby State School、JBS Arena |
| Ipswich Grammar School | 支持，仅本校学生 | 无 | 无 |
| Central Bulldogs | unresolved | 无 | Springfield Central YMCA |
| Algester Hawks | SWM junior directory 支持 | 无 | Yugumbir、Calamvale，辅助来源 |

基线共 9 Club、6 有 junior 支持、3 未解决；10 条关系＝4 accepted＋6 candidate，9 Venue ID、4 accepted Venue ID、2 accepted mapped Venue ID。Algester 的 Calamvale candidate 指向其他 Club 共用的有坐标实体，不能计为 Algester 已定位训练关系。

实际根因：

1. `ipswich.py` 没有 Club 外站 crawl；`DEEP` 只控制状态标签。Junior 只匹配目录 body 的有限词形，注册平台内容没有进入机会。
2. 只取有文字、符合窄 label 条件的第一个 HTTPS 链接，漏掉图片链接和多渠道。实测目录同时存在错误图片 href：Brothers→Easts、IGS→Brumbies、Central→Mt Crosby，不能全盘信任。
3. 原 `discovery.py` 相关词缺 registration/junior/FAQ/about/contact，跨注册平台 host 也不在原 seed 范围。此次还实证 `registr` 漏 `register-to-play`。
4. SWM 依赖预审 seeds；已有 Facebook 优先级，却没有独立的身份/可访问/内容/事实账本。18 条 registry 不是实际 HTTP 预算，剩余队列缺 deferred 统计。
5. SWM 旧季节门槛与当前 Scope 的无日期单官方来源原则有冲突。本轮没有静默重分类旧快照。
6. 训练关系与定位分开：`geocoding.py` 仍要求独立地址、identity、hash 核验，新来源不自动继承同名地点坐标。

历史 Algester Group 已被 rediscover 过，但未读到正文；本轮 Group 不是“首次新增 Facebook 覆盖”。snapshot 的 website=null/Association fallback 也不证明网站不存在。

## 3. 实现与实际运行

新增 `scripts/v2/recovery.py`、`recovery_extract.py`、`tests/v2/test_recovery.py`；复用 Collector、robots/domain/redirect/login-state、缓存、目录 parsers、stable IDs、训练/期间 classifier。只写私有研究目录，无新依赖、浏览器框架、付费 API、OCR 或 geocoder。

默认离线；在线必须显式 `--online`。目录身份轮先覆盖所有 Club/渠道，再做浅层内容调查；网站和 Facebook 各保留一半 HTTP/时间额度。每 Club 16 actual opener calls、每渠道 10 page attempts/4 posts、深度 2、media 0、retry 0、45 秒 active scheduling budget。单个 Collector 调用有 10/18 秒 timeout，因此不是硬实时总时限。缓存命中、Collector attempt、HTTP open 分开记录。

`--phase discovery/extract` 隔离发现与提取，但 extractor 尚无独立可配置的 CPU、时间或 claim 数量预算；当前依靠有界输入与固定段落长度限制。任务要求的独立 deep-extraction 预算只部分实现，列为原型限制，不能把阶段隔离等同完整预算控制。Agent/model 工具用量由本轮人工编排记录，未实现通用自动配额管理。

| 运行 | 实际 HTTP opens | 结果 |
| --- | ---: | --- |
| A | 21 | 9 Club、66 source rows、23 attempts。**范围 Fail**：Algester 分段包含 Cannons/Hornets，误取两个非样本首页（7 opens）；另把 Instagram 当网站尝试。未继续深查/接受事实，原账本保留。 |
| A2 | 8 | 9 Club、50 rows、19 attempts。修复 Club 边界；仍漏 register-to-play，且 transformed PNG URL 被当 HTML，意外取回 1 张图片，未视觉检查。 |
| A3（最终冻结） | 4 | 9 Club、62 rows、19 attempts、13 成功网站 URL、0 Facebook 正文、69 candidate contexts。未再访问非样本 Club、Instagram、商店或媒体。 |

A3 使用前轮缓存，4 opens 不能代表冷启动成本或与 A 的性能提升。A/A2 的失败未删除，也未因最终修复而改写成 Pass。第三轮后停止修改原型，以辅助核验完成研究交付。

## 4. 九 Club source discovery ledger

每行均完成按目录 Club 名的 website/registration 搜索和 Facebook 定向搜索；所有 Club 的 affiliation 来自 [Ipswich directory](https://ipswichbasketball.com.au/our-clubs) 或 [SWM junior directory](https://www.piratesbasketball.net.au/juniorclub)。完整 ID、source/hash、费用、失败与辅助标记见 `output/multi-source-recovery/nine-club-ledger.json`（本地归档，未纳入仓库）。

| Club | 网站／注册调查 | Facebook 身份与实际访问 | 实际可读渠道类别 |
| --- | --- | --- | --- |
| Brothers | 未验证独立网站；Association 训练/年龄资料已读 | [Page](https://www.facebook.com/BrothersBasketballClubIpswich)，官方目录明确链接；robots_disallowed | Association-only |
| Swifts Comets | 未验证独立网站；Association body 已读 | [Page](https://www.facebook.com/swifts.comets/)，目录链接；robots_disallowed | Association-only |
| Springfield Brumbies | [官网](https://www.springfieldbrumbies.com.au/home/)，A3 读 6 页含 registration/training/FAQ | [Page](https://www.facebook.com/springfieldbrumbiesbball/)，目录链接；robots_disallowed | website-only |
| Ripley Valley Thunder | [官网](https://ripleyvalleybc.com.au/)→[Register to Play](https://ripleyvalleybc.com.au/register-to-play)→Majestri，A3 读 7 页 | [Page](https://www.facebook.com/RipleyValleyBC)，注册页实际 footer；事后 agent-assisted 身份/尝试，robots_disallowed | website-only |
| Easts Basketball | Search-assisted [Tigers/revolutioniseSPORT](https://www.revolutionise.com.au/eastsbasketball/about/) 实读；IBA 身份、同一 FB 链接核验。保留目录 Easts/Tigers 命名差异，不声称法律别名 | [Page](https://www.facebook.com/Easts-Basketball-Ipswich-461663680695470/)，目录链接；robots_disallowed | website-only |
| Mount Crosby | 未验证独立 Club 网站。搜索到的旧 Association article URL 实际已渲染无关 holiday camp，拒作普通球队训练 | [Page](https://www.facebook.com/Mt-Crosby-Basketball-Club-155278794505340/)，目录链接；robots_disallowed | Association-only |
| Ipswich Grammar School | 错误 Brumbies href 在最终请求前拒绝。Search-assisted [学校体育页](https://www.ipswichgrammar.com/education/sports-and-activities) 实读并核验学校身份；保留 students-only | [School Page](https://facebook.com/ipswichgrammarschool)，学校 footer；agent-assisted，robots_disallowed | website-only |
| Central Bulldogs | 无验证独立网站。搜索给出历史 Jotform/centralbulldogsbc 线索，身份未验证、未读取；不拿 snippet 支持事实 | 目录错误指向 Mt Crosby，在请求前拒绝；正确官方渠道未验证 | Association-only |
| Algester Hawks | 独立网站仍未验证；2020 SWM 公告实读仅为历史 junior 资料。两个第三方目录 lead 的 robots 均拒绝 | [Group](https://www.facebook.com/groups/7367579813)，明确 Algester 区块链接；robots_disallowed。单独 Page 未验证 | Association-only |

类别按**实际读到的官方 Club 渠道正文**计算，不把被挡 Page 算 inspected。所有 Club 仍有 Association 信息，因此 neither=0，不代表调查已穷尽。

## 5. Website versus Facebook：发现、读取、提取、接受分别计数

| 指标 | 最终实际结果与口径 |
| --- | --- |
| 官方独立 website domains | 3：Brumbies、Ripley、IGS；前 2 沿目录发现，IGS 是 search/agent-assisted |
| Hosted registration platform domains | 2：Ripley Majestri（自动找到、辅助身份纠错）、Easts revolutioniseSPORT（search/agent-assisted）；Brumbies 的同域 registration page 不重复算 platform |
| 可归属 Facebook Pages / Groups | 7 / 1；5 Page＋1 Group 为 A3 目录身份，额外 2 Page 为事后真实 footer 的 assisted 调查 |
| Facebook 正文 / posts 实际读到 | 0 / 0；没有可核验 Club post 作者或 post date |
| A3 external website URL 成功读取 | 13（含缓存复用），另复用 2 个 Association 目录 |
| 辅助读取 | 4 HTML：IGS、Easts、SWM 2020 公告、内容已变的 Mt Crosby article；两个第三方 lead 页面被 robots 阻止 |
| A3 source-row 身份 | 18 verified、40 unverified、3 wrong-club rejected、1 title conflict；这是 rows，不是 62 个组织渠道 |
| A3 source-row 访问 | 13 read、6 robots_disallowed、43 deferred |
| A3 deferred rows | 38 media limit、3 identity-conflict-before-request、2 unsupported-social |
| A3 deferred events | 711，含 221 重复链接、导航/无关/政策等；不是 711 个独立未调查来源 |
| 新生产事实接受 | 0；所有 69 contexts 与辅助核验均 private review-only |

自动候选 junior flag 不等于资格接受；9 个 eligibleRegularCandidate contexts 包含同地点重复证据和 junior 尚未解决的目录训练字段，不能解释为 9 个新增关系。没有建立适用于全 QLD 的 recall/precision 分母。

## 6. Facebook 身份方法与保护

官方 Association 明确 Club 区块内的链接可单独支持渠道身份，即使 Facebook body 不可读；没有强制第二网站。身份在请求前验证，与访问结果分开。重复错链、共享 Association 导航、另一 Club 的明确 owner 要拒绝/复核。Numeric Group 的唯一目录归属能支持 Group identity，但不能证明每个成员或 post 都由 Club admin 发布。

来源读取继续经过原 Collector 的 robots、域名/redirect、失败缓存与 Facebook login-state 检查。没有登录、私人 Group、个人浏览器账户或 robots bypass。补充两页同样先检查 robots。相似名称、第三方镜像和 search snippet 未自动建立官方身份。

## 7. Ripley Valley acceptance

**Source discovery / retrieval：Pass（目录链接图自动发现；不是严格盲测泛化结论）。**

实际链路：Ipswich 目录→`https://ripleyvalleybc.com.au/`→`/register-to-play`→[官方注册页](https://ripleyvalleybc.majestri.com.au/wspregistration.aspx)。后者 source SHA-256：
`2d064078d78750be68a28e4b83686d4adf533cd84ef8f2818fb1acf528567f85`，
checkedAt `2026-11-17T06:53:19+00:00`（Brisbane 16:53:19）。

**自动身份/完整事实提取：Partial。** 标题 `Registration - Ripley Valley Basketball Club` 被过严 owner regex 误判。年龄组与 Amare 原文进入候选，但主训练段的 label/正文分离漏抽；不能报完整自动恢复。

**Agent-assisted source review：支持以下候选，生产接受为 0。**

- U8、U10、U12、U14、U16、U18 junior participation。
- 普通球队在 Ripley Valley State Secondary College 训练。
- 部分女孩球队在 Booval 的 Amare Center at Sacred Heart School 训练；这是同一 school-centre 描述，不能拆成两个独立新地点。
- Ipswich Basketball Stadium 位于 Games 部分，明确拒绝将其当此来源支持的训练场地。

R1–R5 决定有 19 个精确 raw spans、offsets、source/hash/check date 和决定理由，见 `data/v2/private/multi-source-recovery/agent-review-decisions.json`（私有本地归档，未纳入仓库）。页面 registration section 有 Summer 26/27，训练 subsection 未独立注明活动期间；单列 sourcePageSeason 与 training activityPeriod=unknown，不把页面季节传播为训练当前季确认。页面 post publication date 未知，不等于核查日期。没有把训练时间表公开为产品功能。

## 8. Algester Hawks acceptance

- Association affiliation：Pass。
- 官方关联 Facebook Group 发现/归属：Pass，历史已有同一 Group 发现，不作为新 Page 成功。
- 独立官方 Page：**Not Verified**；bounded search 未找到可核验 Page，不能用第三方镜像名称代替。
- Standalone Club website：**Not Verified**，不能宣称不存在。
- Club-authored posts、普通球队训练 venue、post/activity 日期：**Not Verified**，Group robots 拒绝正文。
- 2020 SWM 公告属于历史参加信息，不建立现行训练关系。
- 搜索中出现的 Yugumbir cancellation、team-list/media、Calamvale 等只作未经访问验证的辅助 leads；不当作 Facebook-derived fact，不下载儿童名单。

因此 Algester 核心训练召回验收未完成。更强模型不能读取被访问策略挡住的内容；本轮没有证明授权登录浏览器能改善它。

## 9. 实际恢复事实与基线覆盖

| 指标 | 基线 | 自动原型／辅助核验后的研究结果 | 生产 |
| --- | ---: | --- | ---: |
| 有来源 junior Club | 6/9 | 7/9：Ripley +1；Mount Crosby/Central 仍未解决 | 基线不变 |
| 支持普通训练的 Club | 4/9 | 5/9：Ripley +1，需辅助语义判断 | 基线不变 |
| 支持训练关系 | 4 accepted | 新支持 2 条 Ripley 候选；可审事实总量 6，不能称 6 accepted | 仍 4 |
| 相对基线新增 named physical venue candidate | — | Amare at Sacred Heart 1；RVSSC 已有旧 candidate | 0 新增 |
| Facebook 训练事实 | 0 已读支持 | 0 | 0 |
| 新坐标／Marker | — | 未尝试 | 0 |

Brumbies FAQ 的无日期 weekly Woodcrest 关系是既有场地的新佐证，不是新场地。Top/Bottom Courts、Senior/Junior Hall 是 subfacility label，不自动建立四个新实体。未调查完整地址或精度，不声称 Amare 已完成物理地址匹配。

## 10. 负例、错误与归属风险

真实负例：3 个目录 wrong-club href 在最终请求前拒绝；Brumbies `Season 1, 2026` 训练页保留期间 review，不提升为当前训练；Ripley Games stadium 在辅助核验中拒绝；Mt Crosby 旧 article URL 实际 holiday camp 内容不属于目标 Club 普通球队训练。混合训练/比赛整段保留 review，不能笼统接受所有 venue mentions。

新增 34 个明确标注 synthetic/mocked tests，覆盖 wrong/similar/shared identity、Club-author 与第三方 comments、历史/否定/competition/camp/one-off/cancellation、unreviewed image、错误 Club–Venue、无坐标生成、重复链接/posts、跨 Club 分段、注册优先、media0、重试/HTTP计数、渠道公平与私有路径边界。Independent QA 另有 16 个探针。真实 Facebook post/media 不可读，因此不能把 synthetic post 测试说成已通过真实 Facebook extraction。

错误/不支持事实的**生产接受数量为 0，是候选隔离设计的结果，不是自动 precision=100%**。A3 的 69 contexts 包含冗余/无关段落、假阴性和未知身份；没有逐一建立通用语义 truth set。原型 title false-negative 和跨段落漏抽保留为明确未解决项。

## 11. 实际访问限制

- 首次沙箱内两个目录 robots 请求失败，Collector 返回 robots_unavailable；获运行时批准后重试同一 Collector 成功。保留两次受限 opener attempts，不能写成官网禁止。
- 最终 7 Page＋1 Group 均 robots_disallowed；未读 Facebook body，没有实际 login_required 或 authenticated-access 测试。A3 的 6 个 Facebook 状态复用 A 的失败缓存，A3 没有重新请求它们；原始核查时间保留在 failure cache（失败 source-row 的 checkedAt 仍可能为空）。补充 2 个 footer Page 才是新的 robots 请求，不以 A3 运行时间冒充全部渠道重新核查时间。
- 两个 Algester 第三方 lead 页同样 robots_disallowed，未换工具获取其正文。
- A2 的 network_request_budget、media 检测错误单列为实现/预算问题，不解释为站点不存在。
- 最终 A3 43 个 deferred rows 有明确原因；未知网站/正确 Central 账号是未验证，不是“无资料”。
- 没有浏览器会话，因此 UAT/浏览器关闭不适用；不声称浏览器账户、缓存清理或已登录访问已验证。原始研究缓存保留在项目私有目录。

## 12. 实际成本

核心代码 816 行（569＋247），测试 342 行；另有 6 个 project-local 采集/评估辅助脚本（212 行）和私有账本。无 dependency/config/global/service 改动。可复用逻辑占主要部分，但本实验仍使用 Ipswich/SWM 既有目录 adapter 与限定九 Club 配置，不能称任意 Association 即插即用。

| 计量 | 实际值 |
| --- | --- |
| Web search | 8 tool calls / 24 queries；最初每 Club 双渠道共18，补充6；其中9个FB-domain queries无结果 |
| 获批采集 HTTP opens | 49：目录 bootstrap4＋A21＋A2 8＋A3 4＋辅助初读8＋两个third-party robots2＋补充FB robots2 |
| 初始沙箱失败 | 另2个 opener attempts，未证明请求到达origin |
| 采集/缓存读取 active time | 各已记录阶段合计约45.69秒；不含完整开发、QA、工具审批、配额中断，不是端到端工程耗时 |
| A3 website / FB Collector attempts | 13 / 6；FB额外2次为辅助读取，网页辅助读取另4及两个third-party失败 |
| A3 每Club attempts（website, FB） | Brothers(0,1)、Swifts(0,1)、Brumbies(6,1)、Ripley(7,0)、Easts(0,1)、Mt Crosby(0,1)、IGS(0,0)、Central(0,0)、Algester(0,1)；0包括无可信链接/错链阻塞，九家搜索均已做 |
| Agent-assisted decisions | 5个Ripley source/事实决定＋2个额外网站身份决定；2个FB footer URL人工转入Collector；held-out注册URL手工插入0 |
| 人类事实审批 | 0；Owner网络授权不当作事实接受 |
| 模型/工程成本 | 3个子代理（Developer、Explorer、独立QA）；多次配额中断恢复。tokens、计费金额、净人工review分钟与排除等待后的工程工时未测量；无生产AI API |

所有轮次累计缓存中有24个read HTML URL；最终分析使用其中19个（2目录＋A3 13＋辅助4）。另外5个是早期非样本首页2及非重点关于页3；另有A2意外图片1，未检查。不能从最终A3低请求数隐藏这些成本。

## 13. 可复用部分与第四 Association 前提

可复用：独立渠道身份/访问/提取账本、fair rounds、actual HTTP/缓存计量、private snapshots、source-bound spans、未接受坐标、offline replay、deferred 原因和负例。Site-specific：既有目录结构、SWM Club 容器边界、Ipswich 已有 alias key。没有把期望场地或 Majestri target URL写入 extractor。

第四 Association 应先做目录 Club 守恒、错误/共享 links fixture、每 Club 双渠道首轮，然后用小范围实际 sources 校准身份标题与段落结构。先修 P1/P2 和观察到的两个语义假阴性，再考虑自动接受。保留无训练/未定位 Club，不为了提高覆盖把比赛或第三方片段转成训练。此建议不授权启动第四 Association。

## 14. 架构选择 A–E

| 方法 | 基于实际结果的建议 |
| --- | --- |
| A deterministic links | 主干。目录→官网→registration 已成功发现参考URL；必须先隔离Club边界、验证错链，页面优先级需通用词形。 |
| B targeted search | 有界辅助：找到了IGS/Easts来源，FB定向搜索并未带来正文。候选URL必须实际读取与归属；本轮搜索由agent调用，不是部署中的自动search API。 |
| C rule extraction | 明确字段/简单段落适用；可重放且成本低，但当前title/分段仍不足，保持review-only。 |
| D AI-assisted interpretation | 本轮对可读原文的辅助核验确有收益；source/span/identity必须保留，摘要不是独立证据。尚无token/人工净收益对照，不建议先上全量AI。 |
| E authorised browser | 本轮未试。只有Owner、运行时和来源政策均允许时才另评估；不能绕robots/login/private Group，也不把模型升级当访问方案。 |

推荐 A＋有限 B＋C 候选主干，D用于已经取得内容的少量异常；E保留独立审批。无需通用browser framework、全州crawl、长期后台服务或付费API。

## 15. P1/P2 安全前提

现有 combiner 是结构校验器，不是事实准入器。前次评估的 P1 缺口包括缺 evidenceId、evidence错Club、historical evidence支持confirmed、资格未知配accepted、无效checkedAt和nested额外字段；旧快照缺完整span/method，不能补造。P2仍包括否定、主体/活动角色、整页污染、日期上下文和SWM旧季节门槛。

本实验候选 schema/tests **不代表生产P1/P2已实现**。新增自动接受必须另有严格claim/endpoint/context/eligibility/时期/公开字段gate，并保留旧snapshot的具体版本兼容。训练证据不替代地址或G-NAF核验；任何坐标均未请求/生成。

## 16. 验证、复现与剩余项

实际加载自定义 `qa`（YSF-QA-1），独立性是流程约束，不是技术只读sandbox。Independent QA 总体结论为 **Partial Pass**。完整报告 `output/multi-source-recovery/qa/report.md` 为本地归档，未纳入仓库。

| 检查 | 结果 |
| --- | --- |
| 新增tests | Pass：34 |
| `npm run test:v2` | Pass：144 Python＋8 Node，Developer与Independent QA均实际执行 |
| 独立synthetic probes | Pass：16 |
| A3实际source/span/预算/私有边界检查 | Pass：19项；69 contexts的原文/heading offsets和hash可回查 |
| 固定输入重复提取＋完整cache重放 | Pass：候选完全一致、禁止网络时0请求 |
| R1–R5辅助决定及2个渠道决定 | Pass：独立核对真实source/hash/spans；保留agent-assisted标签 |
| 保护文件/版本 | Pass：41/41 SHA一致，HEAD/branch不变，无tracked生产diff |
| A/A2范围与媒体 | Fail已保留；A3修复已验证，历史错误不改写 |
| Ripley完整自动语义、Algester训练内容 | Partial / Not Verified，见§7–8 |
| UI/build/UAT、真实G-NAF、地址/新坐标 | 未涉及或Not Verified，不以无关检查冒充本实验验收 |

冻结版本：
- `recovery.py` SHA-256 `74e8d33957a5281328f4b62ca809fcb83b5042a664510777d33b564d0c1bb0dd`
- `recovery_extract.py` SHA-256 `7defc86b779ff3b577062947954ebf39cbd904ad3ce939df304b8570dae04341`
- `test_recovery.py` SHA-256 `926e6f9e052088d0f0f3eebc29625ffb69ebe3fd91901076b2badac7d405f8de`

离线复现需要本地私有缓存及归档中的 `evaluate.py`。以下命令保留供持有归档的维护者参考，复现输出位于私有目录：

```sh
.venv/bin/python -B scripts/v2/recovery.py --run-id owner-offline-review \
  --cache data/v2/private/multi-source-recovery/directory-cache \
  --offline --phase all --evaluation-date 2026-11-17
npm run test:v2
python3 -B output/multi-source-recovery/evaluate.py
```

正式证据保留在 `data/v2/private/multi-source-recovery/` 和 `output/multi-source-recovery/`，两处均为本地归档，未纳入仓库。包括 A/A2/A3 `discovery.json`、A3 `candidates.json/source-ledger.json/deferred-links.json`、`nine-club-ledger.json`、`evaluation-metrics.json`、搜索 ledger、辅助采集各次 metrics 和 QA 目录。原始 HTML、媒体、缓存、完整原文上下文与私有决策账本均保留在本地。

剩余Not Verified或未完整实现：Algester独立Page/官网与真实Club posts，全部FB正文/作者/post日期和图像，登录浏览器增益，完整自动身份/跨段落语义、独立可配置提取预算，真实G-NAF/地址、新事实生产接受，广泛样本precision/recall和工程经济性。结论只适用于这九家Club。**到此停止，等待Owner审阅；不开始后续阶段。**
