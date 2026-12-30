---
name: weread-insight
description: 自动采集微信读书个人阅读统计、书籍划线和个人想法，识别合适的年度区间，提炼有证据的阅读人格与思想演变分析，并生成互动式单文件 HTML 年度阅读人格档案。用户要求微信读书年度报告、阅读复盘、读书笔记分析或思想变化研究时使用。
---

# WeRead Insight — 微信读书年度阅读人格档案

## 目标与输出约束

将微信读书的可访问数据转化为一份互动式、有深度、可追溯证据的个人年度阅读人格档案：先给出「阅读人格」结论，再用六大板块的滚动叙事和原始证据支撑它，数据与局限收进附录。默认自动运行，不先询问年份、书籍范围或展示偏好。最终只交付一个自包含 HTML 文件；不得额外生成 PDF、Excel、CSV 或 Markdown 报告。

本 Skill 只读访问微信读书。API Key 仅从 `WEREAD_API_KEY` 环境变量读取，不得要求用户把 Key 发在聊天里，不得写入文件、日志或 HTML。

## 重要接口规则

执行前必须阅读本目录中的 `references/api-contract.md`。当前核对的腾讯官方版本为 1.0.7；如官方仓库有更新，以官方文档为准。

- `upgrade_info` 是非阻塞通知。处理当前回包业务数据，不要暂停、重试或中断本次运行。
- 所有业务参数与 `api_name`、`skill_version` 平铺在 JSON 顶层。
- `/readdata/detail` 年度时长字段使用秒；以 `totalReadTime` 为总量口径。
- 年度普通内容 ID 可能包含电子书、公众号、云书；音频专辑 ID 必须单独处理。
- `/user/notebooks` 分页使用 `count + lastSort`；笔记数口径为 `reviewCount + noteCount + bookmarkCount`。
- `/book/bookmarklist` 只返回划线，不返回书签正文。
- `/review/list/mine` 使用小写参数 `bookid`，按 `hasMore + synckey` 分页。
- `reviewCount` 包含非书籍想法，而逐本 `/review/list/mine` 不能保证逐条导出所有非书籍想法。必须披露这个缺口。
- 401/403 立即停止并指导重新授权。瞬时网络错误最多重试 2 次。分页游标不前进时停止该分页并记录缺口。

## 执行流程

### 1. 检查环境

检查 Python 3 是否可用、`WEREAD_API_KEY` 是否存在。缺少 Key 时停止采集，提示用户前往 https://weread.qq.com/r/weread-skills 获取，并在本机设置环境变量。不要打印 Key。

### 2. 采集数据

在系统临时目录创建唯一工作目录，执行：

```bash
python3 "<本 Skill 目录>/scripts/collect_weread.py" --output-dir "<临时目录>/weread-insight"
```

Windows PowerShell：

```powershell
python "<本 Skill 目录>\scripts\collect_weread.py" --output-dir "$env:TEMP\weread-insight"
```

采集器会探测当前自然年及前四年，拉取年度阅读统计、全量有笔记书籍索引、每本有笔记书籍的可导出划线及个人想法/点评，并输出 `collection.json`、`manifest.json` 与分年批次 `analysis_batches/`。失败书目、游标问题和非标准内容 ID 会记入 manifest，不得把失败解释为 0。

确认当前年标注为“截至采集日期”。没有年度数据时，不生成虚构阅读统计；可以生成透明的“数据不足”档案。

### 3. 自动选择年份

以年度阅读统计和带时间戳的个人表达为依据：

- 默认选择最近两个有有效活动数据的年份；只有一年时生成单年画像。
- 如果最近三年连续活跃且每年个人表达不少于 20 条，可扩展为三年比较。
- 如果两个有效年份不连续，必须说明中间年份缺口，不要写成连续演变。
- 当前年份为不完整年度，必须标注“截至采集日期”。

采集器输出的 `selected_years` 是建议范围；如数据边界显示其中某年只有零星统计、缺乏表达，应收窄结论并在报告中说明。

### 4. 思想分析（由 Agent / 模型完成）

完整读取 `collection.json`、`manifest.json` 和所有选定年份对应的 `analysis_batches/*.json`。笔记量较大时逐批处理，先形成按年摘要与证据索引，再进行跨年综合；不要只抽样几条笔记就声称分析了全部数据。

**分析姿态。** 这份档案的读者只关心一件事：这说的是我吗？所以先读完全部个人表达，回答一个问题——这是一个什么样的读者——把它命名成一个「阅读人格」：主标签（4-6 字）+ 一句金句副标签 + 3-4 个关键词。人格必须从证据里长出来：每个关键词、每条矛盾、每句评价都要能落回 `evidence_id`，并引用具体书名和原话。**不合格的写法**：「你读了很多哲学书，所以你更注重内心修养」——这种换个人也成立的通用结论不要写。要主动去找换个人不成立的东西：

