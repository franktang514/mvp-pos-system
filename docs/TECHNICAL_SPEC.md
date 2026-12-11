# AI Coffee 工程級技術規格書（內部交接）

| 項目 | 規格與內容 |
| :--- | :--- |
| **文件名稱** | AI Coffee Technical Specification / Handover |
| **文件版本** | `2.1`（對齊程式 **API v1.2.0** 重構） |
| **生效日期** | `2026-07-29` |
| **修訂摘要** | 路由拆分 · DB WAL/health · Request-ID · pytest · VendorRest skeleton · 前端 `api_base` · ARCH status 別名 |
| **專案根目錄** | `/Users/tessasek/ai-coffee` |
| **對齊規格** | `AIC-ARCH-001` · `AIC-ORCH-001` · `AIC-middleware-001` |
| **Backend** | FastAPI **`1.2.0`** · `./be` → `http://127.0.0.1:8000` |
| **Frontend** | 靜態 HTML/JS · `./fe` → `http://127.0.0.1:3000` · `static/api_base.js` |
| **SoR** | SQLite · **WAL** · `data/ai_coffee.db` |
| **測試** | `PYTHONPATH=backend pytest backend/tests -v` |
| **關聯文件** | `docs/HANDOVER.md` · `docs/pos-system/*` · `README.md` |

**一句話定位：**  
本地示範級 **共融咖啡店 POS + 店長營運 + 顧客自助 + 員工燈號 + Mock 機器出杯**。商業真相在 SQLite（WAL）；付款後可走 **`brew_v1` → `machine_jobs` → Adapter（mock｜vendor_rest）**。

**非目標（仍 Out of Scope）：**  
- 完整真機 Vendor 簽章 webhook / 生產級重試  
- AuthN / AuthZ、正式收款；目前僅有 Stripe 測試模式 Checkout + success URL 查詢確認（無 Webhook）
- 多店同步、獨立 Worker 進程  
- 將 `database.py` 3500 行 **物理剪檔**（目前為連線層 + 域 facade；業務仍在 monolith）

---

# 0. 系統總覽

## 0.1 執行時拓撲

| 部署單元 | 啟動 | Host:Port | 進程 |
| :--- | :--- | :--- | :--- |
| Backend | `./be` | `127.0.0.1:8000` | `uvicorn app.main:app --reload` |
| Frontend | `./fe` | `127.0.0.1:3000` | `python3 -m http.server` |
| 停止 | `./stop-be` / `./stop-fe` | — | `lsof` + `kill` |
| 測試 | `pytest backend/tests` | — | 每測獨立 temp SQLite |

## 0.2 邏輯分層（v1.2）

| 層 | 路徑 | 職責 |
| :--- | :--- | :--- |
| **App 入口** | `backend/app/main.py`（~56 行） | CORS · Request-ID · lifespan · `include_router` |
| **HTTP 路由** | `backend/app/routers/*` | 按域 APIRouter + Pydantic DTO |
| **觀測 Middleware** | `backend/app/middleware/request_context.py` | `X-Request-ID` · access log |
| **連線層** | `backend/app/db/connection.py` | WAL · busy_timeout · `check_db_health` |
| **域 Facade** | `backend/app/db/{orders,products,…}.py` | 對 `database` 的分域 re-export |
| **POS SoR 業務** | `backend/app/database.py`（~3528 行） | 產品/收據/訂單/庫存/CRM… 實作本體 |
| Domain 常數 | `backend/app/domain.py` | ARCH 狀態 / recipe map |
| ARCH 表 | `backend/app/domain_schema.py` | `task_cards` / `machine_jobs` / `event_log` / `workflow_runs` |
| Orchestration | `backend/app/orchestration/` | `brew_v1` 狀態機 |
| Middleware | `backend/app/integration/` | 入列、派工、**Mock + VendorRest** |
| Stripe payments | `backend/app/routers/payments.py` | 測試模式 Checkout · success URL 回跳後由後端查詢 Session 確認付款 |
| AI（可選） | `backend/app/ai_agent.py` | DeepSeek + rule fallback |
| 財務預測 | `backend/app/prediction.py` | 36 月 + Monte Carlo |
| UI | `frontend/` + `static/api_base.js` | 可設定 `API_BASE` |
| 測試 | `backend/tests/` | pay → job · 冪等 · health |

