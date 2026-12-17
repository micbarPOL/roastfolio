"""The real dashboard (src/) on the UI 20 branch, in a real browser: layout, behaviour, frames, touch targets.

Serves src/ with the repo's mock API (server.InvestmentHandler) on a free port; no browser window is opened.
Needs Playwright Chromium and network access for the chart CDNs. Run with ./test.sh design.
"""
import socketserver
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytestmark = [pytest.mark.design, pytest.mark.browser]

sync_api = pytest.importorskip("playwright.sync_api")
import server  # noqa: E402

SETTLE_MS = 700  # entrance animations and canvas fade-in after the data arrives
THEMES = ["dark", "light"]
VIEWPORTS = [(1440, 900), (1024, 768), (768, 1024), (390, 844)]
MIN_TARGET = 43.5  # 44px minus sub-pixel rounding

FRAMELESS_SCAN = """() => {
  const out = [];
  for (const el of document.querySelectorAll('#tab-dashboard *')) {
    if (el.closest('svg, .glass-island, .card-cl-overlay, canvas, .bench-chart, .eng-strip, .segmented, .market-index-carousel, .roast-reactions')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 160 || r.height < 72) continue;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') continue;
    const radius = Math.max(...['TopLeft', 'TopRight', 'BottomLeft', 'BottomRight'].map(k => parseFloat(s['border' + k + 'Radius']) || 0));
    if (radius < 12) continue;
    const border = ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(s['border' + k + 'Width']) > 0 && s['border' + k + 'Style'] !== 'none');
    const fill = s.backgroundColor !== 'rgba(0, 0, 0, 0)' || s.backgroundImage !== 'none';
    if (border || fill || s.boxShadow !== 'none') out.push(`${el.tagName.toLowerCase()}.${String(el.className).split(' ')[0]} ${Math.round(r.width)}x${Math.round(r.height)} radius ${radius}`);
  }
  return out;
}"""

COLLECT_TARGETS = """() => Array.from(document.querySelectorAll('#tab-dashboard a[href], #tab-dashboard button, .bottom-tabs button'))
  .filter(el => !el.closest('[hidden],[aria-hidden="true"]') && el.id !== 'tv-attr-logo')  // the chart library's licence mark is third-party
  .map(el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return {label: (el.getAttribute('aria-label') || el.textContent).trim().slice(0, 30), cls: String(el.className).slice(0, 40),
            w: r.width, h: r.height, shown: r.width > 0 && r.height > 0 && s.visibility !== 'hidden'}; })
  .filter(t => t.shown)"""


@pytest.fixture(scope="module")
def base_url():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("", 0), server.InvestmentHandler)
    port = httpd.server_address[1]
    server.PORT = port  # the mock config.js points the API at this port
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://localhost:{port}/index.html"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:  # browser binary missing
            pytest.skip(f"Chromium is not available: {exc}")
        yield instance
        instance.close()


@pytest.fixture
def open_page(browser, base_url):
    contexts = []

    def _open(width=1440, height=900, theme="dark", reduced=False, storage=None):
        context = browser.new_context(
            viewport={"width": width, "height": height},
            has_touch=width < 768,
            reduced_motion="reduce" if reduced else "no-preference",
        )
        contexts.append(context)
        entries = {"roastfolio-theme": theme, **(storage or {})}
        context.add_init_script("try{" + "".join(f"localStorage.setItem('{k}','{v}');" for k, v in entries.items()) + "}catch(e){}")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base_url)
        page.wait_for_selector("#tab-dashboard .hero")
        page.wait_for_selector("#dash-breakdown .m-row", timeout=30000)
        page.wait_for_selector("#gauge-benchmark-tooltip .roast-msg", timeout=30000)
        page.wait_for_selector(".market-ticker-lane", timeout=30000)
        page.wait_for_timeout(SETTLE_MS)
        return page, errors

    yield _open
    for context in contexts:
        context.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_portfolio_is_not_an_active_navigation_entry(open_page, width, height):
    page, errors = open_page(width, height)
    assert page.locator('[data-tab="portfolio"]').count() == 0
    assert page.locator('.sidenav-nav [data-tab="dashboard"]').count() == 1
    assert page.locator('.sidenav-nav [data-tab="wallets"]').count() == 1
    assert not errors, errors


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_dashboard_never_scrolls_sideways_and_has_no_script_errors(open_page, width, height, theme):
    page, errors = open_page(width, height, theme)
    assert page.evaluate("document.documentElement.dataset.theme") == theme
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"page is {overflow}px wider than the {width}px viewport"
    assert not errors, errors


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_intraday_comparison_renders_real_chart_and_saved_window(open_page, width, height):
    page, errors = open_page(width, height)
    page.evaluate("""() => {
        const start = IntradayComparison.localTime('2026-10-14', '09:00', 'Europe/Warsaw');
        const end = start + 8 * 3600000;
        const now = end + 2 * 3600000;
        Date.now = () => now;
        window.BENCHMARK_ID = 'WIG';
        window.BENCHMARK_NAME = 'WIG';
        window.BENCHMARK_DATA = {session: {start: start/1000, end: end/1000}, intraday: [], previousClose: 100};
        for (let t = start; t < end; t += 60000) {
            BENCHMARK_DATA.intraday.push({t: t/1000, o: 100, c: 101});
        }
        window.PORTFOLIO_DATA = window.PORTFOLIO_DATA.map(holding => {
            if (!holding.ticker) return holding;
            const price = holding.priceOriginal;
            const todayBars = [];
            for (let t = start; t < now; t += 60000) todayBars.push([t, price * (t < end ? 1.01 : 1.02)]);
            return {...holding, todayBars, comparisonBars: todayBars, intradayFxRate: 1,
                intradayBaseline: {openTime: start, openPrice: price, previousClose: price}};
        });
        document.dispatchEvent(new CustomEvent('liveDataReady'));
    }""")
    page.select_option("#intraday-comparison-window", "day")
    chart_data = page.evaluate("""() => {
        const chart = Chart.getChart('intraday-comparison-chart');
        return {portfolio: chart.data.datasets[0].data.at(-1),
            benchmark: chart.data.datasets[1].data.at(-1),
            count: chart.data.datasets[0].data.length,
            closureMarker: chart.config.plugins[0].id};
    }""")
    assert chart_data["count"] == 586
    assert chart_data["portfolio"]["y"] > 0
    assert chart_data["benchmark"]["y"] is None
    assert chart_data["closureMarker"] == "benchmarkSessionClose"
    timings = page.evaluate("DashboardPerformance.snapshot()")
    assert any(sample["name"] == "intraday-synthesis" for sample in timings["samples"])
    assert any(sample["name"] == "intraday-render" and sample.get("status") == "ok"
               for sample in timings["samples"])
    assert any(sample["name"] == "api-parse" for sample in timings["samples"])
    assert "Benchmark closed 17:00" in page.locator("#intraday-comparison-status").text_content()
    page.select_option("#intraday-comparison-window", "session")
    assert page.evaluate("Chart.getChart('intraday-comparison-chart').data.datasets[0].data.length") == 481
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    assert not errors, errors


