# SWM Geocoding Coverage Improvement — Implementation Result

2026-11-15（Australia/Brisbane）。基线及当前 HEAD：`aa28e47d3be23aedfe923b0ffd92322027c90911`，Worktree 为 V2，Branch 为 `basketball-v2`。开始时工作区干净；以下为未提交的实施结果。

本轮端到端改进及必要检查 **Verified**；地图覆盖为 **Partial Pass：8/10**。真实 G-NAF 为 **Not Verified：0 matches**，没有用测试数据或其他坐标冒充。未定位的两个场地继续保留确认训练状态及列表入口。

## A. Before / After

| 指标 | Before | After |
| --- | ---: | ---: |
| Association | 1 | 1 |
| Affiliated Junior Clubs | 8 | 8 |
| Clubs with confirmed regular training | 4 | 4 |
| Confirmed physical training venues | 10 | 10 |
| Confirmed Club–Venue relationships | 12 | 12 |
| Successfully mapped venues | 2 | 8 |
| Real G-NAF matches | 0 | 0 |
| Official school campus fallbacks | 2 | 7 |
| Direct official sports venue points | 0 | 0 |
| Verified open government sports-property fallback | 0 | 1 |
| Remaining unmapped venues | 8 | 2 |

Hibiscus 的新增点是政府多边形推导的 **property** 点，不计作直接发布的官方 sports-venue Point。最终 Review Queue 为 62 项，包含其他未确认/历史/受限来源事项，不能把它解读为 62 个未定位训练场地。

## B. Venue-by-Venue Results

地址链接指向实际核查的官方来源；校园坐标来自 Queensland Department of Education 图层，数据日期 22/07/2026，CC BY 4.0。精度、来源、核查时间、匹配地址及归属均保留在 JSON/GeoJSON。所有 Venue IDs 与基线一致。

