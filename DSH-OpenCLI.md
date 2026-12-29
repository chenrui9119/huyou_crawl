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