def test_benchmark_price_chart_is_hidden_until_requested(open_page):
    page, errors = open_page(1440, 900)
    disclosure = page.locator("#benchmark-chart-disclosure")
    assert not disclosure.evaluate("element => element.open")
    assert page.locator("#intraday-comparison-title").is_visible()
    assert page.locator("#benchmarkChartContainer").is_hidden()
    assert page.locator("#benchmarkChartContainer .tv-lightweight-charts").count() == 0
    disclosure.locator("summary").click()
    assert disclosure.evaluate("element => element.open")
    assert page.locator("#benchmarkChartContainer").is_visible()
    page.wait_for_selector("#benchmarkChartContainer .tv-lightweight-charts", timeout=10000)
    assert not errors, errors


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_intraday_baseline_note_is_a_compact_dismissible_tooltip(open_page, width, height):
    page, errors = open_page(width, height)
    tip = page.locator("#intraday-comparison-basis")
    button = page.locator(".intraday-info-btn")
    page.evaluate("document.documentElement.style.scrollBehavior = 'auto'")  # Playwright's hover scroll misfires with smooth scrolling
    button.evaluate("el => el.scrollIntoView({block: 'center'})")  # keep it clear of the sticky header
    assert not tip.is_visible()
    if width >= 768:  # touch viewports report hover: none, so only focus and tap open the tip there
        button.hover()
        page.wait_for_timeout(250)
        assert tip.is_visible()
        page.mouse.move(0, 0)
    button.focus()
    page.wait_for_timeout(250)
    assert tip.is_visible()
    assert "previous close" in tip.inner_text()
    box = tip.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    assert not tip.is_visible()
    page.evaluate("document.activeElement.blur()")
    page.mouse.move(0, 0)
    button.evaluate("el => el.click()")  # a tap without focus or hover, as on iOS Safari
    page.wait_for_timeout(250)
    assert tip.is_visible()
    page.evaluate("document.body.click()")
    page.wait_for_timeout(250)
    assert not tip.is_visible()
    assert not errors, errors


def _tops(page, selectors):
    return [page.locator(f"#tab-dashboard {s}").first.bounding_box()["y"] for s in selectors]


def test_desktop_layout_order_matches_the_decisions(open_page):
    page, _ = open_page(1440, 900)
    main = ["section.hero", "section.bench", "section.ath-six", "section.summary"]
    ys = _tops(page, main)
    assert ys == sorted(ys), f"main column order is wrong: {dict(zip(main, ys))}"
    rail = _tops(page, ["section.movers", "section.accounts"])
    assert rail == sorted(rail)
    hero = page.locator("#tab-dashboard section.hero").bounding_box()
    dashboard = page.locator("#tab-dashboard .d-page").bounding_box()
    benchmark = page.locator("#tab-dashboard section.bench").bounding_box()
    movers = page.locator("#tab-dashboard section.movers").bounding_box()
    accounts = page.locator("#tab-dashboard section.accounts").bounding_box()
    assert abs(hero["x"] - dashboard["x"]) <= 1
    assert abs(hero["width"] - benchmark["width"]) <= 1
    assert movers["y"] <= hero["y"] + 1
    assert movers["x"] > hero["x"] + hero["width"]
    assert accounts["x"] > benchmark["x"] + benchmark["width"]


def test_mobile_layout_order_matches_the_decisions(open_page):
    page, _ = open_page(390, 844)
    order = ["section.hero", "section.bench", "section.movers", "section.accounts", "section.ath-six", "section.summary"]
    ys = _tops(page, order)
    assert ys == sorted(ys), f"mobile order is wrong: {dict(zip(order, ys))}"
    assert page.locator("#tab-dashboard section.movers").bounding_box()["x"] < 40


def test_every_dashboard_value_is_still_present(open_page):
    page, _ = open_page(1440, 900)
    for selector in ("#dash-total-value", "#dash-daily-pln", "#gauge-lead", "#dash-ath-lake", "#monthly-return-val",
                     "#monthly-benchmarks-score", "#monthly-deposit-status", "#monthly-return-goal-status", "#dash-breakdown"):
        assert page.locator(selector).count() == 1, selector
    assert "PLN" in page.inner_text("#dash-total-value")
    assert page.locator("#dash-breakdown .m-row").count() >= 1
    assert page.locator("#daily-verdict .dv-plot").is_visible()
    assert page.locator("#gaugeChart").count() == 0


def test_ticker_tape_is_mounted_once(open_page):
    page, _ = open_page(1440, 900)
    assert page.locator("[data-market-carousel]").count() == 1
    assert page.locator(".market-ticker-lane").count() == 1


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_dashboard_has_no_boxed_areas(open_page, width, height, theme):
    page, _ = open_page(width, height, theme)
    boxes = page.evaluate(FRAMELESS_SCAN)
    assert not boxes, "rounded boxes on the frameless dashboard (D-026):\n" + "\n".join(boxes)


@pytest.mark.parametrize("theme", THEMES)
def test_dashboard_sections_paint_no_background_rectangles(open_page, theme):
    page, _ = open_page(1440, 900, theme)
    filled = page.evaluate("""() => Array.from(document.querySelectorAll(
        '#tab-dashboard section, .market-index-carousel, .market-index-carousel-shell, .market-index-carousel-track'))
      .filter(el => { const s = getComputedStyle(el); return s.backgroundColor !== 'rgba(0, 0, 0, 0)' || s.backgroundImage !== 'none'; })
      .map(el => el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0])""")
    assert not filled, f"sections paint a fill (frame by another name): {filled}"


def test_dashboard_stays_frameless_with_everything_open(open_page):
    page, _ = open_page(1440, 900)
    page.evaluate("window.ROAST_DATA = {message: 'The index did nothing and still made you work.', templateId: 'test-verdict'}; renderDashboard();")
    page.locator(".roast-toggle").first.click()
    page.locator(".acct-toggle").first.click()
    page.locator("#monthly-benchmarks-btn").click()
    page.click("#tab-summary-yearly")
    boxes = page.evaluate(FRAMELESS_SCAN)
    assert not boxes, "\n".join(boxes)


def test_roast_reactions_stay_hidden_until_tapped(open_page):
    page, _ = open_page(1440, 900)
    page.evaluate("window.ROAST_DATA = {message: 'The index did nothing and still made you work.', templateId: 'test-verdict'}; renderDashboard();")
    assert page.locator("#roast-reactions").is_hidden()
    page.locator(".roast-toggle").first.click()
    assert page.locator("#roast-reactions").is_visible()
    assert page.get_attribute(".roast-toggle", "aria-expanded") == "true"
    page.locator(".roast-toggle").first.click()
    assert page.locator("#roast-reactions").is_hidden()


def test_roast_message_does_not_use_the_legacy_banner_styles(open_page):
    page, _ = open_page(1440, 900)
    size = page.evaluate("parseFloat(getComputedStyle(document.querySelector('.roast-msg')).fontSize)")
    assert size >= 20, f"roast headline is only {size}px"
    assert page.locator(".bm-msg").count() == 0


def test_account_rows_expand_in_place(open_page):
    page, _ = open_page(1440, 900)
    toggle = page.locator(".acct-toggle").first
    panel_id = toggle.get_attribute("aria-controls")
    assert page.locator(f"#{panel_id}").is_hidden()
    toggle.click()
    assert page.locator(f"#{panel_id}").is_visible()
    assert toggle.get_attribute("aria-expanded") == "true"


def test_summary_switches_between_month_and_year(open_page):
    page, _ = open_page(1440, 900)
    assert page.locator("#panel-summary-monthly").is_visible()
    assert page.locator("#panel-summary-yearly").is_hidden()
    page.click("#tab-summary-yearly")
    assert page.locator("#panel-summary-yearly").is_visible()
    assert page.locator("#panel-summary-monthly").is_hidden()
    assert page.get_attribute("#tab-summary-yearly", "aria-selected") == "true"
    page.focus("#tab-summary-yearly")
    page.keyboard.press("ArrowLeft")
    assert page.locator("#panel-summary-monthly").is_visible()
    assert page.evaluate("document.activeElement.id") == "tab-summary-monthly"


