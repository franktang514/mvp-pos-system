# AI Coffee — 內部團隊交接文件（Handover Documentation）

| 項目 | 內容 |
|------|------|
| **專案路徑** | `/Users/tessasek/ai-coffee` |
| **文件版本** | 1.1 · 2026-08-20 |
| **對齊規格** | finalized `AIC-POS-SYS-001` · `AIC-MW-001-ZH v1.1` · `AIC-ORCH-001-ZH v1.1` |
| **完整技術規格** | **[`TECHNICAL_SPEC.md`](./TECHNICAL_SPEC.md)** · **[`TECHNICAL_SPEC.docx`](./TECHNICAL_SPEC.docx)**（Word **v2.1 / API 1.2.0**） |
| **執行時** | Backend `./be` → `http://127.0.0.1:8000` · Frontend `./fe` → `http://127.0.0.1:3000` |
| **資料庫** | SQLite · `data/ai_coffee.db` |
| **API 文件** | 啟動後 `http://127.0.0.1:8000/docs` |

**給接手者的一句話：**  
這是「店長營運 + 顧客自助 + 共融員工任務板」的本地 FastAPI/靜態前端 demo；**POS 真相在 SQLite（WAL）**；付款後可走 **Orchestration → Middleware(Mock 機)** 閉環。`database.py` 仍是業務巨石，但 HTTP 已拆 `routers/`、連線在 `db/connection.py`。改表前先看 `domain.py` / `domain_schema.py`。

**回歸測試：** `PYTHONPATH=backend pytest backend/tests -v`

---

## 0. 專案地圖（先看這個）

```
ai-coffee/
├── be / fe / stop-*     # 啟動腳本（venv + uvicorn / http.server）
├── .env / .env.example  # DeepSeek + MW_* + ORCH_* + STORE_*
├── backend/app/
│   ├── main.py              # FastAPI 路由匯總（~80 routes）
│   ├── config.py            # env 載入
│   ├── domain.py            # ARCH 狀態／recipe 常數 ★新碼必 import
│   ├── domain_schema.py     # task_cards / machine_jobs / event_log / workflow_runs
│   ├── database.py          # 巨石 SoR：產品、收據、訂單、庫存、CRM…（3500+ 行）
│   ├── ai_agent.py          # DeepSeek 可選能力（可關）
│   ├── prediction.py        # 財務預測 / Monte Carlo
│   ├── integration/         # Middleware（機器 job）
│   └── orchestration/       # brew_v1 工作流
├── frontend/                # 純靜態 HTML（無 build）
└── docs/                    # 本文件 + pos-system System Note
```

**主業務路徑（出杯）：**

```
customer.html  POST /api/customer/orders
       → pay  POST /api/customer/orders/{id}/pay
       → [ORCH_AUTO_DISPATCH_ON_PAY]
            orchestration.confirm_and_dispatch
              → integration.enqueue_order_confirmed  (machine_jobs)
              → dispatcher.dispatch_next             (MockMachineAdapter)
              → task_cards / order status=preparing|ready
staff.html  GET /api/staff/queue (+ task_cards)
```

---

# A. 後端核心模組

---

## A1. `backend/app/main.py`

### 1. 模組定位

| 項目 | 說明 |
|------|------|
| **角色** | FastAPI **應用入口與 HTTP 邊界**。幾乎所有 API 定義在此（薄 handler）。 |
| **職責** | CORS、startup `init_db`、Pydantic request body、呼叫 `db` / `ai_agent` / `orchestration` / `integration`。 |
| **上游** | `frontend/*.html`（`fetch` → `API_BASE`，預設 `http://127.0.0.1:8000`） |
| **下游** | `database`、`domain_schema`、`ai_agent`、`prediction`、`orchestration`、`integration` |

### 2. 核心運作邏輯

