import json
from pathlib import Path

root = Path(__file__).parents[1]
days = json.loads((root / "results/week.json").read_text("utf8"))
out = root.parents[1] / "docs/v3"
out.mkdir(parents=True, exist_ok=True)
(out / "week.html").write_text(
    """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>Evolve · 七天回放</title>
<style>*{box-sizing:border-box}body{font:16px/1.7 system-ui;color:#213932;margin:0 auto;max-width:730px;padding:5vh 5vw}header,nav,.day{display:flex;justify-content:space-between;align-items:center}header b{font:italic bold 30px Georgia}small{color:#526c63}h1{font-size:26px;margin:28px 0 6px}blockquote{margin:24px 0;padding:19px 22px;border-left:3px solid #ce9254;background:#f9f7f2}button{cursor:pointer;background:white;color:inherit;border:1px solid #d5ded7;border-radius:18px;padding:10px 14px}button.active,#next{background:#22473b;color:white}button:disabled{opacity:.5}.day{border-bottom:1px solid #e1eae7;padding:10px 0;gap:8px}.day b{flex:1}nav{gap:4px;margin:24px 0}#dates button{flex:1;padding:9px 2px}section{min-height:100px}p{margin:4px 0}</style>
<header><b>Evolve.</b><small>模拟回放 · 力量计划</small></header><nav id="dates"></nav><main></main><nav><button id="prev">前一天</button><button id="next">推进一天 →</button></nav>
<small>本地 PostgreSQL 服务实测快照 · 合成账号 · 切换日期不会修改个人数据</small>
<script>const data="""
    + json.dumps(days, ensure_ascii=False)
    + """;let i=0;function draw(n){i=Math.max(0,Math.min(6,n));let d=data[i];document.querySelector('#dates').innerHTML=data.map((x,j)=>'<button class="'+(j===i?'active':'')+'" onclick="draw('+j+')">'+x.date.slice(5).replace('-','/')+'</button>').join('');document.querySelector('main').innerHTML='<h1>'+d.title+'</h1><blockquote>'+d.text+'</blockquote><section><b>'+(['记录已确认','超额表现先作随记，待核对组次','已确认明天精简','记录实际训练','已确认延期到明天','恢复训练，维持总计划','下次训练建议待确认'][i])+'</b><p>'+(d.week[1].reason||d.week[0].reason||'总计划保持不变。')+'</p></section>'+d.week.map((x,j)=>'<div class="day"><small>'+(j===0?'今天':j===1?'明天':x.date.slice(5))+'</small><b>'+x.theme+'</b><small>'+(x.done?'已记录 · ':x.adjusted?'已调整 · ':'')+(x.original!==x.minutes?x.original+' → ':'')+x.minutes+(x.estimate!==x.minutes?' → 建议 '+x.estimate:'')+' 分</small></div>').join('');document.querySelector('#prev').disabled=i===0;document.querySelector('#next').textContent=i===6?'重新回放':'推进一天 →'}document.querySelector('#next').onclick=()=>draw((i+1)%7);document.querySelector('#prev').onclick=()=>draw(i-1);document.onkeydown=e=>{if(e.key==='ArrowRight')draw(i+1);if(e.key==='ArrowLeft')draw(i-1)};draw(0)</script></html>""",
    "utf8",
)