## 0.3 主業務 Happy Path（付款 → 出杯）

- **Stripe 前端流程**：`POST /api/customer/orders`（`pay_now=false`）→ `POST /api/customer/orders/{id}/stripe-checkout` → Stripe 託管測試付款頁
- **付款確認**：成功回跳時前端呼叫 `POST /api/payments/stripe/confirm`；後端以 Secret Key 查詢 Stripe Session，驗證測試模式、session、訂單、金額及幣別後才寫入 `paid` 與收據
- **舊 API 流程**：非 Stripe 訂單仍可由 `POST /api/customer/orders/{id}/pay` 付款；Stripe 訂單禁止走此路徑
- **派工**：付款確認後若 `ORCH_AUTO_DISPATCH_ON_PAY=true` → `await confirm_and_dispatch(order_id)`
- **Step 4**：`start_brew_for_order` → `task_cards` + `enqueue_order_confirmed` → `machine_jobs`
- **Step 5**：`dispatch_next` → `get_adapter().start_job`（mock auto-complete 或 vendor HTTP）
- **Step 6**：訂單 → `preparing` / `ready`；員工 `GET /api/staff/queue`

## 0.4 模組清冊（更新後）

| ID | 路徑 | 約行數 | 核心職責 |
| :--- | :--- | ---: | :--- |
| M01 | `main.py` | **56** | App 組裝（非路由本體） |
| M01b | `routers/*` | **~960 合計** | 全 HTTP 路由（12 檔） |
| M01c | `middleware/request_context.py` | 97 | Request-ID + logging |
| M02 | `database.py` | ~3528 | POS SoR 業務巨石 |
| M02b | `db/connection.py` | 86 | WAL 連線 + health |
| M02c | `db/{orders,products,…}` | facade | 分域 import 入口 |
| M03 | `domain.py` | 124 | 領域常數 |
| M04 | `domain_schema.py` | 539 | ARCH 持久化 |
| M05 | `config.py` | 62 | 環境變數 |
| M06 | `orchestration/engine.py` | 240 | `brew_v1` |
| M07 | `orchestration/strategies.py` | 39 | Prioritizer |
| M08 | `integration/enqueue.py` | 69 | 入列 |
| M09 | `integration/dispatcher.py` | 148 | 派工 + adapter factory |
| M10 | `integration/schemas.py` | 62 | Pydantic 合約 |
| M11 | `adapters/mock.py` | 38 | Mock 機器 |
| M11b | `adapters/vendor_rest.py` | 88 | Vendor REST skeleton |
| M12 | `ai_agent.py` | 1366 | DeepSeek agents |
| M13 | `prediction.py` | 300 | 財務預測 |
| M14 | `frontend/*` + `api_base.js` | 6k+ | 靜態 UI |
| M15 | `backend/tests/*` | ~200 | pytest 回歸 |

## 0.5 v1.2 變更對照（相對 v1.1 / 文件 2.0）

| 項目 | 舊況 | 現況 |
| :--- | :--- | :--- |
| HTTP 路由 | 全在 `main.py` ~1160 行 | `routers/*` + 瘦 `main.py` |
| DB 連線 | 同步 sqlite3 無 WAL | **WAL** + busy_timeout + health |
| Health | 固定 `ok` | 含 `db` 探測；失敗 → `degraded` |
| 觀測 | 幾乎無 request 關聯 | **`X-Request-ID`** + `rid=` log |
| 機器 adapter | 僅 Mock（且 vendor 仍建 Mock） | **Factory**：`mock` \| `vendor_rest` |
| 訂單 status | 僅 legacy 字串 | **ARCH 別名** 正規化後入庫 |
| 測試 | 無 | pytest 回歸（含 Stripe 測試付款驗證） |
| 前端 API | 硬編碼 127.0.0.1:8000 | `?api=` / localStorage / 預設 |
| Startup | `@app.on_event("startup")` | **`lifespan`** context manager |

