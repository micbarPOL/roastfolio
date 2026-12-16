(() => {
    const root = document.documentElement;
    const theme = document.getElementById('roast-theme');
    const logo = document.getElementById('roast-logo');
    const canvas = document.getElementById('espresso');
    const ctx = canvas.getContext('2d');
    const controls = document.getElementById('roast-controls');
    const pause = document.getElementById('roast-pause');
    const headlines = [...document.querySelectorAll('.roast-copy p')];
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const prices = [253,230,201,215,184,155,173,195,172,143,121,135,103,78,98,123,103,71,84,58,29];
    const candleTime = 165;
    const cycle = 6500;
    const completeAt = (prices.length - 1) * candleTime + 1100;
    const progress = value => Math.max(0, Math.min(1, value));
    let elapsed = reduced.matches ? completeAt : 0;
    let playing = !reduced.matches;
    let frame, previous, active, colors;

    function updateTheme() {
        const styles = getComputedStyle(root);
        colors = ['color-success', 'color-danger', 'accent-primary', 'text-muted'].map(name => styles.getPropertyValue('--' + name).trim());
        const dark = root.dataset.theme === 'dark';
        theme.textContent = dark ? '☀' : '☾';
        theme.title = dark ? 'Light theme' : 'Dark theme';
        theme.setAttribute('aria-label', theme.title);
        document.querySelector('meta[name="theme-color"]').content = styles.getPropertyValue('--bg-canvas').trim();
    }

    function shape(path, fill, stroke, width) {
        if (typeof path === 'string') path = new Path2D(path);
        if (fill) { ctx.fillStyle = fill; ctx.fill(path); }
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = width; ctx.stroke(path); }
    }

    function oval(left, top, wide, tall, ...style) {
        const path = new Path2D();
        path.ellipse(left, top, wide, tall, 0, 0, Math.PI * 2);
        shape(path, ...style);
    }

    function glaze(start, end, stops) {
        const gradient = ctx.createLinearGradient(start, 0, end, 0);
        stops.forEach((color, index) => gradient.addColorStop(index / (stops.length - 1), color));
        return gradient;
    }

    const ceramic = glaze(103, 400, ['#17293c','#41617b','#29465f','#182f46','#101f32','#0a1422','#29445e']);
    const copper = glaze(85, 414, ['#8b4927','#ffdc9f','#b76d38','#ffcf85','#894625','#f0ad69']);
    const crema = glaze(120, 385, ['#985322','#f6b962','#ce7831','#ffcd80','#a35726']);
    const cup = new Path2D('M103 258 Q113 346 173 380 Q251 408 329 380 Q389 346 399 258Z');
    const center = 251;
    ctx.scale(2, 2);
    ctx.translate(canvas.width / 4 - center, 0);
    ctx.lineJoin = ctx.lineCap = 'round';

    function drawEspresso() {
        oval(center,407,210,24,'#030b1944');
        oval(center,391,202,34,ceramic,'#526e87',1.4);
        oval(center,386,202,33,'#233c53',copper,2);
        oval(center,389,166,22,'#081220','#46647c',1.5);
        const handle = 'M122 290 C12 225 18 363 157 353';
        shape(handle,null,'#48647b',27);
        shape(handle,null,'#192e43',23);
        shape('M107 293 C34 251 33 328 117 345',null,copper,3);
        oval(center,383,80,16,copper);
        shape(cup,ceramic,'#4c6479',1.5);
        ctx.save();
        ctx.clip(cup);
        for (let rib = -12; rib <= 12; rib++) {
            const offset = 146 * Math.sin(rib * .12);
            const groove = `M${center+offset} 260 Q${center+offset*.96} 330 ${center+offset*.52} 385`;
            shape(groove,null,'#040e1c75',6);
            ctx.translate(3,0);
            shape(groove,null,'#a2c7e44d',2);
            ctx.translate(-3,0);
        }
        ctx.restore();
        oval(center,258,148,43,'#101e2e',copper,4);
        oval(center,261,138,35,crema);
        oval(center,263,127,30,'#773915');
        shape('M131 264 C148 228 350 230 369 266 Q356 286 275 289 C224 282 165 296 131 264','#391b13');
        shape('M146 264 C170 230 334 240 358 257 C319 240 189 235 146 264 M171 273 Q225 301 332 274 Q246 306 171 273',crema);
        for (let index = 0; index < 33; index++) {
            const angle = index * 2.4;
            oval(center+Math.cos(angle)*(120+index%12),261+Math.sin(angle)*30,1+index%3,1,'#ffda9577');
        }
        if (logo.naturalWidth) {
            ctx.save();
            ctx.globalCompositeOperation = 'lighten';
            ctx.drawImage(logo,center-33,312,66,66);
            ctx.restore();
        }
    }

    function drawChart(phase) {
        const [up, down, accent, muted] = colors;
        ctx.save();
        ctx.globalAlpha = progress((cycle - phase) / 300);
        const ripple = progress(phase / 550);
        oval(center,261,12+ripple*32,3+ripple*6,null,crema,1.5);
        ctx.translate(center,0);
        ctx.scale(.76,1);
        ctx.translate(-center,0);
        for (let index = 0; index < prices.length - 1; index++) {
            const amount = progress(phase / candleTime - index);
            if (!amount) break;
            const left = center + 22 * index;
            const open = prices[index], close = prices[index + 1];
            const color = close < open ? up : down;
            const end = open + (close - open) * amount;
            shape(`M${left} ${Math.min(open,end)-(8+index%4)*amount}V${Math.max(open,end)+8*amount}`,null,color,2.5);
            ctx.fillStyle = color;
            ctx.fillRect(left-6,open,12,end-open);
        }
        const analysis = phase - (prices.length - 1) * candleTime;
        function trace(delay, left, top, right, bottom, color) {
            const amount = progress((analysis - delay) / 350);
            if (amount) shape(`M${left} ${top}L${left+(right-left)*amount} ${top+(bottom-top)*amount}`,null,color,2);
        }
        trace(50,340,227,698,80,accent);
        trace(400,279,169,664,11,accent);
        ctx.setLineDash([7,7]);
        trace(750,471,68,700,68,muted);
        ctx.restore();
    }

    const dots = headlines.map((headline, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'roast-dot';
        button.setAttribute('aria-label', `Headline ${index+1}`);
        button.onclick = () => {
            elapsed = index * cycle + (playing ? 0 : completeAt);
            render();
        };
        pause.before(button);
        return button;
    });

    function render() {
        const next = Math.floor(elapsed / cycle) % headlines.length;
        if (next !== active) {
            active = next;
            headlines.forEach((headline, index) => {
                headline.hidden = index !== active;
                dots[index].setAttribute('aria-pressed', String(index === active));
            });
        }
        ctx.clearRect(center-360,0,720,450);
        drawEspresso();
        drawChart(elapsed % cycle);
    }

    function tick(now) {
        if (now - previous >= 32) {
            const last = elapsed % cycle;
            elapsed += Math.min(64, now - previous);
            previous = now;
            if (last < completeAt || elapsed % cycle >= cycle - 300 || elapsed % cycle < last) render();
        }
        frame = requestAnimationFrame(tick);
    }

    function play(enabled) {
        playing = enabled;
        cancelAnimationFrame(frame);
        pause.title = enabled ? 'Pause animation' : 'Play animation';
        pause.setAttribute('aria-label', pause.title);
        pause.textContent = enabled ? 'Ⅱ' : '▶';
        previous = performance.now();
        if (enabled) frame = requestAnimationFrame(tick);
    }

    theme.onclick = () => {
        root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem('roastfolio-theme', root.dataset.theme); } catch (_) {}
        updateTheme();
        render();
    };
    pause.onclick = () => play(!playing);
    reduced.onchange = () => {
        if (reduced.matches) elapsed += completeAt - elapsed % cycle;
        play(!reduced.matches);
        render();
    };
    logo.addEventListener('load', render);
    controls.hidden = false;
    updateTheme();
    render();
    play(playing);
})();