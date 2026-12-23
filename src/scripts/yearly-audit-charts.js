(() => {
    'use strict';

    const number = value => value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
    const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
    const percent = value => number(value) === null ? 'Unavailable' : `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
    const dateTime = value => /^\d{4}-\d{2}-\d{2}$/.test(value || '') ? Date.parse(`${value}T00:00:00Z`) : NaN;
    const dateLabel = value => Number.isFinite(dateTime(value)) ? new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(dateTime(value)) : 'Unavailable';
    const rows = value => Array.isArray(value) ? value : [];

    function journey(item) {
        const points = rows(item.journey?.points).filter(point => Number.isFinite(dateTime(point.date))).sort((a, b) => dateTime(a.date) - dateTime(b.date));
        if (!points.some(point => number(point.portfolio_pct) !== null)) return '<p class="ya-unavailable">Dated portfolio return history unavailable.</p>';
        const start = dateTime(points[0].date), end = dateTime(points.at(-1).date);
        const x = value => 54 + (dateTime(value) - start) / Math.max(1, end - start) * 622;
        const values = points.flatMap(point => [number(point.portfolio_pct), number(point.benchmark_pct)]).filter(value => value !== null);
        const low = Math.min(0, ...values), high = Math.max(0, ...values), span = Math.max(1, high - low);
        const y = value => 16 + (high - value) / span * 162;
        const highs = new Set(rows(item.story?.ath_dates || item.ath_dates));
        const series = ['portfolio_pct', 'benchmark_pct'].map((key, index) => {
            let segment = [];
            const segments = [];
            const flush = () => { if (segment.length) segments.push(segment); segment = []; };
            points.forEach(point => {
                const value = number(point[key]);
                if (value === null) { flush(); return; }
                if (segment.length && dateTime(point.date) - dateTime(segment.at(-1).point.date) > 86400000) flush();
                segment.push({ point, value });
            });
            flush();
            return segments.map(segment => `<g class="ya-series ${index ? 'ya-series-benchmark' : 'ya-series-portfolio'}"><path d="${segment.map((entry, pos) => `${pos ? 'L' : 'M'}${x(entry.point.date).toFixed(2)} ${y(entry.value).toFixed(2)}`).join(' ')}"/>${segment.map(entry => `<circle cx="${x(entry.point.date).toFixed(2)}" cy="${y(entry.value).toFixed(2)}" r="2"><title>${escape(dateLabel(entry.point.date))}: ${escape(percent(entry.value))}</title></circle>`).join('')}</g>`).join('');
        }).join('');
        const stars = points.filter(point => highs.has(point.date) && number(point.portfolio_pct) !== null).map(point => `<text class="ya-ath-star" x="${x(point.date).toFixed(2)}" y="${Math.max(14, y(number(point.portfolio_pct)) - 8).toFixed(2)}" text-anchor="middle"><title>Performance high: ${escape(dateLabel(point.date))}</title>★</text>`).join('');
        return `<div class="ya-legend"><span class="ya-key-portfolio">Portfolio TWR</span><span class="ya-key-benchmark">${escape(item.journey?.benchmark_name || 'Benchmark')} · ${escape(item.journey?.benchmark_currency || 'currency unavailable')}</span><span class="ya-key-ath">★ Performance high</span></div><svg class="ya-journey-chart" data-field="yearly-journey" viewBox="0 0 700 215" role="img" aria-label="Dated portfolio and benchmark returns, with observed performance highs"><rect class="ya-month-highlight" y="10" height="176" visibility="hidden"/><line class="ya-zero" x1="54" y1="${y(0)}" x2="676" y2="${y(0)}"/><text x="45" y="${y(0) + 4}" text-anchor="end">0%</text>${series}${stars}<text x="54" y="207">${escape(dateLabel(points[0].date))}</text><text x="676" y="207" text-anchor="end">${escape(dateLabel(points.at(-1).date))}</text></svg><p class="ya-note">Returns use dated observations. Benchmark returns are in their native currency; missing observations are not filled.</p>`;
    }

    function drawdown(item) {
        const points = rows(item.drawdown_series).filter(point => Number.isFinite(dateTime(point.date))).sort((a, b) => dateTime(a.date) - dateTime(b.date));
        if (!points.some(point => number(point.drawdown_pct) !== null)) return '<p class="ya-unavailable">Dated drawdown history unavailable.</p>';
        const start = dateTime(points[0].date), end = dateTime(points.at(-1).date);
        const x = value => 48 + (dateTime(value) - start) / Math.max(1, end - start) * 628;
        const values = points.map(point => number(point.drawdown_pct)).filter(value => value !== null);
        const min = Math.min(-1, ...values);
        const y = value => 14 + Math.abs(value / min) * 145;
        const lakes = [];
        let current = null, previous = null;
        points.forEach(point => {
            const value = number(point.drawdown_pct);
            if (previous && dateTime(point.date) - dateTime(previous.date) > 86400000) {
                if (current) { current.incomplete = true; lakes.push(current); current = null; }
                previous = null;
            }
            if (value === null) {
                if (current) { current.incomplete = true; lakes.push(current); current = null; }
                previous = null;
                return;
            }
            if (value < 0) {
                if (!current) current = { peak: point.peak_date || (previous && number(previous.drawdown_pct) === 0 ? previous.date : null), points: [], depth: number(point.lake_depth_pct) ?? value, incomplete: point.lake_incomplete === true || (!previous && point.lake_incomplete == null) || Boolean(previous && number(previous.drawdown_pct) !== 0) };
                current.points.push(point);
                current.depth = Math.min(current.depth, value, number(point.lake_depth_pct) ?? value);
                current.incomplete ||= point.lake_incomplete === true;
            } else if (current) {
                current.recovery = point.date;
                lakes.push(current);
                current = null;
            }
            previous = point;
        });
        if (current) lakes.push(current);
        const shapes = lakes.map((lake, index) => {
            const first = lake.points[0], last = lake.points.at(-1);
            const begin = lake.peak && dateTime(lake.peak) >= start ? lake.peak : first.date;
            const finish = lake.recovery || last.date;
            const path = `M${x(begin).toFixed(2)} ${y(0)} ${lake.points.map(point => `L${x(point.date).toFixed(2)} ${y(number(point.drawdown_pct)).toFixed(2)}`).join(' ')} L${x(finish).toFixed(2)} ${y(0)} Z`;
            const strokeStart = begin === lake.peak ? `M${x(begin).toFixed(2)} ${y(0)}` : `M${x(first.date).toFixed(2)} ${y(number(first.drawdown_pct)).toFixed(2)}`;
            const line = `${strokeStart} ${lake.points.map(point => `L${x(point.date).toFixed(2)} ${y(number(point.drawdown_pct)).toFixed(2)}`).join(' ')}${lake.recovery ? ` L${x(lake.recovery).toFixed(2)} ${y(0)}` : ''}`;
            const elapsed = lake.peak ? Math.round((dateTime(finish) - dateTime(lake.peak)) / 86400000) : null;
            const detail = `${lake.peak ? `Peak ${dateLabel(lake.peak)}` : 'Peak date unavailable'} · ${lake.recovery ? `Recovered ${dateLabel(lake.recovery)}` : `Open at ${dateLabel(last.date)}`} · ${elapsed === null ? 'Duration unavailable' : `${elapsed} calendar days${lake.recovery ? '' : ' so far'}`} · deepest observed ${percent(lake.depth)}${lake.incomplete ? ' · incomplete observations' : ''}`;
            return `<path class="ya-lake" d="${path}" tabindex="0" role="button" aria-label="${escape(detail)}" data-lake-detail="${escape(detail)}" data-lake-index="${index}"><title>${escape(detail)}</title></path><path class="ya-lake-line" d="${line}" aria-hidden="true"/>`;
        }).join('');
        const dots = points.filter(point => number(point.drawdown_pct) !== null).map(point => `<circle class="ya-drawdown-dot" cx="${x(point.date).toFixed(2)}" cy="${y(number(point.drawdown_pct)).toFixed(2)}" r="2"><title>${escape(dateLabel(point.date))}: ${escape(percent(point.drawdown_pct))}</title></circle>`).join('');
        return `<svg class="ya-drawdown-svg" data-field="yearly-drawdown" viewBox="0 0 700 190" role="group" aria-label="Dated drawdown lakes"><line class="ya-zero" x1="48" y1="14" x2="676" y2="14"/><text x="40" y="18" text-anchor="end">0%</text>${shapes}${dots}<text x="48" y="185">${escape(dateLabel(points[0].date))}</text><text x="676" y="185" text-anchor="end">${escape(dateLabel(points.at(-1).date))}</text></svg><p class="ya-lake-readout" data-field="lake-readout" role="status">Select a lake to inspect its observed depth and recovery.</p><p class="ya-note">Depth uses available observations since the peak, including earlier years. Recovery after the last observation is not inferred.</p>`;
    }

    function bind(root, item) {
        const points = rows(item.journey?.points).filter(point => Number.isFinite(dateTime(point.date))).sort((a, b) => dateTime(a.date) - dateTime(b.date));
        const chart = root.querySelector('[data-field="yearly-journey"]');
        const highlight = chart?.querySelector('.ya-month-highlight');
        root.querySelectorAll('[data-month-index]').forEach(button => button.addEventListener('click', () => {
            const row = rows(item.monthly_returns)[Number(button.dataset.monthIndex)];
            if (!row) return;
            root.querySelectorAll('[data-month-index]').forEach(node => node.setAttribute('aria-pressed', String(node === button)));
            const readout = root.querySelector('[data-field="month-readout"]');
            if (readout) readout.textContent = `${row.period}: ${percent(row.twr_pct)} time-weighted return for the month`;
            if (!highlight || !points.length) return;
            const begin = dateTime(`${row.period}-01`), next = new Date(begin); next.setUTCMonth(next.getUTCMonth() + 1);
            const first = dateTime(points[0].date), last = dateTime(points.at(-1).date), scale = value => 54 + (value - first) / Math.max(1, last - first) * 622;
            const left = Math.max(54, scale(begin)), right = Math.min(676, scale(next.getTime()));
            highlight.setAttribute('x', String(left)); highlight.setAttribute('width', String(Math.max(0, right - left))); highlight.setAttribute('visibility', right >= left ? 'visible' : 'hidden');
        }));
        root.querySelectorAll('[data-lake-detail]').forEach(lake => {
            const show = () => { const out = root.querySelector('[data-field="lake-readout"]'); if (out) out.textContent = lake.dataset.lakeDetail; lake.classList.add('is-selected'); };
            const hide = () => lake.classList.remove('is-selected');
            lake.addEventListener('pointerenter', show); lake.addEventListener('pointerleave', hide); lake.addEventListener('focus', show); lake.addEventListener('blur', hide); lake.addEventListener('click', show);
        });
    }

    window.YearlyAuditCharts = Object.freeze({ journey, drawdown, bind });
})();