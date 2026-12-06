# 取绘 · 少儿绘本流转图样对本换页

竹桥亲子阅读站维护两个印次的虚构绘本《风车洼的手套》。过去凭封面和页码补配，两个印次同名且内页近似，图样倒放时容易装反，补描照片和实物捐页也没有分账。服务接收流转册、印次图样采点、备选活页来源及人工朝向凭证，向借阅岗输出恢复投放的装页签收记录。全部图样为合成二值特征。

| 角色 | 工作 |
|---|---|
| operator | 登修补、备选页出处、图样采点与实际朝向 |
| admin | 维护参考采集，独立签放 |
| viewer | 查册版、修复案和已签凭证 |

1. 09:00 竹桥借包 `WIND-BAG-04` 第 2 页错装。
2. 09:05 查第一印 `WIND-P1` 的 24 位图样谱。
3. 09:10 录进活页 `LEAF-WRONG-2`，发现外观很近却是第二印。
4. 09:15 使用第一印合法留存的 `LEAF-DONOR-2`。
5. 09:18 采点发现方向需转 180°，更正后重扫页角。
6. 09:22 按右侧装订标记现场复核标题正向。
7. 09:26 主管独立签装页，列出来源、采点和朝向证据。
8. 09:30 借阅岗回读签收并登记案号，两个印次账目保持独立。

## 运行和 API

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

用 `docker compose port gateway 80` 查地址。访问 `GET /health` 和 `GET /openapi.json`。通过 `POST /auth/login` 提交 `username`、`password` 获取 Bearer Token。演示 `admin`、`operator`、`viewer` 的密码依次为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

查 `GET /picture-editions/WIND-P1` 和 `GET /circulating-copies`。用 `POST /binding-repairs` 开案，依次调用 `/binding-repairs/{code}/samples`、`/matching`、`/orientation`、`/release`。异步作业用 `GET /jobs/{id}`，案卷用 `GET /binding-repairs/{code}`。seed 含两个印次、流转册、参考图样及三种备选页。

## 借阅岗错页同类拆验

退回的 `WIND-BAG-04`（第一印 `WIND-P1`，竹桥亲子阅读包，第 2、5 页错装）牵出同印次已签册的批量拆验。新工作流把「签收采点相对应装图样的偏离位置」作为错例指纹：对每册每页的签收二值采点，用印次图谱学习到的逐位权重计算与应装页主谱的加权 Hamming 偏离，再以偏离位置集合重合、偏离向量余弦和错位采点图样相似度，与退回错册的偏离谱比对排序；每拆一本回填 `correct`/`wrong`，班内证据实时加权余下候选。退回错册本身、已有回填的已验册、本班已领册一律跳过；原签收照与采点只追加不改写。

种子在第一印下准备了 9 本签收册（`WIND-BAG-04/11/12/13/14/15/16/17/18`）：`WIND-BAG-11`、`WIND-BAG-13` 与锚点偏离位置（第 2、5 页）和错位图样完全一致，`WIND-BAG-17` 已在历史班 `SHIFT-PRIOR-001` 判错、`WIND-BAG-18` 判对；当班演示班 `SHIFT-TRIAGE-001` 名额两本、尚无领册。候选排序为 `WIND-BAG-11 → WIND-BAG-13 → WIND-BAG-16 → WIND-BAG-12 → WIND-BAG-15 → WIND-BAG-14`（同分按册号）。

| 接口 | 作用 |
|---|---|
| `POST /inspection-shifts` | 开拆验班，body 至少 `anchor_copy`（或 `anchor_repair`），`quota` 默认 2（每班共两本），可自带 `code` |
| `GET /inspection-shifts` / `GET /inspection-shifts/{code}` | 班次列表 / 班情（名额、领册、回填、排序、跳过清单） |
| `GET /inspection-shifts/{code}/ranking`（`/rankings`、`/candidates` 同义） | 全部同印次册的偏离比对排序与可解释分量 |
| `POST /inspection-shifts/{code}/claims` | **领册接口**：锁班行选当前最优可拆册；响应含 `copy_code`、`score`、`reason`（中文理由串）与 `reason_detail`（重合位置、分量、证据） |
| `POST /inspection-claims`（别名 `/inspection/claims`、`/book-inspections/claim`、`/triage/claims`、`/misbinding-triage/claims`） | 不带 `shift_code` 时按 `anchor_copy` 自动开新班 |
| `POST /inspection-claims/{id}/verdict`（别名 `/inspection/claims/{id}/verdict`、`/book-inspections/{id}/verdict`；班内路径 `/inspection-shifts/{code}/claims/{id}/verdict`） | 回填 `{"result":"correct\|wrong"}`（也接受 `verdict`/`correct`/`wrong` 等别名），返回班进度与下一名候选 |
| `GET /inspection-shifts/{code}/route-impact`（顶层 `/inspection-route-impact`、`/inspection/routes`、`/misbinding-routes`、`/borrowing-route-impact`） | 按借阅路线汇总错页波及册、状态、重合页位与确认错例 |
| `POST /circulating-copies`、`POST /copy-signoffs`、`POST /copy-signoff-points`（`/bulk`） | 建档流转册、原签收照与签收采点（已存在的原记录不覆盖） |
| `GET /inspection-copies?edition=WIND-P1`、`GET /inspection-candidates?shift_code=` | 册状态总览 / 候选排序 |

