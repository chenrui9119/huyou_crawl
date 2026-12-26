# -*- coding: utf-8 -*-
"""小红书扫码登录：生成二维码 -> 用户扫码 -> 轮询 -> 写 cookies/xhs.txt
用法: python xhs_qr_login.py  （二维码保存在 data/xhs_login_qr.png）
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "repos", "Spider_XHS"))
os.chdir(ROOT)

import qrcode  # noqa: E402
from apis.xhs_pc_login_apis import XHSLoginApi  # noqa: E402

PROXIES = {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}
QR_PATH = os.path.join(ROOT, "data", "xhs_login_qr.png")


def seed_cookies():
    """从旧 cookie 文件取设备级 cookie（a1/webId/gid 等）做种子。"""
    seed = {}
    try:
        with open(os.path.join(ROOT, "cookies", "xhs.txt")) as f:
            for part in f.read().strip().split(";"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    seed[k.strip()] = v.strip()
    except OSError:
        pass
    return {k: v for k, v in seed.items() if k in ("a1", "webId", "gid", "xsecappid")}


def main():
    api = XHSLoginApi(proxies=PROXIES)
    for attempt in range(1, 4):
        cookies = seed_cookies()
        ok, msg, data = api.generate_qrcode(cookies)
        if not ok:
            print(f"[attempt {attempt}] generate failed: {msg}")
            time.sleep(3)
            continue
        img = qrcode.make(data["qr_url"])
        img.save(QR_PATH)
        print(f"[attempt {attempt}] QR saved: {QR_PATH}")
        print(f"QR URL: {data['qr_url']}", flush=True)

        success = False
        for _ in range(75):  # 最多等 5 分钟
            time.sleep(4)
            ok2, msg2, cookies = api.check_qrcode_status(
                data["qr_id"], data["code"], cookies)
            print("poll:", msg2, flush=True)
            if ok2:
                success = True
                break
            if "过期" in msg2:
                break
        if success:
            header = "; ".join(f"{k}={v}" for k, v in cookies.items() if v)
            directory = os.path.join(ROOT, "cookies")
            os.makedirs(directory, mode=0o700, exist_ok=True)
            with open(os.path.join(directory, "xhs.txt"), "w",
                      opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                if hasattr(os, "fchmod"):
                    os.fchmod(f.fileno(), 0o600)
                f.write(header)
            print("LOGIN SUCCESS. cookie names:",
                  sorted(k for k, v in cookies.items() if v))
            return 0
        print(f"[attempt {attempt}] not logged in, regenerating...")
    print("LOGIN FAILED after 3 attempts")
    return 1


if __name__ == "__main__":
    sys.exit(main())