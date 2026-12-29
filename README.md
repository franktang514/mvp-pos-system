# AI Coffee — 顧客端 + 店長營運中心

本地 Web App：顧客自助點餐付款、無障礙語音／打字支援；店長即時接單、語音播報、營運儀表板與預測。

預測邏輯參考 Colab（36 個月模型 + Monte Carlo）。

對齊 finalized：`AIC-POS-SYS-001`（系統）、`AIC-MW-001-ZH v1.1`（Middleware）、`AIC-ORCH-001-ZH v1.1`（Workflow）。  
MVP 可 **零 LLM** 出杯；機器預設 **MockAdapter**；派工預設 **FIFO**；無 recipe 走 **ManualBrew**。

---

## 專案結構

```
ai-coffee/
├── be / fe / stop-*     ← 啟動／停止腳本
├── backend/
│   ├── app/
│   │   ├── main.py              ← 入口（middleware + include routers）v1.2
│   │   ├── routers/             ← HTTP 路由（按域拆分）
│   │   ├── db/                  ← 連線層（WAL）+ 域 facade
│   │   ├── middleware/          ← X-Request-ID + 結構化 access log
│   │   ├── domain.py            ← ARCH 狀態／recipe 常數
│   │   ├── domain_schema.py     ← task_cards / machine_jobs / event_log
│   │   ├── database.py          ← POS SoR 業務函式（相容 re-export）
│   │   ├── integration/         ← Middleware（mock + vendor_rest skeleton）
│   │   ├── orchestration/       ← brew_v1
│   │   ├── ai_agent.py · prediction.py
│   │   └── …
│   └── tests/                   ← pytest（pay → job 冪等）
├── frontend/                    ← 靜態頁；static/api_base.js 可設 API
├── data/                        ← SQLite（WAL）
├── docs/                        ← HANDOVER / TECHNICAL_SPEC
└── requirements.txt
```

### 測試

```bash
cd /Users/tessasek/ai-coffee
source .venv/bin/activate   # 若尚未
pip install -r requirements.txt
PYTHONPATH=backend pytest backend/tests -v
```

### 前端 API 位址

預設 `http://127.0.0.1:8000`。可改：

- URL 參數：`http://127.0.0.1:3000/customer.html?api=http://192.168.1.10:8000`（會寫入 localStorage）
- 或瀏覽器：`AI_COFFEE_SET_API_BASE('http://host:8000')`

### 與規格文件對齊（ARCH / ORCH / Middleware）

| 規格 | 程式位置 | 重點 |
|------|----------|------|
| **AIC-POS-SYS-001** | POS SoR、顧客／員工 UI | POS 為唯一訂單真相；任務板不直連機器 |
| **AIC-ORCH-001-ZH v1.1** | `orchestration/` | `brew_v1` 節點；ManualBrew；FIFO；取餐確認；AI 可關 |
| **AIC-MW-001-ZH v1.1** | `integration/` | 202 入列、冪等、CAS 派工、合法狀態機、錯誤碼、凍結 |

付款後預設自動跑編排 + Mock 出杯（`ORCH_AUTO_DISPATCH_ON_PAY=true`）。

常用 API：

- `POST /api/orders/{id}/confirm` — 確認出品（編排+Middleware）
- `POST /api/orders/{id}/pickup` — 取餐確認（不呼叫機器）
- `GET /api/task-cards` / `POST /api/task-cards/{id}/complete`
- `GET /api/jobs` · `POST /internal/v1/jobs/from-order`（**202**）
- `POST /internal/v1/machine/events` — 機器 webhook
- `GET /api/workflow/runs` · `GET /api/event-log`
- `GET /api/domain/constants` — 狀態枚舉／錯誤碼
- `POST /api/queue/hold` · `POST /api/queue/resume`

| 服務 | 指令 | 網址 |
|------|------|------|
| **Backend** | `./be` | http://127.0.0.1:8000 |
| **Frontend** | `./fe` | http://127.0.0.1:3000 |
| **入口** | | http://127.0.0.1:3000 |
| **顧客端** | | http://127.0.0.1:3000/customer.html |
| **員工平板** | | http://127.0.0.1:3000/staff.html |
| **店長端** | | http://127.0.0.1:3000/manager.html |

---

## 下次如何開啟（兩步驟）

需要 **兩個 Terminal 視窗**。

### ① Terminal 1 — 開 Backend

```bash
cd /Users/tessasek/ai-coffee
./be
```

看到 `Uvicorn running on http://127.0.0.1:8000` 即可。

### ② Terminal 2 — 開 Frontend

```bash
cd /Users/tessasek/ai-coffee
./fe
```

### ③ 開瀏覽器

