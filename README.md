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
各自脚本顶部的关键词常量默认是占位的 `XX大学`，使用前改成你的目标词。

## 目录结构

```
collect/
  collect_huyou.py    狐友圈子采集（帖子+评论+楼中楼）
  huyou_lib/          狐友签名/会话层（vendored, MIT）
  collect_weibo*.py   微博搜索采集（可选）
  collect_douyin.py   抖音采集（可选）
  collect_xhs.py      小红书采集（可选）
  digest.py           多平台汇总生成 digest.md（可选）
cookies/              登录态（不入库）
data/                 采集产出
```

## 许可

仓库整体以 GPL-3.0 发布（见 `LICENSE`，Copyright (c) 2026 Chen Rui）。
`huyou_lib` 衍生自 fishOfOUC/huyou-mcp（MIT © 2026 fishOfOUC）——MIT 代码可并入
GPL 作品，原版权声明保留；接口协议参考资料：[XxxGBRCxxX/haut-protocol](https://github.com/XxxGBRCxxX/haut-protocol)。

`repos/` 下为参考用的第三方项目（cv-cat/Douyin_Spider、cv-cat/Spider_XHS、
dataabc/weibo-crawler），版权归原作者：Spider_XHS 上游 README 标注 MIT，
另两个上游未见明确 LICENSE 文件，仅作本地运行参考。
