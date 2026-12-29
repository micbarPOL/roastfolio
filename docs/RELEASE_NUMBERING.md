# Roastfolio Release Numbering & Versioning Policy

**Owner:** TOMINEX  
**Current Release:** `16.8.0`
*Target Release Numbering Standard — v16.8.0*

---

## 1. Overview

Roastfolio uses a structured three-tier versioning format to identify every release deployed across development, staging/test, and production environments:

$$\textbf{MAJOR} \ . \ \textbf{MINOR} \ . \ \textbf{SERVICE}$$

Example: **`11.2.1`**

| Tier | Name | Purpose | Example Transition |
| :--- | :--- | :--- | :--- |
| **X** | **Major Version** | **New features** & capabilities added to the application | `11.2.1` $\rightarrow$ `12.0.0` |
| **Y** | **Minor Version** | **Changes to existing features** (refinements, UX redesigns, logic updates) | `11.2.1` $\rightarrow$ `11.3.0` |
| **Z** | **Service Release** | **Bug fixes**, performance improvements, security hotfixes | `11.2.1` $\rightarrow$ `11.2.2` |

---

## 2. Release Numbering Scheme

### 2.1 Major Releases (`MAJOR.0.0`)
A Major release represents **monumental architectural milestones, new fundamental sub-systems, or complete paradigm shifts**.

* **Triggers:**
  * Introducing a brand new core capability or user-facing screen (e.g., dedicated Release Summary & Changelog screen, automated monthly performance summaries, Monte Carlo retirement modeling engine, multi-wallet ledger reconciliation, or tax accounting overhaul).
  * Major breaking database schema transitions or protocol overhauls.
* **Increment Rules:** Major increments by 1; Minor and Service reset to 0.

### 2.2 Minor Releases (`MAJOR.MINOR.0`)
A Minor release introduces **significant functional enhancements, redesigned user journeys, or new views within existing modules**.

* **Triggers:**
  * Enhancements to existing features (e.g., brand visual redesigns, hiding cash/PLN amounts in email notifications, interactive milestone calendars, floating tooltip charts).
  * Non-breaking data structure enrichments.
* **Increment Rules:** Minor increments by 1; Service resets to 0.

### 2.3 Service Releases (`MAJOR.MINOR.SERVICE`)
A Service release increment indicates **defect corrections, stability fixes, or performance optimizations**.
* **Triggers:**
  * Bug fixes (e.g., timezone parsing discrepancies, rounding errors, layout clipping on mobile).
  * Performance tuning (e.g., DynamoDB batch optimizations, client-side asset caching).
  * Security patches and dependency updates.
* **Increment Rules:** Service increments by 1; Major and Minor remain untouched.

---

## 3. Active Release State

* **Current Active Release:** `16.8.0`
  * **Minor 8:** The Then and Now table in the yearly letter uses one limit for both dates: holdings of at least 5% at the start or at the end of the year.
* **Previous Active Release:** `16.7.1`
  * **Service 1:** Monthly and yearly emails show CD Projekt RED instead of "Cdprojekt", which came from the imported label "CDPROJEKT (CDR)".
* **Previous Active Release:** `16.7.0`
  * **Minor 7:** The yearly journey chart uses a dynamic, rounded Y-axis. Yearly reports prefer saved holding names over transaction aliases so holdings such as CD Projekt Red keep their display name.
* **Previous Active Release:** `16.6.0`
  * **Minor 6:** The yearly letter opens with big numbers and a headline based on the result and the benchmark. Markets are labelled by region and listed from Poland to the world. Large opening positions that became small show "Under 5%", and cash always shows its share.
* **Previous Active Release:** `16.5.0`
  * **Minor 5:** Removed the nominal BUY/SELL split from total annual turnover. The Then and Now table shows holdings above 10% at the start or at least 5% at year end; fully sold opening positions show their sale date. Yearly wrap schema version 4 stores those dates.
* **Previous Active Release:** `16.4.0`
  * **Minor 4:** Added a monthly trading calendar to the yearly letter, a date and a number for both the highest value and the deepest drop, and a unique message reference intended to stop Gmail from grouping letters and collapsing repeated sections.
