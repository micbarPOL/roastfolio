function fmtPLN(v) {
    return Number(v || 0).toLocaleString('pl-PL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' PLN';
}
function fmtPct(v) {
    const num = Number(v || 0);
    if (num === 0) return '0%';
    return (num > 0 ? '+' : '') + num.toFixed(2) + '%';
}
function fmtDate(d) {
    return new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}
function daysBetween(dateStr) {
    const then = new Date(dateStr);
    const now = new Date();
    return Math.floor((now - then) / (1000 * 60 * 60 * 24));
}
function fmtMonth(m) {
    const [y, mo] = m.split('-');
    return new Date(y, mo - 1).toLocaleString('en-US', { month: 'long', year: 'numeric' });
}
function statCard(label, value, sub) {
    return `<div class="stat-card">
        <div class="stat-label">${label}</div>
        <div class="stat-value num">${value}</div>
        ${sub ? `<div class="stat-sub">${sub}</div>` : ''}
    </div>`;
}

let _statisticsHistoryCache = {};
let _statisticsHistoryPromise = {};

function _renderStatisticsWalletSelect(strip, keys, labels, selected, onChange) {
    strip.removeAttribute('role');
    const label = document.createElement('label');
    label.className = 'statistics-wallet-control';
    label.append('Wallet');
    const select = document.createElement('select');
    select.setAttribute('aria-label', `${strip.id.startsWith('underwater') ? 'Underwater lakes' : strip.id.startsWith('heatmap') ? 'Monthly performance' : 'Snapshot summary'} wallet`);
    keys.forEach((key, index) => select.add(new Option(labels[index], key)));
    select.value = selected;
    select.addEventListener('change', () => onChange(select.value));
    label.append(select);
    strip.replaceChildren(label);
}

function _paginateStatisticsTable(wrap) {
    const rows = [...wrap.querySelectorAll('tbody tr')];
    const mobileRows = [...wrap.querySelectorAll('.bm-mobile-row')];
    const pageSize = 12;
    if (rows.length <= pageSize) return;
    let currentPage = 0;
    const pages = Math.ceil(rows.length / pageSize);
    const controls = document.createElement('nav');
    controls.className = 'statistics-pagination';
    controls.setAttribute('aria-label', wrap.id === 'bm-cmp-wrap' ? 'Benchmark pages' : 'Snapshot pages');
    const first = document.createElement('button');
    const previous = document.createElement('button');
    const next = document.createElement('button');
    const last = document.createElement('button');
    const status = document.createElement('span');
    first.type = previous.type = next.type = last.type = 'button';
    first.textContent = '\u00ab';
    previous.textContent = '\u2039';
    next.textContent = '\u203a';
    last.textContent = '\u00bb';
    first.setAttribute('aria-label', 'First page');
    previous.setAttribute('aria-label', 'Previous page');
    next.setAttribute('aria-label', 'Next page');
    last.setAttribute('aria-label', 'Last page');
    first.title = 'First page';
    previous.title = 'Previous page';
    next.title = 'Next page';
    last.title = 'Last page';
    status.setAttribute('aria-live', 'polite');
    const update = () => {
        const start = currentPage * pageSize;
        [...rows, ...mobileRows].forEach((row, index) => {
            const position = index < rows.length ? index : index - rows.length;
            row.hidden = position < start || position >= start + pageSize;
        });
        first.disabled = previous.disabled = currentPage === 0;
        last.disabled = next.disabled = currentPage === pages - 1;
        status.textContent = `${currentPage + 1} / ${pages}`;
    };
    first.addEventListener('click', () => { currentPage = 0; update(); });
    previous.addEventListener('click', () => { currentPage = Math.max(0, currentPage - 1); update(); });
    next.addEventListener('click', () => { currentPage = Math.min(pages - 1, currentPage + 1); update(); });
    last.addEventListener('click', () => { currentPage = pages - 1; update(); });
    controls.append(first, previous, status, next, last);
    wrap.append(controls);
    update();
}

function _sortSnapshotRows(rows) {
    return [...(rows || [])]
        .map(row => ({
            date: String(row.snapshotDate || '').slice(0, 10),
            value: Number(row.portfolioValue || 0),
            investment: Number(row.investmentValue || 0),
            unitPrice: row.unitPrice ?? row.unit_price ?? null,
            cumulativeReturnPct: row.cumulativeReturnPct ?? row.cumulative_return_pct ?? null,
            xirr: row.xirr != null ? Number(row.xirr) : null,
        }))
        .filter(row => row.date)
        .sort((a, b) => a.date.localeCompare(b.date));
}

async function _loadStatisticsHistory(portfolioId = 'summary', force = false) {
    if (!window.PortfolioClient) return [];
    if (_statisticsHistoryCache[portfolioId] && !force) return _statisticsHistoryCache[portfolioId];
    if (_statisticsHistoryPromise[portfolioId] && !force) return _statisticsHistoryPromise[portfolioId];
    _statisticsHistoryPromise[portfolioId] = PortfolioClient.listSnapshots(portfolioId)
        .then(data => {
            const rows = _sortSnapshotRows(data?.snapshots || []);
            _statisticsHistoryCache[portfolioId] = rows;
            _statisticsHistoryPromise[portfolioId] = null;
            return rows;
        });
    return _statisticsHistoryPromise[portfolioId];
}

// ── Benchmark columns registry ────────────────────────────────────────────
const BENCHMARK_COLS = [
    { id: 'WIG',        short: 'WIG' },
    { id: 'WIG20',      short: 'WIG20' },
    { id: 'MWIG40',     short: 'mWIG40' },
    { id: 'SWIG80',     short: 'sWIG80' },
    { id: 'SP500',      short: 'S&P 500' },
    { id: 'NASDAQ',     short: 'NASDAQ' },
    { id: 'DAX',        short: 'DAX' },
    { id: 'MSCI_WORLD', short: 'MSCI W' },
];

// ── Benchmark data cache ──────────────────────────────────────────────────
let _benchmarkAllCache = null;
let _benchmarkAllPromise = null;

function _emptyBenchmarkCache() {
    const out = {};
    for (const b of BENCHMARK_COLS) out[b.id] = {};
    return out;
}

function _normalizeBenchmarkCache(raw) {
    const out = _emptyBenchmarkCache();
    if (!raw || typeof raw !== 'object') return out;

    for (const b of BENCHMARK_COLS) {
        const source = raw[b.id];
        if (!source || typeof source !== 'object') continue;
        for (const [month, value] of Object.entries(source)) {
            const n = Number(value);
            if (month && Number.isFinite(n)) {
                out[b.id][month] = n;
            }
        }
    }
    return out;
}

async function _loadAllBenchmarkReturns(force = false) {
    if (_benchmarkAllCache && !force) return _benchmarkAllCache;
    if (_benchmarkAllPromise && !force) return _benchmarkAllPromise;

    _benchmarkAllPromise = (async () => {
        const cache = _benchmarkAllCache ? _normalizeBenchmarkCache(_benchmarkAllCache) : _emptyBenchmarkCache();

        if (!window.PortfolioClient || !window.PortfolioClient.getBenchmarkReturns) {
            _benchmarkAllCache = cache;
            _benchmarkAllPromise = null;
            return cache;
        }

        for (const b of BENCHMARK_COLS) {
            try {
                const data = await window.PortfolioClient.getBenchmarkReturns(b.id, '2010-01');
                const returns = Array.isArray(data?.returns) ? data.returns : [];

                const fresh = {};
                for (const r of returns) {
                    const month = String(r?.month || '');
                    const value = Number(r?.returnPct);
                    if (month && Number.isFinite(value)) {
                        fresh[month] = value;
                    }
                }

                // Replace only when backend returned usable data; otherwise keep current in-memory values.
                if (Object.keys(fresh).length > 0) {
                    cache[b.id] = fresh;
                }
            } catch (err) {
                console.warn(`Failed to load benchmark ${b.id}`, err);
                // Keep last known values for this benchmark from memory.
            }
        }

        const normalized = _normalizeBenchmarkCache(cache);
        _benchmarkAllCache = normalized;
        _benchmarkAllPromise = null;
        return normalized;
    })();

    return _benchmarkAllPromise;
}

// ── Modified Dietz monthly return ─────────────────────────────────────────
// gain = ΔValue − net_cash_flows
// return = gain / (V0 + net_cash_flows × 0.5)
// Assumes cash flows occur at mid-month (CFA Institute standard).
function _monthReturn(prev, curr) {
    const netFlow = curr.investment - prev.investment;
    const gain = (curr.value - prev.value) - netFlow;
    const denom = prev.value + netFlow * 0.5;
    if (denom <= 0) return null;
    return gain / denom * 100;
}

function _nextMonthString(month) {
    const [year, rawMonth] = month.split('-').map(Number);
    const next = new Date(year, rawMonth, 1);
    return next.getFullYear() + '-' + String(next.getMonth() + 1).padStart(2, '0');
}

function _firstSnapshotOnOrAfter(snapshots, date) {
    return snapshots.find(row => row.date >= date) || null;
}

function _buildPortfolioMonthlyPeriods(snapshots) {
    const sorted = [...(snapshots || [])].sort((a, b) => a.date.localeCompare(b.date));
    const months = [...new Set(sorted.map(row => row.date.slice(0, 7)))].sort();
    
    return months.map(month => {
        const snapsInMonth = sorted.filter(r => r.date.startsWith(month));
        if (snapsInMonth.length === 0) return null;

        const end = snapsInMonth[snapsInMonth.length - 1];

        let start = null;
        const prevMonthSnaps = sorted.filter(r => r.date < `${month}-01`);
        if (prevMonthSnaps.length > 0) {
            start = prevMonthSnaps[prevMonthSnaps.length - 1];
        } else {
            start = snapsInMonth[0];
        }

        if (!start || !end || start.date === end.date) return null;
        const netGain = (end.value - start.value) - (end.investment - start.investment);
        return {
            month,
            start,
            end,
            endValue: end.value,
            invested: end.investment,
            netGain,
            pct: _monthReturn(start, end),
            xirr: end.xirr,
        };
    }).filter(Boolean);
}

function _buildPortfolioDailyPeriods(snapshots) {
    const sorted = [...(snapshots || [])].sort((a, b) => a.date.localeCompare(b.date));
    const result = [];
    for (let i = 1; i < sorted.length; i++) {
        const start = sorted[i - 1];
        const end = sorted[i];
        const netGain = (end.value - start.value) - (end.investment - start.investment);
        result.push({
            month: end.date, // Represents the date, but using 'month' key for compatibility with existing render loop
            start,
            end,
            endValue: end.value,
            invested: end.investment,
            netGain,
            pct: _monthReturn(start, end),
            xirr: end.xirr,
        });
    }
    return result;
}

// ── Accordion toggle ──────────────────────────────────────────────────────
function toggleStatsAccordion(id) {
    const body = document.getElementById('acc-' + id);
    const btn  = body && body.previousElementSibling;
    if (!body) return;
    const isOpen = body.classList.toggle('stats-acc-body--open');
    if (btn) {
        btn.setAttribute('aria-expanded', isOpen);
        const arrow = btn.querySelector('.stats-acc-arrow');
        if (arrow) arrow.style.transform = isOpen ? 'rotate(0deg)' : 'rotate(180deg)';
    }
}

function _openAccordion(id) {
    const body = document.getElementById('acc-' + id);
    const btn  = body && body.previousElementSibling;
    if (!body) return;
    body.classList.add('stats-acc-body--open');
    if (btn) {
        btn.setAttribute('aria-expanded', 'true');
        const arrow = btn.querySelector('.stats-acc-arrow');
        if (arrow) arrow.style.transform = 'rotate(0deg)';
    }
}

function toggleMobileBmRow(rowEl) {
    if (!rowEl) return;
    const isExpanded = rowEl.classList.toggle('bm-mobile-row--expanded');
    const arrow = rowEl.querySelector('.bm-mobile-arrow-icon');
    if (arrow) {
        arrow.style.transform = isExpanded ? 'rotate(180deg)' : 'rotate(0deg)';
    }
}
window.toggleMobileBmRow = toggleMobileBmRow;

// ── Section 1: Monthly Snapshot Summary ──────────────────────────────────
function renderMonthlySnapshotTable(data, granularity = 'monthly') {
    const wrap = document.getElementById('returns-table-wrap');
    if (!wrap) return;

    if (!data.length) {
        wrap.innerHTML = '<div class="stats-empty">No snapshot history yet.</div>';
        return;
    }

    const isDaily = granularity === 'daily';
    const rows = (isDaily ? _buildPortfolioDailyPeriods(data) : _buildPortfolioMonthlyPeriods(data)).reverse();

    if (rows.length < 1) {
        wrap.innerHTML = `<div class="stats-empty">Need at least two ${isDaily ? 'days' : 'months'} of snapshots to build the summary.</div>`;
        return;
    }

    const rowsHTML = rows.map(r => {
        const gainColor  = r.netGain >= 0 ? '#34d399' : '#f87171';
        const pctColor   = r.pct == null ? '#94a3b8' : r.pct >= 0 ? '#34d399' : '#f87171';
        const pctDisplay = r.pct == null ? '—' : (r.pct >= 0 ? '+' : '') + r.pct.toFixed(2) + '%';
        const gainDisplay = (r.netGain >= 0 ? '+' : '') + fmtPLN(r.netGain);
        
        let xirrDisplay = '—';
        let xirrColor = '#94a3b8';
        if (r.xirr != null) {
            const xirrPct = r.xirr * 100;
            xirrColor = xirrPct >= 0 ? '#34d399' : '#f87171';
            xirrDisplay = (xirrPct >= 0 ? '+' : '') + xirrPct.toFixed(2) + '%';
        }
        
        const dateLabel = isDaily ? fmtDate(r.month) : fmtMonth(r.month);

        return `<tr>
            <td style="padding:6px 10px;font-weight:500;white-space:nowrap;">${dateLabel}</td>
            <td style="padding:6px 10px;text-align:right;">${fmtPLN(r.endValue)}</td>
            <td style="padding:6px 10px;text-align:right;">${fmtPLN(r.invested)}</td>
            <td style="padding:6px 10px;text-align:right;color:${gainColor};font-weight:700;">${gainDisplay}</td>
            <td style="padding:6px 10px;text-align:right;color:${pctColor};font-weight:700;">${pctDisplay}</td>
            <td style="padding:6px 10px;text-align:right;color:${xirrColor};font-weight:700;">${xirrDisplay}</td>
        </tr>`;
    }).join('');

    const dateHeader = isDaily ? 'Date' : 'Month';

    wrap.innerHTML = `
        <div style="overflow-x:auto;margin-top:4px;">
            <table class="holdings-table" style="width:100%;font-size:13px;">
                <thead>
                    <tr>
                        <th style="text-align:left;">${dateHeader}</th>
                        <th style="text-align:right;">End Value</th>
                        <th style="text-align:right;">Total Invested</th>
                        <th style="text-align:right;">Net Gain</th>
                        <th style="text-align:right;">Return %</th>
                        <th style="text-align:right;">XIRR</th>
                    </tr>
                </thead>
                <tbody>${rowsHTML}</tbody>
            </table>
        </div>`;
        _paginateStatisticsTable(wrap);
    }

    // ── Section 2: Benchmark Comparison ──────────────────────────────────────
function renderBenchmarkComparisonTable(snapshotData, benchmarkData) {
    const wrap = document.getElementById('bm-cmp-wrap');
    if (!wrap) return;

    if (!snapshotData.length) {
        wrap.innerHTML = '<div class="stats-empty">No snapshot history available.</div>';
        return;
    }

    const monthlyPeriods = _buildPortfolioMonthlyPeriods(snapshotData);

    if (monthlyPeriods.length < 1) {
        wrap.innerHTML = '<div class="stats-empty">Need at least two months of snapshot data.</div>';
        return;
    }

    // Build portfolio monthly returns map
    const portReturns = {};
    for (const period of monthlyPeriods) {
        portReturns[period.month] = period.pct;
    }

    // Determine which months to show (portfolio month ∩ any benchmark month)
    const allBmMonths = new Set();
    for (const b of BENCHMARK_COLS) {
        Object.keys(benchmarkData[b.id] || {}).forEach(m => allBmMonths.add(m));
    }
    const periodMonths = monthlyPeriods.map(period => period.month);
    const displayMonths = periodMonths
        .filter(m => portReturns[m] != null || allBmMonths.has(m))
        .reverse(); // newest first

    const previewEl = document.getElementById('bm-cmp-header-preview');
    if (previewEl) {
        if (displayMonths.length > 0) {
            const m = displayMonths[0];
            const portPct = portReturns[m];
            const portDisplay = portPct == null ? '—' : (portPct >= 0 ? '+' : '') + portPct.toFixed(2) + '%';
            
            let wins = 0, total = 0;
            BENCHMARK_COLS.forEach(b => {
                const bmRet = benchmarkData[b.id]?.[m];
                if (bmRet != null && bmRet !== undefined) {
                    total++;
                    if (portPct != null && portPct > bmRet) {
                        wins++;
                    }
                }
            });
            const scoreStr = total > 0 ? `Beat ${wins}/${total}` : '';
            const monthStr = fmtMonth(m);
            const scoreStyleClass = total > 0 ? (wins / total >= 0.6 ? 'bm-score-good' : wins / total >= 0.4 ? 'bm-score-mid' : 'bm-score-bad') : '';
            
            previewEl.innerHTML = `<span class="stats-acc-preview-badge ${scoreStyleClass}">${scoreStr}</span> <span class="stats-acc-preview-month">(${monthStr})</span> <span class="stats-acc-preview-pct" style="${portPct != null ? (portPct >= 0 ? 'color:#34d399;' : 'color:#f87171;') : ''}font-weight:700;">${portDisplay}</span>`;
        } else {
            previewEl.innerHTML = '';
        }
    }

    if (!displayMonths.length) {
        wrap.innerHTML = '<div class="stats-empty">No overlapping months between portfolio history and benchmark data. Deploy and seed benchmark data to enable this view.</div>';
        return;
    }

    const headerCells = BENCHMARK_COLS.map(b =>
        `<th class="bm-th">${b.short}</th>`
    ).join('');

    const rowsHTML = displayMonths.map(m => {
        const portPct = portReturns[m];
        const portDisplay = portPct == null ? '—'
            : (portPct >= 0 ? '+' : '') + portPct.toFixed(2) + '%';
        const portStyle = portPct == null ? '' : portPct >= 0
            ? 'color:#34d399;font-weight:700;'
            : 'color:#f87171;font-weight:700;';

        let wins = 0, total = 0;
        const bmCells = BENCHMARK_COLS.map(b => {
            const bmRet = benchmarkData[b.id]?.[m];
            if (bmRet == null || bmRet === undefined) {
                return '<td class="bm-td bm-na">—</td>';
            }
            total++;
            const hasPct = portPct != null;
            const beat   = hasPct && portPct > bmRet;
            const loss   = hasPct && portPct <= bmRet;
            if (beat) wins++;
            const cls  = !hasPct ? '' : beat ? 'bm-win' : 'bm-loss';
            const icon = !hasPct ? '' : beat ? '✓' : '✗';
            const diff = hasPct ? portPct - bmRet : null;
            const diffHtml = diff != null
                ? `<span class="bm-diff">${diff >= 0 ? '+' : ''}${diff.toFixed(1)}</span>`
                : '';
            const bmPctStr = (bmRet >= 0 ? '+' : '') + bmRet.toFixed(2) + '%';
            return `<td class="bm-td ${cls}"><span class="bm-icon">${icon}</span>${bmPctStr}${diffHtml}</td>`;
        }).join('');

        const scoreStr = total > 0 ? `${wins}/${total}` : '—';
        const scoreCls = total > 0 ? (wins / total >= 0.6 ? 'bm-score-good' : wins / total >= 0.4 ? 'bm-score-mid' : 'bm-score-bad') : '';

        return `<tr>
            <td class="bm-td bm-month">${fmtMonth(m)}</td>
            <td class="bm-td bm-port" style="${portStyle}">${portDisplay}</td>
            ${bmCells}
            <td class="bm-td bm-score ${scoreCls}">${scoreStr}</td>
        </tr>`;
    }).join('');

    const mobileRowsHTML = displayMonths.map(m => {
        const portPct = portReturns[m];
        const portDisplay = portPct == null ? '—' : (portPct >= 0 ? '+' : '') + portPct.toFixed(2) + '%';
        const portColor = portPct == null ? '#94a3b8' : portPct >= 0 ? '#34d399' : '#f87171';

        let wins = 0, total = 0;
        const detailsHTML = BENCHMARK_COLS.map(b => {
            const bmRet = benchmarkData[b.id]?.[m];
            if (bmRet == null || bmRet === undefined) {
                return `<div class="bm-mobile-detail-item">
                    <span class="bm-mobile-detail-name">${b.short}</span>
                    <span class="bm-mobile-detail-val bm-na">—</span>
                </div>`;
            }
            total++;
            const beat = portPct != null && portPct > bmRet;
            if (beat) wins++;
            const statusClass = portPct == null ? '' : beat ? 'bm-mobile-win' : 'bm-mobile-loss';
            const icon = portPct == null ? '' : beat ? '✓' : '✗';
            const bmPctStr = (bmRet >= 0 ? '+' : '') + bmRet.toFixed(2) + '%';
            const diff = portPct != null ? portPct - bmRet : null;
            const diffStr = diff != null ? ` (${diff >= 0 ? '+' : ''}${diff.toFixed(1)}%)` : '';
            return `<div class="bm-mobile-detail-item ${statusClass}">
                <span class="bm-mobile-detail-name">${b.short}</span>
                <span class="bm-mobile-detail-val">${icon} ${bmPctStr} <span class="bm-mobile-detail-diff">${diffStr}</span></span>
            </div>`;
        }).join('');

        const scoreStr = total > 0 ? `Beat ${wins}/${total}` : '—';
        const scoreCls = total > 0 ? (wins / total >= 0.6 ? 'bm-score-good' : wins / total >= 0.4 ? 'bm-score-mid' : 'bm-score-bad') : '';

        return `
            <div class="bm-mobile-row" onclick="toggleMobileBmRow(this)">
                <div class="bm-mobile-summary">
                    <div class="bm-mobile-summary-left">
                        <span class="bm-mobile-month">${fmtMonth(m)}</span>
                        <span class="bm-mobile-score ${scoreCls}">${scoreStr}</span>
                    </div>
                    <div class="bm-mobile-summary-right">
                        <span class="bm-mobile-port" style="color:${portColor}">${portDisplay}</span>
                        <svg class="bm-mobile-arrow-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>
                    </div>
                </div>
                <div class="bm-mobile-details">
                    <div class="bm-mobile-details-grid">${detailsHTML}</div>
                </div>
            </div>
        `;
    }).join('');

    wrap.innerHTML = `
        <div class="bm-scroll bm-desktop-only">
            <table class="bm-table">
                <thead>
                    <tr>
                        <th class="bm-th bm-th-month">Month</th>
                        <th class="bm-th bm-th-port">Portfolio</th>
                        ${headerCells}
                        <th class="bm-th bm-th-score">Score</th>
                    </tr>
                </thead>
                <tbody>${rowsHTML}</tbody>
            </table>
        </div>
        <div class="bm-mobile-only">
            <div class="bm-mobile-list">${mobileRowsHTML}</div>
        </div>`;
    _paginateStatisticsTable(wrap);
}

function _injectLiveSummaryValue(data) {
    if (typeof window === 'undefined' || !window.PORTFOLIO_TOTAL_VALUE) return data;
    const now = new Date();
    const todayStr = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');
    const hasToday = data.some(d => d.date === todayStr);
    let latestInvestment = 0;
    let latestXirr = null;
    let latestUnitPrice = null;
    let latestCumulativeReturnPct = null;
    if (data.length > 0) {
        latestInvestment = data[data.length - 1].investment;
        latestXirr = data[data.length - 1].xirr;
        latestUnitPrice = data[data.length - 1].unitPrice;
        latestCumulativeReturnPct = data[data.length - 1].cumulativeReturnPct;
    }
    const liveXirr = (typeof WALLET_SUMMARIES !== 'undefined' && WALLET_SUMMARIES && WALLET_SUMMARIES.Summary)
        ? WALLET_SUMMARIES.Summary.annualReturn
        : null;
    const todayXirr = liveXirr != null ? Number(liveXirr) : latestXirr;
    if (!hasToday) {
        return [...data, {
            date: todayStr,
            value: Number(window.PORTFOLIO_TOTAL_VALUE),
            investment: latestInvestment,
            xirr: todayXirr,
            unitPrice: latestUnitPrice,
            cumulativeReturnPct: latestCumulativeReturnPct,
        }];
    } else {
        return data.map(d => d.date === todayStr ? {
            ...d,
            value: Number(window.PORTFOLIO_TOTAL_VALUE),
            xirr: todayXirr,
            unitPrice: d.unitPrice ?? latestUnitPrice,
            cumulativeReturnPct: d.cumulativeReturnPct ?? latestCumulativeReturnPct,
        } : d);
    }
}

async function renderStatisticsSummary(force = false) {
    let data = await _loadStatisticsHistory('summary', force);
    data = _injectLiveSummaryValue(data);
    const snapshotAth = window.PORTFOLIO_ATH || null;
    const txRows = window.LedgerTransactions ? await window.LedgerTransactions.loadRows() : [];
    const tradeRows = txRows.filter(r => r.operation !== 'Deposit' && r.operation !== 'Withdrawal');

    if ((!data || data.length === 0) && !snapshotAth) {
        ['stats-alltime', 'stats-monthly', 'stats-daily'].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = '<div class="stat-card"><div class="stat-label">Waiting for summary snapshots</div><div class="stat-sub">Daily statistics will appear after snapshot history is available.</div></div>';
        });
        renderMonthlySnapshotTable([]);
        return;
    }

    let athValue = snapshotAth && snapshotAth.athValue != null ? Number(snapshotAth.athValue) : -Infinity;
    let athDate = snapshotAth && snapshotAth.athDate ? snapshotAth.athDate : '';
    let maxSpread = -Infinity, maxSpreadDate = '';
    for (const d of data) {
        const spread = d.value - d.investment;
        if (spread > maxSpread) { maxSpread = spread; maxSpreadDate = d.date; }
        if (d.value > athValue) {
            athValue = d.value;
            athDate = d.date;
        }
    }

    const latest = data[data.length - 1] || { value: Number(window.PORTFOLIO_TOTAL_VALUE || 0), investment: 0, date: '' };
    const latestValue = latest.value;
    const hasAth = Number.isFinite(athValue) && athValue > 0 && !!athDate;
    const isAthToday = hasAth && latestValue >= athValue;
    const drawdownPct = hasAth ? Math.min(0, ((latestValue - athValue) / athValue) * 100) : 0;
    const drawdownDiff = hasAth ? Math.min(0, latestValue - athValue) : 0;
    const daysFromATH = hasAth ? (isAthToday ? 0 : daysBetween(athDate)) : 0;
    const athSourceLabel = snapshotAth && snapshotAth.athSource === 'MANUAL' ? 'Manual override' : (hasAth ? 'Daily snapshots' : 'Pending snapshot');

    let avgTxCard = '';
    if (tradeRows.length > 0) {
        const txByMonth = {};
        for (const r of tradeRows) {
            const m = r.date.slice(0, 7);
            txByMonth[m] = (txByMonth[m] || 0) + 1;
        }
        const txMonths = Object.keys(txByMonth).sort();
        const last6 = txMonths.slice(-6);
        const prev6 = txMonths.slice(-12, -6);
        const avg6 = last6.length ? last6.reduce((s, m) => s + txByMonth[m], 0) / last6.length : 0;
        const avgPrev6 = prev6.length ? prev6.reduce((s, m) => s + txByMonth[m], 0) / prev6.length : 0;
        const change = avg6 - avgPrev6;
        const changeSub = avgPrev6 > 0
            ? `${change >= 0 ? '+' : ''}${change.toFixed(1)} vs prev 6 months (avg ${avgPrev6.toFixed(1)}/mo)`
            : 'No prior 6-month comparison available';
        avgTxCard = statCard('Avg Transactions / Month (6mo MA)', avg6.toFixed(1), changeSub);
    }

    document.getElementById('stats-alltime').innerHTML =
        statCard('All-Time High', hasAth ? fmtPLN(athValue) : '—', hasAth ? `${fmtDate(athDate)} · ${athSourceLabel}` : athSourceLabel) +
        statCard('Days Since ATH', hasAth ? (daysFromATH + ' days') : '—', hasAth ? fmtDate(athDate) : 'Nightly snapshot not available yet') +
        statCard('Drawdown from ATH', hasAth ? (drawdownPct === 0 ? '0%' : fmtPct(drawdownPct)) : '—', hasAth ? fmtPLN(drawdownDiff) : 'Waiting for snapshot data') +
        statCard('Highest Profit (Value − Invested)', Number.isFinite(maxSpread) ? fmtPLN(maxSpread) : '—', maxSpreadDate ? fmtDate(maxSpreadDate) : 'Historical snapshot data unavailable') +
        avgTxCard;

    if (data.length < 2) {
        document.getElementById('stats-monthly').innerHTML = '<div class="stat-card"><div class="stat-label">Monthly statistics pending</div><div class="stat-sub">Need at least two daily snapshots.</div></div>';
        document.getElementById('stats-daily').innerHTML = '<div class="stat-card"><div class="stat-label">Daily statistics pending</div><div class="stat-sub">Need at least two daily snapshots.</div></div>';
        renderMonthlySnapshotTable(data);
        return;
    }

    const monthlyPeriods = _buildPortfolioMonthlyPeriods(data);
    let bestMonthGain = -Infinity, bestMonth = '';
    let worstMonthGain = Infinity, worstMonth = '';
    for (const period of monthlyPeriods) {
        const net = period.netGain;
        const month = period.month;
        if (net > bestMonthGain) { bestMonthGain = net; bestMonth = month; }
        if (net < worstMonthGain) { worstMonthGain = net; worstMonth = month; }
    }

    let monthTurnoverCard = '';
    if (tradeRows.length > 0) {
        const turnoverByMonth = {};
        for (const r of tradeRows) {
            const m = r.date.slice(0, 7);
            turnoverByMonth[m] = (turnoverByMonth[m] || 0) + Math.abs(r.value);
        }
        let bestTurnoverMonth = '', bestTurnoverVal = -Infinity;
        for (const [m, v] of Object.entries(turnoverByMonth)) {
            if (v > bestTurnoverVal) { bestTurnoverVal = v; bestTurnoverMonth = m; }
        }
        if (bestTurnoverMonth) monthTurnoverCard = statCard('Highest Monthly Turnover', fmtPLN(bestTurnoverVal), fmtMonth(bestTurnoverMonth));
    }

    document.getElementById('stats-monthly').innerHTML =
        statCard('Best Month (Net Gain)', fmtPLN(bestMonthGain), fmtMonth(bestMonth)) +
        statCard('Worst Month (Net Gain)', fmtPLN(worstMonthGain), fmtMonth(worstMonth)) +
        monthTurnoverCard;

    let bestDayPct = -Infinity, bestDayPctDate = '';
    let worstDayPct = Infinity, worstDayPctDate = '';
    let bestDayPLN = -Infinity, bestDayPLNDate = '';
    let worstDayPLN = Infinity, worstDayPLNDate = '';
    for (let i = 1; i < data.length; i++) {
        const prev = data[i - 1], curr = data[i];
        if (prev.value === 0) continue;
        const netPLN = (curr.value - prev.value) - (curr.investment - prev.investment);
        const netPct = (netPLN / prev.value) * 100;
        if (netPct > bestDayPct) { bestDayPct = netPct; bestDayPctDate = curr.date; }
        if (netPct < worstDayPct) { worstDayPct = netPct; worstDayPctDate = curr.date; }
        if (netPLN > bestDayPLN) { bestDayPLN = netPLN; bestDayPLNDate = curr.date; }
        if (netPLN < worstDayPLN) { worstDayPLN = netPLN; worstDayPLNDate = curr.date; }
    }

    let dailyTurnoverCard = '';
    if (tradeRows.length > 0) {
        const turnoverByDay = {};
        for (const r of tradeRows) {
            turnoverByDay[r.date] = (turnoverByDay[r.date] || 0) + Math.abs(r.value);
        }
        let bestDay = '', bestDayVal = -Infinity;
        for (const [d, v] of Object.entries(turnoverByDay)) {
            if (v > bestDayVal) { bestDayVal = v; bestDay = d; }
        }
        if (bestDay) dailyTurnoverCard = statCard('Highest Daily Turnover', fmtPLN(bestDayVal), fmtDate(bestDay));
    }

    document.getElementById('stats-daily').innerHTML =
        statCard('Best Day (%)', fmtPct(bestDayPct), fmtDate(bestDayPctDate)) +
        statCard('Worst Day (%)', fmtPct(worstDayPct), fmtDate(worstDayPctDate)) +
        statCard('Best Day (PLN)', fmtPLN(bestDayPLN), fmtDate(bestDayPLNDate)) +
        statCard('Worst Day (PLN)', fmtPLN(worstDayPLN), fmtDate(worstDayPLNDate)) +
        dailyTurnoverCard;

    // ── Render both accordions ────────────────────────────────
    refreshSnapshotTable();

    // Benchmark comparison loads async in parallel, renders when ready
    _loadAllBenchmarkReturns(false).then(benchmarkData => {
        renderBenchmarkComparisonTable(data, benchmarkData);
    }).catch(() => {
        const w = document.getElementById('bm-cmp-wrap');
        if (w) w.innerHTML = '<div class="stats-empty">Could not load benchmark data.</div>';
    });
}

