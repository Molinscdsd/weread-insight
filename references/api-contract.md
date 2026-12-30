# 微信读书 Agent Gateway 接口契约（核对日期：2026-12-30）

官方资料：
- https://github.com/Tencent/WeChatReading/blob/main/skills/SKILL.md
- https://github.com/Tencent/WeChatReading/blob/main/skills/readdata.md
- https://github.com/Tencent/WeChatReading/blob/main/skills/notes.md
- https://github.com/Tencent/WeChatReading/blob/main/skills/book.md
- https://github.com/Tencent/WeChatReading/blob/main/skills/album.md

## 通用规范

- `POST https://i.weread.qq.com/api/agent/gateway`
- `Authorization: Bearer $WEREAD_API_KEY`
- `Content-Type: application/json`
- 当前官方 Skill 版本：`1.0.7`
- JSON 顶层平铺 `api_name`、接口参数、`skill_version`；禁止 params 包裹。
- `upgrade_info` 是非阻塞通知：照常处理当前回包业务数据，不重试、不打断。
- 非 0 `errcode` 视为接口错误；401/403 为授权问题。

## 阅读统计 `/readdata/detail`

请求：`{"api_name":"/readdata/detail","mode":"annually","baseTime":<UTC秒时间戳>,"skill_version":"1.0.7"}`。

- `totalReadTime`、`readTimes`、`dailyReadTimes`、`dayAverageReadTime` 单位均为秒。
- 总时长主口径使用 `totalReadTime`，不要把 readTimes 的展示值累加替代它。
- `readDays` 是有效阅读天数，当前口径单日满 1 分钟。
- `shareInfo.hadReadingBookIds` 是读过的非有声专辑内容，可能含电子书、公众号、云书；不可把它们全部当成普通电子书。
- `shareInfo.finishReadingBookIds` 为读完的非有声专辑内容。
- 有声内容使用 `hadReadingAlbumIds` / `finishReadingAlbumIds`，ID 必须传给 `/album/info`，不可传给 `/book/info`。
- `readLongest` 最多展示 10 条，不是完整书目。
- 当前年须标注截至采集日期。

## 笔记本概览 `/user/notebooks`

- 请求参数 `count` 和 `lastSort`。
- 首次只传 count；有 `hasMore=1` 时，取本页 `books` 最后一项的 `sort` 作为下一页 lastSort。
- `reviewCount` 包含个人想法/点评、书评想法、书摘及非书籍想法；接口概览无法把这些拆分。
- `noteCount` 是划线数，不是单本书总笔记数。
- `bookmarkCount` 是书签数量；当前接口不提供书签正文。
- 统计总笔记数量时：reviewCount + noteCount + bookmarkCount，不能再次叠加点评数。

## 划线 `/book/bookmarklist`

请求 `bookId`。返回 `updated[]` 划线，常见字段 `bookmarkId`、`markText`、`createTime`、`chapterUid`、`range`。自动过滤书签(type=0)，仅返回划线(type=1)。

## 个人想法与点评 `/review/list/mine`

- 参数名是小写 `bookid`，另有 `count`、`synckey`。
- 返回 `reviews[]`，正文通常在 `reviews[].review.content`。
- `abstract`/`range` 是条件字段；对划线想法常有值，对章节点评、书评可能为空。
- `hasMore=1` 时使用响应的 `synckey` 继续；若游标不前进或无新增记录，停止并标记数据缺口。
- 该接口按单本书请求。`reviewCount` 中的非书籍个人想法未必能通过这条路径逐条导出。

## 书籍与有声专辑

- `/book/info` 使用 `bookId`，可能对公众号/云书等非标准 ID 失败；失败需记录，不能臆造书名。
- `/album/info` 使用 `albumId`；`albumInfoExtra.listenTime` 是用户对专辑累计收听秒数。
- `/book/readinfo` 可查单书逐日明细；当前收集器主要用年度 `dailyReadTimes`，避免为每个历史 ID 产生过量请求。

## 数据解释约束

- 划线不等于认同，读过不等于读完。
- 书签正文不可导出，不补造。
- 缺失字段不补 0。
- 用户原始笔记是证据，书籍简介只做背景，不可当作用户观点。