def test_benchmark_comparison_dropdown_still_opens(open_page):
    page, _ = open_page(1440, 900)
    page.click("#monthly-benchmarks-btn")
    assert page.locator("#monthly-benchmarks-dropdown").is_visible()


def test_floating_player_shows_the_total_and_scrolls_to_top(open_page):
    page, _ = open_page(1440, 900)
    player = page.locator("#tab-dashboard .d-player")
    assert player.is_visible()
    box = player.bounding_box()
    assert 0 <= box["y"] and box["y"] + box["height"] <= 900, f"the player is outside the viewport: {box}"
    page.evaluate("window.scrollTo(0, 600)")
    assert abs(player.bounding_box()["y"] - box["y"]) < 1, "the player must stay fixed while scrolling"
    assert page.inner_text("#dash-player-total").replace("\u00a0", " ") == page.inner_text("#dash-total-value").replace("\u00a0", " ")
    page.evaluate("window.scrollTo(0, 600)")
    page.click(".d-player-top")
    page.wait_for_function("window.scrollY < 5")


def test_sidebar_collapses_to_a_rail_and_remembers_it(open_page):
    page, _ = open_page(1440, 900)
    full = page.locator("#sidenav").bounding_box()["width"]
    page.click("#sidenav-collapse")
    page.wait_for_function("document.getElementById('sidenav').dataset.state === 'collapsed'")
    rail = page.locator("#sidenav").bounding_box()["width"]
    assert rail < full / 2 and rail >= 56
    assert page.get_attribute("#sidenav-collapse", "aria-pressed") == "true"
    assert page.evaluate("localStorage.getItem('roastfolio-sidebar')") == "collapsed"
    page.keyboard.press("Control+b")
    page.wait_for_function("document.getElementById('sidenav').dataset.state === 'expanded'")


def test_collapsed_sidebar_is_restored_on_load(open_page):
    page, _ = open_page(1440, 900, storage={"roastfolio-sidebar": "collapsed"})
    assert page.evaluate("document.getElementById('sidenav').dataset.state") == "collapsed"


def test_theme_switch_changes_the_page(open_page):
    page, _ = open_page(1440, 900, "dark")
    dark = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg-canvas').trim()")
    page.click('[data-theme-choice="light"]')
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    light = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg-canvas').trim()")
    assert dark and light and dark != light


def test_other_tabs_still_open_and_hide_the_dashboard(open_page):
    page, _ = open_page(1440, 900)
    page.evaluate("showTab('wallets')")
    assert page.locator("#tab-wallets").is_visible()
    assert page.locator("#tab-dashboard").is_hidden()
    assert page.locator("#tab-dashboard .d-player").is_hidden()
    page.evaluate("showTab('dashboard')")
    assert page.locator("#tab-dashboard").is_visible()


def test_mobile_uses_bottom_tabs_and_a_drawer(open_page):
    page, _ = open_page(390, 844)
    assert page.locator(".bottom-tabs").is_visible()
    assert page.locator("#sidenav").bounding_box()["x"] < 0 or not page.locator("#sidenav").is_visible()
    page.click(".bottom-tab[data-tab='wallets']")
    assert page.locator("#tab-wallets").is_visible()


def test_desktop_hides_the_bottom_tabs(open_page):
    page, _ = open_page(1440, 900)
    assert page.locator(".bottom-tabs").is_hidden()


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (768, 1024), (390, 844)])
def test_header_is_compact_and_groups_title_with_live_status(open_page, width, height):
    page, errors = open_page(width, height)
    header = page.locator(".brand-header").bounding_box()
    title = page.locator("#header-tab-indicator").bounding_box()
    status = page.locator("#live-data-status").bounding_box()
    assert header["height"] <= 52
    # Phones keep the menu button before the title; nothing else (no logo, no centred brand) sits in the row.
    lead = page.locator(".sidenav-toggle-btn").bounding_box()["width"] if width < 768 else 0
    assert title["x"] - header["x"] - lead <= 24
    assert page.locator(".brand-header .brand-logo-btn").is_hidden()
    assert page.locator(".brand-header .brand-title").is_hidden()
    commentary = page.locator("header .market-commentary")
    if commentary.is_visible() and commentary.inner_text().strip():
        assert commentary.evaluate("el => getComputedStyle(el).textAlign") in ("left", "start")
        assert abs(commentary.bounding_box()["x"] + 1 - (title["x"] if width >= 768 else header["x"] + 12)) <= 14
    assert 8 <= status["x"] - title["x"] - title["width"] <= 24
    assert abs(title["y"] + title["height"] / 2 - status["y"] - status["height"] / 2) <= 2
    page.evaluate("showTab('wallets')")
    assert page.locator("#header-tab-indicator").inner_text() == "Wallets"
    assert page.locator("#live-data-status").is_visible()
    assert not errors, errors


def test_header_wraps_long_status_without_overflow(open_page):
    page, _ = open_page(768, 1024)
    page.locator("#live-data-status").evaluate(
        "el => el.textContent = 'Using cached prices while refreshing. '.repeat(12)"
    )
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    assert page.locator("#header-tab-indicator").is_visible()


@pytest.mark.parametrize("width,height", [(390, 844)])
def test_touch_targets_are_at_least_44px(open_page, width, height):
    page, _ = open_page(width, height)
    small = [f"{t['label']!r} ({t['cls']}) {t['w']:.0f}x{t['h']:.0f}" for t in page.evaluate(COLLECT_TARGETS)
             if t["h"] < MIN_TARGET or t["w"] < MIN_TARGET]
    assert not small, "targets below 44px:\n" + "\n".join(small)


def test_reduced_motion_stops_the_ticker(open_page):
    page, _ = open_page(1440, 900, reduced=True)
    assert page.evaluate("getComputedStyle(document.querySelector('.market-ticker-lane')).animationName") == "none"


def test_phone_hero_orders_return_cash_axis_roast_and_total(open_page):
    page, _ = open_page(390, 844)
    selectors = ["#dash-daily-return", "#dash-daily-pln", ".dv-plot", "#gauge-lead", "#gauge-benchmark-tooltip", "#dash-total-value"]
    boxes = [page.locator(selector).bounding_box() for selector in selectors]
    assert all(previous["y"] + previous["height"] <= following["y"] for previous, following in zip(boxes, boxes[1:]))
    assert page.locator(".dv-plot").bounding_box()["width"] > 250


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_roast_comment_uses_full_daily_verdict_column(open_page, width, height):
    page, _ = open_page(width, height)
    verdict = page.locator("#daily-verdict").bounding_box()
    comment = page.locator("#gauge-benchmark-tooltip").bounding_box()
    assert abs(comment["width"] - verdict["width"]) <= 1
    assert abs(comment["x"] - verdict["x"]) <= 1


@pytest.fixture
def verdict_page(browser):
    contexts = []

    def create(width=390, reduced=False):
        context = browser.new_context(viewport={"width": width, "height": 1200}, reduced_motion="reduce" if reduced else "no-preference")
        contexts.append(context)
        page = context.new_page()
        markup = page.evaluate("html => new DOMParser().parseFromString(html, 'text/html').querySelector('#daily-verdict').outerHTML", (ROOT / "src/index.html").read_text())
        page.set_content(f'<html data-theme="dark"><body><div id="tab-dashboard">{markup}</div></body></html>')
        page.add_style_tag(path=str(ROOT / "src/styles/tokens-v9.css"))
        page.add_style_tag(path=str(ROOT / "src/styles/daily-verdict.css"))
        page.add_script_tag(path=str(ROOT / "src/scripts/daily-verdict.js"))
        return page

    yield create
    for context in contexts:
        context.close()


