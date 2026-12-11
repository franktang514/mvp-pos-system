# 共融 AI 咖啡店系統 — 系統說明與架構（中文）

**目錄：** `docs/pos-system/`  
**PDF：**  
- [英文版 System Note](./Inclusive_AI_Cafe_System_Note_Architecture_EN.pdf)  
- [中文版 System Note](./Inclusive_AI_Cafe_System_Note_Architecture_ZH.pdf)

**架構圖原始檔：** [architecture.mmd](./architecture.mmd)

## 摘要
以員工為先的無障礙 POS（正式記錄系統）＋ 顧客 QR／網頁 ＋ 中介層 ＋ 機械人 AI 協調 ＋ 咖啡機 ＋ 分析監控。目標是讓殘疾人士更容易擔任前線／店長，而非一般餐飲 POS。

## 模組
1. 顧客點餐（網頁／QR）  
2. 無障礙 POS（System of Record）  
3. 中介層／整合  
4. 機械人 AI 協調  
5. 咖啡機執行  
6. 資料庫／分析／監控  

## 無障礙
語音輸入＋文字同步、可視化任務卡、支援聽障／視障／肢體／認知等需求。

## 資料流（簡）
顧客下單 → **POS** → 中介層 → 機械人 AI → 咖啡機 → 狀態回 POS／任務板 → 分析層。

完整內容、Mermaid 圖、假設與待決問題見 PDF。