* **Previous Active Release:** `16.3.1`
  * **Service 1:** The yearly letter chart marks every new all-time high instead of one per run of consecutive days. Merged the money and journey sections and removed the column chart.
* **Previous Active Release:** `16.3.0`
  * **Minor 3:** Added the yearly letter email with a daily return chart, sent automatically on 1 January or on demand, using the monthly recipients and amount-hiding setting. Recap emails now go out as one message per recipient. Fixed double counting of a deposit dated on the first recorded value in yearly results.
* **Previous Active Release:** `16.2.0`
  * **Minor 2:** Refined Yearly Audit with a readable portfolio and benchmark journey, daily inspection, the five largest absolute holding contributions and a scrollable list of other holdings. Added a local yearly commentary review dataset generated from existing rules.
* **Previous Active Release:** `16.1.0`
  * **Minor 1:** Updated Yearly Audit with daily return and performance-high charts, interactive drawdown lakes and monthly trading activity, market comparisons and a monthly-style private share preview.
* **Previous Active Release:** `16.0.0`
  * **Major 16:** Added the Yearly Audit to History / Summaries with annual unit-price TWR, dated monthly and quarterly returns, deterministic factual commentary, contribution and drawdown analysis, benchmark context, prior-year comparisons, and a local privacy-first poster.
* **Previous Active Release:** `15.21.0`
  * **Minor 21:** Added first/last page controls and visible pagination arrows in Statistics and Transactions. Reduced CloudWatch costs using standard structured logs by default, stack-scoped retention and a production API 5xx alarm; detailed EMF remains opt-in.
* **Previous Active Release:** `15.20.1`
  * **Service 1:** Restored markers for each new all-time high on the History value chart, with a legend and tooltip identifying new records.
* **Previous Active Release:** `15.20.0`
  * **Minor 20:** Redesigned the Sign In experience with Roastfolio branding, an animated espresso/candlestick illustration and responsive theme-aware styling. Preserved existing Cognito login, signup, verification and password-reset flows.
* **Previous Active Release:** `15.19.0`
  * **Minor 19:** Added automatic daily refresh of the current-month wrap and an on-demand Refresh now action for live month-to-date returns.
* **Previous Active Release:** `15.18.0`
  * **Minor 18:** Redesigned Retirement and Achievements with responsive layouts and shared application context. Preserved the Retirement simulation, saved plans, API behavior and financial calculations, along with Achievements XP, streak, milestone, badge, filter, recap and detail behavior.
  * **Minor 15:** Added daily return share posters with the monthly wrap visual style, actual delayed portfolio-versus-benchmark curves, optional PLN amount, post/story formats, local PNG export and native file sharing where supported.
* **Previous Active Release:** `15.14.7`
  * **Service 2:** Fixed foreign-currency conversion in Wallets, historical snapshots, and transaction price suggestions for European/international tickers (such as `.SG`, `.DE`, `.F`, `.AS`, `.PA`, `.L`, `.SW`) bought in PLN wallets — inferring the market quote currency from Yahoo Finance `fast_info.currency` and exchange suffixes so EUR/GBP/CHF/USD prices are always converted to PLN instead of being treated 1:1 as PLN.
* **Previous Active Release:** `15.13.1`
  * **Service 1:** Fixed the Wallets transaction search dropdown (`#mgmt-ticker-dropdown`) being clipped below `.tflow-body` / `.wallet-tx-card` by switching it to in-flow (`position: static`) inside the sheet so matching holdings and Yahoo Finance results are always visible.
* **Previous Active Release:** `15.13.0`
  * **Minor 13:** Added ISIN search support across the Wallets transaction sheet, Quick Entry natural-language parser, Asset Analysis picker, and Transactions ledger filter, with automatic ISIN normalization, clean company name resolution for Warsaw Stock Exchange (`.WA`) quotes, and ISIN badges in search dropdowns.
* **Previous Active Release:** `15.12.1`
  * **Service 1:** Fixed two UI issues on the Wallets screen: raised the transaction side-sheet/backdrop z-index above the sticky header and prevented auto-scroll from hiding the search input when opening or selecting a holding, and removed the legacy `max-height: min(58vh, 620px)` / `overflow: hidden` clipping on the holdings table so the last Cash row is always fully visible.