---

# 1. M01 · `main.py` + `routers/*` + Middleware — HTTP 邊界

## 1.1 模組基本資訊與邊界

### 1.1.1 檔案元資料

| 項目 | 規格與內容 |
| :--- | :--- |
| **入口路徑** | `backend/app/main.py` |
| **路由路徑** | `backend/app/routers/{health,products,receipts,records,inventory,ai,crm,forecast,orchestration_mw,customer,staff,whatsapp}.py` |
| **Middleware** | `backend/app/middleware/request_context.py` |
| **核心技術堆疊** | Python 3.11+ · FastAPI `0.115.6` · Pydantic v2 · Uvicorn `0.34` · Starlette BaseHTTPMiddleware |
| **預估代碼量** | `main` ~56 + routers ~960 + middleware ~97 |
| **應用實例** | `app = FastAPI(..., version="1.2.0", lifespan=lifespan)` |
| **檔案核心職責** | **組裝層**：CORS、Request-ID、lifespan 初始化 DB、掛載 `ALL_ROUTERS`。**業務路由不寫在 main。** |

### 1.1.2 上下游依賴

- **上游**
  - `frontend/static/*.js`（`API_BASE` via `api_base.js`）
  - OpenAPI `/docs`、curl、pytest `TestClient`
- **下游**
  - `app.database` / `app.db.connection`
  - `app.domain_schema` · `app.ai_agent` · `app.prediction`
  - `orchestration.engine` · `integration.*`
- **CORS 白名單（硬編碼）**：`127.0.0.1:3000` · `localhost:3000` · `:5500` · `:8080`；**expose** `X-Request-ID`
- **Lifespan**：`db.init_db()` → `db.seed_sample_if_empty()`

### 1.1.3 Router 對照表

| Router 檔 | tags | 代表路徑 |
| :--- | :--- | :--- |
| `health.py` | system | `/api/health` · `/api/domain/constants` |
| `products.py` | products | `/api/products` · `/api/sales/{date}` · `/api/records/by-products` |
| `receipts.py` | receipts | `/api/receipts*` |
| `records.py` | records | `/api/records` · `/api/summary` · `/api/analytics/daily` |
| `inventory.py` | inventory | `/api/inventory` · `/api/events` · purchase/deliveries |
| `ai.py` | ai | `/api/ai/*` |
| `crm.py` | crm | reviews / members / coupons |
| `forecast.py` | forecast | `/api/forecast/*` · `/api/params/default` |
| `orchestration_mw.py` | middleware | jobs / task-cards / workflow / event-log / queue · `/internal/v1/jobs/*` |
| `customer.py` | customer | menu · orders · pay · order-chat · support |
| `payments.py` | payments | Stripe test Checkout · success-URL session retrieval |
| `staff.py` | staff | queue · complete-cup · machine-map · cognitive/barrier |
| `whatsapp.py` | whatsapp | complaints* |

## 1.2 核心架構與執行流向

### 1.2.1 組件與設計模式

| 組件 | 型別 | 說明 |
| :--- | :--- | :--- |
| `app` | FastAPI Singleton | 僅組裝 |
| `ALL_ROUTERS` | list[APIRouter] | 在 `routers/__init__.py` 匯總 |
| `CORSMiddleware` | Middleware | Cross-origin |
| `RequestContextMiddleware` | Middleware | Request-ID + access log |
| `lifespan` | async context | 取代 deprecated `on_event` |
| `api_*` in routers | Thin Adapter | Transaction Script；無 DI |

### 1.2.2 請求生命週期

- **Step 1**：CORS 處理
- **Step 2**：`RequestContextMiddleware` 取/產 `X-Request-ID` → `contextvars`
- **Step 3**：路由 handler（Pydantic 驗證）
- **Step 4**：委派 `db` / ORCH / MW / AI
- **Step 5**：回應 header 寫入 `X-Request-ID`；access log（跳過 noisy 的可選 health）