@pytest.mark.parametrize("portfolio,benchmark,mood,effect", [
    (.73, .31, "winning", "fireworks"), (.31, .73, "profitable", "fireworks"),
    (-.28, -.70, "losing-less", "umbrella"), (-.70, -.28, "losing", "rain"),
    (.73, -.31, "exceptional", "fireworks"), (-.46, .31, "against-market", "spotlight"),
    (.01, -.31, "neutral", "none"), (0, 0, "neutral", "none"),
    (.05, -.31, "neutral", "none"), (-.05, .31, "neutral", "none"),
    (None, .31, "unavailable", "none"), (.31, None, "unavailable", "none"),
    ("0.31", .31, "unavailable", "none"),
])
def test_daily_verdict_mood_matrix(verdict_page, portfolio, benchmark, mood, effect):
    page = verdict_page()
    page.evaluate("values => DailyVerdict.render({...values, cash: -12, name: 'WIG', ready: true})", {"portfolio": portfolio, "benchmark": benchmark})
    assert page.locator("#daily-verdict").get_attribute("data-mood") == mood
    assert page.locator("#daily-verdict").get_attribute("data-effect") == effect
    if mood == "unavailable":
        assert page.locator(".dv-plot").is_hidden()
    else:
        assert page.locator("#dash-daily-return").inner_text() == f'{"+" if portfolio > 0 else ""}{portfolio:.2f}%'
    if mood == "losing-less":
        assert page.locator("#dash-daily-return").evaluate("el => getComputedStyle(el).color") != page.locator(".dv-spread").evaluate("el => getComputedStyle(el).color")


def test_daily_verdict_against_market_effect_reads_as_a_spotlight(verdict_page):
    page = verdict_page()
    page.evaluate("DailyVerdict.render({portfolio: -.46, benchmark: .31, cash: -12, name: 'WIG', ready: true})")
    assert page.locator("#daily-verdict").get_attribute("data-mood") == "against-market"
    spotlight = page.locator(".dv-spotlight")
    assert spotlight.is_visible()
    beam = spotlight.evaluate("el => getComputedStyle(el, '::before')")
    lamp = spotlight.evaluate("el => getComputedStyle(el, '::after')")
    assert beam["clipPath"].startswith("polygon(")
    assert "linear-gradient" in beam["backgroundImage"]
    assert lamp["content"] != "none"
    assert float(lamp["width"].removesuffix("px")) >= 20
    effect = page.locator(".dv-effect").bounding_box()
    marker = page.locator(".dv-point.dv-you").bounding_box()
    assert effect["y"] + effect["height"] < marker["y"]


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_daily_verdict_long_roast_scale_and_safe_text(verdict_page, width):
    page = verdict_page(width)
    page.evaluate("""() => DailyVerdict.render({portfolio: 2.34, benchmark: -.8, cash: 1234.56, name: 'MSCI World', ready: true,
        roast: {message: '<img src=x onerror=alert(1)> ' + 'Long commentary. '.repeat(60)}})""")
    assert page.locator(".dv-spread").inner_text() == "+3.14 pp"
    assert page.locator(".dv-high").inner_text() == "+3%"
    assert page.locator(".roast-msg img").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for selector in (".dv-annotation.dv-you", ".dv-annotation.dv-benchmark"):
        box = page.locator(selector).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width


@pytest.mark.parametrize("reduced", [False, True])
def test_daily_verdict_effect_replays_and_respects_reduced_motion(verdict_page, reduced):
    page = verdict_page(reduced=reduced)
    page.clock.install()
    render = "DailyVerdict.render({portfolio: .73, benchmark: -.31, cash: 123, name: 'WIG', ready: true})"
    page.evaluate(render)
    assert page.locator(".dv-effect").get_attribute("data-playing") == ("false" if reduced else "true")
    effect = page.locator(".dv-effect").bounding_box()
    label = page.locator(".dv-annotation.dv-you").bounding_box()
    if not reduced:
        assert effect["y"] + effect["height"] < label["y"]
    page.clock.fast_forward(1800)
    assert page.locator(".dv-effect").get_attribute("data-playing") == "false"
    page.evaluate(render)
    assert page.locator(".dv-effect").get_attribute("data-playing") == "false"
    assert page.locator(".dv-point.dv-you").evaluate("el => getComputedStyle(el).animationName") == "none"
    for _ in range(2):
        page.clock.fast_forward(10000)
        page.evaluate(render)
        assert page.locator(".dv-effect").get_attribute("data-playing") == "false"
    page.clock.fast_forward(10000)
    assert page.locator(".dv-effect").get_attribute("data-playing") == ("false" if reduced else "true")


def test_daily_verdict_unavailable_clears_stale_comparison(verdict_page):
    page = verdict_page()
    page.evaluate("DailyVerdict.render({portfolio: .73, benchmark: .31, cash: 123, name: 'WIG', ready: true})")
    page.evaluate("DailyVerdict.render({portfolio: .73, benchmark: null, cash: 123, name: 'WIG', ready: true})")
    assert page.locator("#dash-daily-return").inner_text() == "+0.73%"
    assert page.locator("#gauge-lead").is_hidden()
    assert page.locator(".dv-effect").get_attribute("data-playing") == "false"
    assert page.locator(".dv-unavailable").is_visible()


