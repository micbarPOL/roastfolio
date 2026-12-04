(() => {
  const plans = {
    balanced: {name:'Balanced plan', total:'2,140,000', confidence:'84%', age:65, monthly:2200, spending:8000, color:'#45d4a0'},
    catchup: {name:'Catch-up at 50', total:'2,680,000', confidence:'91%', age:65, monthly:3200, spending:8000, color:'#b6ef67'},
    early: {name:'Retire at 60', total:'1,720,000', confidence:'68%', age:60, monthly:2200, spending:9000, color:'#f2bd61'},
  };
  const canvas = document.getElementById('retirement-chart');
  const context = canvas.getContext('2d');
  const chart = {range:'ALL', zoom:100, pan:0};
  const money = value => new Intl.NumberFormat('en-GB').format(value);

  function drawChart() {
    const ratio = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    canvas.width = Math.round(rect.width * ratio);
    canvas.height = Math.round(rect.height * ratio);
    context.setTransform(ratio,0,0,ratio,0,0);
    context.clearRect(0,0,rect.width,rect.height);
    const left=48, right=rect.width-16, top=18, bottom=rect.height-32;
    const historyYears = chart.range === '1Y' ? 1 : chart.range === '3Y' ? 3 : chart.range === '5Y' ? 5 : chart.range === '10Y' ? 10 : 25;
    const yearStart = chart.range === 'ALL' ? 2024 : 2026 - historyYears;
    const yearEnd = chart.range === 'ALL' ? 2049 : 2026;
    const years = yearEnd - yearStart;
    const scale = Number(document.getElementById('retirement-chart-scale-mode').value === 'Log' ? 1.22 : 1);
    const zoom = chart.zoom / 100;
    const max = 3000000 * scale * zoom;
    const y = value => bottom - value/max*(bottom-top) + chart.pan;
    const x = year => left + (year-yearStart)/years*(right-left);
    context.font='10px system-ui, sans-serif'; context.textAlign='right'; context.fillStyle='#84918e';
    for(let i=0;i<=4;i++) { const value=max*i/4, py=y(value); context.strokeStyle='#34433b'; context.beginPath(); context.moveTo(left,py); context.lineTo(right,py); context.stroke(); context.fillText(`${(value/1000000).toFixed(1)}m`,left-8,py+3); }
    const actual=Array.from({length:11},(_,i)=>{const year=2016+i;return{year,value:150000+i*33300+Math.sin(i*.65)*17000};}).filter(point=>point.year>=yearStart&&point.year<=2026).map(point=>({x:x(point.year),v:point.value}));
    const future=Array.from({length:24},(_,i)=>{const year=2026+i;const progress=i/23;const baseline=482600*Math.pow(1.065,i);return{year,v:baseline,low:baseline*(.78-progress*.08),high:baseline*(1.22+progress*.18)};}).filter(point=>point.year>=yearStart&&point.year<=yearEnd);
    if(future.length){context.beginPath();future.forEach((point,index)=>{index?context.lineTo(x(point.year),y(point.high)):context.moveTo(x(point.year),y(point.high));});for(let i=future.length-1;i>=0;i--)context.lineTo(x(future[i].year),y(future[i].low));context.closePath();context.fillStyle='rgba(69,212,160,.12)';context.fill();}
    const line=(points,color,width,dash=[])=>{if(!points.length)return;context.beginPath();points.forEach((point,i)=>i?context.lineTo(point.x,y(point.v)):context.moveTo(point.x,y(point.v)));context.strokeStyle=color;context.lineWidth=width;context.setLineDash(dash);context.stroke();context.setLineDash([]);};
    line(actual,'#a8c4d2',2);line(future.map(point=>({x:x(point.year),v:point.v})),plans[document.querySelector('.plan-chip.selected').dataset.plan].color,2.5,[6,4]);
    const retireX=x(Math.max(yearStart,Math.min(yearEnd, plans[document.querySelector('.plan-chip.selected').dataset.plan].age===60?2044:2049)));
    context.strokeStyle='#e7bb67';context.setLineDash([4,4]);context.beginPath();context.moveTo(retireX,top);context.lineTo(retireX,bottom);context.stroke();context.setLineDash([]);
    context.textAlign='left';context.fillStyle='#84918e';
    for(let i=0;i<=4;i++)context.fillText(String(yearStart+Math.round(years*i/4)),left+(right-left)*i/4,bottom+20);
  }

  function selectPlan(key) {
    const plan=plans[key]; if(!plan)return;
    document.querySelectorAll('.plan-chip').forEach(button=>button.classList.toggle('selected',button.dataset.plan===key));
    document.getElementById('retirement-plan-title').childNodes[0].textContent=plan.name+' ';
    document.getElementById('hero-total').textContent=plan.total;
    document.getElementById('hero-confidence').textContent=plan.confidence;
    document.getElementById('retirement-retirement-age').value=plan.age;
    document.getElementById('retirement-monthly-investment').value=plan.monthly;
    document.getElementById('retirement-monthly-spending').value=plan.spending;
    document.getElementById('retirement-summary-transition').textContent=plan.total+' PLN';
    document.getElementById('retirement-summary-spending').textContent=money(plan.spending)+' PLN';
    document.getElementById('retirement-chart-badge').textContent=key==='balanced'?'Live preview':'Scenario preview';
    document.getElementById('retirement-plan-status-copy').textContent=key==='balanced'?'Sample plan · Changes not saved':'Scenario preview · Not saved';
    drawChart();
  }

  document.querySelectorAll('.plan-chip').forEach(button=>button.addEventListener('click',()=>selectPlan(button.dataset.plan)));
  document.querySelectorAll('[data-range]').forEach(button=>button.addEventListener('click',()=>{
    chart.range=button.dataset.range;
    document.querySelectorAll('[data-range]').forEach(item=>item.classList.toggle('active',item===button));
    drawChart();
  }));
  document.getElementById('retirement-chart-scale-mode').addEventListener('change',drawChart);
  document.getElementById('retirement-chart-y-zoom').addEventListener('input',event=>{chart.zoom=Number(event.target.value);document.getElementById('retirement-chart-y-zoom-value').value=`${chart.zoom}%`;drawChart();});
  document.getElementById('retirement-chart-y-pan').addEventListener('input',event=>{chart.pan=(Number(event.target.value)-50)*1.5;document.getElementById('retirement-chart-y-pan-value').value=`${event.target.value}%`;drawChart();});
  document.getElementById('retirement-rerun-btn').addEventListener('click',()=>{document.getElementById('retirement-chart-badge').textContent='Updated preview';document.getElementById('retirement-plan-status-copy').textContent='Preview recalculated · Sample assumptions';});
  document.getElementById('retirement-save-btn').addEventListener('click',()=>{document.getElementById('retirement-plan-status-copy').textContent='Sample only · No plan was saved';});
  document.getElementById('retirement-delete-btn').addEventListener('click',()=>{document.getElementById('retirement-plan-status-copy').textContent='Sample only · No plan was deleted';});
  document.getElementById('retirement-create-btn').addEventListener('click',()=>{document.getElementById('retirement-plan-status-copy').textContent='New scenario preview · No plan was created';});
  document.getElementById('retirement-form').addEventListener('input',()=>{document.getElementById('retirement-plan-status-copy').textContent='Unsaved sample changes';document.getElementById('retirement-chart-badge').textContent='Needs preview';});
  document.querySelector('[data-field="theme-switch"]').addEventListener('click',()=>{document.documentElement.dataset.theme=document.documentElement.dataset.theme==='dark'?'light':'dark';drawChart();});
  new ResizeObserver(drawChart).observe(canvas);
  drawChart();
})();