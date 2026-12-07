# MBTA 地鐵停駛與限速｜2023-01-01 至 2026-12-06

資料更新於 2026-12-07T17:28:44-05:00（美東時間）。

## 停駛集中在哪裡？

**停駛次數**

- Green · Brigham Circle – Fenwood Road　95 次
- Green · Fenwood Road – Mission Park　95 次
- Green · Mission Park – Riverway　95 次

**累計停駛時數**

- Green · Haymarket – Government Center　4569.37 小時
- Green · North Station – Haymarket　4563.95 小時
- Green · Blandford Street – Boston University East　3135.54 小時

**限速天數**

- Red · JFK/UMass – North Quincy　762 天
- Orange · Wellington – Assembly　745 天
- Green · North Station – Haymarket　727 天

## 熱點是怎麼形成的？

- Haymarket – Government Center 有 10 件有時長紀錄且不超過 6 小時、30 件達 24 小時，另有 661 天通報限速。主要事件為 mbta-519318（Green Line: Service is suspended between North Station and Government Center through October 12 for work on the Government Center Garage demolition. An accessible van is on standby to accommodate customers upon request.）、mbta-611483（Green Line: No train service between Medford/Tufts, Union Sq., and Park St., through Dec 20, for track work. Use shuttle buses between Medford/Tufts & North Station. Use the Orange Line downtown. Shuttles will not service Union Sq - use Routes 91 & 109.）、mbta-679818（Green Line: No trains between North Station & Babcock St (B), Kenmore (C+D), & Heath St (E) through December 22. Use buses between Babcock, Kenmore, Heath St (Rt 39) & Copley/Back Bay. Use Orange Line between Back Bay & North Station.）。
- North Station – Haymarket 有 7 件有時長紀錄且不超過 6 小時、30 件達 24 小時，另有 727 天通報限速。主要事件為 mbta-519318（Green Line: Service is suspended between North Station and Government Center through October 12 for work on the Government Center Garage demolition. An accessible van is on standby to accommodate customers upon request.）、mbta-611483（Green Line: No train service between Medford/Tufts, Union Sq., and Park St., through Dec 20, for track work. Use shuttle buses between Medford/Tufts & North Station. Use the Orange Line downtown. Shuttles will not service Union Sq - use Routes 91 & 109.）、mbta-679818（Green Line: No trains between North Station & Babcock St (B), Kenmore (C+D), & Heath St (E) through December 22. Use buses between Babcock, Kenmore, Heath St (Rt 39) & Copley/Back Bay. Use Orange Line between Back Bay & North Station.）。
- Blandford Street – Boston University East 有 20 件有時長紀錄且不超過 6 小時、19 件達 24 小時，另有 433 天通報限速。主要事件為 mbta-549108（Green Line B Branch: Service is suspended between Copley and Babcock St through Friday, March 8, due to track work. Trains will operate between BC and Babcock St. Use shuttles between Babcock St and Copley.）、mbta-679818（Green Line: No trains between North Station & Babcock St (B), Kenmore (C+D), & Heath St (E) through December 22. Use buses between Babcock, Kenmore, Heath St (Rt 39) & Copley/Back Bay. Use Orange Line between Back Bay & North Station.）、mbta-547613（Green Line: No trains between North Station and Babcock St (B), Kenmore (C+D), and Heath St (E), Jan 16-28, due to track work. Use buses for service to Copley/Back Bay. Use Orange Line between Back Bay and North Station.）。

## 復駛後有什麼可觀測的變化？

200/725 件定位到區段的停駛可配對（27.6%）。表中的秒數為各事件與方向之「復駛後減復駛前」的中位數。

| 區段 | 行車時間（秒） | 班距（秒） | 比較筆數 | 方向或事件間同時有增減 |
| --- | ---: | ---: | ---: | --- |
| JFK/UMass – North Quincy | -3 | -8.5 | 72 | 有 |
| Broadway – Andrew | -1.1 | -2.65 | 60 | 有 |
| Andrew – JFK/UMass | -1.25 | -9.1 | 60 | 有 |
| Haymarket – Government Center | +0 | +2 | 58 | 有 |
| North Station – Haymarket | +0 | +4.5 | 58 | 有 |
| Quincy Adams – Braintree | +0.85 | -14.9 | 52 | 有 |
| North Quincy – Wollaston | -0.5 | -0.25 | 52 | 有 |
| Quincy Center – Quincy Adams | -1 | -8.5 | 52 | 有 |

數值反映觀測變化。施工因果效果需要獨立研究設計。

## 資料品質與查核

- 限速來源在 1436 天中有 1320 天提供至少一筆紀錄。
- 810 件事件中，9 件僅能定位路線（1.1%），14 件至少有一段缺少結束時間（1.7%），101 件至少有一段使用估計或不確定的結束時間（12.5%），481 件至少有一段時長截算至公告撤回（59.4%）。
- Tracker 共 186 條區間，109 條的區段與服務日期皆有對應，45 條部分相符。[逐筆對照](tracker-audit.csv)
- [原始公告與事件 ID](events.csv) · [區段統計](segments.csv) · [限速紀錄](restrictions.csv) · [行車配對與樣本](comparisons.csv)