打開：**http://127.0.0.1:3000**

- 選 **顧客端** → 點餐、付款、請求店長支援、WhatsApp AI 客訴  
- 選 **員工平板** → 紅綠燈排單（紅／黃／綠 + 咖啡機數字鍵）  
- 選 **店長端** → 現場服務 + 防衝突屏障（WhatsApp AI）+ 營運功能  

（網頁會打 API：http://127.0.0.1:8000）

### 停止

- 各 Terminal 按 `Ctrl + C`，或：

```bash
./stop-be
./stop-fe
```

---

## 第一次安裝（只需一次）

```bash
cd /Users/tessasek/ai-coffee
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
chmod +x be fe stop-be stop-fe
```

---

## 常見問題

**`Address already in use` / port 被占用**

```bash
./stop-be    # 清 8000
./stop-fe    # 清 3000
# 再 ./be  /  ./fe
```

**前端開了但資料載不入**

- 確認 Backend 已開：瀏覽器開 http://127.0.0.1:8000/api/health  
  應看到 `{"status":"ok",...}`

**改 port**

```bash
BE_PORT=8001 ./be
FE_PORT=3001 ./fe
```

若改了 Backend port，請同步改 `frontend/index.html` 裡的 `window.API_BASE`。

---

## DeepSeek API Key（AI Agent）

1. 複製範本並編輯：

```bash
cp .env.example .env
# 用編輯器打開 .env，填入：
# DEEPSEEK_API_KEY=sk-xxxxxxxx
```

2. 重啟 backend：`./stop-be && ./be`

3. 確認設定：開啟 `http://127.0.0.1:8000/api/ai/status`，`configured` 應為 `true`。未設定有效 Key 時會使用規則式備援。

4. 開啟網站 → **AI Agent** 分頁

| Agent | 功能 |
|-------|------|
| 精準銷量預測 | POS + 天氣 + 節慶 → 時段/品項需求、備料、即期品促銷建議 |
| 智能採購叫貨 | 庫存 + 預測 → 叫貨時機/數量、採購清單、提醒 |
| 配送最佳化 | 鮮度與歷史配送 → 最適到貨時機與數量 |
| **社群評價回覆** | 監控 Google Maps / Facebook 評價 → 自動草稿回覆 + 節慶促銷文案 |
| **精準行銷** | 依會員分群消費習慣 → 個性化優惠券 + 發送文案 |

未設定 API Key 時會自動使用**離線規則引擎**，功能仍可試用。

## Stripe 支付（測試模式）

顧客結帳會轉到 Stripe 託管付款頁。付款後 Stripe 將顧客導回成功網址，後端再用 Secret Key 向 Stripe 查詢 Checkout Session，核對測試模式、Session、訂單、金額及幣別後才會標記為已付款。此流程僅接受 `sk_test_` 測試密鑰，不是正式收款設定。

1. 在 Stripe 測試模式取得 Secret key，並在本機 `.env` 加入（不要覆蓋已有的 DeepSeek 設定）：

```env
STRIPE_SECRET_KEY=sk_test_...
STRIPE_CURRENCY=hkd
```

2. 確認 `STRIPE_SUCCESS_URL` 含有 `{CHECKOUT_SESSION_ID}`，然後重新啟動 backend。查詢設定狀態：`http://127.0.0.1:8000/api/payments/stripe/status`。

3. 啟動前端，顧客端選飲品並按「前往 Stripe 付款」。Stripe 測試卡可使用 `4242 4242 4242 4242`、任意未來到期日及任意 CVC。測試卡不會產生真實扣款。付款後回到成功頁時，前端會把 Session ID 送到後端，由後端向 Stripe 查證後更新訂單。

注意：此流程不使用 Webhook Secret 或 Stripe CLI。若顧客付款後沒有返回成功頁，系統不會收到通知，訂單會暫時保持待付款；顧客返回頁面後可刷新重試確認。不要把 `.env` 或任何密鑰放在前端或提交至版本庫。此應用目前沒有登入權限，不可直接公開部署或用於正式收款。

---

## 功能

### 顧客端
| 功能 | 說明 |
|------|------|
| 菜單點餐 | 選擇咖啡加入購物車（鍵盤 Tab／Enter／方向鍵可用） |
| **語音點餐** | 直接說話下單（例：「兩杯美式」「一杯拿鐵少冰」「確認下單」） |
| 付款下單 | Stripe 測試模式託管結帳；成功回跳後由後端查證 Session，再更新付款狀態並送交製作 |
| 請求店長支援 | 浮動按鈕；**語音或打字**聯絡店長 |
| **WhatsApp 反映問題** | 客訴走 AI 客服，無需櫃檯爭執（防衝突屏障） |
| 語音朗讀 | 瀏覽器 TTS 確認加入購物車／訂單成立（可開關） |
| 訂單狀態 | 本機記住近期訂單，顯示製作／可取餐狀態 |
| WCAG 無障礙 | 字體放大、高對比、讀屏 ARIA、鍵盤導航 |

