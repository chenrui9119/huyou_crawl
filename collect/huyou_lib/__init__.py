"""狐友（搜狐校园社区 hy.sns.sohu.com）读取层。

签名/会话层 vendored 自 fishOfOUC/huyou-mcp（MIT License, (c) 2026 fishOfOUC），
该层逆向自狐友 Web 前端 bundle；采集编排在 ../collect_huyou.py。
"""
from .api import HuyouAPI, Page, HuyouError
from .session import HuyouSession
from . import constants

__all__ = ["HuyouAPI", "Page", "HuyouError", "HuyouSession", "constants"]
