# dsh 交接｜小红书周报筛选与采集

2026 年 12 月 29 日 · 在 yuqing 根目录执行。新增入口为 collect/xhs_week.py 的 --opencli，仍可去掉该选项，沿用手动打开搜索页并选“一周内”的流程。未改定时任务、付费接口、正式快照或其他平台。

## 本机运行

使用已正常登录小红书、在本机 127.0.0.1:9222 提供调试连接的浏览器。不要将端口对外开放。遇到登录、权限或安全验证提示时暂停，在官方页面处理。每次跑一个关键词，按需替换下方示例词。

```bash
.venv/bin/python collect/xhs_week.py --opencli --keyword 示例大学食堂 --days 7 --end now --rounds 0 --top 0
```

上面只查首屏。正常周报改用本期北京时间起止点，例如下列跨年周。网页只提供运行时的滚动一周，延后运行会漏掉窗口开头，不能据此还原历史全量。

```bash
.venv/bin/python collect/xhs_week.py --opencli --keyword 示例大学 --start '2026-12-27 12:00' --end '2027-01-03 12:00' --rounds 60 --top 3 --min-likes 100
```

OpenCLI 在专用标签页选择“最新”和“一周内”。命令请求 12 条用于准备页面，周报程序再按标签页 ID 复核发布时间分组、读取页面并滚动，最终数量不受 12 条限制。退出时关闭本次标签。详情仍走原浏览器抽样，仅选标题含关键词、时间确认且达到点赞门槛的笔记，评论最多取 30 条文本。未接入 OpenCLI 的独立评论命令。

## 验收与故障处理

查 data/weekly_review/ 本次时间戳目录的 review.json。核对 quality.keyword、source=opencli_browser、起止时间、status、stop 和 confirmed。退出码 2 需读报告。partial 表示覆盖不全，首屏测试通常为 limit。failed 时查 stage，opencli_search 查安装和浏览器，filter 查页面标题与“一周内”选中状态。不要将失败写为零舆情，不自动转付费。按笔记 ID 跨词去重，只纳入 time_status=confirmed 且人工核实相关的内容。unknown 尤其是周日中午附近须另核。OpenCLI 的 published_at 由 ID 估算，不作正式时间依据。

原版 2.2.0 在部分布局对 SVG 图标调用 click()，导致筛选面板打不开。食堂关键词单测最新、单测一周内及组合均复现。补丁仅在 SVG 缺少 click 方法时派发冒泡点击事件。修复后食堂、宿舍组合筛选分别返回 12 条，页面两项均选中。集成首屏测试食堂得到 27 条时间确认笔记，未测试完整周覆盖。

## 新机器安装或重装

Node.js 至少 20.18.1，本机测试为 22.22.1。使用项目虚拟环境及原有 websocket-client 依赖。npm ci 会重建工具子目录的 node_modules。

```bash
(cd tools/opencli && npm ci --ignore-scripts --no-audit --no-fund)
.venv/bin/python tools/opencli/patch.py
.venv/bin/python -m unittest discover -s tests -p 'test_xhs*.py'
```

每次重装后重跑补丁。脚本可重复执行，校验上游文件 SHA-256，版本变化时停止。升级前先核查上游是否已修复，再复测上述两词和原手动入口。不要提交浏览器状态、带令牌的链接或原始采集数据。

## 小红书每日历史与周汇总

在 data/xhs_history/keywords.json 放本机关键词 JSON 数组。运行
`.venv/bin/python collect/xhs_daily.py`，按北京时间最近一个 08:00 截点采集此前 24 小时。
使用本机已登录、调试连接可用的浏览器，不强制重启。每词最多滚动 30 轮，详情抽样沿用原门槛。
同一天同一关键词已有尝试时跳过，登录或验证异常暂停。手工补采可用上面的 xhs_week.py 命令指定原 24 小时窗口。
完整和部分样本均入库，失败只留状态。保留各次 review.json。旧的一周搜索、专题 API 任务不混入每日历史。

周报取上周日 08:00 至本周日 08:00，含起点不含终点。运行
`.venv/bin/python collect/xhs_history.py` 重算最近已结束的周期，或传 `--end YYYY-MM-DD` 指定周日。
输出 data/xhs_history/weekly/周日日期/summary.json 和 summary.md。每日任务也更新本周预览。
按笔记 ID 合并跨日跨词命中，保留关键词与最后一次点赞数。相对时间按采集时刻重判周窗口。
items 只代表周内时间确认，写正式周报前仍需核实相关性。pending 不计入。
检查 checks 中每天每词状态，退出码 2 表示有缺口或没有可确认的完整结果。
本机调度由用户级 launchd 运行，按 Mac 当地时间每日 08:15、周日 09:00。

## 双来源离线评估

`collect/xhs_api.py` 仅回放本机已有的 `data/xhs_api/*/result.json`。例如
`.venv/bin/python collect/xhs_api.py --replay-day 2026-12-31` 以当日 08:00 为终点，
用原观察时刻重判时间并跨关键词比较 ID，输出 `data/xhs_history/replay/2026-12-31/comparison.json`。
只在临时 SQLite 中合并，禁止把离线候选增量当作完整覆盖率。日报主通道只看 opencli_browser。
旧历史库打开时将事务迁移，旧记录归为主通道，运行和样本主键包含 source。升级前备份数据库。

`xhs_week.py` 的人工入口和 OpenCLI 共用本机文件锁及 `data/xhs_history/access.json`。
按北京时间每天最多两次关键词任务，每词一次，不是 HTTP 请求计数。补充通道没有联网入口。
退出码 3 表示停采、互斥或达到上限。登录、限制、异常中断等情况保持停采，跨日不自动解除。
仅在用户核实并明确同意恢复后使用 `.venv/bin/python collect/xhs_guard.py --acknowledge-after-review`，
只解除停采标记，保留当天次数。该锁不能约束其他机器、外部程序和独立旧脚本。