* **Previous Active Release:** `15.12.0`
  * **Minor 12:** Comprehensive User Guide (`src/guide.html`) update covering all UI 20 screens, workflows, and design-system patterns — including Daily Verdict & intraday benchmark comparison, Under the Surface (Deep Ocean ATH), Wallets allocation & Quick Entry, History Overview & Monthly Recap Summaries with privacy-first sharing, Statistics & Underwater Lakes, Retirement Planner with Monte Carlo confidence bands, Transactions Activity Calendar & filterable ledger, Asset Analysis technical indicators & Favorites, Master-Detail Coping Diary Focus Sheet, and User Settings preferences.
* **Previous Active Release:** `15.11.6`
  * **Service 6:** Rebase portfolio returns to start from 0% on filtered sub-ranges (1W, 1M, YTD, 1Y, 3Y, 5Y) to match benchmark range-relative baselines and eliminate multi-thousand percent distortion against benchmarks.
* **Previous Active Release:** `15.11.5`
  * **Service 5:** Reject incomplete or inconsistent benchmark histories that produced exaggerated History returns. Recover Polish index daily closes from available hourly data, validate cached and fetched series, and avoid plotting corrupt data.
* **Previous Active Release:** `15.11.4`
  * **Service 4:** Fixed the Wallets Value history chart so deposit and withdrawal markers sit on the plotted wallet-value line instead of below it, and hovering a marker shows its type, date and amount.
* **Previous Active Release:** `15.11.3`
  * **Service 3:** Animated scuba tank bubbles only while diving. Below a 12% drawdown, the Danger marker and label pulse neon red; reduced-motion preferences disable the effects.
* **Previous Active Release:** `15.11.2`
  * **Service 2:** Let Roastfolio Says use the full Daily Verdict column instead of a narrow 34-character measure, and clarify the against-market animation with a visible spotlight housing, lens and beam.
* **Previous Active Release:** `15.11.1`
  * **Service 1:** Ensured all candlestick animation loaders across dashboard, wallet, chart, and analysis cards consistently render the full 8-bar animation sequence with fixed dimensions and `flex-wrap: nowrap` to prevent dropped or squeezed candles in constrained viewports.
* **Previous Active Release:** `15.11.0`
  * **Minor 11:** Daily Verdict sits beside Today's Movers from the top of the dashboard, aligned to the Since previous close chart. The separate benchmark price chart is opt-in and renders on demand. Verdict effects last 1.8 seconds and replay every 30 seconds only while visible, respecting reduced-motion preferences.
* **Previous Active Release:** `15.10.0`
  * **Minor 10:** Daily Verdict replaces the main dashboard gauge with a shared axis. Daily return and PLN change lead the hierarchy; context-aware accents, brief one-shot effects, reduced-motion support and explicit unavailable states preserve existing calculations and roast reactions.
* **Previous Active Release:** `15.9.0`
  * **Minor 9:** Redesigned Coping Diary with a responsive master-detail ledger, searchable and tag-filterable notes, a focused thesis sheet, dated checkpoints, and a mobile composer. Existing API-backed data, local fallback, and diary actions are preserved.
* **Previous Active Release:** `15.8.0`
  * **Minor 8:** Redesigned Statistics and Transactions with independent analytical controls, responsive charts, a filterable transaction ledger, and preserved live APIs and edit behavior.
* **Previous Active Release:** `15.4.3`
  * **Service 3:** Cleaned up dashboard intraday chart by integrating the verbose market timing and quote metadata status line into the info tooltip popup ("i" button) next to the chart title, keeping the main chart view uncluttered.
* **Earlier Release:** `15.4.2`
  * **Service 2:** Fixed "Show PLN amounts" switch toggle visibility in the History Summaries recap share section ("Share your month") by introducing a dedicated `.rc-switch-track` element and styling, preventing transparent background overrides from global input resets and ensuring cross-browser rendering in Safari/WebKit.