def test_daily_verdict_legacy_entry_does_not_invent_zero_returns(open_page):
    page, errors = open_page()
    page.evaluate("""() => {
        window.PORTFOLIO_DAILY_CHANGE_PCT = null;
        window.BENCHMARK_DAILY_PCT = null;
        window.WIG_DAILY_PCT = 1;
        window.BENCHMARK_ID = 'SP500';
        window._gaugeDataReady = true;
        animateGaugeEntry('gaugeChart', 0, 1, () => { window.verdictComplete = true; });
    }""")
    assert page.locator("#daily-verdict").get_attribute("data-state") == "unavailable"
    assert page.locator("#dash-daily-return").inner_text() == "\u2014"
    assert page.evaluate("window.verdictComplete") is True
    assert not errors


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (768, 1024), (390, 844)])
def test_ath_summary_layout_preserves_the_separate_rail(open_page, width, height):
    page, errors = open_page(width, height)
    layout = page.evaluate("""() => {
        const box = selector => document.querySelector(selector).getBoundingClientRect().toJSON();
        return { ath: box('.ath-part'), six: box('.six-part'), summary: box('.summary'),
            railSeparate: document.querySelector('.col-rail').parentElement === document.querySelector('.d-page')
                && !document.querySelector('.ath-six .col-rail') };
    }""")
    assert layout['railSeparate']
    if width >= 900:
        assert layout['six']['width'] / layout['ath']['width'] == pytest.approx(2, abs=0.02)
        assert layout['summary']['x'] == pytest.approx(layout['six']['x'], abs=1)
        assert layout['summary']['width'] == pytest.approx(layout['six']['width'], abs=1)
        assert layout['summary']['y'] - layout['six']['bottom'] == pytest.approx(32, abs=1)
    else:
        assert layout['six']['y'] >= layout['ath']['bottom']
        assert layout['summary']['y'] >= layout['six']['bottom']
    assert not errors, errors


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('width,height', VIEWPORTS)
def test_statistics_redesign_preserves_independent_charts_and_tokens(open_page, theme, width, height):
    page, errors = open_page(width, height, theme)
    page.evaluate("showTab('statistics')")
    page.wait_for_selector('#underwater-lakes-portfolio-btns select')
    page.wait_for_function('typeof _underwaterPathChart !== "undefined" && _underwaterPathChart !== null')
    page.wait_for_function('_underwaterLakesChart !== null && _underwaterLakesChart.width > 0')
    assert page.locator('#tab-statistics').evaluate('node => getComputedStyle(node).opacity') == '1'
    page.wait_for_function("""() => [_underwaterPathChart, _underwaterLakesChart].every(chart =>
        chart.width > 0 && chart.height > 0 && chart.ctx.getImageData(0, 0, chart.canvas.width, chart.canvas.height).data.some(value => value > 0))""")
    titles = page.locator('#tab-statistics .uwl-chart-title').all_text_contents()
    assert titles == ['Valuation Path vs High-Water Mark', 'The Lakes (Underwater Drawdown %)']
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    boxes = page.locator('#tab-statistics .uwl-chart-panel').evaluate_all('nodes => nodes.map(node => node.getBoundingClientRect().toJSON())')
    if width >= 900:
        assert boxes[1]['x'] >= boxes[0]['right']
        assert boxes[1]['y'] == pytest.approx(boxes[0]['y'], abs=1)
    else:
        assert boxes[1]['y'] >= boxes[0]['bottom']
    assert page.locator('#tab-statistics .stats-section').evaluate_all("nodes => nodes.every(node => getComputedStyle(node).borderRadius === '0px' && getComputedStyle(node).backgroundColor === 'rgba(0, 0, 0, 0)')")
    assert page.locator('#tab-statistics select:visible').evaluate_all('nodes => nodes.every(node => node.getBoundingClientRect().height >= 43.5)')
    theme_matches = page.evaluate("""() => _underwaterPathChart.data.datasets[0].borderColor === getComputedStyle(document.documentElement).getPropertyValue('--accent-primary').trim()""")
    assert theme_matches
    page.locator('#tab-statistics .statistics-help').first.locator('summary').click()
    assert page.locator('#tab-statistics .statistics-help').first.get_attribute('open') is not None
    page.keyboard.press('Escape')
    assert page.locator('#tab-statistics .statistics-help[open]').count() == 0
    assert not errors, errors


def test_statistics_lake_selection_has_its_own_dates_and_wallet_filters(open_page):
    page, errors = open_page()
    page.evaluate("showTab('statistics')")
    page.wait_for_selector('#statistics-lake-select:not([disabled])')
    options = page.locator('#statistics-lake-select option').evaluate_all("nodes => nodes.map(node => node.value).filter(Boolean)")
    assert options
    page.locator('#statistics-lake-select').select_option(options[0])
    page.wait_for_function('expected => String(_underwaterSelectedLakeId) === expected', arg=options[0])
    dates = page.evaluate('({path:_underwaterPathChart.data.labels, lake:_underwaterLakesChart.data.labels})')
    assert dates['path'] and dates['lake']
    assert len(dates['lake']) <= len(dates['path'])
    assert dates['lake'][0] >= dates['path'][0]
    wallet_select = page.locator('#underwater-lakes-portfolio-btns select')
    wallet_options = wallet_select.locator('option').evaluate_all('nodes => nodes.map(node => node.value)')
    assert len(wallet_options) > 1
    wallet_select.select_option(wallet_options[1])
    page.wait_for_function('expected => _underwaterPortfolio === expected', arg=wallet_options[1])
    assert not errors, errors


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_statistics_snapshot_pagination_and_empty_state(open_page, width, height, theme):
    page, errors = open_page(width, height, theme)
    page.evaluate("showTab('statistics'); _openAccordion('monthly-snap')")
    page.evaluate("""() => {
        const rows = Array.from({length:30}, (_, index) => ({date:`2026-10-${String(index+1).padStart(2,'0')}`, value:1000+index*10, investment:1000, unitPrice:100+index, xirr:.12}));
        renderMonthlySnapshotTable(rows, 'daily');
    }""")
    assert page.locator('#returns-table-wrap tbody tr:visible').count() == 12
    assert page.locator('#returns-table-wrap tbody tr').count() == 29
    controls = page.locator('#returns-table-wrap .statistics-pagination')
    assert controls.get_by_role('button', name='First page').is_disabled()
    assert controls.get_by_role('button', name='Previous page').is_disabled()
    assert [controls.get_by_role('button', name=name).inner_text() for name in ('First page', 'Previous page', 'Next page', 'Last page')] == ['«', '‹', '›', '»']
    page.locator('#returns-table-wrap button[aria-label="Next page"]').click()
    assert page.locator('#returns-table-wrap .statistics-pagination span').inner_text() == '2 / 3'
    assert page.locator('#returns-table-wrap tbody tr:visible').count() == 12
    controls.get_by_role('button', name='Last page').click()
    assert controls.locator('span').inner_text() == '3 / 3'
    assert page.locator('#returns-table-wrap tbody tr:visible').count() == 5
    assert controls.get_by_role('button', name='Last page').is_disabled()
    assert controls.get_by_role('button', name='Next page').is_disabled()
    controls.get_by_role('button', name='First page').click()
    assert controls.locator('span').inner_text() == '1 / 3'
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.evaluate('renderMonthlySnapshotTable([], "daily")')
    assert page.locator('#returns-table-wrap .stats-empty').is_visible()
    assert page.locator('#returns-table-wrap .statistics-pagination').count() == 0
    assert not errors, errors


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_transactions_redesign_retains_filters_pagination_and_mobile_context(open_page, width, height, theme):
    page, errors = open_page(width, height, theme)
    page.evaluate("showTab('transactions')")
    page.wait_for_function("document.querySelectorAll('#tx-body tr[data-tx-id]').length > 0")
    assert page.locator('#tab-transactions').evaluate("node => getComputedStyle(node).opacity") == '1'
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert page.locator('#tx-body tr[data-tx-id]').count() <= 12
    assert page.locator('#tx-pagination').is_visible()
    assert page.locator('#tx-calendar .cal-day.cal-active').evaluate_all('nodes => nodes.every(node => node.tagName === "BUTTON" && node.getAttribute("aria-label"))')
    assert page.locator('#tx-month-value').inner_text() != '—'
    if width <= 767:
        assert page.locator('#tx-body tr:first-child .tx-asset-mobile-meta').inner_text()
        assert page.locator('#tx-body tr:first-child td:first-child').is_hidden()
        assert page.locator('#tx-calendar .cal-day.cal-active').evaluate_all('nodes => nodes.every(node => node.getBoundingClientRect().width >= 43.5 && node.getBoundingClientRect().height >= 43.5)')

    asset = page.locator('#tx-body tr:first-child .tx-asset-text').inner_text()
    page.locator('#f-asset').fill(asset.split('(')[0].strip())
    assert page.locator('#tx-body tr[data-tx-id]').count() > 0
    assert page.locator('#tx-page-status').inner_text().endswith('1 of 1')
    page.locator('#tx-clear-filters').click()
    assert page.locator('#f-asset').input_value() == ''
    assert page.locator('#tx-body tr[data-tx-id]').count() <= 12

    page.locator('#tx-page-next').click()
    assert 'page 2 of' in page.locator('#tx-page-status').inner_text()
    page.locator('#tx-page-prev').click()
    assert 'page 1 of' in page.locator('#tx-page-status').inner_text()
    assert page.locator('#tx-page-first').is_disabled()
    assert page.locator('#tx-page-prev').is_disabled()
    assert [page.locator(f'#tx-page-{name}').inner_text() for name in ('first', 'prev', 'next', 'last')] == ['«', '‹', '›', '»']
    page.locator('#tx-page-last').click()
    assert page.locator('#tx-page-last').is_disabled()
    assert page.locator('#tx-page-next').is_disabled()
    assert not page.locator('#tx-page-first').is_disabled()
    page.locator('#tx-page-first').click()
    assert 'page 1 of' in page.locator('#tx-page-status').inner_text()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

    page.locator('#btn-op').click()
    operation = page.locator('#op-checkboxes .op-pill').first
    operation.click()
    assert page.locator('#tx-page-status').inner_text()
    page.locator('#tx-clear-filters').click()
    page.locator('#btn-value').click()
    thumb = page.locator('#thumb-min')
    thumb.focus()
    before = float(thumb.get_attribute('aria-valuenow'))
    page.keyboard.press('ArrowRight')
    assert float(thumb.get_attribute('aria-valuenow')) > before

    page.locator('#btn-date').click()
    assert page.locator('#pop-date').is_visible()
    page.locator('#date-quick-month').click()
    assert page.locator('#tx-page-status').inner_text()
    page.keyboard.press('Escape')
    assert page.locator('.filter-popup.open').count() == 0
    assert not errors, errors