1. `startup` → `db.init_db()`（建表 + seed 產品/庫存/CRM + domain 表）  
2. 路由分組（命名空間大致如下）：
   - `/api/products|receipts|records|summary|analytics` — 店長營運
   - `/api/inventory|ingredients|events|purchase-*|deliveries` — 庫存
   - `/api/ai/*` — DeepSeek agent（未配置 key 時部分 fallback / 500）
   - `/api/customer/*` — 顧客訂單 / 對話點餐
   - `/api/staff/*` — 紅綠燈佇列 + 完成杯
   - `/api/whatsapp/*` — 客訴屏障
   - `/api/orders/{id}/confirm` · `/api/jobs` · `/api/task-cards` · `/api/workflow/*` · `/api/event-log` · `/internal/v1/jobs/*` — **ARCH 閉環**
3. **付款觸發出杯**：`POST /api/customer/orders/{id}/pay` 在 `ORCH_AUTO_DISPATCH_ON_PAY=true` 時 `await confirm_and_dispatch(order_id)`。

### 3. 技術債與坑點

- **God router**：所有 API 塞同一檔，merge conflict 機率高。長期應拆 `routers/`。
- **雙套「events」命名**：
  - `/api/events` = 店務活動（`store_events`）
  - `/api/event-log` = ARCH 稽核 log  
  **不要搞混。**
- **狀態字串雙軌**：前端仍用 `pending_payment|paid|preparing|ready`；ARCH 用 `brewing` 等。`domain.map_legacy_order_status` 只做讀側對照，**DB 仍寫 legacy**。
- `pay` 裡 orchestration 失敗只塞 `orch.error`，**不回滾付款**（故意：錢已記；出杯可手動 `/confirm`）。

### 4. 例外與 Logging

- 業務錯誤：`ValueError` → `HTTPException(400/404)`。
- Agent：裸 `Exception` → 500 + `str(e)`（可能洩漏內部字串）。
- **幾乎沒有 structured logging**；integration 有少量 `logging.getLogger`。

### 5. 維護與測試

- **勿**在 handler 裡寫 SQL；業務進 `database` / `domain_schema`。
- 改路由後看 OpenAPI：`/docs`。
- 煙測：

```bash
cd /Users/tessasek/ai-coffee && ./be
curl -s http://127.0.0.1:8000/api/health | jq
curl -s http://127.0.0.1:8000/api/domain/constants | jq
# 顧客端下單付款後：
curl -s http://127.0.0.1:8000/api/jobs | jq
curl -s http://127.0.0.1:8000/api/task-cards | jq
```

- **目前幾乎沒有 unit test 目錄**；回歸靠手動 + curl。

---

## A2. `backend/app/database.py`（~3500 行）

### 1. 模組定位

| 項目 | 說明 |
|------|------|
| **角色** | **主 System of Record（實際落地）** + 營運/CRM/庫存/客訴全部 SQL。 |
| **職責** | SQLite schema、seed、CRUD、日結重算、紅綠燈佇列、customer_orders。 |
| **上游** | `main.py` handlers |
| **下游** | `data/ai_coffee.db`；`domain_schema.init_domain_tables` 在 `init_db` 末尾呼叫 |

### 2. 核心運作邏輯

- **路徑常數**：`DB_PATH = <repo>/data/ai_coffee.db`（相對於 `backend/app` 上兩層）。
- **`init_db()`**：建大量表 → domain 表 → seed products/inventory/crm → 補 `recipe_id`。
- **顧客訂單**：`create_customer_order` → `pay_customer_order`（寫 receipt + status=paid）→ 由 main 觸發 orch。
- **`build_traffic_light_queue`**：對 paid/preparing 訂單算紅黃綠（**不是** ORCH prioritizer；是 UI 認知減負）。
- **`complete_staff_cup`**：`cups_done++`，全完成 → `ready`。

### 3. 技術債與坑點

- **巨石檔**：任何 schema 變更都痛。新 ARCH 表已拆到 `domain_schema.py`，**舊表仍全在這裡**。
- **同步 sqlite3**（非 aiosqlite）：與 FastAPI async 路由混用時，長查詢會堵 event loop。
- **日結雙來源**：手動 `daily_records` vs 收據匯總 `recompute_daily_from_receipts`；註記含「收據匯總」才敢清零。
- **`seed_sample_if_empty` 永遠 return 0**：歷史殘留，startup 仍呼叫。
- 產品預設成本 **售價×30%**（預算粗估），不是 recipe BOM 真實扣料（BOM 表有，但出杯路徑未扣庫存）。

### 4. 例外