let _snapshotGranularity = 'monthly';
let _snapshotPortfolio = 'summary';

window.setSnapshotGranularity = function(gran) {
    _snapshotGranularity = gran;
    const btns = document.querySelectorAll('#stats-snap-granularity-btns .history-wallet-btn');
    btns.forEach(b => {
        if (b.getAttribute('data-val') === gran) b.classList.add('is-active');
        else b.classList.remove('is-active');
    });
    refreshSnapshotTable();
};

window.setSnapshotPortfolio = function(port) {
    _snapshotPortfolio = port;
    const btns = document.querySelectorAll('#stats-snap-portfolio-btns .history-wallet-btn');
    btns.forEach(b => {
        if (b.getAttribute('data-wallet-key') === port) b.classList.add('is-active');
        else b.classList.remove('is-active');
    });
    refreshSnapshotTable();
};

async function refreshSnapshotTable() {
    const wrap = document.getElementById('returns-table-wrap');
    if (wrap && !wrap.innerHTML) {
        wrap.innerHTML = '<div class="stats-loading">Loading snapshots…</div>';
    }
    
    try {
        let rawData = await _loadStatisticsHistory(_snapshotPortfolio, false);
        if (_snapshotPortfolio === 'summary') {
            rawData = _injectLiveSummaryValue(rawData);
        }
        renderMonthlySnapshotTable(rawData, _snapshotGranularity);
    } catch (e) {
        console.error('Error refreshing snapshot table:', e);
        if (wrap) wrap.innerHTML = '<div class="stats-empty">Error loading snapshots.</div>';
    }
}