| Venue / Stable ID | Final physical address | Coordinate source | Precision | Result |
| --- | --- | --- | --- | --- |
| Runcorn State High School<br>`venue-4d10b61f5f39f829` | [132 Hill Road, Runcorn QLD 4113](https://runcornshs.eq.edu.au/our-school/contact-us) | [官方校园 / 2167](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/5/query?where=centre_code%3D%272167%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Rochedale State High School<br>`venue-4d5f0f1001e063fd` | [249 Priestdale Road, Rochedale QLD 4123](https://rochedaleshs.eq.edu.au/our-school/contact-us) | [官方校园 / 2158](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/5/query?where=centre_code%3D%272158%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Calamvale Community College<br>`venue-62406adbf51afb65` | [11 Hamish Street, Calamvale QLD 4116](https://calamvalecc.eq.edu.au/SupportAndResources/FormsAndDocuments/Documents/Whole%20College%20Information/College%20Map%202025.pdf) | [官方校园 / 1699](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/4/query?where=centre_code%3D%271699%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Hibiscus Stadium<br>`venue-668a6062295571cb` | [90 Klumpp Road, Upper Mount Gravatt QLD 4122](https://www.hibiscusstadium.com.au/copy-2-of-venue-hire) | [政府体育园区多边形推导点](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Structure/PhysicalInfrastructure/MapServer/260/query?where=pfi%3D%27111008000014840%27&outFields=%2A&outSR=4326&f=pjson) | property | Mapped |
| Stretton State College Junior Campus<br>`venue-6eddd3cb5691096f` | [990 Gowan Road, Stretton QLD 4116](https://strettonsc.eq.edu.au/our-school/contact-us) | [官方校园 / 5554](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/4/query?where=centre_code%3D%275554%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Sunnybank Hills State School<br>`venue-8a096bd48a00fe53` | [77 Symons Road, Sunnybank Hills QLD 4109](https://sunnybankhillsss.eq.edu.au/our-school/contact-us) | [官方校园 / 1889](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/4/query?where=centre_code%3D%271889%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Eagles Sports Complex<br>`venue-d96fded6daf0bc6b` | [109 Weedon Street West, Mansfield QLD 4122](https://www.eaglessportcomplex.com.au/contact) | 未取得可接受坐标 | — | Unmapped |
| Warrigal Road State School<br>`venue-dcb51501f9d9cf7d` | [314 Warrigal Road, Eight Mile Plains QLD 4113](https://warrigalroadss.eq.edu.au/our-school/contact-us) | [官方校园 / 1885](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/4/query?where=centre_code%3D%271885%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Wishart State School<br>`venue-e185e4d7c037ef44` | [Morella Street, Wishart QLD 4122](https://wishartss.eq.edu.au/our-school/contact-us) | [官方校园 / 0633](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Society/SchoolsAndSchoolCatchments/MapServer/4/query?where=centre_code%3D%270633%27&outFields=centre_name%2Ccentre_code%2Csource%2Cdata_currency%2Cdisclaimer&outSR=4326&f=pjson) | school_campus | Mapped |
| Nissan Arena<br>`venue-fd51c00fd22806a2` | [590 Mains Road, Nathan QLD 4111](https://qld.netball.com.au/contact-us) | 未取得可接受坐标 | — | Unmapped |

关键地址核查：

- **Runcorn / Sunnybank Hills**：原坐标和 IDs 完全保留，补齐 provenance/status；原始 `SHS Stadium` / `Rd` 等名称地址保留在私有转换记录。
- **Calamvale**：训练资料的 `School Access Rd, off Hamish St` 是入场说明。官方校园地图确认 Sports Centre（SC）及 11 Hamish Street 地址；使用校园点，不宣称体育馆或 Access Road 入口。
- **Stretton**：原资料明确 Primary；官方首页绑定 primary=Gowan、secondary=Illaweena，Contact 页列出 Gowan P–6 的 **990 Gowan Road**。选 primary layer 4 / centre 5554，拒绝旧的未证实 966 建议及 secondary layer 5 的不同位置。
- **Warrigal**：训练资料写 **312**；学校明确 Physical address 为 **314 Warrigal Road**。仅这个已审查的精确冲突获更正，未知数字冲突仍拒绝；训练确认状态不变。
- **Wishart**：训练海报写 41 Colwyn Street；学校 Physical address 为 **Morella Street**，官方 Tuckshop 页证实学校的 Colwyn St 一侧。定位同一学校校园，不制造 Morella 门牌、不推断 Colwyn property/球馆入口。因官方地址无门牌，跳过 G-NAF。
- **Hibiscus**：官方 Stadium Getting Here 给出 90 Klumpp Road、Upper Mount Gravatt、4122，并说明 stadium 在 complex 的入口。政府 Recreation areas 选择 **Sporting Complex PFI 111008000014840**，不是独立的 Pool PFI 111008000014841。保留 Stadium 的原训练身份/ID，以整个园区 property 表达。Hornets、Rockets 共用一个 Marker。
- **Eagles**：当前官方 Contact 确认 **109 Weedon St W, Mansfield QLD 4122**，规范展开为 Street West。地址核实成功；没有独立取得并验证可许可的场馆坐标，保持 Unmapped。
- **Nissan**：场馆运营方 Netball Queensland 的 Physical Address 明确 **590 Mains Road, Nathan QLD 4111**；Door/Level 是接待说明。地址核实成功；没有可接受坐标，保持 Unmapped。

两项未定位的具体阻塞：Nissan 网站采集受 robots 限制；Eagles 官方 Google embed 未使用；本轮政府设施名称查询未识别这两项。OSM raw API 的 robots_disallowed 和 Overpass 的 robots_unavailable 均保留为失败，未绕过或将第三方展示中心点用于生产。

Hibiscus 的 `[153.0726697522462, -27.552877065672945]` 来自真实政府单环多边形的面积质心，且通过点在面内检查，**不是 suburb/bounding-box centroid**。数据 revision 为 2026-09-23，geometry 为 2023-05-21，attributes 为 2022-09-26。[实时官方许可元数据](https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Location/Places/FeatureServer/16/metadata?f=html&format=default)明确 CC BY 4.0 及归属；JSON/GeoJSON 保留 `featureId`、`coordinateMethod=verified_polygon_centroid`、日期及派生说明。普通数据门户 resource URL 当次返回 404，未依赖它代替实际取得的许可证据。

完整 raw/canonical names、raw/resolved addresses、来源 hash、转换依据、状态及坐标审计保留在 ignored `output/geocoding/address-audit.json` 和 `data/v2/private/runs/`，不作为前端公开原文。

## C. Engineering Changes

- 新增 `scripts/v2/geocoding.py`：来源配置与匹配逻辑分离；核实地址 → G-NAF exact matching → 官方校园/体育点 → 可验证开放地理 property fallback。G-NAF ambiguous 不允许 fallback。官方体育点路径具备身份拒绝测试，本轮没有真实该类匹配。
- 新增 `data/v2/evidence/geocoding-verifications.json`：10 份有来源的身份/地址记录，不含经纬度常量。严格比较已审核原地址、可见身份文本及 source hashes；学校 code/name/layer 和地块 PFI/type/name 分别核对。
- 仅接受唯一有限 QLD Point，或 WGS84 单环简单闭合 polygon。多候选、孔洞、自交、退化、错误 CRS、质心在面外均进入 Review。来源变化不会复用旧点；无坐标也保留已核实地址。
- Pipeline 输出新的 geocoding status、G-NAF status、source type、precision、licence、attribution、checked date、release/feature method；公开投影继续排除 raw pages、contacts、转换原文及操作信息。
- 修复重建时标准化展示 suburb 导致的 ID 漂移；缺失原 suburb 而继承既有物理身份时保留原 ID。新增连续三次重建回归。训练发现分类、attestations、eligibility、关系与训练证据保持原样。
- 地图/列表新增 Verified address source；弹窗链接保留 coordinate/training/licence 来源，打开时焦点先落到场地标题，移动端不会因先聚焦 Club 按钮而隐藏场地名称。
- 更新 `data/v2/README.md`、相关单测及四个静态导出；无新产品运行依赖。Playwright CLI 仅装入 ignored 项目 npm cache，用已有 Chromium 执行 UAT。

运行命令：

```sh
npm run pipeline:swm
npm run pipeline:swm -- --offline
npm run pipeline:swm -- --refresh
npm run test:v2
node --experimental-strip-types --test tests/providerPopup.test.mjs
npm run check
npm run lint
npm run build
```

保留原 G-NAF CSV/SQLite adapter 和 `--gnaf-csv` / `--gnaf-index`。本地项目目录未发现可用 CSV/SQLite/DuckDB/Parquet G-NAF 输入；官方 G-NAF 目录研究返回 403，未取得经验证且符合下载限制的 QLD 子集。因此未下载大型 G-NAF、未建真实索引、未声明 PID/release 实测。合成单测仅验证 adapter 行为。

正常运行复用七天缓存；offline 不联网，保留原采集时间；refresh 会重新采集并使变化的地址/支持来源 hash 失效，需要审查后更新记录。网页布局等无关字节变化也可能触发复核，这是当前明确限制。新 checkout 需先取得来源缓存才能完整离线重建。

## D. Actual Verification

| Check | Actual result |
| --- | --- |
| Real SWM Pipeline | Pass；真实官方来源采集后运行，8 mapped / 10 confirmed / 12 relations |
| Offline/cache rebuild | Pass；Main 与独立 QA 均实际重建；QA 最终两次 GeoJSON/review 与公开文件 byte-identical，实体/IDs 一致 |
| Geocoding / discovery / integrity unit tests | Pass；59 Python + 6 frontend pilot Node tests |
| Popup frontend tests | Pass；另 6 Node tests |
| TypeScript / Lint / Build / diff whitespace | Pass；实际执行。Vite 大 chunk warning 保留，无构建失败 |
| Independent data QA | Pass；首轮 285 项及最终增量 55 项真实检查，含独立 Decimal 重心与 containment；ID 漂移在第 1 轮修复后复验关闭 |
| Desktop / mobile Browser UAT | Pass；Main 实际 Chromium，1440×1000 / 390×844，16 次最终场地交互，未独立委派浏览器角色 |
| Browser console | 0 errors / page errors；OpenFreeMap 的非阻塞 style-filter warnings 保留 |
| Browser / server shutdown | Pass；CLI 返回 `Browser 'swm-geocoding' closed`，本轮 Vite 返回 SIGINT exit 130。只关闭本轮会话；不声称所有缓存已删除 |
| Real G-NAF dataset/PID accuracy | Not Verified；0 matches |
| Complete 10/10 geocoding | Partial Pass；Eagles、Nissan 仍 Unmapped |
| V1 historical full suite / publication / deployment | Not Verified / Not performed；不宣称修复旧私有输入测试，不发布 |

浏览器实际检查：新增/原有 Marker 点击、场地名称/地址/精度/来源，列表定位与实际 map centre，Hibiscus 两 Clubs 单 Marker、Popup Club 选择、Escape 焦点归还，两个未定位场地仍在列表且没有定位按钮，搜索/清除、桌面/移动端弹窗边界、无横向溢出及原两个校园点未损坏。

本地证据（均在 ignored output）：

- `output/geocoding/qa/final-report.md`、`final-audit-results.json`：独立 QA 及精确被测 hashes。
- `output/geocoding/real-pipeline.json`、`offline-pipeline.json`、`v2-tests.log`、`popup-tests.log`、`typescript.log`、`lint.log`、`build.log`。
- `output/geocoding/uat-final.log`、`capture-final.log`、`browser-close.log`：实际交互/截图/关闭返回。
- `output/playwright/swm-geocoding/1440-Hibiscus.png`、`390-Stretton.png`：Main 已查看的关键截图。
- `output/geocoding/tested-version.json`：HEAD 与最终实现/产物 SHA-256。截图辅助脚本曾在截图后读取 Node 中不存在的 window 导致返回错误；已修正并取得成功 capture-final 返回，不属于应用 Console Error。

## E. Git / Boundaries

没有 Commit、Push、Deploy 或 Cloudflare project；没有使用付费 API、Google 坐标或儿童私人资料。只改 V2 工作区。没有切换、修改或读取 V1 Worktree/备份；HEAD、branch 和基线保持不变。下载仅小型公开页面/查询，Collector 单响应上限 10 MB；未触及 250 MB 下载/1 GB 解压边界。raw/cache/本地工具与截图继续 ignored。

修改/新增文件（本报告也包含在交付中）：

```text
 M data/v2/README.md
 M public/data/v2/pilot.json
 M public/data/v2/review.json
 M public/data/v2/summary.json
 M public/data/v2/venues.geojson
 M scripts/v2/run_pipeline.py
 M src/App.tsx
 M src/ClubMap.tsx
 M src/pilot.ts
 M src/providerPopup.ts
 M tests/v2/test_pipeline.py
?? data/v2/evidence/geocoding-verifications.json
?? scripts/v2/geocoding.py
?? tests/v2/test_geocoding.py
?? docs/SWM-GEOCODING-COVERAGE-RESULT.md
```

完成本轮后停止，等待 Owner 验收；不自动调查其他 Association 或部署。
