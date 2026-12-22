"""The configuration bar of a preview in Revisión: added to the preview page the portal serves to a
reviewer, never written into the report. What the reviewer saves goes to vista.py (drafts.save_view);
published reports have no bar and stay as the reviewer left them."""
from __future__ import annotations

import json

from . import arrastrar

CSS = """
#sofibot-barra{position:fixed;top:0;right:0;bottom:0;width:320px;z-index:1000;background:#fff;border-left:1px solid #dfe5ee;
  box-shadow:-8px 0 24px rgba(28,39,72,.12);font:14px/1.45 Roboto,Arial,sans-serif;color:#26314d;display:flex;flex-direction:column}
#sofibot-barra[data-closed]{transform:translateX(100%)}
#sofibot-barra header{padding:14px 16px;border-bottom:1px solid #dfe5ee;background:#f5f7fa}
#sofibot-barra header{display:flex;gap:10px;align-items:flex-start}
#sofibot-barra .plegar{flex:none;width:30px;height:30px;border:1px solid #c5cedc;border-radius:6px;background:#fff;color:#2C3968;
  font:700 16px/1 Roboto,Arial,sans-serif;cursor:pointer}#sofibot-barra .plegar:hover{background:#eef2f8}
#sofibot-barra header b{display:block;font-size:15px;color:#1d2748}#sofibot-barra header p{margin:4px 0 0;font-size:12px;color:#5c6880}
#sofibot-barra .body{overflow:auto;padding:6px 16px 16px;flex:1}
#sofibot-barra h3{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#5c6880;margin:16px 0 6px}
#sofibot-barra .item{border:1px solid #e0e5ee;border-radius:8px;padding:8px 10px;margin:6px 0}
#sofibot-barra .item-head{display:flex;justify-content:space-between;align-items:flex-start;gap:6px;margin-bottom:6px}
#sofibot-barra .item-head b{font-weight:600;color:#1d2748;font-size:13px}
#sofibot-barra .item-head .row{margin:0;flex:none}
#sofibot-barra label{display:flex;align-items:center;gap:6px;margin:4px 0;font-size:13px}
#sofibot-barra select{font:inherit;padding:2px 4px;border:1px solid #c5cedc;border-radius:5px;max-width:170px}
#sofibot-barra .row{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:4px 0;font-size:13px}
#sofibot-barra .row button{width:28px;height:26px;padding:0;border:1px solid #c5cedc;border-radius:5px;background:#fff;cursor:pointer}
#sofibot-barra footer{border-top:1px solid #dfe5ee;padding:12px 16px;display:flex;flex-direction:column;gap:6px}
#sofibot-barra footer button{font:inherit;font-weight:500;padding:8px;border-radius:6px;border:1px solid #c5cedc;background:#fff;cursor:pointer}
#sofibot-barra footer button.primary{background:#2C3968;border-color:#2C3968;color:#fff}
#sofibot-barra .said{font-size:12px;color:#5c6880;min-height:16px}
#sofibot-barra-abrir{position:fixed;top:90px;right:0;z-index:999;writing-mode:vertical-rl;padding:12px 6px;border:0;border-radius:8px 0 0 8px;
  background:#D16B1B;color:#fff;font:600 13px Roboto,Arial,sans-serif;cursor:pointer}
body.sofibot-con-barra{margin-right:320px}
@media print{#sofibot-barra,#sofibot-barra-abrir{display:none}body.sofibot-con-barra{margin-right:0}}
"""