并发与重试约定：两岗同时提交时，所有领册事务先对班次行 `SELECT ... FOR UPDATE` 串行化，配合 `UNIQUE(shift_code, request_key)` 与 `UNIQUE(shift_code, copy_code)`，保证每班恰好发出 `quota` 本不同册、超领返回 409。重试必须带同一幂等键（body `idempotency_key`/`request_key`/`key` 或 `Idempotency-Key` 头）或同一 `station`/`post`/`desk` 岗标识：命中原领册时返回 200 且 `idempotent_replay=true`、同一 `claim_id`/`copy_code`，不重复占名额。写接口需 `operator` 或 `admin`，读接口任意已登录角色（`viewer` 只读）。

```sh
TOKEN=$(curl -s localhost:18625/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"operator","password":"operator-wangxu-demo"}' | jq -r .access_token)
curl -s localhost:18625/inspection-shifts/SHIFT-TRIAGE-001/ranking -H "Authorization: Bearer $TOKEN" | jq '.claimable[0]'
curl -s -X POST localhost:18625/inspection-shifts/SHIFT-TRIAGE-001/claims \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"station":"desk-1","idempotency_key":"shift-desk1-001"}' | jq '.copy_code,.reason'
curl -s -X POST localhost:18625/inspection-claims/1/verdict \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"result":"wrong","found_leaf_no":2}' | jq '.shift_progress'
curl -s localhost:18625/inspection-shifts/SHIFT-TRIAGE-001/route-impact -H "Authorization: Bearer $TOKEN" | jq '.summary'
```

| 技术 | 职责 |
|---|---|
| Python 3.12 / FastAPI | 册版、保留、修复与签放 |
| NumPy | 位可靠性训练和加权 Hamming |
| PostgreSQL | 册版、图样、来源和装页 |
| Redis / Nginx | 心跳、API 网关 |
| Compose | 五服务和健康检查 |

`.env.example` 保存三端口、数据库、JWT、种子配置。初次种子可设 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，关闭用 `SEED_DEMO=false`。本机在 `backend/` 安装 `requirements.txt` 后，设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，分别运行 `uvicorn main:app` 和 `python -m core.queue_worker`。

## 模型

逐位权重由同版不同页之间的出现均衡及同页对齐复刻的一致性决定，权重归一化。查询特征分别原向与反向，与同印次页比较加权 Hamming。绝对距离与第二名边界同时合格才进入候选；至少四页各两个复刻。模型 SHA-256 用于确保流程中新增图样记录不会绕过复验。签发另检源印次、工作坊授权、人工朝向、装订边、来源唯一耗用。

`backend/domain/` 含册版、流转、采集、算法及装页；`triage.py` / `triage_routes.py` / `triage_contracts.py` 实现借阅岗错页同类拆验的偏离谱排序、领册幂等配额、回填证据加权与路线波及。`backend/migrations/` 管领域存储。 `Fault`、`Source`、`Side` 见 `domain/contracts.py` 和迁移 010、020、030；拆验班、签收照、签收采点、领册与回填见迁移 040。MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                        FastAPI 应用、业务处理和后台任务
│   ├── main.py                     应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                  构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt            Python 依赖清单
│   ├── core/                       运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py               读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py          登录和身份查询接口
│   │   ├── jobs.py                 后台任务入队与状态查询
│   │   └── queue_worker.py         从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                     绘本印次、散页图样比对、朝向核验、装页放行与错页拆验
│   │   ├── routes.py               业务 API 的路由入口
│   │   ├── edition_atlas.py        保存各印次的参考页与图样
│   │   ├── shape_similarity.py     比较二值图样并评估候选页
│   │   ├── reading_orientation.py  核对页面实际装入朝向
│   │   ├── binding_release.py      绑定实物页凭据并生成装页放行记录
│   │   ├── triage.py               签收偏离谱排序、领册配额幂等、回填证据与路线波及
│   │   ├── triage_routes.py        拆验班、领册、回填、排序与路线影响接口
│   │   ├── triage_contracts.py      拆验工作流的请求模型与多名字段兼容
│   │   ├── tasks.py                为 worker 注册本项目的异步任务
│   │   └── seed.py                 准备业务演示数据（含同印次拆验场景）
│   ├── migrations/                 按编号执行的 PostgreSQL 迁移，覆盖绘本印次、流转修复、装页签收与拆验班
│   │   ├── 001_core.sql            创建账号、审计事件和任务队列表
│   │   └── 040_inspection_triage.sql  拆验班、签收照/采点、领册与回填表
│   └── scripts/                    演示环境初始化命令
│       └── seed_demo.py            初始化演示账号并导入业务样例
├── gateway/                        Nginx 网关配置
│   └── default.conf                转发 HTTP 请求到 API，并限制登录频率
├── .env.example                    本地启动所需的环境变量示例
└── docker-compose.yml              编排网关、API、worker、PostgreSQL 与 Redis
```
