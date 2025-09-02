// 互動概覽頁面
(function(){
  const ENG_URL = '/server-insight/api/engagement';
  const HEAT_URL = '/server-insight/api/heatmap';
  const REFRESH_MS = 60000; // 1 分鐘

  let hourlyChart = null;
  let heatmapChart = null;

  function $(s){return document.querySelector(s);}  
  async function fetchJSON(u){try{const r=await fetch(u,{cache:'no-store'});return await r.json();}catch(e){return {status:'error',message:e.message};}}

  function renderSummary(data){
    const box = $('#eng-summary');
    if(!box) return;
    if(!data || data.status!=='ok') { box.innerHTML = '<span class="text-danger">無資料</span>'; return; }
    const items = [
      {label:'成員', value:data.member_count},
      {label:'線上', value:`${data.online_members} (${Math.round(data.online_members/Math.max(data.member_count,1)*100)}%)`},
      {label:'近60分鐘訊息', value:data.messages_last_60m},
      {label:'24h 平均/小時', value:data.avg_per_hour_24h},
      {label:'語音頻道數', value:data.voice_participants}
    ];
    box.innerHTML = '';
    items.forEach(it=>{
      const div = document.createElement('div');
      div.className='d-flex justify-content-between mb-1';
      div.innerHTML = `<span class="text-muted">${it.label}</span><span class="fw-semibold">${it.value}</span>`;
      box.appendChild(div);
    });
    box.appendChild(Object.assign(document.createElement('div'),{className:'text-muted small mt-2',textContent:'更新：'+ new Date(data.generated_at).toLocaleTimeString()}));
  }

  function buildHourlyChart(metrics){
    const ctx = document.getElementById('engMsgHourlyChart');
    if(!ctx) return;
    const hours = metrics.last24Hours.map(r=>r.hourLabel);
    const values = metrics.last24Hours.map(r=>r.count);
    if(hourlyChart) hourlyChart.destroy();
    hourlyChart = new Chart(ctx.getContext('2d'),{
      type:'bar',
      data:{labels:hours,datasets:[{label:'訊息數',data:values,backgroundColor:'#4e79ff'}]},
      options:{
        responsive:true,
        scales:{
          x:{ticks:{color:'#ccc'}},
          y:{beginAtZero:true,ticks:{color:'#ccc'}}
        },
        plugins:{legend:{display:false}}
      }
    });
  }

  function buildHeatmap(matrix){
    const ctx = document.getElementById('engHeatmap');
    if(!ctx) return;
    const wdLabels = ['一','二','三','四','五','六','日'];
    const hours = [...Array(24).keys()].map(h=>h+'');
    // flatten for a simple pseudo-heatmap using stacked bar per weekday
    // (簡化：每個 weekday 一組 24 堆疊 colored segments)
    const datasets = [];
    const colorBase = (h)=> `hsl(${(h/24*240)|0},70%,55%)`;
    for(let h=0; h<24; h++){
      const data = [];
      for(let d=0; d<7; d++) data.push(matrix[d]?.[h]||0);
      datasets.push({
        label: hours[h],
        data,
        stack:'heat',
        backgroundColor: colorBase(h),
        borderWidth:0
      });
    }
    if(heatmapChart) heatmapChart.destroy();
    heatmapChart = new Chart(ctx.getContext('2d'), {
      type:'bar',
      data:{labels:wdLabels,datasets},
      options:{
        responsive:true,
        interaction:{mode:'index',intersect:false},
        plugins:{legend:{display:false}},
        scales:{x:{stacked:true,ticks:{color:'#ccc'}},y:{stacked:true,display:false}}
      }
    });
  }

  function deriveHourlyFromBundle(bundle){
    // Use message_metrics_meta not enough details -> fallback reconstruct from message_metrics cache if needed.
    // For simplicity: approximate last24 hours counts from message_metrics by_hour keys.
    const raw = bundle.message_metrics_meta_raw; // may not exist
    if(raw && raw.by_hour){
      const keys = Object.keys(raw.by_hour).sort().slice(-24);
      return keys.map(k=>({hourLabel:k.slice(11),count:raw.by_hour[k]}));
    }
    // placeholder empty
    const now = new Date();
    const out = [];
    for(let i=23;i>=0;i--){
      const d = new Date(now.getTime()-i*3600*1000);
      const label = d.getHours().toString().padStart(2,'0');
      out.push({hourLabel:label,count:0});
    }
    return out;
  }

  async function loadAll(){
    const [eng, heat] = await Promise.all([
      fetchJSON(ENG_URL), fetchJSON(HEAT_URL)
    ]);
    renderSummary(eng);
    if(heat.status==='ok' && heat.matrix){buildHeatmap(heat.matrix);}    
    // hourly chart: we don't have per-hour in engagement endpoint; optionally fetch bundle
    const bundle = await fetchJSON('/server-insight/api/realtime');
    let hourly = [];
    if(bundle.status==='ok' && bundle.guild_summary){
      hourly = (bundle.message_metrics_meta && bundle.message_metrics_meta.hour_points)
        ? deriveHourlyFromBundle(bundle)
        : deriveHourlyFromBundle({});
    }
    buildHourlyChart({last24Hours:hourly});
  }

  function init(){
    loadAll();
    setInterval(loadAll, REFRESH_MS);
  }
  document.addEventListener('DOMContentLoaded', ()=>{
    if(document.getElementById('eng-summary')) init();
  });
})();