### 1.2.3 付款 → 出杯（`routers/customer.py`）

- **Step 1**：驗證 body
- **Step 2**：`db.pay_customer_order`
- **Step 3**：若 `ORCH_AUTO_DISPATCH_ON_PAY` → `confirm_and_dispatch`
- **Step 4**：ORCH 例外 **soft-fail** → `orchestration: {ok:false, error}`（HTTP 仍 200）
- **Step 5**：回傳 `{ok, order, orchestration, domain.order_status_arch}`

## 1.3 介面與參數字典表

### 1.3.1 `health` · `GET /api/health`（**v1.2 擴充**）

- **功能描述**：探活 + feature flags + **DB 探測**。

| 回傳欄位 | 型態 | 業務定義 |
| :--- | :--- | :--- |
| `status` | `str` | `"ok"` 或 **`"degraded"`**（`db.ok=false`） |
| `version` | `str` | `"1.2.0"` |
| `store_id` / `mw_*` / `orch_*` / `deepseek` | mixed | 執行時設定 |
| `db.ok` | `bool` | SQLite 可連且 `SELECT 1` 成功 |
| `db.journal_mode` | `str` | 預期 **`wal`** |
| `db.path` / `exists` / `tables_count` / `has_products` | mixed | 診斷用 |
| `db.error` | `str\|null` | 失敗原因 |

**回應 Header：** `X-Request-ID`

### 1.3.2 `api_create_customer_order` · `POST /api/customer/orders`

| 參數名稱 | 資料型態 | 必填 | 預設值 | 技術用途與邊界說明 |
| :--- | :--- | :--- | :--- | :--- |
| `items` | `list` | 是 | N/A | `product_id` + `quantity≥1` |
| `customer_name` | `str` | 否 | `""` | DB 空→`"顧客"` |
| `pay_now` | `bool` | 否 | **`True`** | 預設即付款 |
| `discount` | `float` | 否 | `0` | ≥0 且 ≤ subtotal |

| 回傳型態 | 資料結構 | 業務定義 |
| :--- | :--- | :--- |
| `dict` | `{ ok, order }` | 新建訂單 |
| `HTTP 400` | `{ detail }` | `ValueError` |

### 1.3.3 `api_pay_customer_order` · `POST /api/customer/orders/{order_id}/pay`

| 參數 | 型態 | 必填 | 說明 |
| :--- | :--- | :--- | :--- |
| `order_id` | path `int` | 是 | 訂單 PK |
| `payment_method` | body `str` | 否 | 預設「線上付款」 |

| 回傳 | 結構 | 定義 |
| :--- | :--- | :--- |
| 200 | `{ ok, order, orchestration, domain }` | ORCH soft-fail 不影響 ok=true（若 pay 成功） |

### 1.3.4 `api_update_order_status` · `PATCH .../status`（**ARCH 別名**）

- 接受 legacy：`pending_payment|paid|preparing|ready|completed|cancelled`
- 接受 ARCH：`received→pending_payment` · `brewing|queued→preparing` · `error→cancelled`
- 實作：`database.normalize_order_status` + `update_customer_order_status`

### 1.3.5 Middleware 路由（`orchestration_mw.py`）

| Method | Path | 行為 |
| :--- | :--- | :--- |
| `POST` | `/internal/v1/jobs/from-order` | `enqueue_order_confirmed` |
| `POST` | `/internal/v1/jobs/dispatch` | `dispatch_next` |
| `POST` | `/internal/v1/jobs/status` | `on_job_status` |
| `GET/POST` | `/api/jobs*` · `/api/task-cards*` · `/api/workflow/*` · `/api/event-log` · `/api/queue/*` | ARCH 觀測/控制 |

### 1.3.6 Request-ID 行為

