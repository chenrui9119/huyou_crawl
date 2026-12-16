#!/usr/bin/env python3
"""确保 360Chrome 以 CDP(9222) 调试模式运行，供每周任务在刷新 cookie 前调用。

逻辑：
- 9222 已可访问        → 什么都不做
- 360Chrome 在运行但没开调试端口 → 重启它并带上 --remote-debugging-port=9222
- 360Chrome 没在运行    → 直接以调试模式启动
登录态保存在浏览器用户数据目录里，重启/冷启动都不丢；只有平台风控强制
重登时才需要人工在浏览器里登一次。
"""
from __future__ import annotations

import subprocess
import sys
import time
import urllib.request

CDP_URL = "http://127.0.0.1:9222/json/version"
APP = "/Applications/360Chrome.app"
PROC_PAT = "360Chrome.app/Contents/MacOS/360Chrome"


def cdp_ok(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(CDP_URL, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def proc_running() -> bool:
    r = subprocess.run(["pgrep", "-f", PROC_PAT], capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


def wait_cdp(seconds: float = 30.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < seconds:
        if cdp_ok():
            return True
        time.sleep(1.5)
    return False


def main() -> int:
    if cdp_ok():
        print("[browser] CDP 已在运行（9222），无需处理")
        return 0

    if proc_running():
        print("[browser] 360Chrome 在运行但未开调试端口 → 重启以启用 CDP")
        subprocess.run(["pkill", "-f", PROC_PAT])
        time.sleep(2)
    else:
        print("[browser] 360Chrome 未运行 → 以调试模式启动")

    subprocess.run(["open", "-a", APP, "--args", "--remote-debugging-port=9222"])
    if wait_cdp():
        print("[browser] CDP 就绪 ✓")
        return 0
    print("[browser] 超时：9222 仍未就绪，请手动检查 360Chrome")
    return 1


if __name__ == "__main__":
    sys.exit(main())