- 業務：`raise ValueError("中文訊息")` → main 轉 HTTP。
- SQLite `IntegrityError` 包成 ValueError（重名產品等）。
- **無交易邊界統一策略**：多步 update 多數靠單一 `with get_conn()`。

### 5. 維護與測試

- **禁止**隨便改 `customer_orders.status` 枚舉而不改 frontend + `complete_staff_cup` 允許列表。
- 改表：優先 `CREATE TABLE IF NOT EXISTS` + `_ensure_column` / `domain_schema` 遷移風格；**無正式 migration 工具**。
- 驗證：刪除/備份 `data/ai_coffee.db` 後重啟 `./be` 看能否 clean init。

---

## A3. `backend/app/domain.py` + `domain_schema.py`

### 1. 模組定位

| 檔案 | 角色 |
|------|------|
| **domain.py** | **單一真相的常數層**（狀態、事件名、recipe map）。新功能必須 import 這裡，禁止魔法字串散落。 |
| **domain_schema.py** | ARCH 邏輯表 CRUD + `event_log` / 冪等 / queue hold。 |

### 2. 核心邏輯

- `recipe_for_product(name)` → `RCP-*`  
- `create_machine_job`：`idempotency_key` **UNIQUE**，撞鍵回傳舊 job  
- `update_job_status`：連帶更新 `customer_order_items.line_status`  
- `set_queue_hold`：機器 error 時 dispatcher 會 hold  

### 3. 坑點

- **常數與 DB legacy 並存**：`preparing` vs `brewing`；文件寫 ARCH，DB 寫 legacy。
- `append_event` 在 own connection 時 commit；若外層已有 transaction **不會共用**（巢狀 conn）。

### 4. 錯誤

- `get_*` 找不到 → `ValueError`  
- job 建置撞 UNIQUE → 靜默改讀舊列（冪等預期行為）

### 5. 維護

- 新增狀態：**先改 domain.py，再改 schema 約束與 frontend**。  
- 煙測：`GET /api/domain/constants`。

---

## A4. `backend/app/integration/`（Middleware）

### 1. 模組定位

| 檔案 | 職責 |
|------|------|
| `schemas.py` | Pydantic 契約：`OrderConfirmedEvent`、`JobStatusEvent`… |
| `enqueue.py` | OrderConfirmed → `machine_jobs`（冪等） |
| `dispatcher.py` | FIFO+priority 派工；hold queue；組 alert 任務卡 |
| `adapters/mock.py` | **預設**：假機器，async sleep 後標 completed |
| `adapters/base.py` | `MachineAdapter` Protocol |

**上游：** `orchestration.engine`  
**下游：** `domain_schema`；未來 `vendor_rest`  

### 2. 控制流

```
enqueue_order_confirmed(event)
  → idempotency hit? return old job_ids
  → for each item (optional qty split): create_machine_job
  → idempotency_put

dispatch_next()
  → if queue held or machine busy: skip
  → pick oldest queued by priority
  → adapter.start_job
  → on fail: job error + hold + red task card

apply_job_status_event / on_job_status
  → normalize vendor codes
  → update_job_status
  → completed → yellow 取杯任務卡
```

### 3. 坑點

- **只有 MockAdapter 真的接好**；`vendor_rest` / `edge` 名字在 config 有，**程式未實作**。
- Mock **同步 await 完成整段 brewing**（極短 delay）；`MW_ALLOW_PARALLEL=false` 時行為像序列機。
- Mock 直接 `ds.update_job_status`，**不保證**每次都走 `apply_job_status_event` 的手卡邏輯（orchestration 會再補卡）。
- 預估等待 `queue_position * 30` 秒是 **拍腦袋**，不是真實 prep time。

### 4. 錯誤

- adapter 例外 → log + job `error` + **queue hold**  
- 未知 vendor status → 當 `error`  

### 5. 維護

- 接真機：實作 `VendorRestAdapter`，`config.MW_MACHINE_ADAPTER=vendor_rest`，**不要**在 orchestration 裡直連廠商。  
- 測試重點：**同一 `idempotency_key` 重送不得雙杯**。  

```bash
# 內部入列（需合法 body，見 OpenAPI）
curl -s -X POST http://127.0.0.1:8000/internal/v1/jobs/dispatch
```