| 項目 | 規格 |
| :--- | :--- |
| 入站 Header | 可選 `X-Request-ID`；缺則 `uuid4.hex[:16]` |
| 出站 Header | 一律 echo `X-Request-ID` |
| Log 格式 | `%(asctime)s %(levelname)s [%(name)s] rid=%(request_id)s %(message)s` |
| Logger | `ai_coffee.access` · `ai_coffee.db` · orchestration/integration |

## 1.4 異常處理與觀測維護

### 1.4.1 錯誤捕捉

- `ValueError` → `HTTPException(400|404)`
- 付款後 ORCH：`except Exception` → soft-fail
- Middleware 未捕捉例外：log `unhandled` 後 re-raise
- **無** Auth / rate limit / 全域 retry

### 1.4.2 觀測點

- Access：`METHOD path → status (ms)` + `rid=`
- DB：`ai_coffee.db`（pragma / health 失敗）
- 業務：`GET /api/event-log` · `workflow_runs` · `machine_jobs`
- **排查順序**：`X-Request-ID` → Uvicorn/app log → event_log → jobs

## 1.5 技術債與修改守則

### 1.5.1 技術債

- CORS origin 仍硬編碼
- 雙軌 status 仍 **存 legacy**、API 可收 ARCH
- `/api/events` vs `/api/event-log` 命名易混
- `pay_now` 預設 `True`

### 1.5.2 修改防線

- **新路由只加在 `routers/`**，並登錄 `ALL_ROUTERS`
- **禁止** 在 router 寫 SQL
- 狀態字串走 `domain.py` + `normalize_order_status`
- 改 pay soft-fail 語意需 changelog

---

# 2. M02 · `database.py` + `db/*` — POS System of Record

## 2.1 模組基本資訊與邊界

### 2.1.1 檔案元資料

| 項目 | 規格與內容 |
| :--- | :--- |
| **業務本體** | `backend/app/database.py`（~3528 行） |
| **連線層** | `backend/app/db/connection.py` |
| **域 Facade** | `db/orders.py` · `products.py` · `receipts.py` · `records.py` · `inventory.py` · `crm.py` · `support.py` · `staff.py` · `whatsapp.py` · `schema.py` |
| **堆疊** | Python · `sqlite3` · **無 ORM** · **WAL** |
| **DB 路徑** | `DB_PATH` = `<repo>/data/ai_coffee.db`；測試可 `set_db_path(tmp)` |
| **職責** | POS **唯一真相來源**；facade 僅 re-export 以利分域 import |

### 2.1.2 上下游

- **上游**：routers · `ai_agent` · `orchestration` · `domain_schema`（`get_conn`）
- **下游表**：見附錄 15.1（+ ARCH 表由 `domain_schema` 建）

### 2.1.3 連線層規格（`get_conn`）

| PRAGMA / 設定 | 值 | 用途 |
| :--- | :--- | :--- |
| `foreign_keys` | `ON` | FK 強制 |
| `journal_mode` | **`WAL`** | 讀寫較不易互卡 |
| `synchronous` | `NORMAL` | WAL 下常用 |
| `busy_timeout` | `5000` ms | 鎖等待 |
| `temp_store` | `MEMORY` | 暫存 |
| `timeout`（connect） | `30.0` s | 連線逾時 |

| 函式 | 職責 |
| :--- | :--- |
| `get_conn()` | 開連線 + pragma |
| `set_db_path(path\|None)` | **測試**重定向 DB 檔 |
| `check_db_health()` | health 用探測 dict |

## 2.2 核心執行流向（訂單）

- **Step 1**：`create_customer_order` 驗證 items / 折扣
- **Step 2**：INSERT orders + items（價取 `products.price`）
- **Step 3**：`pay_now` → `_sync_order_to_receipt` → `recompute_daily_from_receipts`
- **Step 4**：`pay_customer_order` 僅 `pending_payment` → `paid`
- **Step 5**：`normalize_order_status` + whitelist 更新 status
- **Step 6**：`complete_staff_cup` 推進 `cups_done`

## 2.3 關鍵函式（增量）

