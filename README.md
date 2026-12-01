# 钢桥伸缩缝磨耗估计

岭川市政桥务巡检组的纯后端工作流。根据过车计数、伸缩量、积水小时和上次换缝日龄估计巡检间隔内的磨耗量。交接样点预测、树林离散度和需人工量尺的优先列表。

## 本机启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18240/healthz
curl --fail http://127.0.0.1:18240/api/workflow
```

直接访问 API 使用端口 19240，通过网关使用 18240，PostgreSQL 映射至 17740。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `bridge-joint-w18.csv` 的合成观测及三种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-bridge-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、登记与改期封桥安排、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、激活已获批模型、签发/暂缓封桥安排、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要、桥/时段台账和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/joint-surveys` 定位 `bridge-joint-w18.csv`。自有批次通过 `POST /api/joint-surveys` 以名称和 JSON 行导入。CSV 文件通过 `POST /api/joint-surveys/csv?name=<文件名>` 上传，请求类型为 `text/csv`。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。通过 `GET /api/runs/{id}/triage` 分页取得待复核项。
5. 审核员检查 随机森林回归 指标 `holdout_mae`。门槛为 ≤ 2.5，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18240/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-bridge-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 封桥检修安排签发

封桥检修前，绕行车流按「绕行桥 × 巡检时段」评估：把**已签发**与**拟签发**安排在该时段的新增车轴叠加到平日基准车流，再用当前**已获批模型**（一个已通过审核的成功运行）逐时段估计桥缝磨耗。所有时段均不超过该桥磨耗限值，整份安排才签发；任一桥时段叠加后超限，则整份暂缓。

1. 演示种子自动建立两座绕行桥（含各自三个巡检时段、基准车流与磨耗限值），并激活一个已审核运行作为已获批模型。台账通过 `GET /api/bridges` 与 `GET /api/bridges/slots` 只读查询。
2. 审核员通过 `POST /api/approved-models/activations` 切换已获批模型；只有 `succeeded` 且已 `approve` 的运行可激活，同一时刻仅一个生效。
3. 分析员通过 `POST /api/closure-plans`（需 `Idempotency-Key`）按槽位登记新增车轴，安排进入 `draft`。
4. 审核员调用 `POST /api/closure-plans/{id}/issue` 签发：
   - 每个槽位同时计算**单独**（仅本安排）与**叠加**（含所有已签发安排）两组总车轴与磨耗；
   - 单独即超限直接拒绝（422）；单独达标、叠加超限则安排置为 `deferred`，决策快照记录超限槽位与贡献安排编号；
   - 全部达标才置为 `issued`，取得单调签发序号 `signed_seq`。
5. 并发签发由事务级咨询锁串行化：后签安排一定能看到先签安排的车轴贡献，因此「单独都达标、叠加超限」时后签者暂缓。
6. 暂缓或草稿安排可通过 `POST /api/closure-plans/{id}/reschedule` 改期（替换槽位安排，已签发安排锁定不可改），再重新 `issue` 重算。
7. 重试不重复计轴：只有 `issued` 安排的车轴参与叠加；对已签发安排重复 `issue` 直接返回签发当时冻结的结论，不再次计轴、不增加序号。
8. 交接下载 `GET /api/closure-plans/{id}/handoff` 与 `handoff.csv` 只读取签发瞬间冻结的决策依据（模型身份、数据集 SHA-256、参数、各槽位特征向量、单独/叠加车轴与预测磨耗、贡献安排），之后不再重算。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `axles` | 100–50000 |
| `travel_mm` | 0–60 |
| `wet_hours` | 0–300 |
| `age_days` | 1–2500 |
| `wear_mm` | 0–35 |

调优字段为 `trees`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛和样本。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发可在宿主机运行 Python 3.11。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
