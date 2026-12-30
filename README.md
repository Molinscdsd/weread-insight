# WeRead Insight · 微信读书年度阅读人格

一个 Agent Skill——Claude Code、Codex、DeepSeek harness、WorkBuddy 或任何能读文件、跑命令的 Agent 都能用。读取你微信读书里的阅读统计、划线与想法，先给你的阅读人格起个名字，再用你自己的笔记一条条证明它——最后生成一份可滚动阅读的互动式单文件 HTML 年报。

不是数据仪表盘。是「这一年，你是一个什么样的读者」的答案。

---

## 它长什么样

生成的 HTML 按七个板块展开，数据与证据收进可展开的附录：

| 板块 | 内容 |
|---|---|
| 01 人格揭晓 | 深色开场，主标签逐字浮现 + 一句金句，例：「古典现实派 —— 一边想通透，一边不肯天真」 |
| 02 阅读性格形成 | 先猜谜（真关键词混入干扰词干扰项），再亮关键词卡，点开即是支撑它的真实笔记 |
| 03 思想地图 | 主题为节点、跨书联系为连线的 SVG 网络，滚动描画，点节点看证据 |
| 04 矛盾碰撞 | 你两股相反的观点左右滑入、火花交汇；下方还有「书与书的辩论」：两本立场对立的书，你站哪边 |
| 05 时间漂移 | 人格迁移带（去年 → 今年）+ 带证据的时间线，滚动画出进度线 |
| 06 语言指纹 | 从你自己写下的话里统计：高频词、口头禅（附出现次数）、句式习惯、最像你 / 最不像你的一条表达 |
| 07 写给未来的自己 | 一句话总结、一条没走的路、盲区提醒 + 三款式「年度阅读人格卡」可下载 PNG |

**附录（可展开）**：阅读数据全景（数字滚动、按年小多图的月度柱状图、沉默与喧哗双向对冲图、阅读足迹完成率环图、年度排行与分类横向条形图）、叙事分析、观点与证据（含反证与单点观察提示）、最代表你的十段话、方法 / 口径对照 / 局限。

所有引用都不是 AI 转述——`analysis.json` 只写 `evidence_id`，原文由生成器从采集数据中回填，不存在编造引文。

## 分析怎么做的

普通总结会说「你读了很多哲学书，所以更注重内心修养」——换个人也成立。这个 Skill 强制两遍法：

1. **先挖素材**：划线多但一句没写的书、写得最多的书、立场对立的书对、反复出现的口头禅、最典型和最意外的表达、相反的观点……全部带证据编号。
2. **再写结论**：基于素材命名阅读人格、写矛盾、写语言指纹、写未来信。

每条判断都要能落回原始笔记，并有反证检查：只有一个时间点的表达只标「单点观察」，不包装成「转变」。

## 安装

需要：一个能执行命令的 Agent（Claude Code / Codex / DeepSeek harness / WorkBuddy 等），加上 Python 3.10+（只依赖标准库，零第三方依赖，没有 Claude 专属工具依赖，不需要 MCP）。

这个 Skill 就是一组纯文件：`SKILL.md`（指令）+ `scripts/`（只用标准库的 Python）。任何能读文件、跑 `python` 的 Agent 都能执行。

**Claude Code**：把整个 `weread-insight` 文件夹复制到以下任一位置，重启后输入 `/weread-insight`：

- Windows 用户级：`%USERPROFILE%\.claude\skills\weread-insight\`
- macOS/Linux 用户级：`~/.claude/skills/weread-insight/`
- 项目级：项目内 `.claude/skills/weread-insight/`

**其他 Agent（Codex / DeepSeek harness / WorkBuddy 等）**：把文件夹放在任意位置，按各自的 skills / 指令目录约定接入；或者用最通用的方式——直接对 Agent 说：

```text
读 weread-insight/SKILL.md，按里面的流程生成我的微信读书年度阅读人格报告
```

Agent 读完 SKILL.md 后按同样流程走：跑 `scripts/collect_weread.py` 采集 → 自己完成思想分析写 `analysis.json` → 跑 `scripts/build_report.py` 生成 HTML。

## 配置微信读书 API Key

1. 打开官方页面：https://weread.qq.com/r/weread-skills
2. 获取个人 Agent API Key。
3. 在本机设置环境变量 `WEREAD_API_KEY`（不要把 Key 发到聊天里）。

Windows PowerShell（当前终端）：

```powershell
$env:WEREAD_API_KEY="wrk-你的密钥"
```

Windows PowerShell（长期配置）：

```powershell
[Environment]::SetEnvironmentVariable("WEREAD_API_KEY","wrk-你的密钥","User")
```

macOS / Linux：

```bash
export WEREAD_API_KEY="wrk-你的密钥"
```

长期配置后重新打开终端（和你的 Agent）。

## 运行

```text
/weread-insight
```

不需要先指定年份：Skill 会自动探测最近五年、选出可分析的年份区间（单年、两年或三年）、采集接口允许访问的数据、完成分析，并在当前目录生成 `微信读书_年度阅读人格_YYYY-YYYY.html`——一个**自包含的单文件 HTML**（CSS / JS / SVG / 封面图全部内嵌，无 CDN、无外链，断网可看）。

- 书籍封面会以 base64 内嵌：优先覆盖页面上会显示封面的书（年度排行 → 喧哗区 → 沉默区 → 无痕之书），默认最多 40 本、总量约 900KB 封顶（`--max-covers` 可调）；采集不到封面的书用自动配色的生成式封面兜底。
- 支持 `prefers-reduced-motion`，关掉动画也能完整阅读；无 JS 时内容仍可读。

## 数据边界

- 书签仅能取得数量，无法导出正文。
- 笔记本概览的 `reviewCount` 包含非书籍想法，逐本接口不保证能全部导出；报告里有「口径对照表」，概览统计与实际导出分开列，不混为一谈。
- 普通阅读内容 ID 可能包含公众号、云书等非标准电子书，无法识别的条目不会臆造书名。
- 未能获取的字段不补 0；当前年份自动标注「截至采集日期」。
- API Key 只从环境变量读取，不写入文件、日志或 HTML；采集数据放在系统临时目录，HTML 生成成功后即清理。

## 项目结构

```text
weread-insight/
├── SKILL.md                     # 技能主文档：Agent 执行流程与分析规则
├── references/
│   ├── analysis-schema.json     # analysis.json 的字段定义（人格/矛盾/语言指纹/未来信…）
│   └── api-contract.md          # 微信读书 Agent Gateway 接口契约（核对日期 2026-12-30）
├── scripts/
│   ├── collect_weread.py        # 只读采集器：年度统计 / 笔记本 / 划线 / 想法 / 封面
│   └── build_report.py          # 互动式 HTML 生成器（模板 + 交互 + 图表全部内嵌）
└── tests/test_smoke.py          # 合成数据冒烟测试（不访问个人账号和网络）
```

## 本地测试

```bash
python -m unittest discover -s tests -v
python -m py_compile scripts/collect_weread.py scripts/build_report.py
```

## License

MIT