### 2.3.1 `normalize_order_status(status: str) -> str`（**新**）

| 輸入（ARCH） | 入庫（legacy 相容） |
| :--- | :--- |
| `received` | `pending_payment` |
| `brewing` / `queued` | `preparing` |
| `error` | `cancelled` |
| 其他 | 原樣 |

### 2.3.2 `update_customer_order_status`

- 先 `normalize_order_status`
- 允許集合：`pending_payment|paid|preparing|ready|completed|cancelled`
- 錯誤訊息提示可用 ARCH 別名

### 2.3.3 其餘公開函式

仍見 v2.0 索引（products / receipts / inventory / CRM / support / staff / whatsapp）；**import 建議**：

```text
from app import database as db          # 相容
from app.db.connection import get_conn  # 連線
from app.db import orders               # 域 facade
```

## 2.4 異常與觀測

- 業務：`ValueError` 中文
- 連線/pragma：`ai_coffee.db` warning / exception
- health 失敗不拋到業務路徑（health 端點回 degraded）

## 2.5 技術債與守則

- **業務仍單檔 3.5k 行**（facade 未物理拆實作）
- 改表：`init_db` + migration + 文件
- 收據 = 日結來源
- 測試必須 `set_db_path` 隔離，勿打到 `data/ai_coffee.db`

---

# 3. M03 · `domain.py` — 領域常數

（與 v2.0 相同核心）

| 分類 | 常數 |
| :--- | :--- |
| Order ARCH | `received` · `paid` · `queued` · `brewing` · `ready` · `completed` · `cancelled` · `error` |
| Order Legacy | `pending_payment` · `preparing` |
| Job / Line / Task / Workflow / Events | 見源碼 `JOB_*` · `LINE_*` · `CARD_*` · `NODE_*` · `EVT_*` |

| 函式 | 行為 |
| :--- | :--- |
| `recipe_for_product(name)` | map 或 `RCP-{NAME}` |
| `map_legacy_order_status` | `preparing→brewing` · `pending_payment→received`（**對外** ARCH 視圖） |

**注意：** `map_legacy_*`（讀出給 API）與 `normalize_order_status`（寫入正規化）方向相反，勿混用。

---

# 4. M04 · `domain_schema.py` — ARCH 持久化

表：`task_cards` · `machine_jobs` · `event_log` · `workflow_runs` · `idempotency_keys` · `queue_control`

關鍵 API：`create_machine_job`（冪等 UNIQUE）· `update_job_status`（同步 line_status）· `append_event` · `queue_is_held` / `set_queue_hold` · workflow CRUD

連線：經 `database.get_conn` → 實際 **`db.connection.get_conn`（WAL）**

---

# 5. M05 · `config.py` — 環境設定

| 變數 | 預設 | 用途 |
| :--- | :--- | :--- |
| `DEEPSEEK_*` | 見 `.env.example` | AI |
| `STORE_*` | HK / AI Coffee / `STORE-HK-001` | 店舖 |
| `MW_MODE` | `inprocess` | 部署模式 |
| `MW_MACHINE_ADAPTER` | `mock` | **`mock` \| `vendor_rest` \| `edge`** |
| `MW_VENDOR_BASE_URL` / `MW_VENDOR_API_KEY` | 空 | VendorRest 必填 base |
| `MW_MOCK_DELAY_SEC` | `0.05` | mock sleep |
| `MW_ALLOW_PARALLEL` | `false` | 多 active job |
| `ORCH_WORKFLOW_KEY` | `brew_v1` | |
| `ORCH_AUTO_DISPATCH_ON_PAY` | `true` | 付款自動出杯 |
| `ORCH_SPLIT_QTY` / `ORCH_REQUIRE_PICKUP_CONFIRM` 等 | 見檔 | 編排策略 |

`deepseek_configured()`：key 存在且非 `sk-your-` 前綴。

---

# 6. M06–M07 · Orchestration

## 6.1 `engine.py`

