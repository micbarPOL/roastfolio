(() => {
    'use strict';

    const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
    const num = value => value === null || value === undefined || !Number.isFinite(Number(value)) ? null : Number(value);
    const pct = (value, signed = true) => {
        const n = num(value);
        if (n === null) return 'Unavailable';
        return `${signed && n > 0 ? '+' : ''}${n.toFixed(2)}%`;
    };
    const tone = value => num(value) === null ? '' : Number(value) > 0 ? 'is-positive' : Number(value) < 0 ? 'is-negative' : '';
    const money = value => {
        const n = num(value);
        return n === null ? 'Unavailable' : `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(n)} PLN`;
    };
    const dateLabel = value => {
        if (!value || Number.isNaN(Date.parse(value))) return 'Date unavailable';
        return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${String(value).slice(0, 10)}T00:00:00Z`));
    };
    const safeArray = value => Array.isArray(value) ? value : [];

    function monthlyJourney(rows) {
        const points = safeArray(rows).map(row => num(row.twr_pct));
        const valid = points.filter(value => value !== null);
        if (!valid.length) return '<p class="ya-unavailable">Monthly return path unavailable.</p>';
        const maxAbs = Math.max(1, ...valid.map(Math.abs));
        return `<div class="ya-month-grid" data-field="yearly-monthly-returns" role="img" aria-label="Monthly time-weighted returns. Missing observations are shown as gaps.">${points.map((value, index) => {
            const height = value === null ? 0 : Math.max(3, Math.abs(value) / maxAbs * 42);
            const month = new Intl.DateTimeFormat('en', { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(2020, index, 1)));
            return `<div class="ya-month" aria-label="${month}: ${esc(pct(value))}"><span class="ya-month-value ${tone(value)}">${value === null ? '—' : esc(pct(value))}</span><span class="ya-bar-track">${value === null ? '' : `<i class="${tone(value)}" data-sign="${value < 0 ? 'negative' : 'positive'}" style="--bar-height:${height}%"></i>`}</span><span>${month}</span></div>`;
        }).join('')}</div>`;
    }

    function drawdownChart(rows) {
        const points = safeArray(rows).map(row => ({ date: row.date, value: num(row.drawdown_pct) }));
        const valid = points.filter(point => point.value !== null);
        if (valid.length < 2) return '<p class="ya-unavailable">Dated drawdown path unavailable.</p>';
        const values = points.map(point => point.value).filter(value => value !== null);
        const min = Math.min(-1, ...values);
        const width = 680;
        const height = 170;
        let segment = [];
        const paths = [];
        points.forEach((point, index) => {
            if (point.value === null) {
                if (segment.length > 1) paths.push(segment.join(' '));
                segment = [];
                return;
            }
            const x = index / Math.max(1, points.length - 1) * width;
            const y = 12 + (Math.abs(point.value) / Math.abs(min)) * (height - 28);
            segment.push(`${segment.length ? 'L' : 'M'}${x.toFixed(1)},${Math.min(height - 12, y).toFixed(1)}`);
        });
        if (segment.length > 1) paths.push(segment.join(' '));
        if (!paths.length) return '<p class="ya-unavailable">Not enough dated observations for a drawdown line.</p>';
        return `<svg class="ya-drawdown-svg" data-field="yearly-drawdown" viewBox="0 0 ${width} ${height}" role="img" aria-label="Portfolio drawdown from running unit-price high. Downward values are losses from that high."><line x1="0" y1="12" x2="${width}" y2="12" class="ya-zero"/>${paths.map(path => `<path d="${path}" class="ya-drawdown-line"/>`).join('')}<text x="0" y="${height - 1}">${esc(dateLabel(points[0]?.date))}</text><text x="${width}" y="${height - 1}" text-anchor="end">${esc(dateLabel(points.at(-1)?.date))}</text></svg>`;
    }

    function contributionRows(rows) {
        const values = safeArray(rows).filter(row => num(row.net_contribution_pln) !== null).sort((a, b) => Number(b.net_contribution_pln) - Number(a.net_contribution_pln)).slice(0, 10);
        if (!values.length) return '<p class="ya-unavailable">Holding contributions unavailable for this period.</p>';
        const scale = Math.max(1, ...values.map(row => Math.abs(Number(row.net_contribution_pln))));
        return `<div class="ya-contributions" data-field="yearly-contributions">${values.map(row => {
            const amount = Number(row.net_contribution_pln);
            const label = row.is_residual ? 'Cash & unattributed' : row.name || row.ticker || 'Holding';
            return `<div class="ya-contribution"><span title="${esc(label)}">${esc(label)}</span><i class="${tone(amount)}" style="--bar-width:${Math.abs(amount) / scale * 100}%"></i><strong class="${tone(amount)}">${esc(money(amount))}</strong></div>`;
        }).join('')}</div><p class="ya-footnote">Contribution amounts reconcile to nominal portfolio change; they are not holding returns.</p>`;
    }

    function render(item) {
        const year = Number(item.year);
        const story = item.story || {};
        const journey = item.journey || {};
        const marketContext = safeArray(item.market_context);
        const partial = Boolean(item.is_partial);
        const asOf = item.as_of_date ? dateLabel(item.as_of_date) : dateLabel(item.end_date);
        const returnValue = item.overall_twr_pct;
        const quarterStories = safeArray(story.quarter_stories);
        const quarters = safeArray(item.quarterly_returns);
        const comparisonRows = safeArray(item.comparison_years);
        const athDates = safeArray(story.ath_dates || item.ath_dates);
        const trading = item.trading_activity || {};
        const best = safeArray(item.asset_contributions).filter(row => num(row.net_contribution_pln) !== null).sort((a, b) => Number(b.net_contribution_pln) - Number(a.net_contribution_pln))[0];
        const worst = safeArray(item.asset_contributions).filter(row => num(row.net_contribution_pln) !== null).sort((a, b) => Number(a.net_contribution_pln) - Number(b.net_contribution_pln))[0];
        const contributionName = row => row?.is_residual ? 'Cash & unattributed' : row?.name || row?.ticker || 'Holding';
        const compare = value => num(value) === null ? 'Unavailable' : esc(pct(value));
        const quarterHtml = [1, 2, 3, 4].map(number => {
            const row = quarters.find(entry => Number(entry.quarter) === number);
            const note = quarterStories.find(entry => Number(entry.quarter) === number);
            return `<article class="ya-quarter"><div><span>Q${number}</span><strong class="${tone(row?.twr_pct)}">${esc(pct(row?.twr_pct))}</strong></div><p>${esc(note?.commentary || (row?.twr_pct == null ? 'Insufficient dated observations for a quarterly return.' : 'Quarterly time-weighted return.'))}</p></article>`;
        }).join('');
        const compareHtml = comparisonRows.length ? `<div class="ya-compare-table" role="table" aria-label="Comparable prior years"><div role="row" class="ya-compare-head"><span role="columnheader">Year</span><span role="columnheader">Portfolio TWR</span><span role="columnheader">Max drawdown</span><span role="columnheader">Compared through</span></div>${comparisonRows.map(row => `<div role="row"><span role="cell">${esc(row.year)}${row.is_partial ? ' · partial' : ''}</span><strong role="cell" class="${tone(row.twr_pct)}">${esc(pct(row.twr_pct))}</strong><span role="cell">${esc(pct(row.max_drawdown_pct))}</span><span role="cell">${esc(dateLabel(row.through_date))}</span></div>`).join('')}</div>` : '<p class="ya-unavailable">No like-for-like prior-year observations are available.</p>';
        const benchmarkReturn = journey.benchmark_return_pct;
        const spread = story.benchmark_spread_pp;
        const marketName = journey.benchmark_name || journey.benchmark_id || 'Selected benchmark';
        const athHtml = athDates.length ? athDates.map(date => `<li>${esc(dateLabel(date))}</li>`).join('') : '<li>No dated all-time-high events recorded.</li>';
        const endingDrawdown = item.end_drawdown_pct;
        return `
        <main class="ya-report" data-field="yearly-audit-report" data-year="${esc(year)}">
          <header class="ya-cover ${tone(returnValue)}">
            <div class="ya-cover-top"><span class="ya-edition">ROASTFOLIO · YEARLY AUDIT</span><button class="ya-share" type="button" data-action="poster" aria-label="Create a private yearly summary poster">▧ <span>Poster</span></button></div>
            <p class="ya-kicker">${year}${partial ? ` · year to date through ${esc(asOf)}` : ' · full year'}</p>
            <h1>${esc(story.headline || `${year} portfolio review`)}</h1>
            <p class="ya-summary">${esc(story.summary || 'Annual return is calculated from portfolio unit prices.')}</p>
            <div class="ya-cover-metrics"><div><strong class="${tone(returnValue)}" data-field="yearly-return">${esc(pct(returnValue))}</strong><span>Portfolio time-weighted return</span></div><div><strong data-field="yearly-nominal-change">${esc(money(item.overall_nominal_change_pln))}</strong><span>Market gain, net of external flows</span></div><div><strong>${esc(dateLabel(item.start_date))}–${esc(asOf)}</strong><span>Observed period</span></div></div>
            ${partial ? '<p class="ya-partial-note">Partial-year result. Missing months are not treated as zero.</p>' : ''}
          </header>
          <section class="ya-kpis" aria-label="Year summary"><div><span>Net cash flow</span><strong data-field="yearly-cash-flows">${esc(money(item.net_cash_flow_pln ?? item.cash_flow_pln))}</strong><small>External flows, not investment return</small></div><div><span>Deepest drawdown</span><strong class="is-negative">${esc(pct(item.max_drawdown_pct))}</strong><small>${esc(story.deepest_drawdown_story || 'From running unit-price high')}</small></div><div><span>Year-end from high</span><strong class="${tone(endingDrawdown)}">${esc(pct(endingDrawdown))}</strong><small>${esc(story.ending_story || '')}</small></div><div><span>All-time highs</span><strong>${esc(story.ath_count ?? athDates.length)}</strong><small>dated events during observed period</small></div></section>
          <div class="ya-ath-events" data-field="yearly-ath-events"><strong>Performance highs</strong><ul>${athHtml}</ul></div>
          <section class="ya-section"><div class="ya-section-heading"><span>01</span><div><h2>The year, month by month</h2><p>Monthly time-weighted returns. A gap means the period cannot be calculated from dated observations.</p></div></div>${monthlyJourney(item.monthly_returns)}<div class="ya-readout" aria-live="polite" data-field="month-readout">Select a month to inspect its return.</div><div class="ya-month-buttons">${safeArray(item.monthly_returns).map((row, index) => `<button type="button" data-month-index="${index}" aria-pressed="false" ${row.twr_pct == null ? 'aria-disabled="true" title="Return unavailable for this month"' : ''}><span>${esc(row.period || row.month)}</span><strong class="${tone(row.twr_pct)}">${esc(pct(row.twr_pct))}</strong></button>`).join('')}</div></section>
          <section class="ya-section" data-field="yearly-quarterly-story"><div class="ya-section-heading"><span>02</span><div><h2>Four different quarters</h2><p>Quarterly returns are time-weighted and do not add up to the annual result.</p></div></div><div class="ya-quarters">${quarterHtml}</div></section>
          <section class="ya-section ya-two-col"><div><div class="ya-section-heading"><span>03</span><div><h2>What moved the nominal result</h2><p>Contribution amounts in PLN, including an explicit residual where needed.</p></div></div>${contributionRows(item.asset_contributions)}</div><div class="ya-extremes"><h3>Contribution extremes</h3><p><span>Largest positive</span><strong>${esc(best ? contributionName(best) : 'Unavailable')}</strong></p><p><span>Largest negative</span><strong>${esc(worst ? contributionName(worst) : 'Unavailable')}</strong></p></div></section>
          <section class="ya-section"><div class="ya-section-heading"><span>04</span><div><h2>The drawdown and recovery path</h2><p>Drawdown from running unit-price high; it is not the annual return.</p></div></div>${drawdownChart(item.drawdown_series)}<p class="ya-story-line">${esc(story.ending_story || '')}</p></section>
                  <section class="ya-section ya-two-col"><div><div class="ya-section-heading"><span>05</span><div><h2>Trading activity</h2><p>Turnover is traded volume, not investment return.</p></div></div><div class="ya-trading" data-field="yearly-trading-activity"><div><span>Buys</span><strong>${esc(trading.buy_count ?? 'Unavailable')}</strong><small>${esc(money(trading.buy_total_pln))}</small></div><div><span>Sells</span><strong>${esc(trading.sell_count ?? 'Unavailable')}</strong><small>${esc(money(trading.sell_total_pln))}</small></div><div><span>Total turnover</span><strong>${esc(money(trading.turnover_pln))}</strong><small>${esc(trading.transaction_count ?? 'Unavailable')} BUY/SELL trades</small></div></div><p class="ya-story-line">${esc(story.activity_story || '')}</p></div><div><div class="ya-section-heading"><span>06</span><div><h2>Market context</h2><p>Portfolio return and benchmark spread use the same observed period.</p></div></div><div class="ya-benchmark" data-field="yearly-market-context"><p><span>Portfolio TWR</span><strong class="${tone(returnValue)}">${esc(compare(returnValue))}</strong></p><p><span>${esc(marketName)} · ${esc(journey.benchmark_currency || '')}</span><strong class="${tone(benchmarkReturn)}">${esc(compare(benchmarkReturn))}</strong></p><p><span>Spread</span><strong class="${tone(spread)}">${spread == null ? 'Unavailable' : `${Number(spread) > 0 ? '+' : ''}${Number(spread).toFixed(2)} pp`}</strong></p><small>${esc(story.benchmark_story || 'Benchmark comparison unavailable.')}${journey.benchmark_end_price_date ? ` Quote through ${esc(dateLabel(journey.benchmark_end_price_date))}.` : ''} Benchmark prices are in native currency and are not FX-adjusted to PLN.</small>${marketContext.length > 1 ? `<div class="ya-market-list">${marketContext.map(row => `<p><span>${esc(row.name)} · ${esc(row.currency)}</span><strong class="${tone(row.return_pct)}">${esc(compare(row.return_pct))}</strong><small>Quote through ${esc(dateLabel(row.end_price_date))}</small></p>`).join('')}</div>` : ''}</div></div></section>
                  <section class="ya-section" data-field="yearly-prior-years"><div class="ya-section-heading"><span>07</span><div><h2>Against your previous years</h2><p>${partial ? `Like-for-like comparisons through ${esc(asOf)}.` : 'Prior full-year results; partial periods are labelled.'} Portfolio TWR is not the benchmark spread.</p></div></div>${compareHtml}</section>
          <footer class="ya-footer">Based on dated portfolio snapshots through ${esc(asOf)}. Annual TWR uses unit prices; deposits and withdrawals are excluded from return.</footer>
          <dialog class="ya-poster-dialog" aria-labelledby="ya-poster-title"><div class="ya-poster-actions"><h2 id="ya-poster-title">Your year, unwrapped</h2><button type="button" data-action="close-poster" aria-label="Close poster">×</button></div><canvas data-field="yearly-private-poster" width="1080" height="1350" aria-label="Private yearly poster with return percentages only"></canvas><button class="ya-download" type="button" data-action="download-poster">Download poster</button></dialog>
        </main>`;
    }

    function bind(root, item) {
        const readout = root.querySelector('[data-field="month-readout"]');
        root.querySelectorAll('[data-month-index]').forEach(button => button.addEventListener('click', () => {
            const row = safeArray(item.monthly_returns)[Number(button.dataset.monthIndex)];
            root.querySelectorAll('[data-month-index]').forEach(node => node.setAttribute('aria-pressed', String(node === button)));
            if (readout) readout.textContent = `${row.period || `Month ${row.month}`}: ${row.twr_pct == null ? 'return unavailable from dated observations' : `${pct(row.twr_pct)} time-weighted return`}`;
        }));
        const dialog = root.querySelector('.ya-poster-dialog');
        const canvas = dialog?.querySelector('canvas');
        const drawPoster = () => {
            if (!canvas) return;
            const ctx = canvas.getContext('2d');
            ctx.fillStyle = num(item.overall_twr_pct) < 0 ? '#f2c5b0' : num(item.overall_twr_pct) > 0 ? '#d0f5b0' : '#d4caf2';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.fillStyle = '#1c2c22';
            ctx.textBaseline = 'top';
            ctx.font = '700 34px sans-serif'; ctx.fillText('ROASTFOLIO · YEARLY AUDIT', 84, 86);
            ctx.font = '700 66px sans-serif'; ctx.fillText(String(item.year), 84, 200);
            ctx.font = '700 150px sans-serif'; ctx.fillText(pct(item.overall_twr_pct), 76, 350);
            ctx.font = '500 34px sans-serif'; ctx.fillText('PORTFOLIO TIME-WEIGHTED RETURN', 88, 530);
            ctx.font = '600 38px sans-serif';
            const headline = String(item.story?.headline || 'Your year, unwrapped');
            const words = headline.split(/\s+/); let line = ''; let y = 680;
            words.forEach(word => { const test = `${line}${word} `; if (ctx.measureText(test).width > 900 && line) { ctx.fillText(line.trim(), 88, y); y += 54; line = `${word} `; } else line = test; });
            if (line) ctx.fillText(line.trim(), 88, y);
            ctx.font = '500 30px sans-serif'; ctx.fillText(`Deepest drawdown ${pct(item.max_drawdown_pct)}  ·  ${item.story?.ath_count ?? 0} all-time highs`, 88, 1170);
            ctx.font = '400 24px sans-serif'; ctx.fillText('Percentages only · dated portfolio history', 88, 1240);
        };
        root.querySelector('[data-action="poster"]')?.addEventListener('click', () => { drawPoster(); dialog?.showModal(); });
        root.querySelector('[data-action="close-poster"]')?.addEventListener('click', () => dialog?.close());
        root.querySelector('[data-action="download-poster"]')?.addEventListener('click', () => {
            if (!canvas) return;
            const link = document.createElement('a'); link.download = `roastfolio-year-${item.year}.png`; link.href = canvas.toDataURL('image/png'); link.click();
        });
    }

    window.YearlyAudit = { render, bind };
})();