JS = r"""drawn.then(()=>{  // after the charts are drawn (html.py), so their types are known
const setup=JSON.parse(document.getElementById('sofibot-barra-datos').textContent);
const may=option=>(setup.permitido||{})[option]!==false;  // what an administrator lets reviewers change
const v=view();  // the view the page applies (html.py), replaced by the saved one
Object.keys(v).forEach(k=>delete v[k]);Object.assign(v,JSON.parse(JSON.stringify(setup.vista||{})));
const bar=document.createElement('aside');bar.id='sofibot-barra';bar.setAttribute('aria-label','Configuración del informe');
const open=document.createElement('button');open.id='sofibot-barra-abrir';open.type='button';open.textContent='« Configurar';open.title='Mostrar la barra de configuración';open.hidden=true;
document.body.append(bar,open);document.body.classList.add('sofibot-con-barra');
const el=(tag,attrs={},...children)=>{const node=document.createElement(tag);Object.entries(attrs).forEach(([k,val])=>{
  if(k==='on')Object.entries(val).forEach(([e,f])=>node.addEventListener(e,f));else if(k in node)node[k]=val;else node.setAttribute(k,val);});
  node.append(...children);return node;};
const chart=id=>{v.graficas=v.graficas||{};return v.graficas[id]=v.graficas[id]||{};};
const redraw=()=>{applyView();document.querySelectorAll('.chart').forEach(c=>{if(c.data)Plotly.Plots.resize(c);});said.textContent='Cambios sin guardar.';};
const said=el('p',{className:'said',role:'status'});
const body=el('div',{className:'body'});
const titleOf=node=>(node.closest('.panel')?.querySelector('h2')?.textContent||node.id).trim();
// Cards (charts, tables, summaries), in the order they are on the page
const cardsBox=el('div');body.append(cardsBox);
const idOf=card=>card.id||card.querySelector('.chart')?.id;
const ordered=()=>[...document.querySelectorAll('.grid > .panel')].filter(idOf)
  .sort((a,b)=>(Number(a.style.order)||0)-(Number(b.style.order)||0));
const move=(card,delta)=>()=>{const list=ordered().map(idOf),i=list.indexOf(idOf(card)),j=i+delta;
  if(j<0||j>=list.length)return;[list[i],list[j]]=[list[j],list[i]];v.orden=list;redraw();build();};
const widthSelect=(current,set)=>{const s=el('select',{on:{change:e=>{set(e.target.value);redraw();}}},
  ...[['third','Un tercio'],['half','La mitad'],['two_thirds','Dos tercios'],['full','Ancho entero']].map(([value,text])=>el('option',{value},text)));
  s.value=current;return s;};
function build(){
  cardsBox.replaceChildren();
  const cards=ordered();
  if(cards.length)cardsBox.append(el('h3',{},'Tarjetas, en su orden'));
  if(cards.length&&(may('orden')||may('tamano')))cardsBox.append(el('p',{className:'said'},'También en la página: '+
    [may('orden')?'arrastra ⠿ para mover una tarjeta':'',may('tamano')?'arrastra sus bordes para cambiar su tamaño':''].filter(Boolean).join(' y ')+'.'));
  cards.forEach((card,position)=>{
    const node=card.querySelector('.chart');const parts=[];
    const arrows=may('orden')?el('span',{className:'row'},
      el('button',{type:'button',title:'Subir',disabled:position===0,on:{click:move(card,-1)}},'↑'),
      el('button',{type:'button',title:'Bajar',disabled:position===cards.length-1,on:{click:move(card,1)}},'↓')):'';
    if(node){const c=chart(node.id);
      const current=(node.data?.[0]?.type==='scatter')?'line':(node.data?.[0]?.orientation==='h'?'hbar':'bar');
      const type=el('select',{on:{change:e=>{c.tipo=e.target.value;redraw();}}},
        ...[['bar','Barras verticales'],['hbar','Barras horizontales'],['line','Líneas']].map(([value,text])=>el('option',{value},text)));
      type.value=c.tipo||current;
      const step=(key,delta,low,high,start)=>()=>{const base=c[key]||start();c[key]=Math.max(low,Math.min(high,base+delta));redraw();};
      const height=()=>Math.round(node.getBoundingClientRect().height)||380;
      const labels=()=>Number(node.dataset.labelWidth)||Math.max(6,...((node.data?.[0]?.orientation==='h'?node.data[0].y:node.data?.[0]?.x)||[]).map(x=>String(x).length));
      // Bars and lines can change into each other; donuts, dials, treemaps and combined charts keep their type
      const simple=(node.data||[]).every(t=>t.type==='bar'||(t.type==='scatter'&&!t.fill&&!t.yaxis));
      const axes=categories(node).labels.length>0;
      if(may('tipo')&&simple)parts.push(el('label',{},'Tipo ',type));
      if(may('ver'))parts.push(el('label',{},el('input',{type:'checkbox',checked:!c.oculta,on:{change:e=>{c.oculta=!e.target.checked;redraw();}}}),'Se ve'));
      if(may('tamano')){
        const rows=el('select',{on:{change:e=>{c.filas=Number(e.target.value);delete c.alto;redraw();}}},
          el('option',{value:'1'},'Una fila'),el('option',{value:'2'},'Dos filas'));
        rows.value=String(c.filas||card.dataset.rowsFromCode||1);
        parts.push(el('label',{},'Ancho ',widthSelect(c.ancho||widthOf(card),w=>{c.ancho=w;})),el('label',{},'Alto ',rows),
          el('div',{className:'row'},'Ajustar alto ',el('button',{type:'button',title:'Más baja',on:{click:step('alto',-80,200,1600,height)}},'−'),
            el('button',{type:'button',title:'Más alta',on:{click:step('alto',80,200,1600,height)}},'+')));}
      if(may('etiquetas')&&axes)parts.push(el('div',{className:'row'},'Etiquetas ',el('button',{type:'button',title:'Más estrechas',on:{click:step('etiquetas',-6,6,200,labels)}},'⇤'),
          el('button',{type:'button',title:'Más anchas',on:{click:step('etiquetas',6,6,200,labels)}},'⇥')));
    }else{v.tablas=v.tablas||{};const t=v.tablas[card.id]=v.tablas[card.id]||{};
      if(may('ver'))parts.push(el('label',{},el('input',{type:'checkbox',checked:!t.oculta,on:{change:e=>{t.oculta=!e.target.checked;redraw();}}}),'Se ve'));
      if(may('tamano'))parts.push(el('label',{},'Ancho ',widthSelect(t.ancho||widthOf(card),w=>{t.ancho=w;})));}
    if(parts.length||arrows)cardsBox.append(el('div',{className:'item'},
      el('div',{className:'item-head'},el('b',{},`${position+1}. `+(card.querySelector('h2')?.textContent||idOf(card)).trim()),arrows),...parts));
  });
}
applyView();  // the saved view first, so the controls show it
build();
// The cards on the page itself: drag to move them, their edges to change their size (arrastrar.py)
sofibotDrag({canMove:may('orden'),canSize:may('tamano'),rows:card=>!!card.querySelector('.chart'),
  onOrder:ids=>{v.orden=ids;redraw();build();},
  onWidth:(card,width)=>{const id=idOf(card);if(card.querySelector('.chart'))chart(id).ancho=width;
    else{v.tablas=v.tablas||{};(v.tablas[id]=v.tablas[id]||{}).ancho=width;}redraw();build();},
  onRows:(card,rows)=>{const c=chart(idOf(card));c.filas=rows;delete c.alto;redraw();build();}});
if(may('ver')&&document.querySelector('.kpis')){v.indicadores=v.indicadores||{};
  body.append(el('h3',{},'Indicadores'),el('div',{className:'item'},el('label',{},
    el('input',{type:'checkbox',checked:!v.indicadores.oculta,on:{change:e=>{v.indicadores.oculta=!e.target.checked;redraw();}}}),'Se ven los indicadores')));}
// Filters: their starting values
const filters={};document.querySelectorAll('[data-filter]').forEach(s=>(filters[s.dataset.filter]=filters[s.dataset.filter]||[]).push(s));
if(!may('filtros'))Object.keys(filters).forEach(k=>delete filters[k]);
if(Object.keys(filters).length)body.append(el('h3',{},'Filtros al abrir'),el('p',{className:'said'},'Elige los valores en los filtros del informe y guarda: será como se abra.'));
Object.entries(filters).forEach(([n,selects])=>selects.forEach(s=>s.addEventListener('change',()=>{
  v.filtros=v.filtros||{};v.filtros[n]=selects.map(x=>x.value);said.textContent='Cambios sin guardar.';})));
// Save
const save=el('button',{type:'button',className:'primary',on:{click:async()=>{save.disabled=true;said.textContent='Guardando…';
  try{const answer=await fetch(setup.guardar,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':setup.csrf},
      body:JSON.stringify(v),credentials:'same-origin'});
    const result=await answer.json().catch(()=>({}));
    said.textContent=answer.ok?'Guardado. Se aplicará al publicar.':(result.error||'No se ha guardado.');}
  catch(e){said.textContent='No se ha guardado: comprueba la conexión.';}save.disabled=false;}}},'Guardar para publicar');
const reset=el('button',{type:'button',on:{click:()=>{Object.keys(v).forEach(k=>delete v[k]);
  document.querySelectorAll('[data-filter]').forEach(s=>{s.value=s.dataset.all??'';});
  document.querySelectorAll('.chart').forEach(c=>{c.style.height='';delete c.dataset.labelWidth;});
  location.reload();}}},'Volver a como lo dejó el código');
const close=el('button',{type:'button',className:'plegar',title:'Ocultar la barra',
  'aria-label':'Ocultar la barra',on:{click:()=>{bar.dataset.closed='';open.hidden=false;document.body.classList.remove('sofibot-con-barra');
  document.querySelectorAll('.chart').forEach(c=>{if(c.data)Plotly.Plots.resize(c);});}}},'»');
open.addEventListener('click',()=>{delete bar.dataset.closed;open.hidden=true;document.body.classList.add('sofibot-con-barra');
  document.querySelectorAll('.chart').forEach(c=>{if(c.data)Plotly.Plots.resize(c);});});
bar.append(el('header',{},close,el('div',{},el('b',{},'Configurar el informe'),el('p',{},'Solo en Revisión. Lo que guardes se aplica al publicar; el informe publicado no tiene esta barra.'))),
  body,el('footer',{},said,save,reset));
if(!body.querySelector('.item'))body.append(el('p',{className:'said'},'Un administrador no permite cambiar nada de la vista (Informes → Estilo → Quién puede qué).'));
applyView();
});"""


def inject(page: str, saved: dict, save_url: str, csrf: str, allowed: dict[str, bool] | None = None) -> str:
    """The preview page with the bar, for a reviewer. Only the portal's copy changes, never the file.
    allowed: the options an administrator lets reviewers change (plantillas.bar_options)."""
    data = json.dumps({"vista": saved, "guardar": save_url, "csrf": csrf, "permitido": allowed or {}},
                      ensure_ascii=False).replace("</", "<\\/")
    addition = (f'<style>{CSS}{arrastrar.CSS}</style><script type="application/json" id="sofibot-barra-datos">{data}</script>'
                f'<script>{arrastrar.JS}{JS}</script>')
    position = page.rfind("</body>")
    if position < 0 or 'id="sofibot-vista"' not in page:
        return page  # not a page made by html.Report (or an older one): no bar
    return page[:position] + addition + page[position:]