* **Previous Active Release:** `15.4.1`
  * **Service 1:** Fixed Roastfolio logo click action in the UI 20 sidebar and header so clicking the brand logo or wordmark triggers a live price refresh from the Yahoo Finance price API.
* **Previous Active Release:** `15.4.0`
  * **Minor 4:** Monthly recap summaries (History screen), share poster exports, and monthly email digests now resolve human-readable asset names (e.g. &ldquo;Mobruk&rdquo; instead of &ldquo;MBR.WA&rdquo;) with corporate legal suffixes trimmed (S.A., Ltd, Sp. z o.o., etc.), automatic fallback to clean tickers for names over 15 characters, and title casing.
* **Previous Active Release:** `15.3.2`
  * **Service 2:** Fixed the Wallets value-history chart drawing old deposits/withdrawals (e.g. 2021) past today and below the x-axis; cash-flow markers now follow the plotted line and are hidden when outside the visible window. Also corrected the Monthly Recap headline so anchor losses no longer format with a misleading plus sign ("cost 16,173 PLN" instead of "cost +16,173 PLN").
* **Previous Active Release:** `15.3.1`
  * **Service 1:** Fixed the History section tabs so only the selected tab (Overview or Summaries) is highlighted; previously both looked selected on Summaries.
* **Previous Active Release:** `15.3.0`
  * **Minor 3:** History redesigned using the UI 20 design system: value hero with range facts, merged return-vs-benchmark chart, monthly and daily scatter analysis, recap poster, period navigator, privacy-first share invite, and data-backed recap headlines.
* **Previous Active Release:** `15.2.0`
  * **Minor 2:** Wallets redesigned using the UI 20 design system: wallet chips, value and performance hero, allocation bar, frameless holdings, inline settings, and responsive transaction sheets.
* **Previous Active Release:** `15.1.6`
  * **Patch 6:** Dashboard polish — breakout-style new-ATH banner, log-scale "Under the surface" lake with an above-ATH tide, phone hero with the roast and gauge side by side, a left-aligned header at every width, and the intraday portfolio line delayed 15 minutes to match exchange quotes.
* **Previous Active Release:** `15.1.5`
  * **Minor 1:** Browser-local dashboard timing history with JSON export, API server timing and response-size headers, per-view CloudWatch timings, and a reproducible synthetic before/after benchmark.
  * **Major 15:** UI 20 dashboard with browser-synthesized minute-by-minute portfolio versus benchmark returns, saved benchmark-session/calendar-day windows, constant-FX valuation, data-quality disclosures, and a compact title/live-status header.
  * **Minor 0 / Service 0:** Initial development deployment from `roastfolio_ui_20`; no merge into environment branches.
* **Previous Active Release:** `14.3.10`
  * **Major 14:** Dedicated interactive **Release Summary & Changelog screen** (`src/releases.html`) featuring real-time tier filtering (All/Major/Minor/Service), keyword search, interactive timeline nodes, and universal footer navigation integration across all Roastfolio touchpoints.
  * **Minor 3:** Monthly audit commentary bank scaling (320 AI scenario templates across 4 tone profiles), scenario classification integration, and email wrap commentary injection.
  * **Service Release 10:** Fixed split holding entries in the Summary portfolio and Today's Movers table by normalizing ticker bases (handling Warsaw Stock Exchange `.WA` suffixes) across backend consolidation, transaction ledger rebuilding, and frontend rendering, ensuring unified single-row displays and live market pricing.