def test_transactions_calendar_day_detail_and_filter_recovery(open_page):
    page, errors = open_page(1440, 900)
    page.evaluate("showTab('transactions')")
    page.wait_for_function("document.querySelectorAll('#tx-body tr[data-tx-id]').length > 0")
    active_day = page.locator('#tx-calendar .cal-day.cal-active').first
    assert active_day.get_attribute('aria-label')
    active_day.click()
    assert page.locator('#cal-modal-overlay').is_visible()
    page.locator('#cal-modal-close').click()

    page.locator('#f-asset').fill('definitely-not-an-asset')
    assert page.locator('#tx-filter-empty').is_visible()
    page.locator('#tx-empty-clear').click()
    assert page.locator('#tx-body tr[data-tx-id]').count() > 0
    assert not errors, errors


def test_transactions_value_slider_supports_keyboard(open_page):
    page, errors = open_page(1440, 900)
    page.evaluate("showTab('transactions')")
    page.wait_for_function("document.querySelectorAll('#tx-body tr[data-tx-id]').length > 0")
    page.locator('#btn-value').click()
    thumb = page.locator('#thumb-min')
    thumb.focus()
    before = float(thumb.get_attribute('aria-valuenow'))
    page.keyboard.press('ArrowRight')
    assert float(thumb.get_attribute('aria-valuenow')) > before
    page.keyboard.press('Home')
    assert float(thumb.get_attribute('aria-valuenow')) == pytest.approx(float(thumb.get_attribute('aria-valuemin')))
    assert not errors, errors


def _set_ath(page, ath_value):
    page.evaluate("""ath => { window._SNAPSHOT_ATH = null; window.PORTFOLIO_ATH = {athValue: ath, athDate: '2026-10-01'};
        renderSummaryCards(); renderAthCelebration('dash-ath-celebration'); }""", ath_value)
    page.wait_for_timeout(1400)


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_ocean_uses_live_dashboard_values_and_keeps_new_ath_ashore(open_page, width, height):
    page, errors = open_page(width, height)
    total = page.evaluate("PORTFOLIO_TOTAL_VALUE")
    _set_ath(page, round(total / (1 - 0.003), 2))
    assert page.locator('#dash-ath-lake').get_attribute('data-state') == 'snorkeling'
    assert page.locator('#ath-ocean-depth-readout').text_content() == '−0.30%'
    assert page.locator('.ath-ocean-scene').is_visible()
    _set_ath(page, total * 2)
    assert page.locator('#dash-ath-lake').get_attribute('data-zone') == 'danger'
    assert page.locator('#ath-ocean-depth-readout').text_content() == '−50.00%'
    assert page.locator('.ath-ocean-scene .scale-label').last.text_content() == '−15%'
    _set_ath(page, round(total / 1.012, 2))
    assert page.locator('#dash-ath-lake').get_attribute('data-state') == 'ashore'
    assert page.locator('#ath-ocean-beach-person').is_visible()
    assert page.locator('#ath-ocean-drawdown-marker').is_hidden()
    assert not errors, errors


@pytest.fixture
def ocean_page(browser):
    page = browser.new_page(reduced_motion='reduce')
    page.evaluate("""html => {
        const dashboard = document.createElement('section'); dashboard.id = 'tab-dashboard';
        dashboard.appendChild(new DOMParser().parseFromString(html, 'text/html').querySelector('.ath-part'));
        document.body.appendChild(dashboard);
    }""", (ROOT / 'src/index.html').read_text())
    for stylesheet in ('tokens-v9.css', 'ath-ocean.css'):
        page.add_style_tag(path=str(ROOT / 'src/styles' / stylesheet))
    page.add_style_tag(content='body { margin: 0; } #tab-dashboard { padding: 16px; }')
    page.add_script_tag(path=str(ROOT / 'src/scripts/ath-ocean.js'))
    yield page
    page.close()


@pytest.mark.parametrize('drawdown,state,zone', [
    (3, 'ashore', 'relax'), (0, 'ashore', 'relax'), (-2, 'snorkeling', 'explore'),
    (-2.1, 'diving', 'explore'), (-5, 'diving', 'explore'), (-5.1, 'diving', 'danger'),
])
def test_ocean_equipment_and_zone_thresholds(ocean_page, drawdown, state, zone):
    page = ocean_page
    page.evaluate('value => AthOcean.render(value)', drawdown)
    assert page.locator('#dash-ath-lake').get_attribute('data-state') == state
    assert page.locator('#dash-ath-lake').get_attribute('data-zone') == zone
    assert page.locator('[data-ocean-zone]').text_content() == zone.capitalize() + '.'
    assert page.locator('.ath-ocean-scene .scale-label').all_text_contents() == ['ATH · 0%', '−5%', '−10%', '−15%']
    for selector, expected in [('#ath-ocean-beach-person', 'ashore'), ('#ath-ocean-snorkeler', 'snorkeling'), ('#ath-ocean-expedition-diver', 'diving')]:
        assert page.locator(selector).is_visible() == (state == expected)


@pytest.mark.parametrize('drawdown,critical', [(-12, 'false'), (-12.01, 'true'), (-50, 'true')])
def test_ocean_critical_danger_threshold_is_strictly_below_twelve(ocean_page, drawdown, critical):
    ocean_page.evaluate('value => AthOcean.render(value)', drawdown)
    assert ocean_page.locator('#dash-ath-lake').get_attribute('data-critical-drawdown') == critical


def test_ocean_scuba_bubbles_rise_only_with_diver_and_respect_reduced_motion(ocean_page):
    ocean_page.emulate_media(reduced_motion='no-preference')
    ocean_page.evaluate('AthOcean.render(-3)')
    bubbles = ocean_page.locator('#ath-ocean-expedition-diver .scuba-bubbles')
    assert bubbles.is_visible()
    assert bubbles.locator('circle').count() == 3
    assert bubbles.locator('circle').evaluate_all("nodes => nodes.every(node => getComputedStyle(node).animationName === 'ocean-bubble-rise')")
    ocean_page.emulate_media(reduced_motion='reduce')
    assert bubbles.locator('circle').evaluate_all("nodes => nodes.every(node => getComputedStyle(node).animationName === 'none')")
    ocean_page.evaluate('AthOcean.render(-1)')
    assert not bubbles.is_visible()


