"""远黛的 HTTP 外壳（FastAPI 路由），按领域分文件。

为什么要分（2026-12-05 审查）：`server.py` 长到 6,136 行，`create_app()` 一个函数 3,165 行、
172 条路由全在里面，改动一处要先读整份，谁都不敢动。这里开始按领域往外搬。

规则（`tests/test_architecture.py` 会查）：

1. 这里只放"HTTP 外壳"：收参数、校验、调 `AppState` 上的东西、拼返回值。
   业务逻辑留在 `agent.py` / `memory.py` / `tasks.py` 这些真正的模块里，别搬进来。
2. **不许 import `yuandai.server`**（会循环）。需要的公共小工具放 `api/common.py`。
   要 `AppState` 就由 `build(st)` 传进来，不自己去建。
3. 一个文件最多 400 行；`server.py` 只留组装（lifespan、中间件、`include_router`）。
4. 搬路由时行为必须一模一样：路径、方法、参数、返回字段都不改，
   所以 `tests/test_architecture.py` 里存了一份路由清单快照，少一条、改一条都会红。
"""