- `start_brew_for_order` · `confirm_and_dispatch` · `on_job_status` · `kick_dispatcher`
- 冪等 key：`orch:{idempotency_key}`
- 全 job completed → `ready`（若 `ORCH_REQUIRE_PICKUP_CONFIRM`）或 END
- job error → `StaffIntervene`

## 6.2 `strategies.py`

- `FifoPrioritizer` · `OptionalAIPrioritizer`（flag 開仍 FIFO placeholder）· `get_prioritizer()` Factory

---

# 7. M08–M11 · Integration / Middleware

## 7.1 `enqueue.py`

- 冪等 `event.idempotency_key`
- `ORCH_SPLIT_QTY` 拆 job
- wait 估算 `position * 30` 秒

## 7.2 `dispatcher.py`（**更新**）

| 函式 | 行為 |
| :--- | :--- |
| `get_adapter()` | Factory：`vendor_rest` → `VendorRestAdapter`；否則 `MockMachineAdapter` |
| `reset_adapter()` | **測試**重置 singleton |
| `dispatch_next` | hold / busy / start；失敗 hold 佇列 + red task_card |
| `apply_job_status_event` | 正規化 vendor raw status |

## 7.3 `VendorRestAdapter`（**新 skeleton**）

| 項目 | 規格 |
| :--- | :--- |
| 路徑 | `integration/adapters/vendor_rest.py` |
| `start_job` | `POST {base}/jobs` + Bearer key；失敗 mark `JOB_ERROR` 並 raise |
| `cancel_job` | `POST {base}/jobs/{id}/cancel` |
| 前置 | `MW_VENDOR_BASE_URL` 必填 |

## 7.4 Schemas

`OrderConfirmedEvent` · `JobStatusEvent` · `StartJobCommand` · `EnqueueResult` · `OrderItemIntent` · `JobParams`（未變）

---

# 8. M12–M13 · AI / Prediction

- `ai_agent.py`：DeepSeek + fallback；order-chat actions 白名單
- `prediction.py`：`ForecastParams` · base / Monte Carlo / from-history（不寫 DB）

---

# 9. M14 · Frontend + `api_base.js`

## 9.1 頁面

| 頁面 | 檔案 | 說明 |
| :--- | :--- | :--- |
| 入口 | `index.html` | portal |
| 顧客 | `customer.html` + `customer.js` | 點餐 |
| 員工 | `staff.html` + `staff.js` | 燈號 |
| 店長 | `manager.html` + `app.js` / manager-* | 營運 |

## 9.2 `static/api_base.js`（**新**）

**解析順序：**

1. Query `?api=` 或 `?api_base=`（並寫入 `localStorage`）
2. `localStorage['ai_coffee_api_base']`
3. 既有 `window.API_BASE`
4. 預設 `http://127.0.0.1:8000`

| API | 說明 |
| :--- | :--- |
| `window.API_BASE` | 當前 base（無尾 `/`） |
| `window.AI_COFFEE_SET_API_BASE(url)` | 手動設定並持久化 |

各 HTML **先**載入 `api_base.js`，再 `window.API_BASE = window.API_BASE \|\| default`。

---

# 10. M15 · 測試（`backend/tests`）

## 10.1 結構

| 檔案 | 職責 |
| :--- | :--- |
| `conftest.py` | `temp_db`（`set_db_path`）· `client`（TestClient）· env 預設 mock |
| `test_pay_orchestration.py` | 閉環與冪等 |
| `test_stripe_payments.py` | Stripe Checkout · 回跳 Session／金額／付款狀態驗證 |

## 10.2 案例清冊

| 測試 | 斷言重點 |
| :--- | :--- |
| `test_health_reports_db_ok` | `db.ok` · journal_mode · `X-Request-ID` |
| `test_request_id_echo` | 入站 rid 原樣回 |
| `test_menu_has_products` | seed 產品 |
| `test_pay_triggers_jobs_and_idempotent_confirm` | pay → job_ids · mock completed · confirm 冪等 |
| `test_double_pay_rejected` | 二次 pay → 400 |
| `test_arch_status_alias_brewing` | `brewing` → 存 `preparing` |
| `test_enqueue_idempotency_key` | 同 key 兩次 `job_ids` 相同 |
| Stripe payment tests | pending order · Checkout session reuse · success-URL confirmation idempotency · reject unverified payment |