---

## A5. `backend/app/orchestration/`

### 1. 模組定位

| 檔案 | 職責 |
|------|------|
| `engine.py` | `brew_v1` 入口：`start_brew_for_order` / `confirm_and_dispatch` / `on_job_status` |
| `strategies.py` | `FifoPrioritizer`；`OptionalAIPrioritizer`（旗標開了也仍 FIFO stub） |

**上游：** `main.pay` / `confirm`  
**下游：** `integration`、`domain_schema`、`database`（改 order status）  

### 2. 控制流（簡化）

1. 檢查訂單狀態可編排  
2. `orch:{idempotency_key}` 命中則直接 return  
3. `create_workflow_run` → Validate 品項  
4. 建 `recipe_id`、寫 line  
5. 建 brew **task_cards**  
6. `enqueue_order_confirmed`  
7. order → `preparing`  
8. run → `AwaitProduction` / `waiting`  
9. `confirm_and_dispatch` 迴圈 `dispatch_next`  
10. job completed →（可選）order `ready`，等取餐  

### 3. 坑點

- **不是完整節點圖引擎**：沒有獨立 node registry 檔；邏輯扁平寫在 `engine.py`。規格文件的 N1–N8 是目標模型，**程式是精簡版**。  
- `OptionalAIPrioritizer` **尚未接模型**，只 fallback FIFO（符合 Zero-AI）。  
- `start_brew_for_order` 要求 status 在 paid/preparing；**已 ready 再 confirm 會炸**。  
- qty split 依 `ORCH_SPLIT_QTY`；與 staff `cups_done` 語義可能不一致（一杯 job vs 一單多杯）。  

### 4. 錯誤

- 無品項 / 狀態不對 → `ValueError`  
- pay 路徑捕獲 orch 例外，**付款仍成功**  

### 5. 維護

- 改工作流：優先擴 `engine.py` + 保持 **關閉 AI 仍可跑**。  
- 驗證：

```bash
# 建立並付款一單後
curl -s -X POST http://127.0.0.1:8000/api/orders/<id>/confirm | jq
curl -s http://127.0.0.1:8000/api/workflow/runs | jq
```

---

## A6. `backend/app/config.py`

### 1. 定位

從**專案根** `.env` 載入（`ROOT = backend/app/../../`）。

### 2. 關鍵變數

| 前綴 | 用途 |
|------|------|
| `DEEPSEEK_*` | 可選 LLM |
| `STORE_*` | 店名/城市/`STORE_ID` |
| `MW_*` | Middleware 模式/adapter/重試/並行 |
| `ORCH_*` | 工作流、AI prioritizer、付款自動 dispatch、qty split |

### 3. 坑點

- bool 用 `"true"/"1"/"yes"` 字串；打錯就變 false。  
- `.env` **不要 commit**；以 `.env.example` 為準。  

---

## A7. `backend/app/ai_agent.py` + `prediction.py`

### 1. 定位

| 檔案 | 角色 |
|------|------|
| **ai_agent.py** | DeepSeek（OpenAI-compatible）多 agent：預測備料、採購、社群、行銷、點餐 chat、WhatsApp 客訴 |
| **prediction.py** | **純數值** 36 月 / Monte Carlo / 歷史外推（不需 API key） |

### 2. 邏輯

- 有 key → `OpenAI(base_url=DeepSeek)` + `response_format=json_object`  
- 無 key → 部分 rule fallback；部分 endpoint 直接 500  
- `run_order_chat` / `run_whatsapp_complaint_agent` 被顧客端與屏障強依賴  

### 3. 坑點

- JSON parse 失敗回 `{raw_text, parse_error}`，呼叫端要防。  
- **LLM 不可進出杯主路徑**（規格）；目前出杯不依賴 DeepSeek。  
- Agent prompt 與庫存/CRM schema 耦合，改表可能 silent 爛建議。  

### 4. 維護

```bash
curl -s http://127.0.0.1:8000/api/ai/status | jq
# configured:false 時不要當 bug
```

---

# B. 前端

## B1. `frontend/*.html`

### 1. 定位