def test_ocean_danger_icon_and_label_pulse_neon_red_below_twelve(ocean_page):
    ocean_page.emulate_media(reduced_motion='no-preference')
    ocean_page.evaluate('AthOcean.render(-12)')
    assert ocean_page.locator('#dash-ath-lake').get_attribute('data-critical-drawdown') == 'false'
    assert ocean_page.locator('.danger-zone-label').evaluate('node => getComputedStyle(node).animationName') == 'none'
    ocean_page.evaluate('AthOcean.render(-12.01)')
    assert ocean_page.locator('#dash-ath-lake').get_attribute('data-critical-drawdown') == 'true'
    assert ocean_page.locator('.danger-pulse').evaluate('node => getComputedStyle(node).animationName') == 'ocean-danger-neon'
    label = ocean_page.locator('.danger-zone-label')
    assert label.evaluate('node => getComputedStyle(node).animationName') == 'ocean-danger-text'
    assert label.evaluate('node => getComputedStyle(node).fill') == 'rgb(239, 68, 68)'
    ocean_page.emulate_media(reduced_motion='reduce')
    assert ocean_page.locator('.danger-zone-label').evaluate('node => getComputedStyle(node).animationName') == 'none'


def test_ocean_recent_low_tracks_historical_peaks_and_missing_data(ocean_page):
    result = ocean_page.evaluate("""() => {
        const now = new Date('2026-11-02T12:00:00Z');
        const rows = [{date:'2026-10-20',value:200}, {date:'2026-09-01',value:100},
            {date:'2026-10-10',value:80}, {date:'2026-11-01',value:190}];
        return { low: AthOcean.recentLow(rows,-3,now), live: AthOcean.recentLow(rows,-40,now),
            missing: AthOcean.recentLow([],0,now), old: AthOcean.recentLow([{date:'2026-09-01',value:100}],0,now),
            zero: AthOcean.recentLow([{date:'2026-10-10',value:100},{date:'2026-11-01',value:0}],0,now),
            inputOrder: rows[0].date, large: AthOcean.levels(-50,-55), invalid: AthOcean.levels(NaN) };
    }""")
    assert result['low'] == pytest.approx(-20)
    assert result['live'] == -40
    assert result['missing'] is None and result['old'] is None
    assert result['zero'] == -100
    assert result['inputOrder'] == '2026-10-20'
    assert result['large']['nowY'] == pytest.approx(450)
    assert result['large']['lowY'] == pytest.approx(450)
    assert [tick['value'] for tick in result['large']['ticks']] == [-5, -10, -15]
    assert result['invalid']['state'] == 'pending'


def test_ocean_pending_and_history_refresh(ocean_page):
    page = ocean_page
    page.evaluate('AthOcean.render(null)')
    assert page.locator('.ath-ocean-scene').is_hidden()
    assert page.locator('.ath-ocean-pending').is_visible()
    page.evaluate('AthOcean.render(-7.2)')
    assert page.locator('.ath-ocean-scene').is_visible()
    assert page.locator('#ath-ocean-low-marker').is_hidden()
    assert page.locator('[data-ocean-low]').text_content() == '—'
    page.evaluate("AthOcean.setHistory([{date:new Date().toISOString().slice(0,10),value:100}])")
    assert page.locator('[data-ocean-low]').text_content() == '−7.20%'
    assert page.locator('#ath-ocean-low-marker').is_visible()
    page.evaluate('AthOcean.render(-25)')
    assert page.locator('[data-ocean-low]').text_content() == '−25.00%'
    page.evaluate('AthOcean.setHistory([])')
    assert page.locator('#ath-ocean-low-marker').is_hidden()


@pytest.mark.parametrize('theme', THEMES)
@pytest.mark.parametrize('width', [1440, 390])
def test_ocean_responsive_assets_and_reduced_motion(ocean_page, theme, width):
    page = ocean_page
    page.set_viewport_size({'width': width, 'height': 1000})
    page.evaluate('theme => document.documentElement.dataset.theme = theme', theme)
    page.evaluate('AthOcean.render(-7.2)')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert page.locator('.shark-patrol').count() == 3
    assert page.locator('.reef-swim').count() == 3
    assert page.evaluate("""() => [...document.querySelectorAll('use')].every(node => document.querySelector(node.getAttribute('href')))""")
    assert page.locator('.ath-ocean *').evaluate_all("nodes => nodes.every(node => getComputedStyle(node).animationName === 'none')")
    page.locator('.ath-ocean-help summary').click()
    assert page.locator('.ath-ocean-help').get_attribute('open') is not None
    page.emulate_media(reduced_motion='no-preference')
    for value, selector, name in [(0, '.sun-rays', 'ocean-sun'), (-3, '.sunrays', 'ocean-light'), (-6, '.danger-pulse', 'ocean-danger')]:
        page.evaluate('value => AthOcean.render(value)', value)
        assert page.locator(selector).evaluate('node => getComputedStyle(node).animationName') == name


def test_new_ath_banner_breaks_out_once_per_record(open_page):
    page, errors = open_page(1440, 900)
    _set_ath(page, round(page.evaluate("PORTFOLIO_TOTAL_VALUE") - 183, 2))
    banner = page.locator("#dash-ath-celebration")
    assert banner.is_visible()
    assert banner.locator(".ath20-badge").inner_text().lower() == "new all-time high"
    assert "+183 PLN above the previous peak" in banner.locator(".ath20-meta").inner_text()
    page.wait_for_timeout(300)
    assert page.locator("#dash-ath-celebration .ath20-line").evaluate("el => parseFloat(getComputedStyle(el).strokeDashoffset)") < 0.01  # fully drawn
    page.evaluate("document.querySelector('#dash-ath-celebration .ath20').dataset.marker = 'kept'")
    page.evaluate("renderDashboard()")
    assert page.evaluate("document.querySelector('#dash-ath-celebration .ath20').dataset.marker") == "kept"  # no replay on refresh
    page.evaluate("window.PORTFOLIO_ATH = {athValue: PORTFOLIO_TOTAL_VALUE * 2, athDate: '2026-10-01'}; renderAthCelebration('dash-ath-celebration')")
    assert banner.is_hidden()
    assert not errors, errors


@pytest.mark.parametrize("width,theme", [(1440, "dark"), (390, "dark"), (390, "light"), (320, "light")])
def test_daily_share_poster_download_privacy_and_dialog(open_page, width, theme):
    page, errors = open_page(width, 1000, theme, reduced=True)
    page.evaluate("""() => {
        window._gaugeDataReady = true;
        window.PORTFOLIO_DAILY_CHANGE_PCT = -.46;
        window.PORTFOLIO_DAILY_CHANGE_PLN = -1315.4;
        window.PORTFOLIO_UPDATED_AT = Date.now() / 1000;
        window.BENCHMARK_DATA = null;
        window.ROAST_DATA = {message: 'The market went up. You had other plans.'};
        Object.defineProperty(navigator, 'canShare', {value: () => false, configurable: true});
    }""")
    page.locator('[data-share-daily-return]').click()
    dialog = page.locator('.daily-share-dialog')
    assert dialog.is_visible()
    page.wait_for_function("!document.querySelector('.daily-share-dialog [data-download]').disabled")
    assert dialog.locator('[data-share]').is_hidden()
    canvas = dialog.locator('canvas')
    assert 'Return -0.46 percent' in canvas.get_attribute('aria-label')
    assert 'unavailable' in canvas.get_attribute('aria-label')
    dialog.locator('[data-amount]').uncheck()
    page.wait_for_function("!document.querySelector('.daily-share-dialog [data-download]').disabled")
    assert '1315' not in canvas.get_attribute('aria-label')
    dialog.locator('[value=story]').check(force=True)
    page.wait_for_function("document.querySelector('.daily-share-dialog canvas').height === 1920 && !document.querySelector('.daily-share-dialog [data-download]').disabled")
    with page.expect_download() as downloaded:
        dialog.locator('[data-download]').click()
    assert downloaded.value.suggested_filename.endswith('-story.png')
    bounds = dialog.bounding_box()
    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width
    assert dialog.evaluate('element => element.scrollWidth <= element.clientWidth')
    page.keyboard.press('Escape')
    dialog.wait_for(state='detached')
    assert page.locator('[data-share-daily-return]').evaluate('element => element === document.activeElement')
    assert not errors, errors