- 有反差的阅读行为：划线内容与自己的想法不一致、先质疑后认同、读完一本却几乎没留想法；
- 跨书重复出现的思维：同一句式、比喻或判断在多本书的笔记里反复出现；
- 看似矛盾的观点：不同时间的相反表达并存，呈现张力，不硬凑成成长故事；
- 特别有个人风格的表达：口吻独特的短句、自创的说法；
- 与所读内容不一致的个人表达：不认同作者、修正书里的结论。

**两遍法。** 不要一遍直接写分析。第一遍先做「素材清单」：从全部笔记里挖候选素材——划线多却一句没写的书、写得最多的书、立场对立的书对、反复出现的口头禅和句式、最典型和最意外的表达、疑似矛盾的表达——每条都带 `evidence_id`。清单可以先写在草稿里（不必进 `analysis.json`）。第二遍基于清单命名人格、写矛盾、写语言指纹、写未来信，确保每个判断都能指向清单里的证据。凭印象写出来的东西经不起「这说的是我吗」这一问。

严格区分：

- `highlight`：用户划线的书中原文，不代表用户认同。
- `thought_on_highlight`：用户针对某段划线写下的想法。
- `chapter_comment`：章节点评。
- `book_review`：整本书评。
- `personal_thought_or_comment`：其他个人表达，具体类型未知时不要强行细分。

重点分析：

1. 阅读画像与时间节奏；
2. 关注主题及主题之间的联系（`themes` + `theme_links`，供思想地图）；
3. 不同年份/季度的关注点迁移（`timeline`，供时间漂移）；
4. 观点如何形成、强化、修正或转变；
5. 长期反复出现的问题与思想连续性；
6. 跨书籍、跨领域的知识连接；
7. 阅读与现实行动之间有明确证据的联系；
8. 观点冲突、反证、未解决的问题（`contradictions`）；
9. 下一阶段值得继续追问的方向（`future_letter` + `next_questions`）。

证据规则：

- A 级：用户原创想法、质疑、判断、反思。
- B 级：划线原文、阅读行为和时间记录。
- C 级：书名、作者、分类和简介等背景材料。
- 将某观点描述为“发生变化”，至少需要两个不同时间的个人表达；只有单条证据时标注为“单点观察”。
- 必须检查反证。相反观点并存时呈现张力，不要硬凑成成长故事。
- 不能把读过写成读完、把划线写成认同、把阅读量写成成长证明。
- 不推断心理疾病、人格诊断或用户的政治/宗教/其他敏感身份。
- 不编造原文引用。`analysis.json` 中引用必须使用采集器给出的 `evidence_id`；HTML 生成器会从原始笔记数据中回填原文。
- `contradictions` 的左右两侧都必须引用用户自己的表达（A 级证据），不能拿书里的观点充当任一侧；`spark` 写出真正的张力或开放问题，不许和稀泥。
- `future_letter` 是推测性文字，措辞必须保留不确定性，不写成预言。
- 分析只基于实际导出的 `evidence_index`；`notebooks` 的概览统计（reviewCount / noteCount）只作口径披露，不当作分析依据。`limitations` 中必须写明导出条数与概览统计的差异。

字段要求：

- `personality.keywords`：3-4 个，每个带 `evidence_ids`；
- `personality.keyword_decoys`：3-4 个干扰词，看着像可能的关键词但其实不是（用于开场猜谜），要有迷惑性，不能与真实关键词重复；
- `voice_fingerprint`：语言指纹。**只从用户自己写下的表达里找，不能拿书里的词**。`top_words` 4-8 个高频词；`catchphrases` 2-4 条口头禅（原样摘取短语，配 `evidence_ids`）；`sentence_patterns` 1-3 条句式习惯；`metaphors` 0-2 个反复出现的比喻；
- `signature_quote`：`most_like_you`（最像你的一条：典型口吻+典型主题）与 `most_unexpected`（最不像你的一条：意外的表达），都带 `evidence_id` 和一句 `reason`；
- `themes`：4-7 个，`name` 简洁（2-6 字），它是思想地图的节点；`strength` 是分析判断，不是心理测量；
- `theme_links`：真实的跨书联系，`from`/`to` 必须与 `themes[].name` 完全一致；
- `contradictions`：1-3 组；
- `book_debates`：1-2 组书与书的辩论——两本立场对立的书，`book_a`/`book_b` 各写书名、立场和用户写在那本书下的 `evidence_ids`（A 级证据），`verdict` 说你站哪边（或两边都站了）；
- `silence_and_noise`：`silent_comment` 解读「划线多但一句没写」的书（同意？没想好？不值一说？），`loud_comment` 解读「写得最多」的书。具体书目由 HTML 生成器统计，你写解读；
- `evolution`：分析区间覆盖多个年度时必填——`per_year` 每年一个标签（如「较劲派」）加一句 `note`，`shift` 讲从哪到哪的迁移；
- `timeline`：4-8 个关键转折或阶段，带日期与证据；
- `quotes`：从全部个人表达中挑 8-10 条最有代表性的，各配一句解读；
- `claims`、`narrative_sections`、`next_questions`、`next_year_focus`、`limitations`：供附录与详细阅读。

