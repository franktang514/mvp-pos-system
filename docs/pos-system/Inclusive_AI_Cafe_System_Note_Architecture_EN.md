# Inclusive AI Café System — System Note & Architecture (EN)

**Location:** `docs/pos-system/`  
**PDFs:**  
- [Inclusive_AI_Cafe_System_Note_Architecture_EN.pdf](./Inclusive_AI_Cafe_System_Note_Architecture_EN.pdf)  
- [Inclusive_AI_Cafe_System_Note_Architecture_ZH.pdf](./Inclusive_AI_Cafe_System_Note_Architecture_ZH.pdf) (中文版)

**Diagram source:** [architecture.mmd](./architecture.mmd)

## Summary
Staff-first accessible POS (system of record) + customer QR/web + middleware + robotic AI orchestration + coffee machine + analytics. Designed so people with disabilities can work as operators/leads, not only as a generic F&B POS.

## Modules
1. Customer ordering (web/QR)  
2. Accessible POS interface (SoR)  
3. Middleware / integration  
4. Robotic AI orchestration  
5. Coffee machine execution  
6. Database / analytics / monitoring  

## Accessibility
Voice in + text mirror, visual task cards, multi-disability support (hearing, vision, mobility, cognitive).

## Data flow (short)
Customer order → **POS** → middleware → robotic AI → coffee machine → status → POS/task board → analytics.

See PDF for full note, Mermaid diagram, assumptions and open questions.