* **Prior Releases:**
  * **14.3.9:** Removed redundant Schema declaration from `AWS::Cognito::UserPool` in `template.yaml` to prevent Cognito `UpdateUserPool` 400 errors ("Required custom attributes are not supported currently") during CloudFormation stack updates, unblocking CI/CD deployment pipelines.
  * **14.3.8:** Fixed history summary recalculation drop in multi-portfolio accounts by carrying forward the latest known snapshot value for portfolios without a new transaction on the recalculation date instead of omitting them.
  * **14.3.7:** Added email suppression safeguard for monthly wrap recalculation and maintenance invocations (`send_email=False`/`skip_email=True`), preventing duplicate recap emails to users during recalculations; forced recalculation events now default to suppressing email dispatch.
  * **14.3.6:** Nightly closing snapshot schedule updated to `overwrite: true` to prevent incomplete intra-day valuations from blocking final post-close market records; updated live monthly wrap handler to allow dynamic intraday updates and recalculated historical weekend snapshots.
  * **14.3.5:** Fixed Primary Profit Engine wallet calculation to use true algebraic maximum nominal return instead of absolute value (preventing large loss wallets from overshadowing profitable wallets); added client-side and email fallback resolution.
  * **14.3.4:** Fixed monthly recap email background in Gmail by applying explicit `bgcolor="#07091A"` and inline background styling to every table cell; styled monthly audit commentary with dedicated secondary ink color (`#344634`) and prevented hero from inheriting accent colors.
  * **14.3.3:** Formatted dynamic `{streak}` placeholder with actual green/red streak months in monthly commentary; fixed monthly recap email dark background cutoff in web/mobile clients; and positioned monthly commentary directly inside the hero summary box without background/border framing.
  * **14.3.2:** Disabled Grammarly browser extension hooks globally via standardized DOM attributes (`data-gramm="false"`, `data-enable-grammarly="false"`, `spellcheck="false"`); enhanced global error and unhandled rejection interceptors in `config.js` to suppress third-party extension runtime noise; and added CSS isolation rules to eliminate extension overlays.
  * **14.3.1:** Fixed monthly commentary scenario key mapping for DynamoDB/API responses, centered wrap commentary below main summary box, and stripped frame/background styling from wrap email template.
  * **14.2.0:** Monthly summary wrapped email header branding integration with official neon candlestick logo, BIMI & SVG vector assets for email sender avatars, and multi-client sender picture configuration documentation.
  * **14.1.3:** Fixed Wallets transaction search dropdown visibility to always open downwards without clipping under the overview/history card; enabled instant holdings display on focus, and added automatic live price suggestion by pulling prices and currency conversion directly from Yahoo Finance.
  * **14.1.2:** Fixed disruptive multiple screen reloads during transaction creation on the Wallets screen; prevented background `liveDataReady` events from triggering screen refreshes while drafting transactions, eliminated skeleton loader wipes during in-place table updates, and optimized transaction submission to reload only the holdings and transaction tables.
  * **14.1.1:** Fixed tablet viewport layout in Dashboard "Today's Movers" table where the volume pace chip badge collided with the nominal change column ("Daily PLN"); introduced explicit column proportions (28% Company / 52% Chart / 20% Daily PLN), right-aligned nominal change figures, and tablet media query adjustments.
  * **14.1.0:** Manual wrap share recipient scope selection ("Just me" vs "All emails on list") on Portfolio History Summaries screen when multiple emails are configured in the user profile.
  * **14.0.2:** Sub-second UI test suite differentiation (`./test.sh smoke`, `npm run test:smoke` running in < 0.6s), dedicated `./test.sh` CLI wrapper, testing architecture documentation (`docs/TESTING.md`), and strict Cognito auth bypass policy via `?devAuth=1` / `localStorage.setItem('roastfolio.devAuth', '1')` preventing slow test-user generation loops.
  * **14.0.1:** Browser URL box favicon cache resolution (multi-resolution 16/24/32/48/64 ICO & 32/16 PNG fallbacks), root icon synchronization, and application header brand typography standardization from 'Roastfolio' to 'roastfolio'.
  * **14.0.0:** Baseline release for Major tier 14 introducing dedicated Release Summary screen and universal footer navigation links.
  * **13.5.0:** Complete brand logo and visual asset redesign introducing the neon candlestick "R" app icon across all touchpoints (auth screen, splash loader, navigation header, modal preview, mobile side nav, global footer, PWA manifest, and email templates).
  * **13.4.7:** Calendar hover tooltip improvements and UI polish.
  * **13.0.0:** Baseline release for Major tier 13.
  * **12.1.0:** Added user privacy preference to mask PLN cash flow and nominal positions in notification emails (`hideCashInNotifications`), integrated share dialog privacy checkbox with email dispatch, and resolved journey & market context benchmark return extraction.
  * **12.0.5:** Complete AWS SES domain & DKIM verification for `roastfolio.app` and update dev environment sender to `notifications@roastfolio.app`.
  * **12.0.4:** Update default notification sender address and domain references to `roastfolio.app` (`notifications@roastfolio.app`).
  * **12.0.3:** AWS SES sandbox verification error detection with user-friendly actionable status messages, HTTP 422 unverified identity response, and configurable dev environment SES notification sender address.
  * **12.0.2:** Client-side exponential backoff retry on transient 5xx server errors, graceful fallback caching in `portfolios.js`, and comprehensive exception resilience for `/benchmark-returns`.
  * **12.0.1:** Register `/monthly-wraps/email` in CloudFormation/SAM template to resolve API Gateway CORS preflight failure for email recap dispatches.
  * **12.0.0:** Baseline release for Major tier 12 (automated report email engine, multi-recipient notification preferences, and share dialog email recap trigger).
  * **11.8.0:** Added interactive daily returns calendar widget to The Milestones section on Monthly Summaries, featuring positive/negative return day coloring, hover tooltip with PLN and % returns, Best Day and Worst Day indicators, and celebratory All-Time High (ATH) styling with radiant gold pulsing halo and trophy badge.
  * **11.7.0:** Floating interactive hover tooltip directly on The Journey chart in Summaries (replacing static under-chart display section) showing detailed date, portfolio return, and benchmark return with indicator swatches and bounds clamping.
  * **11.6.2:** Continuous calendar day snapshot backfilling from earliest historical transaction dates (e.g. 2021), fast incremental XIRR/TWR recalculation, and background async worker dispatch for all transaction modifications.
  * **11.6.1:** Present transaction validation errors in dedicated modal popup dialogs instead of inline table rows.
  * **11.6.0:** Base release for Minor tier 6 (cash invariant validation and snapshot reuse).
  * **11.5.1:** Fix monthly wrap production authentication by enabling Authorization Bearer header fallback when API Gateway authorizer claims are omitted.
  * **11.5.0:** Base release for Minor tier 5 (Monthly Recap UX redesigns).
  * **11.4.5:** Benchmark returns API 500 error resilience and browser extension runtime.lastError suppression.
  * **11.4.0:** Summary wrapped benchmarks card in the right bottom corner displaying Poland (WIG) and World (MSCI ACWI) monthly returns.
  * **11.3.0:** Subtle tactile texture and ambient lighting mesh on wrapped covers, global market comparison one-liner against MSCI World, gapless weekend benchmark extrapolation in Journey, and dynamic benchmark returns in The Bigger Picture.
  * **11.2.1:** Boundary date alignments, asset query versioning, and stability fixes.
  * **11.2.0:** Editorial Bento presentation, interactive dated return charts, and private share sheets.