## 10.3 執行

```bash
cd /Users/tessasek/ai-coffee
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=backend pytest backend/tests -v
```

**依賴：** `pytest>=8.0.0` · `httpx`（TestClient）

---

# 11. 附錄

## 11.1 SQLite 全表清單

`agent_runs` · `coupons` · `customer_order_items` · `customer_orders` · `daily_product_sales` · `daily_records` · `deliveries` · `event_log` · `idempotency_keys` · `ingredients` · `inventory_batches` · `machine_jobs` · `members` · `product_recipes` · `products` · `promo_copies` · `purchase_suggestions` · `queue_control` · `receipt_items` · `receipts` · `social_reviews` · `store_events` · `support_messages` · `support_sessions` · `task_cards` · `whatsapp_complaints` · `whatsapp_messages` · `workflow_runs`

## 11.2 依賴（`requirements.txt`）

| 套件 | 用途 |
| :--- | :--- |
| `fastapi` · `uvicorn` | API |
| `numpy` · `pandas` · `numpy-financial` | 預測 |
| `openai` · `python-dotenv` · `httpx` | AI / env / HTTP |
| `stripe` | Stripe test-mode Checkout + server-side Checkout Session retrieval |
| `aiosqlite` | 已列；**主路徑仍同步 sqlite3** |
| **`pytest>=8.0.0`** | 測試（**新增**） |

## 11.3 煙測

```bash
./be
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
# 檢查 db.journal_mode == wal, version 1.2.0

curl -s -X POST http://127.0.0.1:8000/api/customer/orders \
  -H 'Content-Type: application/json' \
  -d '{"items":[{"product_id":1,"quantity":1}],"pay_now":false}'

curl -s -X POST http://127.0.0.1:8000/api/customer/orders/ORDER_ID/pay \
  -H 'Content-Type: application/json' -d '{"payment_method":"線上付款"}'
```

## 11.4 絕對不能踩的雷（更新）

1. 只開 `./fe` 不開 `./be`
2. 混淆 `/api/events` 與 `/api/event-log`
3. 新路由加在 `main.py` 而非 `routers/`（會與架構不一致）
4. 測試未 `set_db_path` 就跑寫入 → 污染正式 `data/ai_coffee.db`
5. `MW_MACHINE_ADAPTER=vendor_rest` 但未設 `MW_VENDOR_BASE_URL`
6. 假設 status 只收 ARCH 或只收 legacy（兩邊都要過 `normalize`）
7. Commit `.env` 真實 key
8. 刪庫當測試未確認路徑
9. 多開 `./be` 搶 port
10. 改 facade 卻以為改了實作（實作在 `database.py`）

## 11.5 後續工程狀態

| 優先 | 項目 | 狀態 |
| :--- | :--- | :--- |
| P0 | 拆 `main.py` routers | **已完成** |
| P0 | 最小 pytest pay→job | **已完成** |
| P0 | DB 分域 | **部分**（facade；物理剪檔未做） |
| P1 | SQLite WAL + health DB | **已完成** |
| P1 | 統一 order status | **部分**（寫入別名；儲存仍 legacy） |
| P2 | VendorRest + webhook | **skeleton** |
| P2 | request-id + 結構化 log | **已完成**（無 Auth） |
| P3 | 前端可設定 API_BASE | **已完成** |
| 未做 | AuthN/AuthZ | 待辦 |
| 未做 | 物理拆 `database.py` 實作 | 待辦 |

---

**文件結束** · 版本 **`2.1`** · 對齊 API **`1.2.0`**  
**維護規則：** 契約或目錄結構變更 → 先改碼 → 跑 `pytest` → 更新本文件 §0.5 / 對應模組節 → 重新匯出 `TECHNICAL_SPEC.docx`。