async function _initSnapshotControls() {
    const strip = document.getElementById('stats-snap-portfolio-btns');
    if (!strip) return;

    try {
        const list = await window.PortfolioClient.listPortfolios();
        const portfolios = Array.isArray(list?.portfolios) ? list.portfolios : [];
        const realPortfolios = portfolios.filter(p => p.portfolioId !== 'summary');
        
        const allKeys = ['summary', ...realPortfolios.map(p => p.portfolioId)];
        const allLabels = ['Total', ...realPortfolios.map(p => p.name || p.portfolioId)];
        
        _renderStatisticsWalletSelect(strip, allKeys, allLabels, _snapshotPortfolio, window.setSnapshotPortfolio);
    } catch (e) {
        console.warn('Failed to load portfolios for snapshot table', e);
    }
}

// ── Monthly Performance Heatmap ─────────────────────────────────────────

let _heatmapMetric = 'pct';
let _heatmapPortfolio = 'summary';

window.setHeatmapMetric = function(metric) {
    _heatmapMetric = metric;
    const btns = document.querySelectorAll('#heatmap-metric-btns .history-wallet-btn');
    btns.forEach(b => {
        if (b.getAttribute('data-metric') === metric) b.classList.add('is-active');
        else b.classList.remove('is-active');
    });
    refreshHeatmapTable();
};