* **Organization:** Powered by **TOMINEX**.

---

## 4. Release Checklist & Version Bump Procedure

When preparing a release for deployment:

1. **Classify the Changes:**
   * Did you add a new feature? $\rightarrow$ Bump **Major** (`12.0.0`).
   * Did you modify an existing feature? $\rightarrow$ Bump **Minor** (`11.5.0`).
   * Did you only fix bugs or performance? $\rightarrow$ Bump **Service** (`11.2.2`).

2. **Update Version in Codebase:**
   * `src/index.html` (Footer badge `<span id="app-version-display">X.Y.Z</span>` and meta tags).
   * `src/guide.html` (Release Numbering section badge).
   * `src/auth.html` (Footer version indicator).
   * `docs/RELEASE_NUMBERING.md` (Current release header and history).

3. **Verify Contract & Integration Tests:**
   ```bash
   .venv/bin/pytest tests/test_footer_and_release_contract.py
   .venv/bin/pytest tests/test_dashboard_ui_contract.py tests/test_monthly_audit_ui_contract.py
   ```

4. **Commit & Deploy:**
   * Commit message format: `Release vX.Y.Z: Summary of changes`
   * Branch deployment follows workspace branching strategy (`dev` $\rightarrow$ `test` $\rightarrow$ `prod`).