将分析结果写入临时目录的 `analysis.json`，结构遵循 `references/analysis-schema.json`。必须包含 `personality`、`contradictions`、`future_letter`、`voice_fingerprint`、`signature_quote`，以及执行摘要、叙事分析、主题、时间线、观点主张及证据 ID、代表笔记、下一阶段问题和数据局限。

### 5. 生成 HTML

执行：

```bash
python3 "<本 Skill 目录>/scripts/build_report.py" --collection "<临时目录>/weread-insight/collection.json" --analysis "<临时目录>/weread-insight/analysis.json" --output "<当前项目目录>/微信读书_年度阅读人格_YYYY-YYYY.html"
```

单年报告使用 `微信读书_年度阅读人格_YYYY.html`。

HTML 要求：

- 单文件、自包含；CSS、JavaScript、SVG 均内嵌，不依赖 CDN、外部字体、远程图片或在线图表库。
- 互动式年度叙事，按顺序七大板块，数据与证据收进可展开的附录（生成器已内置以下全部渲染与交互，分析数据到位即可）：
  1. 人格揭晓（深色开场）：`personality.primary_label` 逐字浮现 + `tagline`；
  2. 阅读性格形成：开场猜谜（真实关键词混入 `keyword_decoys` 干扰词，选中后揭晓）+ `personality.summary` + 关键词卡（点击展开解释、真实笔记与「再抽一条证据」）；
  3. 思想地图：`themes` 为节点、`theme_links` 为连线（缺省时全连中心节点），进入视口描画，点击节点看描述与证据；
  4. 矛盾碰撞：`contradictions` 左右两栏从两侧滑入、火花粒子，中间显示 `spark`；下方「书与书的辩论」展示 `book_debates`；
  5. 时间漂移：`evolution` 人格迁移带（本年标签 → 次年标签 + shift）+ `timeline` 时间线，滚动进度线，附证据卡；
  6. 语言指纹：`voice_fingerprint`（高频词带出现次数、口头禅、句式、比喻）+ `signature_quote`（最像你 / 最不像你各一条）；
  7. 写给未来的自己：`future_letter` 三张卡 + 三款式年度人格分享卡（可下载 PNG）+ `next_questions`；
  - 附录（`<details>` 可展开）：最代表你的十段话、阅读数据全景（数字滚动、月度柱状图、沉默与喧哗、阅读足迹/完成率、排行与分类）、叙事分析、观点与证据（claims）、方法、口径对照与局限。
- 滚动驱动动画用 IntersectionObserver / scroll 事件实现，无第三方库；页面含章节圆点导航与阅读进度条；必须尊重 `prefers-reduced-motion`；桌面与手机自适应；无 JS 时内容仍可读。
- 月度图表只能根据年度接口返回数据绘制；字段缺失就显示“未提供”，不可补虚构 0 值。
- 重要结论必须展示可追溯的书名、日期、笔记类型与证据编号。
- 附录必须包含口径对照表：笔记本概览统计（reviewCount / noteCount）与实际导出条数分开列出并解释差异，不混为一谈。
- 不嵌入 API Key、账号凭证或完整原始数据库。

### 6. 验收与清理

检查 HTML 文件确实存在且非空；检查中文内容、自包含资源、人格与矛盾等新板块已渲染、证据 ID 匹配、当前年时间范围、附录口径对照与数据局限说明。检查 HTML 不包含 `WEREAD_API_KEY` 或 Key 值。

只有 HTML 成功生成且验收通过后，才删除临时目录中的原始笔记与中间数据。失败时保留临时目录以便排错，并告诉用户具体失败点。

最终只向用户提供 HTML 文件路径/链接和简短的数据覆盖说明。不得声称已覆盖接口无法导出的所有非书籍想法或书签正文。
