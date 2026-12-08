# 波士頓 MBTA 地鐵停駛與限速分析

[線上互動地圖](https://mbta-shutdown-atlas.netlify.app/) · [English](README.md)

## 專案概覽

期中考、期末考，或準備去參加萬聖節活動時，原本就不好調整的行程，有時又遇上 MBTA 施工停駛或改搭接駁車。我想知道哪些路段經常停駛、列車服務中斷多久，以及計畫性停駛是否容易碰上乘車需求較高的時段。

隨附快照涵蓋 **2023-01-01 至 2026-12-06**，收錄紅線（Ashmont、Braintree 支線）、橘線、藍線與綠線 B、C、D、E 支線的停駛、封站與限速資料。互動地圖可按日期、路線、支線和地區探索事件。各區段可追溯至公告，並在資料足夠時比較復駛前後的行車時間與班距。

目前回答三個問題。

- 哪些區段最常停駛，哪些區段累計受影響最久？
- 限速持續多久，在哪些區段反覆發生，又與哪些停駛重疊？
- 復駛後，同一路段和方向的行車時間與班距有什麼變化？

考試、活動與乘車需求是否和停駛時段重疊，留待加入相應的行事曆及乘車資料後檢驗。

## 開始使用

若要在本機使用 `web/data/` 隨附的資料快照，請用 **Python 3.10 或更新版本**啟動地圖。

1. 在 Windows 檔案總管開啟專案資料夾，在空白處按右鍵選「在終端機開啟」。目前目錄應包含 `README.md`、`mbta/` 和 `web/`。
2. 在 PowerShell 執行下列指令。

   ```powershell
   python -m http.server 8765 --bind 127.0.0.1 --directory web
   ```

3. 保持終端機開著，在瀏覽器開啟[互動地圖](http://127.0.0.1:8765/)。用完後按 `Ctrl+C` 關閉伺服器。

**要修改資料日期時**，請在[重跑資料流程](#重跑資料流程)的指令指定 `--from` 和 `--to`。重建後將 `web/data/` 提交並推送到 `main`，就能更新線上地圖使用的資料快照。

試著把日期設為 **2024 年 9 月 6–29 日**，選紅線 Braintree 支線，再查看 JFK/UMass 至 Braintree 的區段。點選地圖或排名後，可在「逐筆事件」核對公告。用「連續區段」選兩站，再切到「比較」加入其他區段。共線路段會依所選支線和頁面篩選計數。把游標放在地圖上即可用滾輪縮放。右上角可切換英文、繁體中文、簡體中文和西班牙文，切換時會保留篩選、選取及地圖位置。

點語言選單旁的月亮或太陽，可切換亮色和深色模式。首次開啟會跟隨系統外觀，手動切換後，瀏覽器會記住選擇。寬螢幕上，右側區段清單較高時，地圖會利用多數額外空間，減少下方留白。

連接埠 8765 若已被使用，同時更改指令和網址中的連接埠。OpenStreetMap 街道底圖需要網路，路線、行政區邊界與隨附資料可離線使用。

## 資料來源

| 來源 | 用途 |
| --- | --- |
| MBTA LAMP | 服務公告與列車實績。[資料入口](https://performancedata.mbta.com/) · [欄位字典](https://github.com/mbta/lamp/blob/main/Data_Dictionary.md) |
| MBTA 每日限速紀錄 | 限速通報、解除日期、方向與影響區段。[ArcGIS 資料](https://www.arcgis.com/home/item.html?id=83b729560080401e903345f1058b5cc8) |
| MBTA 歷史 GTFS | 依事件日期取得站點、支線和路線幾何。[歷史版本索引](https://cdn.mbta.com/archive/archived_feeds.txt) |
| MassGIS 與波士頓規劃部門 | 市鎮和規劃鄰里邊界。[市鎮邊界](https://www.mass.gov/info-details/massgis-data-municipalities) · [規劃鄰里](https://gis.bostonplans.org/hosting/rest/services/Hosted/Boston_Neighborhood_Boundaries/FeatureServer) |
| TransitMatters Shutdown Tracker | 核對大型計畫性停駛的日期與起訖站。[Shutdown Tracker](https://mbtashutdowns.info/) |

## 分析結果與匯出

隨附快照收錄 **810** 件停駛與封站事件、**121** 個站間區段、**759** 筆限速通報。725 件可定位到站間的停駛中，200 件達到復駛配對門檻（27.6%），共產出 3,103 筆比較。[一頁結果摘要（英文）](web/data/summary.md)

| 檔案 | 一列代表什麼 |
| --- | --- |
| [events.csv](web/data/events.csv) | 一件合併後的事件，包含公告 ID、生效區間、接駁資訊與來源 |
| [segments.csv](web/data/segments.csv) | 一個站間區段，包含停駛與限速指標及相關事件 ID |
| [restrictions.csv](web/data/restrictions.csv) | 一筆限速通報，包含通報日、解除日、影響範圍與相關事件 |
| [monthly.csv](web/data/monthly.csv) | 一個月份、統計維度、維度值與事件類型的組合 |
| [comparisons.csv](web/data/comparisons.csv) | 一個事件、站間區段、營運服務及方向的復駛前後比較 |
| [tracker-audit.csv](web/data/tracker-audit.csv) | 一筆 TransitMatters 紀錄及其與公告的對照結果 |

地圖可匯出符合當前日期、篩選條件和選取範圍的 CSV。同一事件可能出現在多個月份、區域或路線。計算跨組事件總數時，請按事件 ID 去重。

## 分析口徑與限制

- **停駛與封站**依 MBTA 公告的生效區間和歷史 GTFS 定位，並合併符合條件的公告版本。計畫性、突發與原因未明依公告欄位和文字判定。估算實際施工工時需另取得維修工單或工程紀錄。
- **停駛時數**會合併同一分析範圍內重疊的公告區間。選取多段時，時數代表至少一段受影響的時間。缺少終點的事件只計次數。若區間已開始但公告在預定結束前撤回，時數截算至撤回並加註。快照中的 481 件事件至少包含一個這類區間（59.4%），解讀時數排名時可回查原公告。
- **限速天數**按來源有紀錄的日期計算。1,436 個分析日中，1,320 天至少有一筆來源紀錄。此快照的限速通報最晚記錄至 2026-10-31。整段篩選期間缺少來源紀錄時，地圖顯示「無資料」，區段 CSV 的限速指標留空。復發指同一區段與方向在前次限速解除後另有新通報。停駛和限速的重疊以波士頓當地日期、共用站點或區段及支線判定，雙方都有明確方向時也須相符。
- **復駛比較**在同一站間區段、營運服務及方向，使用停駛前後各 28 天內相同星期與兩小時時窗配對。若明確區間完整覆蓋同一影響範圍內較不確定的公告區間，以明確區間判定配對資格。每個指標至少要有 3 對時窗，且前後各有 20 筆有效觀測。比較描述觀測到的變化，估計施工效果需另設對照。

大型停駛另以 TransitMatters 的起訖站與服務日核對，凌晨 3 點前歸前一個服務日。人工抽查包含 2024 年 9 月 6–29 日紅線 JFK/UMass 至 Braintree，以及 2023 年 1 月 14–15 日橘線 Back Bay 至 North Station。[波士頓市 311 紅線公告](https://www.boston.gov/sites/default/files/file/2024/08/RL0924%20JFK_UMass%20%28Ashmont%29%20to%20Braintree-%20ONS_311%20Talking%20Points.pdf) · [橘線停駛報導](https://www.wcvb.com/article/mbta-announces-upcoming-weekend-service-changes-on-orange-green-red-lines-in-january/42378863)

## 專案結構

```text
.
├── README.md             英文說明
├── README.zh-TW.md        繁體中文說明
├── requirements.txt      Python 套件需求
├── refresh_netlify.py    手動部署站點用的選用資料更新腳本
├── mbta/                 Python 資料流程
│   ├── __main__.py       命令列入口與建置流程
│   ├── sources.py        來源下載與快取
│   ├── network.py        歷史 GTFS、站間區段與地理邊界
│   ├── alerts.py         停駛與封站公告整併
│   ├── restrictions.py   限速資料與重疊比對
│   ├── performance.py    復駛前後配對
│   └── report.py         指標彙總與報表
├── web/                  互動地圖
│   ├── index.html        地圖入口
│   ├── app.js            篩選、選取與匯出
│   ├── map.js            Leaflet 地圖與操作
│   ├── model.js          指標、日期與重疊規則
│   ├── view.js           圖表、逐筆事件與結果
│   ├── locale.js         介面翻譯
│   ├── theme.js          系統外觀與主題偏好
│   ├── styles.css        介面樣式
│   ├── vendor/           隨附的 Leaflet 檔案
│   └── data/             隨附的地圖快照、CSV 與結果摘要
├── tests/                Python 與 JavaScript 測試
├── .cache/               本機下載與衍生快取，由 Git 忽略
└── .venv/                本機 Python 虛擬環境，由 Git 忽略
```

## 重跑資料流程

此次重建的本機快取約占 **10 GiB**，下載和暫存檔還需要額外空間。原始下載與衍生快取預設寫入專案所在磁碟的 `.cache/`。專案在 `C:` 就會占用 `C:` 的空間。`web/data/` 是地圖讀取的輸出，目前隨附快照約 7.4 MiB。只開啟現成地圖可直接使用該快照。

資料流程使用 Python 3.10–3.12。首次設定環境時，在專案根目錄的 PowerShell 執行前兩行。重建地圖時執行最後一行。要調整日期時，替換 `--from` 和 `--to` 的值，範圍包含起訖日。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m mbta --from 2023-01-01 --to 2026-12-06
```

若要把大部分用量放到其他磁碟機或磁碟區，例如 `D:`，可在建置時指定快取位置。

```powershell
.\.venv\Scripts\python.exe -m mbta --from 2023-01-01 --to 2026-12-06 --cache 'D:\MBTA-cache'
```

預設的虛擬環境和地圖輸出分別位於 `.venv/` 與 `web/data/`。使用 `--cache` 可指定下載與衍生快取的位置。日後加上 `--offline` 重算時，沿用同一個快取路徑。

更新會檢查 LAMP 公告的 ETag、ArcGIS 限速項目的 `modified`、列車日檔的 `last_modified` 和檔案大小，並重用已快取的歷史 GTFS。建置完成後重新整理瀏覽器以載入新資料。輸出目錄在重建時會整份替換，個人筆記和自訂分析請放在其他目錄。

- 本機快取已涵蓋所選日期時，可在重建指令加上 `--offline`。
- 另存一段日期的結果可用 `.\.venv\Scripts\python.exe -m mbta --from 2024-01-01 --to 2024-12-31 --output results/2024`。預設地圖讀取 `web/data/`。
- 加上 `--skip-performance` 可略過列車日檔與復駛配對。已有完整快照時，請用 `--output` 指定另一個目錄。

## 部署到 Netlify

線上地圖會發布 `web/` 內的靜態網頁與資料快照。在原有的 Netlify 專案連結這個 GitHub 儲存庫，正式分支設為 `main`、發布目錄設為 `web`，Base directory 和 Build command 留空。啟用自動發布後，推送到 `main` 就會發布已提交的網頁與資料。更新資料時，先在本機執行 Python 資料流程，再提交並推送新的快照。[Netlify 部署欄位說明](https://docs.netlify.com/build/configure-builds/overview/#build-settings)

若有採用手動部署的站點，先用 `netlify login` 登入，再於上述 Python 環境執行 `python refresh_netlify.py YOUR-SITE-NAME`。腳本會讀取站點的公開資料快照，並在暫存目錄重建。若資料內容、日期範圍或來源涵蓋情況有變化，就會將新快照連同本機網頁一起發布。

## 測試

完成 Python 環境設定後執行。JavaScript 測試需 Node.js 22 或更新版本。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test "tests/*.test.mjs"
```

## 未來工作

1. **檢驗計畫性停駛是否集中在高需求時段。** 分開定義通勤尖峰、各校期中與期末，以及萬聖節活動時窗。以校曆、考試排程與活動日期界定時段，並事先指定受影響的車站和方向。按相同站間、方向、星期、時段與相近季節選對照日，計算每 100 小時基準排定營運中的停駛時數。若取得分時進站量，以可比的未停駛日估計需求。萬聖節可先逐年呈現各次停駛案例。
2. **量化公告時間與復駛樣本的不確定性。** 並列只納入明確終點與納入其他可用終點的停駛時數排名。按路線、事件類型與時段公布復駛比較的納入率和排除原因，並以事件或工程計畫為單位估計結果的不確定性。
3. **提高重跑的可重現性，保護自訂檔案。** 將原始來源與歷史 GTFS 的版本、雜湊及解析器版本納入衍生快取的判定。在每次輸出記錄資料來源版本與依賴環境，並將重建時的檔案替換限制在已知的建置產物。
