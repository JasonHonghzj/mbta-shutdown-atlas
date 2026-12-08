# Boston MBTA Subway Shutdowns and Speed Restrictions

[Live demo](https://mbta-shutdown-atlas.netlify.app/) · [繁體中文](README.zh-TW.md)

## Project Overview

I started this project after running into MBTA construction shutdowns at times when changing plans was difficult, including around midterms, finals, and Halloween.

The bundled snapshot covers **2023-01-01 through 2026-12-06** on the Red Line (Ashmont and Braintree branches), Orange Line, Blue Line, and Green Line B, C, D, and E branches. The interactive map connects shutdowns, station closures, and speed restrictions to historical track segments and their source records.

It addresses three questions.

- Which segments shut down most often, and which accumulate the most closure hours?
- Where do speed restrictions persist, recur, or overlap with shutdowns?
- How do travel times and headways change after reopening on the same segment and in the same direction?

Testing whether planned shutdowns cluster around exams or major events requires academic and event calendars. Ridership data would show whether those periods also have higher demand.

## Quick Start

To open the map locally with the bundled snapshot in `web/data/`, run this command with **Python 3.10 or newer** from the repository root.

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory web
```

Keep the terminal open and visit the [local map](http://127.0.0.1:8765/). Press `Ctrl+C` in the terminal to stop the server. If port 8765 is in use, change it in both the command and the address. The bundled data, transit routes, and boundaries work offline. The optional OpenStreetMap street basemap requires an internet connection.

**To change the data dates**, set `--from` and `--to` when you [rebuild the data](#rebuild-the-data). Commit the rebuilt `web/data/` files and push them to `main` to publish the new snapshot to the live demo.

To explore a documented shutdown, select **September 6–29, 2024**, the **Red Line**, and the **Braintree** branch. Inspect the segments from JFK/UMass to Braintree and open **Event evidence** to check the alerts. Use the mouse wheel over the map to zoom. Select **Corridor** to analyze the segments between two stations, or use **Compare** to add more segments. Corridor selections respect the selected branch on shared tracks and apply the active filters. The map supports English, Traditional Chinese, Simplified Chinese, and Spanish.

Use the moon or sun button next to the language menu to switch between light and dark mode. The page follows your system appearance until you choose a theme, then remembers your choice in that browser. On wide screens the map uses most of the extra space created when the segment list is taller.

## Data Sources

- MBTA service alerts and observed train movements come from the **LAMP data platform**. [Data portal](https://performancedata.mbta.com/) · [Data dictionary](https://github.com/mbta/lamp/blob/main/Data_Dictionary.md)
- The MBTA publishes daily track speed restrictions and historical transit feed snapshots. [Daily speed restrictions](https://www.arcgis.com/home/item.html?id=83b729560080401e903345f1058b5cc8) · [Historical GTFS](https://cdn.mbta.com/archive/archived_feeds.txt)
- Municipal and neighborhood boundaries support geographic filters. [MassGIS municipalities](https://www.mass.gov/info-details/massgis-data-municipalities) · [Boston planning neighborhoods](https://gis.bostonplans.org/hosting/rest/services/Hosted/Boston_Neighborhood_Boundaries/FeatureServer)
- TransitMatters provides a reference for the dates and endpoints of planned shutdowns. [Shutdown Tracker](https://mbtashutdowns.info/)

## Results and Exports

The bundled snapshot contains **810 shutdown and station closure events**, **121 station-to-station segments**, and **759 speed restriction reports**. Of the 725 shutdowns assigned to a segment, 200 (27.6%) met the reopening comparison criteria, yielding 3,103 comparisons. The [one-page results summary](web/data/summary.md) includes segment rankings, reopening comparisons, and data quality checks.

| File | One row represents |
| --- | --- |
| [events.csv](web/data/events.csv) | A consolidated event with alert IDs, effective intervals, shuttle information, and sources |
| [segments.csv](web/data/segments.csv) | A station-to-station segment with shutdown and speed restriction metrics and linked event IDs |
| [restrictions.csv](web/data/restrictions.csv) | A speed restriction report with report and clearance dates, affected scope, and related events |
| [monthly.csv](web/data/monthly.csv) | A month, a grouping by route, segment, station, or geography, and an event type |
| [comparisons.csv](web/data/comparisons.csv) | A before-and-after comparison for an event, segment, transit service, and direction |
| [tracker-audit.csv](web/data/tracker-audit.csv) | A TransitMatters record and the outcome of matching it to an alert |

Use the map to export CSVs for the active filters and segment selections. Events can appear in multiple months, routes, or areas. Deduplicate by event ID when combining those groups.

## Methodology and Limitations

- **Shutdowns and station closures.** The pipeline locates events using MBTA alert intervals and historical GTFS. It combines alert versions that meet the matching rules and infers planned, unplanned, or unknown status from alert fields and text. The resulting timeline describes service disruptions. Estimating actual work hours requires separate maintenance records.
- **Closure hours.** The pipeline combines overlapping alert intervals. For a selection of multiple segments, the metric measures time when at least one selected segment was affected. Events without an end time contribute to the event count. If MBTA withdraws an alert after its interval starts and before the scheduled end, the calculation stops at withdrawal and flags the interval. At least one interval was affected in 481 events (59.4%).
- **Speed restrictions.** The source has at least one record on 1,320 of the 1,436 dates in scope. The latest date with a speed restriction record in this snapshot is 2026-10-31. The map shows date coverage and displays **No data** when the selected period has no source records. Segment CSV cells for speed restriction metrics remain blank in that case. A restriction recurs if another report follows a clearance on the same segment and in the same direction. To overlap with a shutdown, a restriction must share a Boston calendar date, station or segment, and branch. When both records specify direction, they must agree.
- **Reopening comparisons.** The pipeline matches day of week and two-hour time windows within 28 days on each side of a shutdown for the same segment, service, and direction. Each metric requires at least three matched windows and at least 20 observations on each side. When a confirmed interval fully covers a less certain interval with the same affected scope, it determines eligibility and the source intervals remain available for review. The results describe observed changes. Estimating the effect of construction requires a separate comparison design.

The TransitMatters audit compares segment coverage and service dates, with times before 3 a.m. assigned to the preceding service day. Manual spot checks include the September 6–29, 2024 Red Line shutdown between JFK/UMass and Braintree and the January 14–15, 2023 Orange Line shutdown between Back Bay and North Station. [Boston 311 Red Line notice](https://www.boston.gov/sites/default/files/file/2024/08/RL0924%20JFK_UMass%20%28Ashmont%29%20to%20Braintree-%20ONS_311%20Talking%20Points.pdf) · [Orange Line reporting](https://www.wcvb.com/article/mbta-announces-upcoming-weekend-service-changes-on-orange-green-red-lines-in-january/42378863)

## Repository Structure

```text
.
├── README.md             # English project documentation
├── README.zh-TW.md       # Traditional Chinese project documentation
├── requirements.txt      # Python dependencies
├── refresh_netlify.py    # Optional data refresh for manually deployed Netlify sites
├── mbta/
│   ├── __main__.py       # Build CLI and output publishing
│   ├── sources.py        # Source downloads and cache handling
│   ├── network.py        # Historical network and geographic boundaries
│   ├── alerts.py         # Alerts, event consolidation, and interval handling
│   ├── restrictions.py  # Speed restrictions and overlaps
│   ├── performance.py   # Reopening comparisons
│   └── report.py        # Summaries and CSV outputs
├── web/
│   ├── index.html        # Map entry point
│   ├── app.js            # Filters, selections, and exports
│   ├── map.js            # Leaflet map and interaction
│   ├── model.js          # Filters, metrics, and date and overlap rules
│   ├── view.js           # Charts, evidence, and results
│   ├── locale.js         # Interface translations
│   ├── theme.js          # System appearance and saved theme preference
│   ├── styles.css        # Interface styles
│   ├── vendor/           # Bundled Leaflet assets
│   └── data/             # Generated map snapshot, CSVs, and one-page summary
├── tests/                # Python and JavaScript regression tests and shared fixture
├── .cache/               # Local input and derived data cache, ignored by Git
└── .venv/                # Optional local Python environment, ignored by Git
```

## Rebuild the Data

Use Python 3.10–3.12 for the data pipeline. Run the first two lines in PowerShell from the repository root when setting up the environment. Run the last line to rebuild the map. Replace the values of `--from` and `--to` to set a different inclusive date range.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m mbta --from 2023-01-01 --to 2026-12-06
```

**Disk usage.** The local cache for this rebuild used approximately 10 GiB, primarily for raw inputs and derived files under `.cache/` on the drive that holds the project. Allow additional free space for downloads and temporary files. For a checkout on `C:`, the cache uses `C:`. The Python environment in `.venv/` and the generated snapshot in `web/data/` use additional local space. The bundled snapshot is about 7.4 MiB and is ready to view with the quick-start command.

To put the cache on another drive or volume, provide `--cache` with an absolute path. For example, if the system has a `D:` drive, run the following command. Use the same cache option in later builds to reuse those files. To reuse an existing cache on the new volume, move that cache separately before running the build. The default output path is `web/data/`, which can be configured separately with `--output`.

```powershell
.\.venv\Scripts\python.exe -m mbta --from 2023-01-01 --to 2026-12-06 --cache 'D:\MBTA-cache'
```

The pipeline checks the LAMP alert ETag, the ArcGIS item's modification timestamp, and the last-modified timestamps and sizes of the daily train files. It reuses cached historical GTFS feeds. Refresh the browser after a successful rebuild to load the new snapshot. The rebuild replaces the output directory, so store personal notes and additional analysis elsewhere.

- Add `--offline` to the rebuild command when the local cache contains the requested date range.
- Export a separate date range using `.\.venv\Scripts\python.exe -m mbta --from 2024-01-01 --to 2024-12-31 --output results/2024`. The map continues to read `web/data/`.
- Use `--skip-performance` to omit the train files and reopening comparisons. Choose a separate `--output` when a full snapshot already exists.

## Deploy to Netlify

The live demo publishes the static files and bundled data from `web/`. In the existing Netlify project, link this GitHub repository, set the production branch to `main` and the publish directory to `web`, and leave the base directory and build command blank. With automatic publishing enabled, pushes to `main` publish the committed site and snapshot. To update the data, run the Python pipeline locally and commit the new snapshot before pushing. [Netlify build settings](https://docs.netlify.com/build/configure-builds/overview/#build-settings)

For a site that uses manual deploys, sign in with `netlify login`, then run `python refresh_netlify.py YOUR-SITE-NAME` in the Python environment above. The script reads the site's public dataset, rebuilds it in a temporary directory, and publishes it with the local web files when the dataset changes, including its date range or source coverage.

## Tests

Run the Python suite using the environment above and the JavaScript suite using Node.js 22 or newer.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test "tests/*.test.mjs"
```

## Future Work

1. **Test whether planned shutdowns cluster in high-demand periods.** Define commuter peaks, school-specific midterms and finals, and Halloween event windows separately. Identify the stations and directions before analyzing the data. Compare equivalent segments, directions, days of the week, times of day, and seasons. Measure closure hours per 100 baseline scheduled service hours. If hourly entries are available, use comparable days without shutdowns to estimate demand. Report each Halloween as an individual case.
2. **Quantify uncertainty in closure timing and reopening results.** Show rankings based on confirmed end times alongside rankings that use other available end times. Report inclusion rates and reasons for exclusion by route, event type, and time of day. Estimate uncertainty at the event or construction-project level.
3. **Make rebuilds reproducible and protect user files.** Include source and GTFS versions, checksums, and parser versions in cache validation. Record source versions and dependency versions in each output. Limit rebuild replacements to known generated files.
