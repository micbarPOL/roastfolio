(() => {
    'use strict';

    const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
    const num = value => value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
    const pct = value => num(value) === null ? 'Unavailable' : `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
    const tone = value => num(value) === null ? '' : Number(value) > 0 ? 'is-positive' : Number(value) < 0 ? 'is-negative' : '';
    const money = value => num(value) === null ? 'Unavailable' : `${Number(value) > 0 ? '+' : ''}${new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 }).format(Number(value))} PLN`;
    const volume = value => num(value) === null ? 'Unavailable' : `${new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 }).format(Number(value))} PLN`;
    const dateLabel = value => !/^\d{4}-\d{2}-\d{2}$/.test(value || '') ? 'Unavailable' : new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${value}T00:00:00Z`));
    const list = value => Array.isArray(value) ? value : [];

    function months(item) {
        return list(item.monthly_returns).map((row, index) => {
            const label = new Intl.DateTimeFormat('en', { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(2020, Number(row.month || index + 1) - 1, 1)));
            return `<button type="button" class="ya-month-button" data-month-index="${index}" aria-pressed="false" aria-label="${esc(`${label}: ${pct(row.twr_pct)}`)}"><span>${esc(label)}</span><strong class="${tone(row.twr_pct)}">${num(row.twr_pct) === null ? '—' : esc(pct(row.twr_pct))}</strong></button>`;
        }).join('');
    }

    function quarterRows(item) {
        return list(item.quarterly_returns).map(row => {
            const story = list(item.story?.quarter_stories).find(entry => Number(entry.quarter) === Number(row.quarter));
            const currentQuarter = item.is_partial && Number(row.quarter) === Math.ceil(Number(String(item.as_of_date || '').slice(5, 7)) / 3);
            const commentary = currentQuarter ? `Observed through ${dateLabel(item.as_of_date)}.` : story?.commentary || '';
            return `<article class="ya-quarter"><span>Q${esc(row.quarter)}${currentQuarter ? ' · partial' : ''}</span><strong class="${tone(row.twr_pct)}">${esc(pct(row.twr_pct))}</strong><p>${esc(commentary)}</p></article>`;
        }).join('') || '<p class="ya-unavailable">Quarterly returns unavailable.</p>';
    }

    function contributions(item) {
        const values = list(item.asset_contributions);
        if (!values.length) return '<p class="ya-unavailable">Holding contributions unavailable.</p>';
        const holdings = values.filter(row => !row.is_residual).sort((left, right) => {
            const first = num(left.net_contribution_pln), second = num(right.net_contribution_pln);
            return first === null ? (second === null ? 0 : 1) : second === null ? -1 : Math.abs(second) - Math.abs(first);
        });
        const residuals = values.filter(row => row.is_residual);
        const scale = Math.max(1, ...values.map(row => Math.abs(num(row.net_contribution_pln) ?? 0)));
        const renderRow = row => {
            const value = num(row.net_contribution_pln);
            const name = row.name || row.ticker || (row.is_residual ? 'Cash & other / unattributed' : 'Holding');
            return `<div class="ya-contribution"><span title="${esc(name)}">${esc(name)}</span>${value === null ? '<i class="ya-contribution-unavailable"></i>' : `<i class="${tone(value)}" style="--bar-width:${Math.abs(value) / scale * 100}%"></i>`}<strong class="${tone(value)}">${esc(money(value))}</strong></div>`;
        };
        const remaining = holdings.slice(5);
        return `${holdings.slice(0, 5).map(renderRow).join('')}${remaining.length ? `<details class="ya-other-holdings"><summary>Other holdings (${remaining.length})</summary><div class="ya-contribution-scroll" tabindex="0" aria-label="Other holding contributions">${remaining.map(renderRow).join('')}</div></details>` : ''}${residuals.length ? `<div class="ya-residual"><span class="ya-note">Cash and unattributed</span>${residuals.map(renderRow).join('')}</div>` : ''}`;
    }

    function activity(item) {
        const monthly = list(item.trading_activity?.monthly);
        if (!monthly.length) return '<p class="ya-unavailable">Monthly trading history unavailable.</p>';
        const max = Math.max(1, ...monthly.map(row => Math.abs(num(row.turnover_pln) || 0)));
        return `<div class="ya-turnover" aria-label="Monthly BUY and SELL turnover">${monthly.map(row => {
            const value = num(row.turnover_pln);
            const label = new Intl.DateTimeFormat('en', { month: 'short', timeZone: 'UTC' }).format(new Date(`${row.period}-01T00:00:00Z`));
            const detail = `${label}: ${row.transaction_count == null ? 'transaction count unavailable' : `${row.transaction_count} BUY / SELL transactions`} · turnover ${volume(value)}`;
            return `<button type="button" class="ya-turnover-month" data-activity-detail="${esc(detail)}" aria-label="${esc(detail)}"><span class="ya-turnover-track">${value === null ? '' : `<i style="height:${Math.max(value ? 2 : 0, value / max * 100)}%"></i>`}</span><span>${esc(label)}</span><strong>${value === null ? '—' : esc(volume(value))}</strong></button>`;
        }).join('')}</div><p class="ya-activity-readout" data-field="activity-readout" role="status">Select a month to inspect trading activity.</p>`;
    }

    function markets(item) {
        const portfolio = num(item.overall_twr_pct);
        const values = list(item.market_context);
        if (!values.length || portfolio === null) return '<p class="ya-unavailable">Market comparison unavailable.</p>';
        const returns = values.map(row => num(row.return_pct)).filter(value => value !== null);
        const low = Math.min(0, portfolio, ...returns), high = Math.max(0, portfolio, ...returns), span = Math.max(1, high - low);
        const position = value => 5 + (value - low) / span * 90;
        return `<div class="ya-legend"><span class="ya-key-portfolio">Your portfolio</span><span class="ya-key-market">Market return</span><span>0% · no change</span></div>${values.map(row => {
            const value = num(row.return_pct), spread = value === null ? null : portfolio - value;
            const detail = `Vertical line: portfolio ${pct(portfolio)}. Dot: ${row.name || row.id} ${pct(value)} in ${row.currency || 'unknown currency'}. Zero line: 0% return. ${spread === null ? 'Spread unavailable.' : `Portfolio difference ${spread > 0 ? '+' : ''}${spread.toFixed(2)} percentage points.`} Quote dates: ${dateLabel(row.start_price_date)} to ${dateLabel(row.end_price_date)}.`;
            return `<button type="button" class="ya-market-row" data-market-detail="${esc(detail)}" aria-label="${esc(detail)}"><span><strong>${esc(row.name || row.id || 'Market')}</strong><small>${esc(row.currency || 'Currency unavailable')} · ${esc(dateLabel(row.end_price_date))}</small></span><span class="ya-market-axis"><i class="ya-market-zero" style="left:${position(0)}%"><b>0%</b></i><i class="ya-market-portfolio" style="left:${position(portfolio)}%"></i>${value === null ? '' : `<i class="ya-market-dot" style="left:${position(value)}%"></i>`}</span><span class="ya-market-result"><strong>${esc(pct(value))}</strong><small>${spread === null ? 'Unavailable' : `${spread > 0 ? '+' : ''}${spread.toFixed(2)} pp`}</small></span></button>`;
        }).join('')}<p class="ya-market-readout" data-field="market-readout" role="status">The vertical line is your return; the dot is the market return. The 0% line means no change.</p><p class="ya-note">Market returns use native currency and actual quote dates and are not FX-adjusted to PLN. Portfolio and market dates may differ.</p>`;
    }

    function previousYears(item) {
        const values = [{ year: item.year, twr_pct: item.overall_twr_pct, max_drawdown_pct: item.max_drawdown_pct, is_partial: item.is_partial }, ...list(item.comparison_years)];
        const scale = Math.max(1, ...values.map(row => Math.abs(num(row.twr_pct) || 0)));
        return `<div class="ya-history-head"><span>Year</span><span>Portfolio TWR</span><span>Return</span><span>Max drawdown</span></div>${values.map(row => {
            const value = num(row.twr_pct), width = value === null ? 0 : Math.abs(value) / scale * 50;
            return `<div class="ya-history-row"><span>${esc(row.year)}${row.is_partial ? ' · YTD' : ''}</span><span class="ya-history-axis">${value === null ? '' : `<i class="${tone(value)}" style="left:${value < 0 ? 50 - width : 50}%;width:${width}%"></i>`}</span><strong class="${tone(value)}">${esc(pct(value))}</strong><small>${esc(pct(row.max_drawdown_pct))}</small></div>`;
        }).join('')}<p class="ya-note">${item.is_partial ? 'Comparable periods use the same calendar cutoff; actual observation dates can differ.' : 'Prior periods use their observed boundaries.'} Outperforming while negative does not mean a profit.</p>`;
    }

    function render(item) {
        const story = item.story || {}, trading = item.trading_activity || {}, journey = item.journey || {};
        const annual = num(item.overall_twr_pct), spread = num(story.benchmark_spread_pp);
        const partial = Boolean(item.is_partial), asOf = dateLabel(item.as_of_date || item.end_date);
        const headline = partial
            ? annual === null ? 'Your year so far.' : annual < 0 ? 'A negative return so far.' : num(item.end_drawdown_pct) < 0 && num(story.ath_count) > 0 ? "You made a new high. You're now below it." : annual > 0 ? 'A positive return so far.' : 'Your year so far.'
            : story.headline || `${item.year} portfolio review`;
        const summary = partial ? `Portfolio time-weighted return ${pct(annual)} through ${asOf}.` : story.summary || '';
        return `<main class="ya-report" data-field="yearly-audit-report" data-year="${esc(item.year)}">
          <header class="ya-cover ${tone(annual)}"><div class="ya-cover-top"><div><strong class="ya-wordmark">roastfolio</strong><span class="ya-edition">YEARLY AUDIT</span></div><button class="ya-share" type="button" data-action="poster" aria-label="Create a private yearly summary poster">Share recap ↗</button></div><p class="ya-kicker">${esc(item.year)}</p><h1>${esc(headline)}</h1><p class="ya-summary">${esc(summary)}</p><div class="ya-cover-metrics"><div><strong data-field="yearly-return">${esc(pct(annual))}</strong><span>Portfolio time-weighted return</span></div><div><strong data-field="yearly-nominal-change">${esc(money(item.overall_nominal_change_pln))}</strong><span>Market gain, net of external flows</span></div><div><strong>${spread === null ? 'Unavailable' : `${spread > 0 ? '+' : ''}${spread.toFixed(2)} pp`}</strong><span>vs ${esc(journey.benchmark_name || 'selected benchmark')}</span></div></div></header>
          <section class="ya-kpis" aria-label="Year summary"><div><span>Performance highs</span><strong>${esc(story.ath_count ?? list(item.ath_dates).length)}</strong><small>Observed unit-price highs</small></div><div><span>Deepest drawdown</span><strong class="${tone(item.max_drawdown_pct)}">${esc(pct(item.max_drawdown_pct))}</strong><small>From running unit-price high</small></div><div><span>${partial ? 'Current' : 'Year-end'} from high</span><strong class="${tone(item.end_drawdown_pct)}">${esc(pct(item.end_drawdown_pct))}</strong><small>As of ${esc(asOf)}</small></div><div><span>Net cash flow</span><strong data-field="yearly-cash-flows">${esc(money(item.net_cash_flow_pln ?? item.cash_flow_pln))}</strong><small>External flows, not return</small></div></section>
          <section class="ya-section"><div class="ya-section-heading"><div><span class="ya-eyebrow">The journey</span><h2>The year, day by day</h2><p>Portfolio TWR and the selected benchmark share a baseline.</p></div></div>${window.YearlyAuditCharts.journey(item)}<p class="ya-readout" data-field="month-readout" aria-live="polite">Select a month to inspect its return.</p><div class="ya-month-buttons">${months(item)}</div><div class="ya-quarters" data-field="yearly-quarterly-story">${quarterRows(item)}</div></section>
          <section class="ya-section ya-two-col"><div><div class="ya-section-heading"><div><span class="ya-eyebrow">The holdings</span><h2>What moved the nominal result</h2><p>Contributions in PLN, not holding returns.</p></div></div><div data-field="yearly-contributions">${contributions(item)}</div><p class="ya-note">Cash and unattributed amounts reconcile the contribution total to market gain.</p></div><div><div class="ya-section-heading"><div><span class="ya-eyebrow">Below the high</span><h2>Drawdown and recovery</h2><p>Drawdown from the running unit-price high.</p></div></div>${window.YearlyAuditCharts.drawdown(item)}</div></section>
          <section class="ya-section"><div class="ya-section-heading"><div><span class="ya-eyebrow">Trading activity</span><h2>Activity over the year</h2><p>Turnover is BUY + SELL volume, not investment return.</p></div></div><div class="ya-trading" data-field="yearly-trading-activity"><div><span>Transactions</span><strong>${esc(trading.transaction_count ?? 'Unavailable')}</strong><small>BUY / SELL trades</small></div><div><span>Turnover</span><strong>${esc(volume(trading.turnover_pln))}</strong><small>Settled PLN amount</small></div></div>${activity(item)}</section>
          <section class="ya-section"><div class="ya-section-heading"><div><span class="ya-eyebrow">Market context</span><h2>Your result alongside the markets</h2><p>Return differences are expressed in percentage points.</p></div></div><div data-field="yearly-market-context">${markets(item)}</div></section>
          <section class="ya-section" data-field="yearly-prior-years"><div class="ya-section-heading"><div><span class="ya-eyebrow">A longer view</span><h2>How this year compares</h2><p>Portfolio TWR; drawdown is shown separately.</p></div></div>${previousYears(item)}</section>
          <section class="ya-share-end"><div><span class="ya-eyebrow">Share your year</span><h2>Your year, in one image.</h2></div><button class="ya-share" type="button" data-action="poster">Share recap ↗</button></section>
          <footer class="ya-footer">Based on dated portfolio observations through ${esc(asOf)}. Deposits and withdrawals do not create TWR.</footer>
        </main>`;
    }

    function openShare(item, opener) {
        const dialog = document.createElement('dialog');
        dialog.className = 'monthly-share-dialog';
        dialog.setAttribute('aria-labelledby', 'yearly-share-title');
        dialog.innerHTML = `<div class="monthly-share-top"><div><span>Your year, ready to go</span><h2 id="yearly-share-title">Share your recap.</h2></div><button type="button" data-close aria-label="Close share preview">×</button></div><div class="monthly-share-layout"><div class="monthly-share-preview"><canvas role="img" aria-label="Yearly recap poster preview"></canvas></div><div class="monthly-share-options"><h3>Make it yours.</h3><label><input type="checkbox" data-private checked> Hide PLN amounts</label><p>Returns and drawdowns are visible. The image never includes your identity, balances or holdings. The email lists your holdings and wallets.</p><p>Only this image is shared. Nothing is uploaded automatically.</p><button type="button" data-share disabled>Share image</button><button type="button" data-download disabled>Download PNG</button><button type="button" data-email>Email recap</button><div class="ma-recipient-prompt" style="display:none;" aria-live="polite"></div><p class="monthly-share-status" role="status" aria-live="polite">Preparing your image…</p></div></div>`;
        document.body.appendChild(dialog);
        const canvas = dialog.querySelector('canvas'), privacy = dialog.querySelector('[data-private]'), share = dialog.querySelector('[data-share]'), download = dialog.querySelector('[data-download]'), status = dialog.querySelector('[role="status"]');
        let file = null, generation = 0;
        const prepare = () => {
            const version = ++generation;
            file = null; share.disabled = download.disabled = true;
            const model = {
                title: `${item.year}${item.is_partial ? ' · YTD' : ''}`, edition: 'YEARLY EDITION', period: String(item.year),
                headline: item.is_partial ? `Through ${dateLabel(item.as_of_date)}` : 'Your year in perspective.',
                twr: pct(item.overall_twr_pct), direction: num(item.overall_twr_pct) === null || num(item.overall_twr_pct) === 0 ? 'neutral' : Number(item.overall_twr_pct) > 0 ? 'positive' : 'negative',
                hideAmounts: privacy.checked, nominalChange: privacy.checked ? null : money(item.overall_nominal_change_pln), maxDrawdown: pct(item.max_drawdown_pct),
                journey: { points: list(item.journey?.points).map(point => ({ date: point.date, portfolio_pct: num(point.portfolio_pct), benchmark_pct: num(point.benchmark_pct) })), benchmark_name: item.journey?.benchmark_name || 'Benchmark' }, benchmarks: {},
            };
            window.MonthlyAuditPresentation.drawPoster(canvas, model);
            canvas.toBlob(blob => {
                if (!blob || version !== generation || !dialog.open) return;
                file = new File([blob], `roastfolio-${item.year}${privacy.checked ? '-private' : ''}.png`, { type: 'image/png' });
                download.disabled = false;
                share.disabled = !(navigator.share && navigator.canShare?.({ files: [file] }));
                status.textContent = share.disabled ? 'Download the PNG to share it.' : 'Ready to share.';
            }, 'image/png');
        };
        privacy.addEventListener('change', prepare);
        window.MonthlyAuditShare.bindEmail(dialog, options => window.sendMonthlyRecapEmail(String(item.year), options));
        download.addEventListener('click', () => { if (!file) return; const url = URL.createObjectURL(file), link = document.createElement('a'); link.href = url; link.download = file.name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30000); });
        share.addEventListener('click', async () => { if (!file) return; try { await navigator.share({ files: [file], title: `Roastfolio · ${item.year}` }); } catch (error) { if (error.name !== 'AbortError') status.textContent = 'Sharing unavailable. Download the PNG instead.'; } });
        dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => { generation++; dialog.remove(); if (opener?.isConnected) opener.focus(); }, { once: true });
        dialog.showModal(); prepare();
    }

    function bind(root, item) {
        window.YearlyAuditCharts.bind(root, item);
        const tooltip = document.createElement('div');
        tooltip.className = 'ya-hover-tooltip';
        tooltip.setAttribute('role', 'tooltip');
        tooltip.hidden = true;
        root.querySelector('.ya-report')?.appendChild(tooltip);
        const moveTooltip = event => {
            const bounds = tooltip.getBoundingClientRect();
            tooltip.style.left = `${Math.max(8, Math.min(window.innerWidth - bounds.width - 8, event.clientX + 14))}px`;
            tooltip.style.top = `${Math.max(8, Math.min(window.innerHeight - bounds.height - 8, event.clientY + 14))}px`;
        };
        root.querySelectorAll('[data-lake-detail], [data-activity-detail], [data-market-detail]').forEach(target => {
            target.addEventListener('pointerenter', event => {
                if (event.pointerType !== 'mouse') return;
                tooltip.textContent = target.dataset.lakeDetail || target.dataset.activityDetail || target.dataset.marketDetail;
                tooltip.hidden = false;
                moveTooltip(event);
            });
            target.addEventListener('pointermove', event => { if (!tooltip.hidden) moveTooltip(event); });
            target.addEventListener('pointerleave', () => { tooltip.hidden = true; });
        });
        root.querySelectorAll('[data-activity-detail], [data-market-detail]').forEach(button => {
            const show = () => {
                const isMarket = button.hasAttribute('data-market-detail');
                const readout = root.querySelector(isMarket ? '[data-field="market-readout"]' : '[data-field="activity-readout"]');
                if (readout) readout.textContent = isMarket ? button.dataset.marketDetail : button.dataset.activityDetail;
                button.classList.add('is-selected');
            };
            const hide = () => button.classList.remove('is-selected');
            button.addEventListener('pointerenter', show); button.addEventListener('pointerleave', hide); button.addEventListener('focus', show); button.addEventListener('blur', hide); button.addEventListener('click', show);
        });
        root.querySelectorAll('[data-action="poster"]').forEach(button => button.addEventListener('click', () => openShare(item, button)));
    }

    window.YearlyAudit = Object.freeze({ render, bind });
})();