### 員工平板（認知減負）
| 功能 | 說明 |
|------|------|
| **紅綠燈排單** | AI 依等候時間／無障礙優先算出紅、黃、綠任務 |
| 大數字按鍵 | 對應全自動咖啡機 1–9 號鍵，不必記食譜 |
| 做完了 | 逐杯完成；全部完成 → 可取餐 |
| 防衝突提示 | 介面標明客訴由 WhatsApp AI，員工無需面對爭執 |

| 顏色 | 意思 |
|------|------|
| 🔴 紅 | 立刻做（等太久或需優先） |
| 🟡 黃 | 接著做 |
| 🟢 綠 | 現在做／排隊中 |

### 店長端
| 頁面 | 說明 |
|------|------|
| **現場服務** | 即時顧客訂單、**語音播報新單**、支援台語音／打字回覆 |
| **防衝突屏障** | WhatsApp AI 客訴台、模擬客訴、升級／結案 |
| 儀表板 | 累計杯數、營業額、趨勢圖、Pie Chart；自動生成今日 DeepSeek 成效摘要（API 不可用時使用本地規則摘要） |
| 每日整理 | 熱門品項、時段、付款、排行 |
| 收據 / POS | 開單、列印、作廢 |
| **AI Agent** | 銷量預測、智能採購、配送最佳化（DeepSeek） |
| 產品管理 | 產品目錄與成本 |
| 每日數據 | 依產品或總量輸入 |
| 歷史預測 | 依近 30 日趨勢外推 |
| 36 月模型 | Colab 參數可調、回本預估 |
| Monte Carlo | ROI / NPV / IRR / 回本機率 |

### 無障礙說明（WCAG 導向）

系統依循國際 **WCAG（網頁內容無障礙指南）** 精神，讓點餐介面與手機內建輔助功能相容（類似 Uber Eats、Foodpanda、inline、Ocard 等常見做法）：

| 能力 | 說明 |
|------|------|
| **讀屏軟體友善** | 完整替代文字（圖示 `role="img"` + `aria-label`）與 ARIA 標籤／`aria-live`。相容 iOS **VoiceOver**、Android **TalkBack**，可聽取菜單、調整份量並送出訂單 |
| **高對比與字體縮放** | 介面提供 **A+／A−**（100%／125%／150%）與**高對比模式**；亦支援瀏覽器／系統字體放大。色彩目標對比度 **≥ 4.5:1**，方便低視能或高齡顧客 |
| **鍵盤與單指導航** | 全鍵盤操作（**Tab** 切換、**Enter** 確認、**方向鍵**瀏覽菜單、**Escape** 關閉對話框）；觸控按鈕加大點擊區，不需依賴滑鼠精準點擊 |

其他：
- 語音輸入／朗讀使用瀏覽器 Web Speech API（建議 **Chrome / Edge**，並允許麥克風）
- 跳過連結（Skip link）、焦點陷阱（支援對話框）、偏好設定會記在本機
- 顧客可填寫「無障礙需求」，店長訂單卡會醒目標示

### 認知減負 · 智障／自閉症友善（重點）

| 設計 | 說明 |
|------|------|
| **紅綠燈排單系統** | AI 在背景算好時間與優先次序 → 平板紅／黃／綠色塊。員工不記食譜、不排次序，只跟顏色按全自動咖啡機 |
| **防衝突屏障** | 點單僅經 **WebApp**；客訴由 **WhatsApp AI** 處理，阻絕「突發社交衝突」 |

相關 API：`GET /api/staff/queue`、`POST /api/staff/orders/{id}/complete-cup`、`POST /api/whatsapp/complaints`、`GET /api/cognitive/barrier`


## POS / System architecture docs

Inclusive AI Café system note (EN + 中文) and Mermaid architecture:

- [`docs/pos-system/Inclusive_AI_Cafe_System_Note_Architecture_EN.pdf`](docs/pos-system/Inclusive_AI_Cafe_System_Note_Architecture_EN.pdf)
- [`docs/pos-system/Inclusive_AI_Cafe_System_Note_Architecture_ZH.pdf`](docs/pos-system/Inclusive_AI_Cafe_System_Note_Architecture_ZH.pdf)
- [`docs/pos-system/architecture.mmd`](docs/pos-system/architecture.mmd)
- Index: [`docs/pos-system/README.md`](docs/pos-system/README.md)