| 檔案 | 角色 |
|------|------|
| `index.html` | 入口分流 |
| `customer.html` | 點餐、付款、支援、WhatsApp 客訴、可選 AI 對話點餐 |
| `staff.html` | 紅綠燈佇列、完成杯、機台鍵位圖 |
| `manager.html` | 接單播報、營運儀表、庫存 AI、防衝突 |

**無 bundler**；`python -m http.server` 靜態托管。  
**API_BASE** 多寫死或預設 `http://127.0.0.1:8000`（跨 port CORS 已在 main 開）。

### 2. 坑點

- **前端不知道 ARCH `task_cards` / jobs**（staff 主要吃 traffic light）。後端 `staff/queue` 已附 `task_cards`，UI **未必渲染**。  
- 狀態字串與後端 legacy 綁死。  
- 無 auth；任何能打到 8000 的人都能改單。  

### 3. 維護

- 改 API 欄位先 grep `fetch(` / `API_BASE`。  
- 驗證：Chrome DevTools Network；CORS 失敗先確認 `./be` origins 列表。  

---

# C. 運維腳本

| 腳本 | 行為 | 雷 |
|------|------|-----|
| `./be` | venv + `uvicorn app.main:app --reload --app-dir backend` | port 8000 佔用要 `./stop-be` |
| `./fe` | `http.server 3000` in `frontend/` | **不 proxy API**；前端必須指到 8000 |
| `stop-be` / `stop-fe` | kill listen port |  |

`PYTHONPATH` 指到 `backend`，import 名是 `app.*`。

---

# D. 規格對照（改碼時用）

| 規格概念 | 程式 |
|----------|------|
| POS SoR | `database.customer_orders` + receipts |
| task_cards | `domain_schema.task_cards` |
| machine_jobs | `domain_schema.machine_jobs` + `integration/` |
| event_log | `domain_schema.event_log` · API `/api/event-log` |
| brew_v1 | `orchestration/engine.py` |
| Zero-AI MVP | 出杯不需 DeepSeek；`ORCH_ENABLE_AI_PRIORITIZER=false` |
| Middleware A 應用內 | `MW_MODE=inprocess` · 無獨立服務 |

外部說明文件（非 repo 必備）：  
`Downloads/Ai coffee/AI_Cafe_架構文件_*` · `AI_Cafe_Middleware說明_*` · `AI_Cafe_AI_Workflow_Orchestration_*`

---

# E. 已知風險清單（接手優先修的）

1. **無 automated tests** — 回歸靠手動。  
2. **database.py 巨石** — 合併衝突與回歸重災區。  
3. **同步 DB on async routes** — 高載會卡。  
4. **Mock 機 ≠ 真機** — 接 vendor 前不要假設 production-ready。  
5. **雙狀態模型** — legacy UI vs ARCH 常數。  
6. **付款成功 / 編排失敗** 分裂 — 需店長補 `/confirm` 或重 dispatch。  
7. **出杯不扣 BOM 庫存** — 庫存模組與訂單模組未閉環。  
8. **無認證授權** — 僅限本地 demo。  

---

# F. 建議接手 30 分鐘路徑

1. 讀本文件 §0 + §D。  
2. `cp .env.example .env`（可先不填 DeepSeek）。  
3. `./be` + `./fe`，走一輪：顧客下單付款 → `/api/jobs` → `/api/task-cards` → staff 完成。  
4. 讀 `domain.py` → `orchestration/engine.py` → `integration/enqueue.py`。  
5. 需要改營運報表再碰 `database.py` 後半。  
6. 需要真機：開 `integration/adapters/vendor_rest.py`，不要改 orch 直連。  

---

# G. 快速指令備忘

```bash
cd /Users/tessasek/ai-coffee
source .venv/bin/activate   # 或依賴 ./be 自動 source
./be                        # :8000
./fe                        # :3000

curl -s localhost:8000/api/health | jq
curl -s localhost:8000/api/domain/constants | jq

# 乾淨 DB（會清資料）
# mv data/ai_coffee.db data/ai_coffee.db.bak && ./be
```

---

**— 交接文件結束 —**  
維護時請同步更新本檔「已知風險」與「規格對照」。路徑：`docs/HANDOVER.md`
