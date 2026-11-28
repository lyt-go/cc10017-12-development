"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, review

# review 里的固定路径（如 /in_situ_test/comparables）必须先于通用 /{module} 注册。
ROUTERS = [review, resource]