window.setHeatmapPortfolio = function(port) {
    _heatmapPortfolio = port;
    const btns = document.querySelectorAll('#heatmap-portfolio-btns .history-wallet-btn');
    btns.forEach(b => {
        if (b.getAttribute('data-wallet-key') === port) b.classList.add('is-active');
        else b.classList.remove('is-active');
    });
    refreshHeatmapTable();
};

async function refreshHeatmapTable() {
    const wrap = document.getElementById('heatmap-table-wrap');
    if (wrap && !wrap.innerHTML) {
        wrap.innerHTML = '<div class="stats-loading">Loading heatmap…</div>';
    }

    try {
        let rawData = await _loadStatisticsHistory(_heatmapPortfolio, false);
        if (_heatmapPortfolio === 'summary') {
            rawData = _injectLiveSummaryValue(rawData);
        }
        renderHeatmapTable(rawData, _heatmapMetric);
    } catch (e) {
        console.error('Error loading heatmap:', e);
        if (wrap) wrap.innerHTML = '<div class="stats-empty">Error loading monthly heatmap.</div>';
    }
}

async function _initHeatmapControls() {
    const strip = document.getElementById('heatmap-portfolio-btns');
    if (!strip) return;

    try {
        const list = await window.PortfolioClient.listPortfolios();
        const portfolios = Array.isArray(list?.portfolios) ? list.portfolios : [];
        const realPortfolios = portfolios.filter(p => p.portfolioId !== 'summary');
        
        const allKeys = ['summary', ...realPortfolios.map(p => p.portfolioId)];
        const allLabels = ['Total', ...realPortfolios.map(p => p.name || p.portfolioId)];
        
        _renderStatisticsWalletSelect(strip, allKeys, allLabels, _heatmapPortfolio, window.setHeatmapPortfolio);
    } catch (e) {
        console.warn('Failed to load portfolios for heatmap table', e);
    }
}

