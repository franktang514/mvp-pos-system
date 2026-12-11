```mermaid
flowchart TB
    subgraph Frontend["前端互動介面"]
        Customer["顧客點餐介面<br>Web / QR / 櫃檯"]
        POS["無障礙 POS 系統<br>訂單 / 付款 / Menu / 正式狀態"]
        Board["共融工作卡板<br>視覺卡片 / 文字顯示 / 語音支援"]
    end

    subgraph Core["系統核心 & 中台"]
        MW["Middleware / 整合層<br>資料正規化 / 路由 / 重試 / 對帳"]
        Engine["工作流編排引擎<br>配方邏輯 / 排隊 / 任務規劃"]
    end

    subgraph Hardware["硬體設備執行層"]
        CoffeeMachine["咖啡機執行層<br>全自動萃取 / 自動打奶"]
        Printer["數碼印花執行層<br>可食用色素噴印"]
    end

    subgraph DataLayer["數據監控與分析"]
        Analytics["分析與監控<br>製作時間 / 故障紀錄 / 使用量 / 趨勢"]
    end

    Customer -- "1. 點餐 / 圖片 / 標語" --> POS
    POS -- "2. 訂單事件、付款狀態" --> MW
    MW -- 狀態更新 --> POS
    MW -- "3. 確認、重複請求、共融模式設定" --> Engine
    Engine -- "4a. 機器指令" --> CoffeeMachine
    Engine -- "4b. 印花圖片指令" --> Printer
    Engine -- "4c. 工作卡片推送" --> Board
    CoffeeMachine -- "5a. Telemetry、開始、完成、錯誤" --> MW
    Printer -- "5b. 列印完成 / 狀態" --> MW
    Board -- "5c. 店員確認 / 完成點擊" --> MW
    CoffeeMachine -- 設備 Telemetry --> Analytics
    Printer -- 耗材與列印狀態 --> Analytics
    POS -- 銷售與訂單紀錄 --> Analytics
    MW -- 營運綜合數據 --> Analytics
```
