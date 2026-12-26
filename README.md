# huyou_crawl

搜狐「狐友」（hy.sns.sohu.com）校园圈子爬虫：全量采集圈子帖子、评论与楼中楼回复。

狐友是搜狐旗下的校园/兴趣社区，很多高校学生在上面发日常、求助、二手、吐槽，
是校园舆情监测的重要信源。本工具面向无官方 API 的现状，直连 Web 端内部 JSON 接口。

## 原理

- 狐友没有官方开放 API，Web 端（Nuxt 3 SPA）直调内部网关 `cs-ol.sns.sohu.com`；
- 请求需签名：query 排序拼接 + app_key 取 MD5 得 `sig`。签名/会话层 vendored 自
  [fishOfOUC/huyou-mcp](https://github.com/fishOfOUC/huyou-mcp)（MIT），
  该层逆向自狐友前端 bundle，见 `collect/huyou_lib/`；
- 读接口匿名即可用；带登录 cookie 更稳（可见内容略多）。

## 使用

```bash
pip install httpx

# 采集某个学校的圈子（--days 指定时间窗，0=全量到圈子里最早一帖）
python collect/collect_huyou.py --circle 学校名 --days 7

# 常用参数
#   --circle-id <id>        直接指定圈子 id（跳过搜索）
#   --days N                只采最近 N 天（默认 0=全量）
#   --no-comments           只采帖子不采评论
#   --comment-max-pages N   每帖评论最多翻几页（每页 20 条，默认 5）
#   --reply-max-pages N     楼中楼每条回复最多翻几页（默认 3）
#   --workers N             评论阶段并发数（默认 3）
#   --sleep S               帖子翻页请求间隔秒数（默认 1.0）
```

产出（默认在 `data/`）：

| 文件 | 内容 |
| --- | --- |
| `huyou_raw.json` | 全量结构化：圈子信息 + 帖子 + 每帖评论 |
| `huyou_items.csv` | 帖子表：时间/作者/正文/图片数/评论数/转发数/链接 |
| `huyou_comments.csv` | 评论表：楼中楼以 `parent_id` 关联主楼评论 |

cookie 放 `cookies/huyou.json`，JSON dict 格式：

```json
{"pchytk": "...", "hyuid": "...", "pchypp": "...", "gidinf": "..."}
```

从已登录的 Chrome 系浏览器导出（DevTools → Application → Cookies，或 CDP
`Storage.getCookies` 后过滤 `pchytk / hyuid / pchypp / gidinf` 四个键）。
`pchytk` 过期后在浏览器重新登录再导出即可；没有 cookie 也能匿名读。

## 其他平台采集（可选扩展）

`collect/` 下另有微博 / 抖音 / 小红书的搜索采集脚本与 `digest.py` 汇总脚本。
各自脚本顶部的关键词常量默认是占位的 `XX大学`，请通过环境变量 YUQING_KEYWORDS 传入目标词。

## 目录结构

```
collect/
  collect_huyou.py    狐友圈子采集（帖子+评论+楼中楼）
  huyou_lib/          狐友签名/会话层（vendored, MIT）
  collect_weibo*.py   微博搜索采集（可选）
  collect_douyin.py   抖音采集壳（可选，引擎见 repos/DouYin_Spider）
  collect_xhs.py      小红书采集壳（可选，引擎见 repos/Spider_XHS）
  digest.py           多平台汇总生成 digest.md（可选）
repos/                第三方爬虫引擎与参考项目（vendored，许可见下）
  DouYin_Spider/      抖音引擎（collect_douyin.py 的运行时依赖）
  Spider_XHS/         小红书引擎（collect_xhs.py 的运行时依赖）
  weibo-crawler/      微博爬虫（仅参考，本仓库代码未引用）
gh/                   上述项目上游 README 快照（离线备查，纯文档）
cookies/              登录态（不入库）
data/                 采集产出
```

## 许可

自研部分（`collect/` 各脚本及本仓库文档）以 GPL-3.0 发布（见 `LICENSE`，
Copyright (c) 2026 chenrui9119）。

以下第三方内容版权归原作者，不适用本仓库许可：

- `repos/DouYin_Spider`、`repos/Spider_XHS`（cv-cat）：抖音/小红书采集脚本的
  运行时依赖；上游均未见 LICENSE 文件（Spider_XHS 上游 README 标注 MIT）；
- `repos/weibo-crawler`（dataabc）：仅参考，本仓库代码未引用；上游未见 LICENSE 文件；
- `collect/huyou_lib/`：衍生自 fishOfOUC/huyou-mcp（MIT © 2026 fishOfOUC），
  MIT 代码可并入 GPL 作品，原版权声明保留；
- `gh/`：上述项目上游 README 快照，纯离线备查。

接口协议参考资料：[XxxGBRCxxX/haut-protocol](https://github.com/XxxGBRCxxX/haut-protocol)。

## 声明

本项目为独立的开源项目，仅供技术研究与学习使用，与搜狐及其关联公司不存在附属、关联、合资或背书关系。「狐友」为搜狐旗下产品品牌，其名称与标识归搜狐所有；本项目对其的使用仅为指示性使用（指代被采集的平台与数据来源），不表示搜狐对本项目或其成果的认可、赞助或推荐。文中提及的其他商标归各自权利人所有。

## 私有配置

- 使用环境变量 `YUQING_KEYWORDS` 指定逗号分隔的搜索词，避免将实际关键词写入源码。
- 人物消歧默认关闭。可通过 `YUQING_PERSON_FILE` 指定仓库外的 JSON 文件，或使用已忽略的 `collect/person_keywords.json`。示例为 `{"monitor":["示例人物"],"corroboration":["示例机构"]}`。
- 候选笔记 ID 放在 `data/xhs_ids.json`，格式为 JSON 字符串数组。可通过 `YUQING_XHS_IDS_FILE` 指定其他路径。
- Cookie 备份含登录状态，请限制访问并及时清理。

## 狐友与微博桌面版的采集窗口

两个脚本按北京时间筛选帖子，包含起点，不包含终点。狐友不指定时间参数时默认全量，微博默认 7 天。狐友传入 `--days 7` 后，两者默认均以最近一次早上 08:00 为终点，向前取整整七天。当天 08:00 前执行会取昨天 08:00。其他天数默认滚动到运行时刻。

在同一个终端内可用以下任意一组参数运行两条命令。每次只选一行 `window` 赋值，适用于 Bash 和 Zsh。

```bash
# 固定区间，适合补跑或跨截点分批执行
window=(--start "2026-01-01 08:00" --end "2026-01-08 08:00")
# 或固定每日截点
# window=(--days 7 --cutoff 18:30)
# 或最近 36 小时，终点为各脚本启动时刻
# window=(--days 1.5 --end now)

python collect/collect_huyou.py --circle 学校名 "${window[@]}"
python collect/collect_weibo2.py "${window[@]}"
```

- 自动任务可共享 `YUQING_DAYS`、`YUQING_CUTOFF`、`YUQING_START`、`YUQING_END`。例如设置 `export YUQING_CUTOFF=09:30` 后再运行两个脚本。自定义区间时去掉原命令里的 `--days 7`，显式 `--days` 会覆盖环境中的起点和天数。
- `--start` 和 `--days` 互斥。指定终点后忽略每日截点。仅指定起点时终点默认为当前时间。只写日期表示当天零点。狐友 `--days 0` 保留全量模式。
- 时间不明的帖子在限定窗口时跳过并计数。微博先按日期搜索，再按卡片时间筛选，仍受搜索页数限制。时间范围只约束帖子，不单独筛选评论。其他平台的窗口不变。

## 小红书候选笔记

`fetch_xhs_dig.py` 默认使用 `data/xhs_raw.json`，文件缺失或列表为空时尝试本地 `data/xhs_raw_am.json`。也可用 `YUQING_XHS_RAW_FILE` 指定单一快照。候选 ID 与快照零匹配时保留原结果。旧快照中的登录相关信息可能已经失效。

## 小红书质量检查

运行 `python collect/collect_xhs.py --days 7 --cutoff 08:00`。搜索来源只覆盖平台最近一周，自定义窗口仅在本地过滤，不能补齐更早的历史。无发布时间的候选保留并标为 `unknown`，不可算作本期已确认帖子。`--comment-top 0` 可关闭评论，默认最多选 15 篇，每篇仅取首屏。评论数相同的非空样本在本机 SQLite 中最多复用 24 小时。

每次先检查 `data/xhs_quality.json` 的 started、start、end 和 status。只有本轮 `ok` 才读取 `xhs_raw.json`。登录失效、平台限制、响应异常或零候选返回 2，保留旧快照。部分结果另存 `xhs_partial.json`，仅在本轮 partial 时供核查。不要自动循环重试。其他平台请独立运行，避免用 `&&` 串联。旧快照与原始 JSON 含敏感字段，请勿公开。

离线回归测试使用 `python -m unittest discover -s tests`，需要安装各采集器的运行依赖。