def test_daily_share_native_file_and_cancel_fallback(open_page):
    page, errors = open_page()
    page.evaluate("""() => {
        window._gaugeDataReady = true;
        window.PORTFOLIO_DAILY_CHANGE_PCT = .73;
        window.PORTFOLIO_DAILY_CHANGE_PLN = 2062.84;
        window.PORTFOLIO_UPDATED_AT = Date.now() / 1000;
        Object.defineProperty(navigator, 'canShare', {value: data => data.files[0].type === 'image/png', configurable: true});
        Object.defineProperty(navigator, 'share', {value: async data => {
            window.sharedImage = {name: data.files[0].name, size: data.files[0].size};
            throw new DOMException('Cancelled', 'AbortError');
        }, configurable: true});
    }""")
    page.locator('[data-share-daily-return]').click()
    page.wait_for_function("!document.querySelector('.daily-share-dialog [data-share]').disabled")
    page.locator('.daily-share-dialog [data-share]').click()
    page.wait_for_function("document.querySelector('.daily-share-dialog [role=status]').textContent.includes('cancelled')")
    assert page.evaluate('window.sharedImage.size') > 10000
    assert page.locator('.daily-share-dialog [data-download]').is_enabled()
    assert not errors, errors


def test_daily_share_unavailable_result_cannot_export(open_page):
    page, errors = open_page()
    page.evaluate('window.PORTFOLIO_DAILY_CHANGE_PCT = null')
    page.locator('[data-share-daily-return]').click()
    dialog = page.locator('.daily-share-dialog')
    assert 'unavailable' in dialog.locator('[role=status]').inner_text()
    assert dialog.locator('[data-download]').is_disabled()
    assert dialog.locator('.daily-share-preview').is_hidden()
    page.keyboard.press('Escape')
    assert not errors, errors


def test_daily_share_freezes_quotes_when_changing_format(open_page):
    page, _ = open_page()
    page.evaluate("""() => {
        window._gaugeDataReady = true;
        window.PORTFOLIO_DAILY_CHANGE_PCT = .73;
        window.PORTFOLIO_DAILY_CHANGE_PLN = 2062.84;
        window.PORTFOLIO_UPDATED_AT = Date.now() / 1000;
    }""")
    page.locator('[data-share-daily-return]').click()
    page.wait_for_function("!document.querySelector('.daily-share-dialog [data-download]').disabled")
    page.evaluate('window.PORTFOLIO_DAILY_CHANGE_PCT = -9; window.PORTFOLIO_DAILY_CHANGE_PLN = -99')
    page.locator('.daily-share-dialog [value=story]').check(force=True)
    page.wait_for_function("document.querySelector('.daily-share-dialog canvas').height === 1920 && !document.querySelector('.daily-share-dialog [data-download]').disabled")
    assert 'Return +0.73 percent' in page.locator('.daily-share-dialog canvas').get_attribute('aria-label')


def test_daily_share_model_uses_real_intraday_bars_and_preserves_opening_gap(open_page):
    page, _ = open_page()
    result = page.evaluate("""() => {
        const zone = 'Europe/Warsaw';
        const start = IntradayComparison.localTime('2026-11-17', '09:00', zone);
        const end = start + 8 * 3600000;
        const now = start + 3600000;
        const benchmark = {previousClose: 95, session: {start: start/1000, end: end/1000}, intraday: []};
        const prices = [];
        for (let stamp = start; stamp < now; stamp += 60000) {
            benchmark.intraday.push({t: stamp/1000, o: 100, c: 101});
            prices.push([stamp, 110]);
        }
        const source = {_gaugeDataReady: true, PORTFOLIO_DAILY_CHANGE_PCT: .73, PORTFOLIO_DAILY_CHANGE_PLN: 123,
            PORTFOLIO_UPDATED_AT: now/1000, BENCHMARK_ID: 'WIG', BENCHMARK_NAME: 'WIG',
            BENCHMARK_DATA: benchmark, IntradayComparison, PORTFOLIO_DATA: [
                {name:'Stock', ticker:'TEST', units:2, intradayFxRate:4,
                 intradayBaseline:{openTime:start, openPrice:100, previousClose:90}, todayBars:prices},
                {name:'Cash', ticker:null, currentValue:200}
            ]};
        const model = DailyReturnShare.buildModel(source, now);
        const poster = document.createElement('canvas');
        DailyReturnShare.drawPoster(poster, model);
        const pixels = poster.getContext('2d').getImageData(76, 618, 820, 268).data;
        let portfolioPixels = 0;
        let benchmarkPixels = 0;
        for (let index = 0; index < pixels.length; index += 4) {
            if (pixels[index] === 245 && pixels[index + 1] === 250 && pixels[index + 2] === 247) portfolioPixels++;
            if (pixels[index] === 255 && pixels[index + 1] === 211 && pixels[index + 2] === 110) benchmarkPixels++;
        }
        prices[0][1] = 900;
        let rejects = 0;
        for (const change of [{PORTFOLIO_DAILY_CHANGE_PCT:null}, {PORTFOLIO_UPDATED_AT:null}, {_gaugeDataReady:false}]) {
            try { DailyReturnShare.buildModel({...source,...change},now); } catch (_) { rejects++; }
        }
        const stale = DailyReturnShare.buildModel(source, now + 86400000 * 3);
        const mismatched = DailyReturnShare.buildModel({...source,PORTFOLIO_UPDATED_AT:now+86400000},now+86400000);
        return {daily:model.daily, nominal:model.nominal, first:model.chart.points[0], last:model.chart.last,
            delay:model.chart.quoteDelay, date:model.date, rejects, stale:stale.latestSession, mismatched:mismatched.chart,
            portfolioPixels, benchmarkPixels};
    }""")
    assert result['daily'] == .73 and result['nominal'] == 123
    assert result['first']['portfolioPct'] == pytest.approx((1000 / 920 - 1) * 100)
    assert result['last']['portfolioPct'] == pytest.approx((1080 / 920 - 1) * 100)
    assert result['last']['benchmarkPct'] == pytest.approx((101 / 95 - 1) * 100)
    assert result['delay'] == 900000
    assert result['date'] == '2026-11-17'
    assert result['rejects'] == 3 and result['stale'] is True and result['mismatched'] is None
    assert result['portfolioPixels'] > 100 and result['benchmarkPixels'] > 100


def test_clicking_roastfolio_logo_triggers_refresh_live_prices(open_page):
    page, errors = open_page(1440, 900)
    page.evaluate("""() => {
        window.__refreshCallCount = 0;
        const orig = window.refreshLivePrices;
        window.refreshLivePrices = function() {
            window.__refreshCallCount++;
            return orig ? orig() : Promise.resolve();
        };
    }""")
    page.locator(".sidenav-header .sidenav-brand").click()
    assert page.evaluate("window.__refreshCallCount") == 1
    assert not errors, errors
