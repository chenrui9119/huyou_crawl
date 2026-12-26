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
