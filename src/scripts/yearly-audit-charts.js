(() => {
    'use strict';

    const number = value => value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
    const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
    const percent = value => number(value) === null ? 'Unavailable' : `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(2)}%`;
    const dateTime = value => /^\d{4}-\d{2}-\d{2}$/.test(value || '') ? Date.parse(`${value}T00:00:00Z`) : NaN;
    const dateLabel = value => Number.isFinite(dateTime(value)) ? new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(dateTime(value)) : 'Unavailable';
    const rows = value => Array.isArray(value) ? value : [];
    const journeyLeft = 112;
    const journeyRight = 676;
    const journeyWidth = journeyRight - journeyLeft;

    function journey(item) {
        const points = rows(item.journey?.points).filter(point => Number.isFinite(dateTime(point.date))).sort((a, b) => dateTime(a.date) - dateTime(b.date));
        if (!points.some(point => number(point.portfolio_pct) !== null)) return '<p class="ya-unavailable">Dated portfolio return history unavailable.</p>';
        const start = dateTime(points[0].date), end = dateTime(points.at(-1).date);
        const x = value => journeyLeft + (dateTime(value) - start) / Math.max(1, end - start) * journeyWidth;
        const values = points.flatMap(point => [number(point.portfolio_pct), number(point.benchmark_pct)]).filter(value => value !== null);
        const low = Math.min(0, ...values), high = Math.max(0, ...values), span = high - low || 1;
        const y = value => 16 + (high - value) / span * 162;
        const highs = new Set(rows(item.story?.ath_dates || item.ath_dates));
        const benchmarkMissing = !points.some(point => number(point.benchmark_pct) !== null);
        const series = ['portfolio_pct', 'benchmark_pct'].map((key, index) => {
            let segment = [];
            const segments = [];
            const flush = () => { if (segment.length) segments.push(segment); segment = []; };
            points.forEach(point => {
                const value = number(point[key]);
                if (value === null) {
                    if (!index) flush();
                    return;
                }
                const maxGap = index ? 4 * 86400000 : 86400000;
                if (segment.length && dateTime(point.date) - dateTime(segment.at(-1).point.date) > maxGap) flush();
                segment.push({ point, value });
            });
            flush();
            return segments.map(segment => `<g class="ya-series ${index ? 'ya-series-benchmark' : 'ya-series-portfolio'}"><path d="${segment.map((entry, pos) => `${pos ? 'L' : 'M'}${x(entry.point.date).toFixed(2)} ${y(entry.value).toFixed(2)}`).join(' ')}"/>${points.length <= 60 || segment.length === 1 ? segment.map(entry => `<circle cx="${x(entry.point.date).toFixed(2)}" cy="${y(entry.value).toFixed(2)}" r="2"><title>${escape(dateLabel(entry.point.date))}: ${escape(percent(entry.value))}</title></circle>`).join('') : ''}</g>`).join('');
        }).join('');
        const highGroups = [];
        points.filter(point => highs.has(point.date) && number(point.portfolio_pct) !== null).forEach(point => {
            const lastGroup = highGroups.at(-1);
            if (lastGroup && dateTime(point.date) - dateTime(lastGroup.at(-1).date) === 86400000) lastGroup.push(point);
            else highGroups.push([point]);
        });
        const stars = highGroups.map(group => {
            const point = group.at(-1);
            const description = group.length === 1 ? `Performance high: ${dateLabel(point.date)}` : `${group.length} consecutive performance highs: ${dateLabel(group[0].date)} to ${dateLabel(point.date)}`;
            return `<text class="ya-ath-star" x="${x(point.date).toFixed(2)}" y="${Math.max(14, y(number(point.portfolio_pct)) - 8).toFixed(2)}" text-anchor="middle"><title>${escape(description)}</title>★</text>`;
        }).join('');
        const ticks = [0];
        [high, low].forEach(value => { if (ticks.every(existing => Math.abs(y(value) - y(existing)) >= 24)) ticks.push(value); });
        return `<div class="ya-legend"><span class="ya-key-portfolio">Portfolio TWR</span><span class="ya-key-benchmark">${escape(item.journey?.benchmark_name || 'Benchmark')} · ${escape(item.journey?.benchmark_currency || 'currency unavailable')}</span><span class="ya-key-ath">★ Performance high</span></div>${benchmarkMissing ? '<p class="ya-unavailable">Benchmark return history unavailable.</p>' : ''}<div class="ya-journey-wrap"><svg class="ya-journey-chart" data-field="yearly-journey" viewBox="0 0 700 215" tabindex="0" role="slider" aria-label="Inspect dated portfolio and benchmark returns" aria-valuemin="0" aria-valuemax="${points.length - 1}" aria-valuenow="0"><rect class="ya-month-highlight" y="10" height="176" visibility="hidden"/>${ticks.map(value => `<line class="${value === 0 ? 'ya-zero' : 'ya-grid'}" x1="${journeyLeft}" y1="${y(value)}" x2="${journeyRight}" y2="${y(value)}"/><text x="${journeyLeft - 8}" y="${y(value) + 4}" text-anchor="end"${percent(value).length > 8 ? ' textLength="95" lengthAdjust="spacingAndGlyphs"' : ''}>${escape(percent(value))}</text>`).join('')}${series}${stars}<g class="ya-journey-cursor" visibility="hidden" aria-hidden="true"><line y1="16" y2="178"/><circle class="ya-cursor-portfolio" r="5"/><circle class="ya-cursor-benchmark" r="5"/></g><text x="${journeyLeft}" y="207">${escape(dateLabel(points[0].date))}</text><text x="${journeyRight}" y="207" text-anchor="end">${escape(dateLabel(points.at(-1).date))}</text></svg><div class="ya-journey-tooltip" data-field="yearly-journey-tooltip" role="tooltip" hidden></div></div><p class="ya-note">Consecutive performance highs are grouped into one marker; inspect individual dates for each record. The benchmark line joins nearby quotes across up to four calendar days; longer gaps remain unconnected. Benchmark returns are in their native currency.</p>`;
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
            const begin = lake.peak && dateTime(lake.peak) >= start && dateTime(first.date) - dateTime(lake.peak) <= 86400000 ? lake.peak : first.date;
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
        if (chart && points.length) {
            const first = dateTime(points[0].date), last = dateTime(points.at(-1).date);
            const values = points.flatMap(point => [number(point.portfolio_pct), number(point.benchmark_pct)]).filter(value => value !== null);
            const low = Math.min(0, ...values), high = Math.max(0, ...values), span = high - low || 1;
            const cursor = chart.querySelector('.ya-journey-cursor');
            const tooltip = root.querySelector('[data-field="yearly-journey-tooltip"]');
            const benchmarkName = item.journey?.benchmark_name || 'Benchmark';
            let selectedPoint = 0;
            const show = (index, event) => {
                selectedPoint = Math.max(0, Math.min(points.length - 1, index));
                const point = points[selectedPoint];
                const x = journeyLeft + (dateTime(point.date) - first) / Math.max(1, last - first) * journeyWidth;
                const isHigh = rows(item.story?.ath_dates || item.ath_dates).includes(point.date) && number(point.portfolio_pct) !== null;
                const label = `${dateLabel(point.date)} · Portfolio ${percent(point.portfolio_pct)} · ${benchmarkName} ${percent(point.benchmark_pct)}${isHigh ? ' · New performance high' : ''}`;
                chart.setAttribute('aria-valuenow', String(selectedPoint));
                chart.setAttribute('aria-valuetext', label);
                cursor.setAttribute('visibility', 'visible');
                const line = cursor.querySelector('line'); line.setAttribute('x1', String(x)); line.setAttribute('x2', String(x));
                ['portfolio_pct', 'benchmark_pct'].forEach((key, position) => {
                    const dot = cursor.querySelectorAll('circle')[position], value = number(point[key]);
                    dot.setAttribute('visibility', value === null ? 'hidden' : 'visible');
                    dot.setAttribute('cx', String(x));
                    if (value !== null) dot.setAttribute('cy', String(16 + (high - value) / span * 162));
                });
                tooltip.textContent = label;
                tooltip.hidden = false;
                const rect = chart.parentElement.getBoundingClientRect();
                const screenPoint = chart.getScreenCTM() && new DOMPoint(x, 16).matrixTransform(chart.getScreenCTM());
                const left = screenPoint ? screenPoint.x - rect.left : rect.width / 2;
                const top = event && Number.isFinite(event.clientY) ? event.clientY - rect.top : 20;
                tooltip.style.left = `${Math.max(4, Math.min(rect.width - tooltip.offsetWidth - 4, left + 12))}px`;
                tooltip.style.top = `${Math.max(4, Math.min(rect.height - tooltip.offsetHeight - 4, top + 12))}px`;
            };
            const hide = () => { cursor.setAttribute('visibility', 'hidden'); tooltip.hidden = true; };
            const inspect = event => {
                const matrix = chart.getScreenCTM();
                if (!matrix) return;
                const local = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
                const target = first + Math.max(0, Math.min(1, (local.x - journeyLeft) / journeyWidth)) * (last - first);
                const index = points.reduce((best, point, current) => Math.abs(dateTime(point.date) - target) < Math.abs(dateTime(points[best].date) - target) ? current : best, 0);
                show(index, event);
            };
            chart.addEventListener('pointermove', inspect);
            chart.addEventListener('pointerdown', event => { chart.focus({ preventScroll: true }); inspect(event); });
            chart.addEventListener('pointerleave', () => { if (document.activeElement !== chart) hide(); });
            chart.addEventListener('focus', () => show(selectedPoint));
            chart.addEventListener('blur', hide);
            chart.addEventListener('keydown', event => {
                const next = { ArrowRight: selectedPoint + 1, ArrowUp: selectedPoint + 1, ArrowLeft: selectedPoint - 1, ArrowDown: selectedPoint - 1, Home: 0, End: points.length - 1 };
                if (Object.hasOwn(next, event.key)) { event.preventDefault(); show(next[event.key]); }
                else if (event.key === 'Escape') { event.preventDefault(); hide(); }
            });
        }
        root.querySelectorAll('[data-month-index]').forEach(button => button.addEventListener('click', () => {
            const row = rows(item.monthly_returns)[Number(button.dataset.monthIndex)];
            if (!row) return;
            root.querySelectorAll('[data-month-index]').forEach(node => node.setAttribute('aria-pressed', String(node === button)));
            const readout = root.querySelector('[data-field="month-readout"]');
            if (readout) readout.textContent = `${row.period}: ${percent(row.twr_pct)} time-weighted return for the month`;
            if (!highlight || !points.length) return;
            const begin = dateTime(`${row.period}-01`), next = new Date(begin); next.setUTCMonth(next.getUTCMonth() + 1);
            const first = dateTime(points[0].date), last = dateTime(points.at(-1).date), scale = value => journeyLeft + (value - first) / Math.max(1, last - first) * journeyWidth;
            const left = Math.max(journeyLeft, scale(begin)), right = Math.min(journeyRight, scale(next.getTime()));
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