function renderHeatmapTable(data, metric = 'pct') {
    const container = document.getElementById('heatmap-table-wrap');
    if (!container) return;

    const monthlyPeriods = _buildPortfolioMonthlyPeriods(data);
    if (!monthlyPeriods || monthlyPeriods.length === 0) {
        container.innerHTML = '<div class="stats-empty">No monthly snapshot history available for heatmap.</div>';
        return;
    }

    const dataMap = {};
    const yearSet = new Set();
    
    for (const p of monthlyPeriods) {
        if (!p.month) continue;
        const parts = p.month.split('-');
        if (parts.length < 2) continue;
        const year = parseInt(parts[0], 10);
        const monthIdx = parseInt(parts[1], 10) - 1; // 0..11
        if (isNaN(year) || isNaN(monthIdx)) continue;
        yearSet.add(year);

        const val = metric === 'pln' ? p.netGain : p.pct;
        dataMap[`${year}-${monthIdx}`] = val;
    }

    const years = [...yearSet].sort((a, b) => a - b);
    if (years.length === 0) {
        container.innerHTML = '<div class="stats-empty">No yearly data available for heatmap.</div>';
        return;
    }

    const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

    // Max absolute value for heatmap opacity scaling
    let maxAbs = 0;
    Object.values(dataMap).forEach(v => {
        if (Number.isFinite(v) && Math.abs(v) > maxAbs) maxAbs = Math.abs(v);
    });
    if (maxAbs === 0) maxAbs = 1;

    let html = `<div class="heatmap-scroll-wrap"><table class="heatmap-table">`;

    // Header row: Month | Avg Return | 2020 | 2021 | 2022 ...
    html += `<thead><tr>`;
    html += `<th class="heatmap-th-month">Month</th>`;
    html += `<th class="heatmap-th-avg">Avg (${metric === 'pln' ? 'PLN' : '%'})</th>`;
    years.forEach(y => {
        html += `<th class="heatmap-th-year">${y}</th>`;
    });
    html += `</tr></thead><tbody>`;

    // 12 Rows for Months
    for (let m = 0; m < 12; m++) {
        html += `<tr>`;
        html += `<td class="heatmap-td-month">${monthNames[m]}</td>`;

        // Compute average return for this month across all years
        let mSum = 0;
        let mCount = 0;
        years.forEach(y => {
            const v = dataMap[`${y}-${m}`];
            if (v !== undefined && Number.isFinite(v)) {
                mSum += v;
                mCount++;
            }
        });

        const mAvg = mCount > 0 ? (mSum / mCount) : null;
        let avgText = '—';
        let avgStyle = '';
        if (mAvg !== null) {
            const sign = mAvg > 0 ? '+' : '';
            if (metric === 'pln') {
                avgText = `${sign}${mAvg.toLocaleString('pl-PL', { minimumFractionDigits: 0, maximumFractionDigits: 0 })} PLN`;
            } else {
                avgText = `${sign}${mAvg.toFixed(2)}%`;
            }
            const color = mAvg > 0 ? '#27ae60' : mAvg < 0 ? '#c0392b' : '#94a3b8';
            avgStyle = `style="color:${color};font-weight:700;"`;
        }

        html += `<td class="heatmap-td-avg" ${avgStyle}>${avgText}</td>`;

        // Year cells
        years.forEach(y => {
            const val = dataMap[`${y}-${m}`];
            if (val === undefined || !Number.isFinite(val)) {
                html += `<td class="heatmap-cell heatmap-empty">—</td>`;
            } else {
                const sign = val > 0 ? '+' : '';
                let text = '';
                if (metric === 'pln') {
                    text = `${sign}${val.toLocaleString('pl-PL', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
                } else {
                    text = `${sign}${val.toFixed(2)}%`;
                }

                const ratio = Math.min(1, Math.abs(val) / maxAbs);
                const alpha = (0.15 + ratio * 0.40).toFixed(2);
                let bg = '', textColor = '', border = '';

                if (val > 0) {
                    bg = `rgba(39, 174, 96, ${alpha})`;
                    textColor = '#2ecc71';
                    border = `rgba(39, 174, 96, ${(0.25 + ratio * 0.45).toFixed(2)})`;
                } else if (val < 0) {
                    bg = `rgba(192, 57, 43, ${alpha})`;
                    textColor = '#e74c3c';
                    border = `rgba(192, 57, 43, ${(0.25 + ratio * 0.45).toFixed(2)})`;
                } else {
                    bg = 'rgba(255, 255, 255, 0.04)';
                    textColor = '#94a3b8';
                    border = 'rgba(255, 255, 255, 0.08)';
                }

                html += `<td class="heatmap-cell" style="background:${bg};color:${textColor};border:1px solid ${border};">${text}</td>`;
            }
        });

        html += `</tr>`;
    }

    html += `</tbody></table></div>`;
    container.innerHTML = html;
}

// ── Underwater Lakes visualizer ─────────────────────────────────────────

let _underwaterPortfolio = 'summary';
let _underwaterRange = 'ALL';
let _underwaterSelectedLakeId = null;
let _underwaterLakeCatalog = [];
let _underwaterAllMetrics = [];
let _underwaterDisplayedMetrics = [];
let _underwaterShouldScrollDetails = false;
let _underwaterFocusResetTimer = null;
let _underwaterPathChart = null;
let _underwaterLakesChart = null;
let _statisticsChartObserver = null;

function _fmtUwlPct(value) {
    const n = Number(value || 0);
    const sign = n > 0 ? '+' : '';
    return `${sign}${n.toFixed(2)}%`;
}

function _normalizeUnderwaterMetrics(payload) {
    const source = Array.isArray(payload)
        ? payload
        : (Array.isArray(payload?.daily) ? payload.daily : []);

    const rows = source
        .map(item => {
            const unitPrice = Number(item?.unit_price ?? item?.unitPrice ?? item?.value ?? 0);
            return {
                date: String(item?.date || '').slice(0, 10),
                unit_price: unitPrice,
            };
        })
        .filter(item => item.date && Number.isFinite(item.unit_price) && item.unit_price > 0)
        .sort((a, b) => a.date.localeCompare(b.date));

    let maxUnitPrice = 0;
    let lakeSeq = 0;
    let isUnderwater = false;
    rows.forEach(row => {
        maxUnitPrice = Math.max(maxUnitPrice, Number(row.unit_price || 0));
        const drawdown = maxUnitPrice > 0
            ? ((Number(row.unit_price || 0) - maxUnitPrice) / maxUnitPrice) * 100
            : 0;
        row.hwm = maxUnitPrice;
        row.drawdown = Math.min(0, drawdown);
        if (row.drawdown < 0) {
            if (!isUnderwater) lakeSeq += 1;
            row.lake_id = lakeSeq;
            isUnderwater = true;
        } else {
            row.lake_id = null;
            isUnderwater = false;
        }
    });

    return rows;
}

function _buildUnderwaterMetricsFromSnapshots(data) {
    const sorted = [...(data || [])]
        .filter(row => row && String(row.date || '').trim())
        .sort((a, b) => String(a.date).localeCompare(String(b.date)));

    let hwm = 0;
    let lakeId = 0;
    let underwater = false;

    return sorted
        .map(row => {
            const rawValue = Number(row.value ?? 0);
            if (!Number.isFinite(rawValue) || rawValue <= 0) {
                return null;
            }

            const value = rawValue;
            const unitBase = row.unitPrice ?? row.unit_price ?? value ?? 0;
            const unitPrice = Number(unitBase);
            if (!Number.isFinite(unitPrice) || unitPrice <= 0) {
                return null;
            }

            hwm = Math.max(hwm, unitPrice);
            const drawdown = hwm > 0 ? ((unitPrice - hwm) / hwm) * 100 : 0;
            const isLakeDay = drawdown < 0;
            if (isLakeDay && !underwater) lakeId += 1;
            underwater = isLakeDay;
            return {
                date: row.date,
                value,
                unit_price: unitPrice,
                hwm,
                drawdown,
                lake_id: isLakeDay ? lakeId : null,
            };
        })
        .filter(Boolean);
}

function _extractUnderwaterExtremes(metrics) {
    const underwater = metrics.filter(r => Number(r.drawdown) < 0 && r.lake_id != null);
    if (!underwater.length) {
        return { deepest: null, widest: null };
    }

    const deepest = underwater.reduce((acc, row) => {
        if (!acc || Number(row.drawdown) < Number(acc.drawdown)) return row;
        return acc;
    }, null);

    const groups = new Map();
    underwater.forEach(row => {
        const id = Number(row.lake_id);
        if (!groups.has(id)) groups.set(id, []);
        groups.get(id).push(row);
    });

    let widest = null;
    groups.forEach((rows, lakeId) => {
        const start = rows[0].date;
        const end = rows[rows.length - 1].date;
        const duration = Math.max(1, Math.round((new Date(end) - new Date(start)) / 86400000) + 1);
        const candidate = { lake_id: lakeId, start, end, duration };
        if (!widest || duration > widest.duration) widest = candidate;
    });

    return { deepest, widest };
}

function _buildUnderwaterLakeCatalog(metrics) {
    const grouped = new Map();
    (metrics || []).forEach((row, index) => {
        const lakeId = Number(row.lake_id);
        if (!Number.isFinite(lakeId) || lakeId <= 0) return;
        if (!grouped.has(lakeId)) grouped.set(lakeId, []);
        grouped.get(lakeId).push({ ...row, index });
    });

    return Array.from(grouped.entries())
        .map(([lakeId, rows]) => {
            const sorted = rows.slice().sort((a, b) => String(a.date).localeCompare(String(b.date)));
            const start = sorted[0];
            const end = sorted[sorted.length - 1];
            const trough = sorted.reduce((acc, row) => (Number(row.drawdown) < Number(acc.drawdown) ? row : acc), sorted[0]);
            const durationDays = Math.max(1, Math.round((new Date(`${end.date}T00:00:00`) - new Date(`${start.date}T00:00:00`)) / 86400000) + 1);

            return {
                lakeId,
                startDate: start.date,
                endDate: end.date,
                isOpen: Number(end.drawdown) < 0,
                durationDays,
                peakTroughDepthPct: Number(trough.drawdown || 0),
                troughDate: trough.date,
                startIndex: start.index,
                endIndex: end.index,
                troughIndex: trough.index,
                rows: sorted,
            };
        })
        .sort((a, b) => a.lakeId - b.lakeId);
}

function _selectedUnderwaterLake(catalog) {
    if (!catalog.length) return null;
    const current = catalog.find(lake => Number(lake.lakeId) === Number(_underwaterSelectedLakeId));
    return current || null;
}

function _underwaterRangeStartDate(endDate, range) {
    const end = new Date(`${endDate}T00:00:00`);
    if (Number.isNaN(end.getTime())) return null;

    if (range === 'YTD') {
        return `${end.getFullYear()}-01-01`;
    }
    if (range === '1Y') {
        const d = new Date(end);
        d.setFullYear(d.getFullYear() - 1);
        return d.toISOString().slice(0, 10);
    }
    if (range === '3Y') {
        const d = new Date(end);
        d.setFullYear(d.getFullYear() - 3);
        return d.toISOString().slice(0, 10);
    }
    return null;
}

function _filterUnderwaterMetricsByRange(metrics, range) {
    const rows = Array.isArray(metrics) ? metrics.slice() : [];
    if (!rows.length || range === 'ALL') return rows;

    const endDate = rows[rows.length - 1].date;
    const startDate = _underwaterRangeStartDate(endDate, range);
    if (!startDate) return rows;

    return rows.filter(row => row.date >= startDate && row.date <= endDate);
}

function _ensureUnderwaterPlugin() {
    if (!window.Chart) return;
    if (window.__uwlOverlayPluginRegistered) return;

    const plugin = {
        id: 'underwaterLakesOverlay',
        afterDatasetsDraw(chart, _args, pluginOptions) {
            const opts = pluginOptions || {};
            const area = chart.chartArea;
            if (!area) return;
            const meta = chart.getDatasetMeta(0);
            const points = (meta && meta.data) || [];
            if (!points.length) return;

            const {
                mode,
                lakeCatalog = [],
                selectedLakeId = null,
                selectedLakeLabel = '',
                troughIndex = null,
                deepestIndex,
                widestStartIndex,
                widestEndIndex,
                deepestLabel,
                widestLabel,
            } = opts;
            const ctx = chart.ctx;

            ctx.save();

            if (mode === 'path' && lakeCatalog.length) {
                if (selectedLakeId) {
                    const selectedLake = lakeCatalog.find(lake => Number(lake.lakeId) === Number(selectedLakeId));
                    if (selectedLake && points[selectedLake.startIndex] && points[selectedLake.endIndex]) {
                        const left = points[selectedLake.startIndex].x;
                        const right = points[selectedLake.endIndex].x;
                        const width = Math.max(1, right - left);
                        ctx.fillStyle = 'rgba(0, 150, 255, 0.20)';
                        ctx.fillRect(left, area.top, width, area.bottom - area.top);

                        const label = selectedLakeLabel || `Lake ${selectedLake.lakeId}`;
                        const cx = left + width / 2;
                        const labelY = Math.max(area.top + 10, area.top + 12);
                        const padX = 8;
                        const padY = 5;
                        ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                        const textW = ctx.measureText(label).width;
                        const boxW = textW + padX * 2;
                        const boxH = 22;
                        const boxX = Math.min(Math.max(cx - boxW / 2, area.left + 6), area.right - boxW - 6);
                        const boxY = labelY;

                        ctx.fillStyle = 'rgba(2, 12, 24, 0.90)';
                        ctx.strokeStyle = 'rgba(56, 189, 248, 0.70)';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                        ctx.fill();
                        ctx.stroke();

                        ctx.fillStyle = '#d8eeff';
                        ctx.fillText(label, boxX + padX, boxY + boxH - padY - 3);
                    }
                } else {
                    lakeCatalog.forEach((lake) => {
                        if (!points[lake.startIndex] || !points[lake.endIndex]) return;
                        const left = points[lake.startIndex].x;
                        const right = points[lake.endIndex].x;
                        const width = Math.max(1, right - left);
                        ctx.fillStyle = 'rgba(0, 150, 255, 0.07)';
                        ctx.fillRect(left, area.top, width, area.bottom - area.top);
                    });
                }

                if (!selectedLakeId && Number.isInteger(widestStartIndex) && Number.isInteger(widestEndIndex) && points[widestStartIndex] && points[widestEndIndex]) {
                    const left = points[widestStartIndex].x;
                    const right = points[widestEndIndex].x;
                    const width = Math.max(1, right - left);
                    ctx.fillStyle = 'rgba(0, 150, 255, 0.10)';
                    ctx.fillRect(left, area.top, width, area.bottom - area.top);

                    if (widestLabel) {
                        const cx = left + width / 2;
                        const labelY = Math.max(area.top + 10, area.top + 12);
                        const padX = 8;
                        const padY = 5;
                        ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                        const textW = ctx.measureText(widestLabel).width;
                        const boxW = textW + padX * 2;
                        const boxH = 22;
                        const boxX = Math.min(Math.max(cx - boxW / 2, area.left + 6), area.right - boxW - 6);
                        const boxY = labelY;

                        ctx.fillStyle = 'rgba(2, 12, 24, 0.86)';
                        ctx.strokeStyle = 'rgba(56, 189, 248, 0.45)';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                        ctx.fill();
                        ctx.stroke();

                        ctx.fillStyle = '#9bdcff';
                        ctx.fillText(widestLabel, boxX + padX, boxY + boxH - padY - 3);
                    }
                }

                if (!selectedLakeId && Number.isInteger(deepestIndex) && points[deepestIndex]) {
                    const x = points[deepestIndex].x;
                    ctx.strokeStyle = 'rgba(56, 189, 248, 0.95)';
                    ctx.setLineDash([4, 4]);
                    ctx.lineWidth = 1.2;
                    ctx.beginPath();
                    ctx.moveTo(x, area.top);
                    ctx.lineTo(x, area.bottom);
                    ctx.stroke();
                    ctx.setLineDash([]);

                    if (deepestLabel) {
                        const padX = 8;
                        const padY = 5;
                        ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                        const textW = ctx.measureText(deepestLabel).width;
                        const boxW = textW + padX * 2;
                        const boxH = 22;
                        const boxX = Math.min(Math.max(x - boxW / 2, area.left + 6), area.right - boxW - 6);
                        const boxY = area.bottom - boxH - 8;

                        ctx.fillStyle = 'rgba(2, 12, 24, 0.90)';
                        ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                        ctx.fill();
                        ctx.stroke();

                        ctx.fillStyle = '#bae6fd';
                        ctx.fillText(deepestLabel, boxX + padX, boxY + boxH - padY - 3);
                    }
                }

                ctx.restore();
                return;
            }

            if (mode === 'lake' && selectedLakeLabel) {
                const padX = 8;
                const padY = 5;
                ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                const textW = ctx.measureText(selectedLakeLabel).width;
                const boxW = textW + padX * 2;
                const boxH = 22;
                const boxX = Math.min(area.left + 8, area.right - boxW - 8);
                const boxY = area.top + 10;

                ctx.fillStyle = 'rgba(2, 12, 24, 0.88)';
                ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                ctx.fill();
                ctx.stroke();

                ctx.fillStyle = '#d8eeff';
                ctx.fillText(selectedLakeLabel, boxX + padX, boxY + boxH - padY - 3);
            }

            if (Number.isInteger(troughIndex) && points[troughIndex]) {
                const x = points[troughIndex].x;
                ctx.strokeStyle = 'rgba(56, 189, 248, 0.95)';
                ctx.setLineDash([4, 4]);
                ctx.lineWidth = 1.2;
                ctx.beginPath();
                ctx.moveTo(x, area.top);
                ctx.lineTo(x, area.bottom);
                ctx.stroke();
                ctx.setLineDash([]);
            }

            if (Number.isInteger(widestStartIndex) && Number.isInteger(widestEndIndex) && points[widestStartIndex] && points[widestEndIndex]) {
                const left = points[widestStartIndex].x;
                const right = points[widestEndIndex].x;
                const width = Math.max(1, right - left);
                ctx.fillStyle = 'rgba(0, 150, 255, 0.10)';
                ctx.fillRect(left, area.top, width, area.bottom - area.top);

                if (widestLabel) {
                    const cx = left + width / 2;
                    const labelY = Math.max(area.top + 10, area.top + 12);
                    const padX = 8;
                    const padY = 5;
                    ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                    const textW = ctx.measureText(widestLabel).width;
                    const boxW = textW + padX * 2;
                    const boxH = 22;
                    const boxX = Math.min(Math.max(cx - boxW / 2, area.left + 6), area.right - boxW - 6);
                    const boxY = labelY;

                    ctx.fillStyle = 'rgba(2, 12, 24, 0.86)';
                    ctx.strokeStyle = 'rgba(56, 189, 248, 0.45)';
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                    ctx.fill();
                    ctx.stroke();

                    ctx.fillStyle = '#9bdcff';
                    ctx.fillText(widestLabel, boxX + padX, boxY + boxH - padY - 3);
                }
            }

            if (Number.isInteger(deepestIndex) && points[deepestIndex]) {
                const x = points[deepestIndex].x;
                ctx.strokeStyle = 'rgba(56, 189, 248, 0.95)';
                ctx.setLineDash([4, 4]);
                ctx.lineWidth = 1.2;
                ctx.beginPath();
                ctx.moveTo(x, area.top);
                ctx.lineTo(x, area.bottom);
                ctx.stroke();
                ctx.setLineDash([]);

                if (deepestLabel) {
                    const padX = 8;
                    const padY = 5;
                    ctx.font = '600 11px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif';
                    const textW = ctx.measureText(deepestLabel).width;
                    const boxW = textW + padX * 2;
                    const boxH = 22;
                    const boxX = Math.min(Math.max(x - boxW / 2, area.left + 6), area.right - boxW - 6);
                    const boxY = area.bottom - boxH - 8;

                    ctx.fillStyle = 'rgba(2, 12, 24, 0.90)';
                    ctx.strokeStyle = 'rgba(56, 189, 248, 0.55)';
                    ctx.lineWidth = 1;
                    ctx.beginPath();
                    ctx.roundRect(boxX, boxY, boxW, boxH, 8);
                    ctx.fill();
                    ctx.stroke();

                    ctx.fillStyle = '#bae6fd';
                    ctx.fillText(deepestLabel, boxX + padX, boxY + boxH - padY - 3);
                }
            }

            ctx.restore();
        },
    };

    Chart.register(plugin);
    window.__uwlOverlayPluginRegistered = true;
}

function _underwaterChartTheme() {
    const style = getComputedStyle(document.documentElement);
    const token = name => style.getPropertyValue(name).trim();
    return {
        grid: token('--border-strong'),
        text: token('--text-secondary'),
        valueLine: token('--accent-primary'),
        hwmLine: token('--text-secondary'),
        drawdownLine: token('--color-danger'),
        fill: token('--color-danger-bg'),
    };
}

function _setUnderwaterCards(extremes) {
    const deepestValue = document.getElementById('uwl-deepest-value');
    const deepestMeta = document.getElementById('uwl-deepest-meta');
    const widestValue = document.getElementById('uwl-widest-value');
    const widestMeta = document.getElementById('uwl-widest-meta');
    const preview = document.getElementById('underwater-lakes-header-preview');

    if (!deepestValue || !deepestMeta || !widestValue || !widestMeta) return;

    if (!extremes.deepest || !extremes.widest) {
        deepestValue.textContent = '0.00%';
        deepestMeta.textContent = 'No underwater periods in selected range';
        widestValue.textContent = '0 days';
        widestMeta.textContent = 'No underwater periods in selected range';
        if (preview) preview.textContent = `No active lakes (${_underwaterRange})`;
        return;
    }

    deepestValue.textContent = _fmtUwlPct(extremes.deepest.drawdown);
    deepestMeta.textContent = `Bottom on ${fmtDate(extremes.deepest.date)}`;

    widestValue.textContent = `${extremes.widest.duration} days`;
    widestMeta.textContent = `${fmtDate(extremes.widest.start)} to ${fmtDate(extremes.widest.end)}`;

    if (preview) {
        preview.innerHTML = `<span class="stats-acc-preview-pct" style="color:#38bdf8;font-weight:700;">${_fmtUwlPct(extremes.deepest.drawdown)}</span> <span class="stats-acc-preview-month">· ${extremes.widest.duration}d lake · ${_underwaterRange}</span>`;
    }
}

function _lakeIndexSpans(metrics, extremes) {
    const deepestIndex = extremes.deepest
        ? metrics.findIndex(item => item.date === extremes.deepest.date && Number(item.drawdown) === Number(extremes.deepest.drawdown))
        : -1;

    let widestStartIndex = -1;
    let widestEndIndex = -1;
    if (extremes.widest) {
        widestStartIndex = metrics.findIndex(item => item.date === extremes.widest.start && Number(item.lake_id) === Number(extremes.widest.lake_id));
        widestEndIndex = metrics.findIndex(item => item.date === extremes.widest.end && Number(item.lake_id) === Number(extremes.widest.lake_id));
    }

    return { deepestIndex, widestStartIndex, widestEndIndex };
}

function _selectedLakeSpan(catalog, selectedLake) {
    if (!selectedLake || !catalog.length) return null;
    return {
        lakeId: selectedLake.lakeId,
        startIndex: selectedLake.startIndex,
        endIndex: selectedLake.endIndex,
        troughIndex: selectedLake.troughIndex,
    };
}

function _selectedLakeDetailMetrics(metrics, selectedLake) {
    if (!selectedLake || !Array.isArray(metrics) || !metrics.length) return metrics;

    const padBefore = 2;
    const padAfter = 2;
    const start = Math.max(0, selectedLake.startIndex - padBefore);
    const end = Math.min(metrics.length - 1, selectedLake.endIndex + padAfter);
    const slice = metrics.slice(start, end + 1);
    if (!slice.length) return metrics;

    const lakeId = Number(selectedLake.lakeId);
    const firstSelectedIndex = slice.findIndex(row => Number(row.lake_id) === lakeId);
    const lastSelectedIndex = slice.length - 1 - [...slice].reverse().findIndex(row => Number(row.lake_id) === lakeId);

    return slice.map((row, idx) => {
        const rowLakeId = Number(row.lake_id);
        if (rowLakeId !== lakeId) return { ...row, drawdown: 0, lake_id: null };

        let drawdown = Number(row.drawdown || 0);
        const isFirstSelected = idx === firstSelectedIndex;
        const isLastSelected = idx === lastSelectedIndex;

        if (isFirstSelected || (!selectedLake.isOpen && isLastSelected)) {
            drawdown = 0;
        }

        return { ...row, drawdown };
    });
}

function _pickLakeFromChart(chart, event) {
    if (!chart || !chart.data || !chart.data.labels) return null;
    const points = chart.getElementsAtEventForMode(event, 'nearest', { intersect: false }, true) || [];
    if (!points.length) return null;
    const index = points[0].index;
    const row = _underwaterDisplayedMetrics[index];
    if (!row || !Number.isFinite(Number(row.lake_id)) || Number(row.lake_id) <= 0) return null;
    return Number(row.lake_id);
}

function _setSelectedLake(lakeId) {
    const safeLakeId = Number(lakeId);
    if (!Number.isFinite(safeLakeId) || safeLakeId <= 0) return;
    _underwaterSelectedLakeId = safeLakeId;
    _underwaterShouldScrollDetails = true;
    refreshUnderwaterLakes();
}

window.setUnderwaterLakeSelection = function (lakeId) {
    if (lakeId === '') {
        _underwaterSelectedLakeId = null;
        refreshUnderwaterLakes();
    } else {
        _setSelectedLake(lakeId);
    }
};

function _scrollUnderwaterLakeDetails() {
    if (!_underwaterShouldScrollDetails) return;
    const panel = document.getElementById('uwl-selected-lake-panel');
    if (!panel) return;
    _underwaterShouldScrollDetails = false;
    window.requestAnimationFrame(() => {
        panel.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center', inline: 'nearest' });
        panel.classList.add('uwl-panel-focus');
        if (_underwaterFocusResetTimer) window.clearTimeout(_underwaterFocusResetTimer);
        _underwaterFocusResetTimer = window.setTimeout(() => {
            panel.classList.remove('uwl-panel-focus');
        }, 1400);
    });
}

function _renderUnderwaterCharts(metrics, extremes) {
    if (!window.Chart) return;
    _ensureUnderwaterPlugin();

    const pathCanvas = document.getElementById('underwater-path-chart');
    const lakesCanvas = document.getElementById('underwater-lakes-chart');
    if (!pathCanvas || !lakesCanvas) return;

    const theme = _underwaterChartTheme();
    const labels = metrics.map(row => row.date);
    const values = metrics.map(row => Number(row.unit_price || 0));
    const hwm = metrics.map(row => Number(row.hwm || 0));
    const valueReturnsPct = values.map(v => ((v / 100) - 1) * 100);
    const hwmReturnsPct = hwm.map(v => ((v / 100) - 1) * 100);
    const lakeCatalog = _underwaterLakeCatalog;
    const selectedLake = _selectedUnderwaterLake(lakeCatalog);
    const lakeSelect = document.getElementById('statistics-lake-select');
    if (lakeSelect) {
        lakeSelect.replaceChildren(new Option('All lakes in range', ''));
        lakeCatalog.forEach(lake => lakeSelect.add(new Option(
            `Lake ${lake.lakeId} · ${lake.startDate} → ${lake.endDate} · ${lake.isOpen ? 'Open' : 'Recovered'}`,
            String(lake.lakeId)
        )));
        lakeSelect.disabled = lakeCatalog.length === 0;
        lakeSelect.value = selectedLake ? String(selectedLake.lakeId) : '';
    }
    const spans = _lakeIndexSpans(metrics, extremes);
    const deepestLabel = extremes?.deepest
        ? `Deepest ${_fmtUwlPct(extremes.deepest.drawdown)} · ${fmtDate(extremes.deepest.date)}`
        : '';
    const widestLabel = extremes?.widest
        ? `Widest ${extremes.widest.duration}d · ${fmtDate(extremes.widest.start)} → ${fmtDate(extremes.widest.end)}`
        : '';
    const selectedLakeMetrics = selectedLake ? _selectedLakeDetailMetrics(metrics, selectedLake) : metrics;
    const selectedLakeLabels = selectedLakeMetrics.map(row => row.date);
    const selectedLakeDrawdowns = selectedLakeMetrics.map(row => {
        const lakeId = Number(row.lake_id);
        if (selectedLake && lakeId === Number(selectedLake.lakeId)) return Math.min(0, Number(row.drawdown || 0));
        if (selectedLake) return 0;
        return Math.min(0, Number(row.drawdown || 0));
    });
    const selectedLakeLabel = selectedLake
        ? `Lake ${selectedLake.lakeId} · ${selectedLake.durationDays}d · ${selectedLake.isOpen ? 'Open' : `${selectedLake.startDate} → ${selectedLake.endDate}`}`
        : '';
    const selectedLakePill = document.getElementById('uwl-selected-lake-pill');
    if (selectedLakePill) {
        selectedLakePill.textContent = selectedLakeLabel || 'Click a lake on the left chart';
    }

    function _fmtUnderwaterXAxisLabel(dateStr) {
        if (!dateStr) return '';
        const raw = String(dateStr).slice(0, 10);
        const parts = raw.split('-');
        if (parts.length < 2) return raw;
        const year = parts[0];
        const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
        const mName = monthNames[parseInt(parts[1], 10) - 1] || parts[1];
        return `${mName} '${year.slice(2)}`;
    }

    const sharedXAxisPath = {
        ticks: {
            color: theme.text,
            maxTicksLimit: 8,
            maxRotation: 0,
            callback: (_value, idx) => _fmtUnderwaterXAxisLabel(labels[idx]),
        },
        grid: { color: theme.grid },
    };

    const sharedXAxisLake = {
        ticks: {
            color: theme.text,
            maxTicksLimit: 8,
            maxRotation: 0,
            callback: (_value, idx) => _fmtUnderwaterXAxisLabel(selectedLakeLabels[idx]),
        },
        grid: { color: theme.grid },
    };

    const sharedTooltip = {
        backgroundColor: 'rgba(4, 12, 22, 0.95)',
        borderColor: 'rgba(56, 189, 248, 0.45)',
        borderWidth: 1,
        padding: 10,
        titleColor: '#f8fafc',
        bodyColor: '#dbeafe',
    };

    const pathData = {
        labels,
        datasets: [
            {
                label: 'Cumulative return %',
                data: valueReturnsPct,
                borderColor: theme.valueLine,
                borderWidth: 2.2,
                pointRadius: 0,
                tension: 0.26,
            },
            {
                label: 'High-water mark %',
                data: hwmReturnsPct,
                borderColor: theme.hwmLine,
                borderDash: [6, 5],
                borderWidth: 1.6,
                pointRadius: 0,
                tension: 0,
            },
        ],
    };

    const lakesData = {
        labels: selectedLakeLabels,
        datasets: [
            {
                label: 'Drawdown %',
                data: selectedLakeDrawdowns,
                borderColor: theme.drawdownLine,
                backgroundColor: theme.fill,
                fill: 'origin',
                pointRadius: 0,
                borderWidth: 2,
                tension: 0.24,
            },
        ],
    };

    const pathOptions = {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        onClick: (event, _elements, chart) => {
            const lakeId = _pickLakeFromChart(chart, event);
            if (lakeId != null) _setSelectedLake(lakeId);
        },
        plugins: {
            legend: { labels: { color: theme.text } },
            tooltip: {
                ...sharedTooltip,
                callbacks: {
                    title: (items) => fmtDate(items?.[0]?.label || ''),
                    label: (ctx) => `${ctx.dataset.label}: ${_fmtUwlPct(ctx.parsed.y || 0)}`,
                },
            },
            underwaterLakesOverlay: {
                mode: 'path',
                lakeCatalog,
                selectedLakeId: selectedLake ? selectedLake.lakeId : null,
                selectedLakeLabel,
                deepestIndex: spans.deepestIndex,
                widestStartIndex: spans.widestStartIndex,
                widestEndIndex: spans.widestEndIndex,
                deepestLabel,
                widestLabel,
            },
        },
        scales: {
            x: sharedXAxisPath,
            y: {
                ticks: { color: theme.text, callback: (v) => `${Number(v).toFixed(1)}%` },
                grid: { color: theme.grid },
            },
        },
    };

    const lakesOptions = {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
            legend: { labels: { color: theme.text } },
            tooltip: {
                ...sharedTooltip,
                callbacks: {
                    title: (items) => fmtDate(items?.[0]?.label || ''),
                    label: (ctx) => `Drawdown: ${_fmtUwlPct(ctx.parsed.y || 0)}`,
                },
            },
            underwaterLakesOverlay: {
                mode: 'lake',
                selectedLakeId: selectedLake ? selectedLake.lakeId : null,
                selectedLakeLabel: selectedLake
                    ? `Lake ${selectedLake.lakeId} · ${selectedLake.durationDays}d · ${selectedLake.isOpen ? 'Open' : `${selectedLake.startDate} → ${selectedLake.endDate}`}`
                    : '',
                troughIndex: selectedLake ? selectedLake.troughIndex : null,
            },
        },
        scales: {
            x: sharedXAxisLake,
            y: {
                min: null,
                max: 0,
                ticks: { color: theme.text, callback: (v) => `${v}%` },
                grid: { color: theme.grid },
            },
        },
    };

    if (_underwaterPathChart) {
        _underwaterPathChart.data = pathData;
        _underwaterPathChart.options = pathOptions;
        _underwaterPathChart.update('none');
    } else {
        _underwaterPathChart = new Chart(pathCanvas.getContext('2d'), {
            type: 'line',
            data: pathData,
            options: pathOptions,
        });
    }

    if (_underwaterLakesChart) {
        _underwaterLakesChart.data = lakesData;
        _underwaterLakesChart.options = lakesOptions;
        _underwaterLakesChart.update('none');
    } else {
        _underwaterLakesChart = new Chart(lakesCanvas.getContext('2d'), {
            type: 'line',
            data: lakesData,
            options: lakesOptions,
        });
    }

    if (!_statisticsChartObserver && typeof ResizeObserver !== 'undefined') {
        _statisticsChartObserver = new ResizeObserver(entries => {
            entries.forEach(entry => {
                const chart = entry.target.contains(pathCanvas) ? _underwaterPathChart : _underwaterLakesChart;
                const width = entry.target.clientWidth;
                const height = entry.target.clientHeight;
                if (chart && width > 0 && height > 0 && (chart.width !== width || chart.height !== height)) {
                    chart.resize(width, height);
                    chart.update('none');
                }
            });
        });
        _statisticsChartObserver.observe(pathCanvas.parentElement);
        _statisticsChartObserver.observe(lakesCanvas.parentElement);
    }
    _scrollUnderwaterLakeDetails();
}

async function _loadUnderwaterMetrics(portfolioId) {
    let snapshots = await _loadStatisticsHistory(portfolioId, false);
    if (portfolioId === 'summary') snapshots = _injectLiveSummaryValue(snapshots);
    return _buildUnderwaterMetricsFromSnapshots(snapshots);
}

async function refreshUnderwaterLakes() {
    const deepestMeta = document.getElementById('uwl-deepest-meta');
    const widestMeta = document.getElementById('uwl-widest-meta');
    if (deepestMeta) deepestMeta.textContent = 'Loading metrics…';
    if (widestMeta) widestMeta.textContent = 'Loading metrics…';

    try {
        const allMetrics = await _loadUnderwaterMetrics(_underwaterPortfolio);
        _underwaterAllMetrics = allMetrics;
        const metrics = _filterUnderwaterMetricsByRange(allMetrics, _underwaterRange);
        _underwaterDisplayedMetrics = metrics;
        _underwaterLakeCatalog = _buildUnderwaterLakeCatalog(metrics);
        if (_underwaterLakeCatalog.length) {
            const stillExists = _underwaterLakeCatalog.some(lake => Number(lake.lakeId) === Number(_underwaterSelectedLakeId));
            if (!stillExists) {
                _underwaterSelectedLakeId = null;
            }
        } else {
            _underwaterSelectedLakeId = null;
        }
        const extremes = _extractUnderwaterExtremes(metrics);
        _setUnderwaterCards(extremes);
        _renderUnderwaterCharts(metrics, extremes);
    } catch (err) {
        if (deepestMeta) deepestMeta.textContent = 'Unable to load drawdown metrics';
        if (widestMeta) widestMeta.textContent = String(err?.message || 'Unknown error');
    }
}

window.setUnderwaterLakesRange = function(range) {
    const safe = ['ALL', '3Y', '1Y', 'YTD'].includes(String(range || '').toUpperCase())
        ? String(range).toUpperCase()
        : 'ALL';
    _underwaterRange = safe;
    _underwaterSelectedLakeId = null;
    _underwaterShouldScrollDetails = false;

    const btns = document.querySelectorAll('#underwater-lakes-range-btns .history-wallet-btn');
    btns.forEach(btn => {
        if (btn.getAttribute('data-range') === _underwaterRange) btn.classList.add('is-active');
        else btn.classList.remove('is-active');
    });

    refreshUnderwaterLakes();
};

window.setUnderwaterLakesSelection = function(lakeId) {
    _setSelectedLake(lakeId);
};

window.setUnderwaterLakesPortfolio = function(portfolioId) {
    _underwaterPortfolio = portfolioId || 'summary';
    _underwaterSelectedLakeId = null;
    _underwaterShouldScrollDetails = false;
    const btns = document.querySelectorAll('#underwater-lakes-portfolio-btns .history-wallet-btn');
    btns.forEach(btn => {
        if (btn.getAttribute('data-wallet-key') === _underwaterPortfolio) btn.classList.add('is-active');
        else btn.classList.remove('is-active');
    });
    refreshUnderwaterLakes();
};

async function _initUnderwaterLakeControls() {
    const strip = document.getElementById('underwater-lakes-portfolio-btns');
    if (!strip) return;

    try {
        const list = await window.PortfolioClient.listPortfolios();
        const portfolios = Array.isArray(list?.portfolios) ? list.portfolios : [];
        const realPortfolios = portfolios.filter(p => p.portfolioId !== 'summary');
        const allKeys = ['summary', ...realPortfolios.map(p => p.portfolioId)];
        const allLabels = ['Total', ...realPortfolios.map(p => p.name || p.portfolioId)];

        _renderStatisticsWalletSelect(strip, allKeys, allLabels, _underwaterPortfolio, window.setUnderwaterLakesPortfolio);
    } catch (e) {
        console.warn('Failed to load portfolios for underwater lakes', e);
    }
}

window.updateUnderwaterLakesVisualizer = function(metricsPayload) {
    const rawMetrics = _normalizeUnderwaterMetrics(metricsPayload);
    const metrics = _filterUnderwaterMetricsByRange(rawMetrics, _underwaterRange);
    _underwaterAllMetrics = metrics;
    _underwaterDisplayedMetrics = metrics;
    _underwaterLakeCatalog = _buildUnderwaterLakeCatalog(metrics);
    if (!_underwaterLakeCatalog.some(lake => Number(lake.lakeId) === Number(_underwaterSelectedLakeId))) {
        _underwaterSelectedLakeId = null;
    }
    const extremes = _extractUnderwaterExtremes(metrics);
    _setUnderwaterCards(extremes);
    _renderUnderwaterCharts(metrics, extremes);
};

window.initUnderwaterLakesVisualizer = async function() {
    await _initUnderwaterLakeControls();
    await refreshUnderwaterLakes();
};

document.addEventListener('DOMContentLoaded', function () {
    const screen = document.getElementById('tab-statistics');
    if (screen) {
        const syncControls = () => {
            screen.querySelectorAll('.stats-acc-btn').forEach(button => {
                const body = button.nextElementSibling;
                button.setAttribute('aria-expanded', String(body.classList.contains('stats-acc-body--open')));
                button.setAttribute('aria-controls', body.id);
            });
            screen.querySelectorAll('.history-wallet-btns[role="tablist"]').forEach(group => group.setAttribute('role', 'group'));
            screen.querySelectorAll('.history-wallet-btn').forEach(button => button.setAttribute('aria-pressed', String(button.classList.contains('is-active'))));
            screen.querySelectorAll('.bm-mobile-row').forEach(row => {
                row.tabIndex = 0;
                row.setAttribute('role', 'button');
                row.setAttribute('aria-expanded', String(row.classList.contains('bm-mobile-row--expanded')));
            });
        };
        syncControls();
        const observer = new MutationObserver(syncControls);
        observer.observe(screen, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
        screen.addEventListener('keydown', event => {
            if (event.key === 'Escape') screen.querySelectorAll('.statistics-help[open]').forEach(help => help.removeAttribute('open'));
            const row = event.target.closest('.bm-mobile-row');
            if (row && (event.key === 'Enter' || event.key === ' ')) {
                event.preventDefault();
                toggleMobileBmRow(row);
            }
        });
        document.addEventListener('pointerdown', event => {
            screen.querySelectorAll('.statistics-help[open]').forEach(help => { if (!help.contains(event.target)) help.removeAttribute('open'); });
        });
    }
    let _statsRendered = false;

    _initSnapshotControls();
    _initHeatmapControls();
    _initUnderwaterLakeControls();
    refreshHeatmapTable();
    refreshUnderwaterLakes();

    // Initial render on page load — loads snapshots + transactions + benchmark data once.
    renderStatisticsSummary().then(() => {
        _statsRendered = true;
    }).catch(error => {
        console.warn('Failed to render statistics summary from live snapshots:', error);
    });

    // liveDataReady fires 2-3 times per page (cached, lite, full).
    // Only trigger a render if the initial load hasn't completed yet
    // (e.g. live data arrived before snapshots finished).
    // Never pass force=true — benchmark returns and snapshots only change monthly.
    document.addEventListener('liveDataReady', () => {
        refreshHeatmapTable();
        refreshUnderwaterLakes();
        if (_statsRendered) return; // already rendered, skip
        renderStatisticsSummary(false).then(() => {
            _statsRendered = true;
        }).catch(error => {
            console.warn('Failed to refresh statistics summary after live data load:', error);
        });
    });

    // ledgerTransactionsUpdated fires every time publish() is called, which itself
    // can be triggered by renderStatisticsSummary → loadRows. Do NOT re-render here
    // or we create an infinite loop. Transactions are already cached by _loaded flag.
});
