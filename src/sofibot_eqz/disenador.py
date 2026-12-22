"""The template editor: the settings, the cards and the Markdown guide on the left, and on the right a live
preview with invented data that changes as they do (estilo.py builds it with plantillas.build_sample from
the unsaved settings, in the template's .borrador folder). On the preview, cards are dragged and resized
(arrastrar.py) and a click on the header, a chart, a card or the page picks its colours. Form, block and
preview are three views of the same settings (ajustes.py): the server reads them back and answers with the
block, so they never say different things. Nothing of it is in a report: only the portal's copy of the
sample page gets the editing script (inject).
"""
from __future__ import annotations

from html import escape
import json

from . import ajustes, arrastrar, marca

PAGE_NAMES = {"pagina": "Fondo de la página", "tarjeta": "Fondo de las tarjetas", "texto": "Texto"}
COLOUR_NAMES = ("Principal (barra, cabecera y tablas)", "Segundo", "Tercero", "Cuarto")

CSS = """
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{font:14px/1.45 Roboto,Arial,sans-serif;color:#26314d;background:#e9edf3;display:grid;grid-template-columns:400px minmax(0,1fr)}
aside{display:flex;flex-direction:column;min-height:0;height:100vh;background:#fff;border-right:1px solid #dfe5ee}
aside>header{padding:14px 18px 10px;background:#2C3968;color:#fff}
aside>header a{color:#cfd7ea;font-size:13px;text-decoration:none}aside>header a:hover{color:#fff}
aside>header h1{font-size:18px;margin:6px 0 2px;line-height:1.25}aside>header p{margin:0;font-size:12px;color:#cfd7ea}
nav.pestanas{display:flex;border-bottom:1px solid #dfe5ee;background:#f5f7fa}
nav.pestanas button{flex:1;font:inherit;font-weight:500;padding:10px 4px;border:0;border-bottom:3px solid transparent;background:none;
  color:#5c6880;cursor:pointer}nav.pestanas button[aria-selected=true]{color:#2C3968;border-bottom-color:#D16B1B}
nav.pestanas .marca{display:inline-block;min-width:18px;padding:0 5px;border-radius:9px;background:#c0392b;color:#fff;font-size:11px;margin-left:4px}
form#marca{display:flex;flex-direction:column;min-height:0;flex:1}
.pestana{overflow:auto;padding:12px 18px 18px;flex:1;min-height:0}
.pestana h2{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#5c6880;margin:16px 0 6px}
.pestana label{display:block;margin:8px 0;font-size:13px}
.pestana input[type=text],.pestana select,.pestana textarea{display:block;width:100%;margin-top:3px;font:inherit;padding:6px 8px;border:1px solid #c5cedc;border-radius:6px}
.pestana label.color{display:flex;align-items:center;gap:8px;margin:5px 0}
.pestana input[type=color]{width:42px;height:28px;padding:0;border:1px solid #c5cedc;border-radius:5px;background:#fff;flex:none}
.pestana fieldset{border:1px solid #e0e5ee;border-radius:8px;padding:6px 10px;margin:10px 0}.pestana legend{font-size:12px;color:#5c6880;padding:0 4px}
.pestana fieldset label{display:flex;gap:6px;align-items:center;margin:4px 0}
.meta{font-size:12px;color:#5c6880}
.tarjeta{border:1px solid #e0e5ee;border-radius:8px;padding:8px 10px;margin:8px 0;background:#fff}
.tarjeta.resaltada{border-color:#D16B1B;box-shadow:0 0 0 2px rgba(209,107,27,.25)}
.tarjeta .cab{display:flex;gap:6px;align-items:center}.tarjeta .cab b{flex:none;width:22px;color:#D16B1B}
.tarjeta .cab select{flex:1;margin:0}.tarjeta .fila{display:flex;gap:6px;margin-top:6px}.tarjeta .fila select{margin:0}
.tarjeta input[type=text]{margin-top:6px}
.mini{width:28px;height:28px;padding:0;border:1px solid #c5cedc;border-radius:5px;background:#fff;cursor:pointer;flex:none;font:inherit}
.mini:disabled{opacity:.35;cursor:default}
.anadir{display:flex;gap:6px;margin-top:10px}.anadir select{margin:0}
button.boton{font:inherit;font-weight:500;padding:8px 12px;border-radius:6px;border:1px solid #c5cedc;background:#fff;cursor:pointer;color:#26314d}
button.boton:hover{background:#eef2f8}button.principal{background:#2C3968;border-color:#2C3968;color:#fff}button.principal:hover{background:#24305a}
textarea#guia{font:13px/1.5 Consolas,'Cascadia Mono',monospace;min-height:420px;resize:vertical}
.avisos{margin:8px 0;padding:0;list-style:none}.avisos li{padding:6px 8px;border-radius:6px;margin:4px 0;font-size:12px}
.avisos li.error{background:#fdecea;color:#8a1f11}.avisos li.aviso{background:#fff4e0;color:#7a4b00}
.herramientas{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.herramientas label.boton{display:inline-block;margin:0}
footer.acciones{border-top:1px solid #dfe5ee;padding:10px 18px;display:flex;flex-wrap:wrap;gap:6px;background:#f5f7fa}
.resultado{width:100%;font-size:12px;margin:0 0 4px}.resultado.mal{color:#8a1f11}.resultado.bien{color:#1d6b35}
ul.historial{list-style:none;padding:0}ul.historial li{border-bottom:1px solid #eef1f6;padding:8px 0}
ul.historial form{margin-top:4px}
main{position:relative;min-width:0;height:100vh;display:flex;flex-direction:column}
.barra-vista{display:flex;gap:10px;align-items:center;padding:8px 16px;background:#f5f7fa;border-bottom:1px solid #dfe5ee;font-size:13px}
.barra-vista .estado{margin-left:auto;color:#5c6880}.barra-vista .estado.mal{color:#8a1f11}
.lienzo{flex:1;min-height:0;overflow:hidden;position:relative}
.lienzo iframe{border:0;transform-origin:0 0;background:#fff;position:absolute;top:0;left:0}
@media (max-width:900px){body{display:block}aside{height:auto}main{height:80vh}}
"""

SCRIPT = r"""(()=>{
const S=JSON.parse(document.getElementById('datos').textContent);
let st=S.ajustes,seq=0,timer=null,lastY=0,dirty=false;
const form=document.getElementById('marca'),guide=document.getElementById('guia'),frame=document.getElementById('vista');
const said=document.getElementById('estado'),notes=document.getElementById('avisos'),badge=document.getElementById('marca-avisos');
const copy=x=>JSON.parse(JSON.stringify(x));
// Tabs
const show=tab=>{document.querySelectorAll('nav.pestanas button').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.tab===tab)));
  document.querySelectorAll('.pestana').forEach(p=>{p.hidden=p.id!=='p-'+tab;});};
document.querySelectorAll('nav.pestanas button').forEach(b=>b.addEventListener('click',()=>show(b.dataset.tab)));
show(S.pestana||'ajustes');
// The preview, as wide as a screen and scaled to fit
const fit=()=>{const box=frame.parentElement,w=box.clientWidth,h=box.clientHeight,width=Math.max(1280,w),scale=Math.min(1,w/width);
  frame.style.width=width+'px';frame.style.height=(h/scale)+'px';frame.style.transform=`scale(${scale})`;};
addEventListener('resize',fit);fit();
// The form and the settings
const font=form.querySelector('select[name=letra]');
const typeFont=()=>{form.querySelector('.own-font').hidden=font.value!=='propia';};
const fromForm=()=>{st.empresa=form.empresa.value;st.logo=form.querySelector('[name=lugar]:checked')?.value||st.logo;st.letra=font.value;
  st.colores=[1,2,3,4].map(i=>form['color'+i].value.toUpperCase());['pagina','tarjeta','texto'].forEach(k=>{st.pagina[k]=form[k].value.toUpperCase();});};
const toForm=()=>{form.empresa.value=st.empresa;const place=form.querySelector(`[name=lugar][value="${st.logo}"]`);if(place)place.checked=true;
  font.value=st.letra;st.colores.forEach((c,i)=>{form['color'+(i+1)].value=c.toLowerCase();});
  ['pagina','tarjeta','texto'].forEach(k=>{form[k].value=st.pagina[k].toLowerCase();});typeFont();};
const layout=()=>{form.esquema.value=JSON.stringify({indicadores:st.indicadores,tarjetas:st.tarjetas});};
form.querySelectorAll('#p-ajustes input,#p-ajustes select').forEach(input=>{
  if(input.type==='file'||input.name==='plantilla')return;
  input.addEventListener(input.type==='text'?'input':'change',()=>{fromForm();later('form',input.type==='text'?700:150);});});
font.addEventListener('change',typeFont);typeFont();
// The cards
const el=(tag,attrs={},...children)=>{const node=document.createElement(tag);Object.entries(attrs).forEach(([k,v])=>{
  if(k==='on')Object.entries(v).forEach(([e,f])=>node.addEventListener(e,f));else if(k in node)node[k]=v;else node.setAttribute(k,v);});
  node.append(...children);return node;};
const options=(pairs,value)=>{const s=el('select');pairs.forEach(([v,t])=>s.append(el('option',{value:v},t)));s.value=value;return s;};
const changed=()=>{layout();cards();later('form',150);};
const startLayout=()=>{if(!st.tarjetas.length){st.tarjetas=copy(S.inicial.tarjetas);if(st.indicadores===null)st.indicadores=S.inicial.indicadores;}};
function cards(){
  const box=document.getElementById('tarjetas');box.replaceChildren();
  const kpis=options([['','Sin fijar (lo que diga la guía)'],...[0,1,2,3,4,5,6,7,8].map(n=>[String(n),String(n)])],st.indicadores===null?'':String(st.indicadores));
  kpis.addEventListener('change',()=>{st.indicadores=kpis.value===''?null:Number(kpis.value);changed();});
  box.append(el('label',{},'Indicadores arriba',kpis));
  if(!st.tarjetas.length)box.append(el('p',{className:'meta'},'Esta plantilla no fija las tarjetas: la vista previa muestra el cuadro de mando de ejemplo y la IA sigue lo que diga la guía. Añade una tarjeta o mueve una en la vista previa para fijarlas.'));
  st.tarjetas.forEach((card,i)=>{
    const type=options(Object.entries(S.tipos),card.tipo);
    type.addEventListener('change',()=>{card.tipo=type.value;if(!S.graficas.includes(card.tipo))card.filas=1;changed();});
    const width=options(Object.entries(S.anchos),card.ancho);width.addEventListener('change',()=>{card.ancho=width.value;changed();});
    const rows=options([['1','Una fila'],['2','Dos filas']],String(card.filas));rows.disabled=!S.graficas.includes(card.tipo);
    rows.addEventListener('change',()=>{card.filas=Number(rows.value);changed();});
    const purpose=el('input',{type:'text',value:card.para,maxLength:S.max_para,placeholder:'Para qué es (lo lee la IA): «el ranking de tiendas»'});
    purpose.addEventListener('change',()=>{card.para=purpose.value;changed();});
    const move=d=>()=>{const j=i+d;[st.tarjetas[i],st.tarjetas[j]]=[st.tarjetas[j],st.tarjetas[i]];changed();};
    box.append(el('div',{className:'tarjeta','data-i':String(i)},
      el('div',{className:'cab'},el('b',{},String(i+1)),type,
        el('button',{type:'button',className:'mini',title:'Subir',disabled:i===0,on:{click:move(-1)}},'↑'),
        el('button',{type:'button',className:'mini',title:'Bajar',disabled:i===st.tarjetas.length-1,on:{click:move(1)}},'↓'),
        el('button',{type:'button',className:'mini',title:'Quitar',on:{click:()=>{st.tarjetas.splice(i,1);changed();}}},'×')),
      el('div',{className:'fila'},width,rows),purpose));});
  const kind=options(Object.entries(S.tipos),'donut');
  box.append(el('div',{className:'anadir'},kind,el('button',{type:'button',className:'boton',on:{click:()=>{
    startLayout();st.tarjetas.push({tipo:kind.value,ancho:'third',filas:1,para:''});changed();
    requestAnimationFrame(()=>box.querySelector('.tarjeta:last-of-type input[type=text]')?.focus());}}},'Añadir tarjeta')));
  box.append(el('div',{className:'herramientas'},
    ...Object.entries(S.modelos).map(([name,model])=>el('button',{type:'button',className:'boton',on:{click:()=>{
      if(st.tarjetas.length&&!confirm('¿Sustituir las tarjetas por las de «'+name+'»?'))return;
      st.tarjetas=copy(model.tarjetas);st.indicadores=model.indicadores;changed();}}},'Empezar con «'+name+'»')),
    st.tarjetas.length||st.indicadores!==null?el('button',{type:'button',className:'boton',on:{click:()=>{
      if(!confirm('¿Quitar la distribución? La IA seguirá lo que diga la guía.'))return;st.tarjetas=[];st.indicadores=null;changed();}}},'No fijar la distribución'):''));
}
// The guide: its block is the same settings
const setBlock=block=>{const text=guide.value.replace(/\r\n/g,'\n');const found=text.match(/^\uFEFF?---\n[\s\S]*?\n---[ \t]*(\n|$)/);
  const body=found?text.slice(found[0].length).replace(/^\n+/,''):text;guide.value=block+'\n'+body;};
guide.addEventListener('input',()=>later('guia',900));
const notesOf=r=>{notes.replaceChildren(...(r.errores||[]).map(t=>el('li',{className:'error'},t)),...(r.avisos||[]).map(t=>el('li',{className:'aviso'},t)),
  ...(r.error?[el('li',{className:'error'},r.error)]:[]));const n=(r.errores||[]).length+(r.error?1:0);
  badge.textContent=n?String(n):'';badge.hidden=!n;};
const status=(text,bad)=>{said.textContent=text;said.classList.toggle('mal',!!bad);};
function later(origin,ms){dirty=true;clearTimeout(timer);timer=setTimeout(()=>sync(origin),ms);}
async function sync(origin){
  const n=++seq;status('Actualizando la vista previa…');
  const payload={guia:guide.value,ajustes:st,origen:origin,logo:form.logo.value,fichero_letra:form.fichero_letra.value,
    quitar_logo:!!form.querySelector('[name=quitar_logo]')?.checked};
  let r;
  try{r=await fetch(S.borrador,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':S.csrf},body:JSON.stringify(payload)})
    .then(x=>x.json());}catch(e){if(n===seq)status('No se ha podido actualizar la vista previa: comprueba la conexión.',true);return;}
  if(n!==seq)return;
  notesOf(r);
  if(r.error){status(r.error,true);return;}
  st=r.ajustes;layout();
  if(origin!=='guia')setBlock(r.bloque);
  if(origin!=='form')toForm();
  cards();
  frame.src=r.vista+'&y='+Math.round(lastY);
  status(r.errores&&r.errores.length?'La guía contradice los ajustes: mira la pestaña Markdown.':'Vista previa al día (sin guardar).',!!(r.errores&&r.errores.length));
}
// What is done on the preview
addEventListener('message',e=>{
  if(e.origin!==location.origin||e.source!==frame.contentWindow)return;const m=e.data||{};
  if(m.tipo==='scroll'){lastY=m.y;return;}
  if(m.tipo==='listo'){frame.contentWindow.postMessage({tipo:'ajustes',ajustes:st,nombres:S.nombres},location.origin);return;}
  if(m.tipo==='tarjeta'){show('tarjetas');const item=document.querySelector(`.tarjeta[data-i="${m.i}"]`);
    document.querySelectorAll('.tarjeta.resaltada').forEach(x=>x.classList.remove('resaltada'));
    if(item){item.classList.add('resaltada');item.scrollIntoView({block:'center',behavior:'smooth'});}return;}
  if(['orden','ancho','filas','quitar'].includes(m.tipo))startLayout();
  if(m.tipo==='orden')st.tarjetas=m.orden.map(i=>st.tarjetas[i]).filter(Boolean);
  else if(m.tipo==='ancho'&&st.tarjetas[m.i])st.tarjetas[m.i].ancho=m.ancho;
  else if(m.tipo==='filas'&&st.tarjetas[m.i])st.tarjetas[m.i].filas=m.filas;
  else if(m.tipo==='quitar')st.tarjetas.splice(m.i,1);
  else if(m.tipo==='color'&&/^#[0-9a-fA-F]{6}$/.test(m.valor||'')){
    if(/^color[1-4]$/.test(m.clave))st.colores[Number(m.clave.slice(5))-1]=m.valor.toUpperCase();
    else if(m.clave in st.pagina)st.pagina[m.clave]=m.valor.toUpperCase();else return;toForm();}
  else return;
  layout();cards();later('vista',60);});
// Files: logo, font and Markdown
const file=document.getElementById('fichero-logo'),fontFile=document.getElementById('fichero-letra');
file.addEventListener('change',()=>{const chosen=file.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{form.logo.value=reader.result;later('form',50);};reader.readAsDataURL(chosen);});
fontFile.addEventListener('change',()=>{const chosen=fontFile.files[0];if(!chosen)return;const reader=new FileReader();
  reader.onload=()=>{form.fichero_letra.value=reader.result;later('form',50);};reader.readAsDataURL(chosen);});
form.querySelector('[name=quitar_logo]')?.addEventListener('change',()=>later('form',50));
const importer=document.getElementById('importar-guia'),imported=document.getElementById('importada');
importer.addEventListener('change',()=>{const chosen=importer.files[0];if(!chosen)return;
  if(chosen.size>200000){imported.textContent='El fichero es demasiado grande para una guía de estilo.';return;}
  chosen.text().then(text=>{if(text.length>guide.maxLength){imported.textContent='La guía puede tener como mucho '+guide.maxLength+' caracteres.';return;}
    guide.value=text.replace(/\r\n/g,'\n');imported.textContent='Importado «'+chosen.name+'»: si empieza con un bloque de ajustes, ya están en el formulario y en la vista previa.';
    sync('guia');}).catch(()=>{imported.textContent='No se ha podido leer el fichero.';});importer.value='';});
document.getElementById('cargar-ejemplo').addEventListener('click',()=>{
  if(guide.value.trim()&&!confirm('¿Sustituir el texto de la guía por la guía de ejemplo de Datasofi? Los ajustes de arriba se quedan.'))return;
  const found=guide.value.replace(/\r\n/g,'\n').match(/^\uFEFF?---\n[\s\S]*?\n---[ \t]*(\n|$)/);
  guide.value=(found?found[0].replace(/\n?$/,'\n')+'\n':'')+document.getElementById('guia-ejemplo').value;sync('guia');});
// Leaving with unsaved changes
form.addEventListener('submit',()=>{dirty=false;layout();});
addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
layout();cards();sync('inicio');
})();"""

# In the sample page of the preview (inject): the cards move and resize, and a click picks colours
PREVIEW_CSS = """
.sb-quitar{top:6px;left:38px;width:26px;height:26px;border-radius:6px;border:1px solid #c0392b;background:#fff;color:#c0392b;
  font:700 16px/22px Roboto,Arial,sans-serif;cursor:pointer;padding:0}
#sb-colores{position:fixed;z-index:50;background:#fff;color:#26314d;border:1px solid #c5cedc;border-radius:10px;padding:10px 12px;
  box-shadow:0 10px 30px rgba(28,39,72,.25);font:13px Roboto,Arial,sans-serif;min-width:230px}
#sb-colores b{display:block;margin-bottom:6px}#sb-colores label{display:flex;align-items:center;gap:8px;margin:5px 0}
#sb-colores input{width:40px;height:26px;padding:0;border:1px solid #c5cedc;border-radius:5px}
#sb-colores button{float:right;border:0;background:none;font-size:16px;cursor:pointer;color:#5c6880}
"""

PREVIEW_JS = r"""drawn.then(()=>{
const post=m=>parent.postMessage(m,location.origin);
const y=Number(new URLSearchParams(location.search).get('y'))||0;if(y)requestAnimationFrame(()=>window.scrollTo(0,y));
let wait;addEventListener('scroll',()=>{clearTimeout(wait);wait=setTimeout(()=>post({tipo:'scroll',y:scrollY}),120);});
const number=card=>Number((card.id||card.querySelector('.chart')?.id||'x-1').split('-')[1]);
sofibotDrag({canMove:true,canSize:true,rows:card=>!!card.querySelector('.chart'),
  onOrder:ids=>post({tipo:'orden',orden:ids.map(id=>Number(id.split('-')[1]))}),
  onWidth:(card,width)=>post({tipo:'ancho',i:number(card),ancho:width}),
  onRows:(card,rows)=>post({tipo:'filas',i:number(card),filas:rows})});
document.querySelectorAll('.grid>.panel.sb-tarjeta').forEach(card=>{const b=document.createElement('button');
  b.type='button';b.className='sb-asa sb-quitar';b.title='Quitar la tarjeta';b.textContent='×';
  b.addEventListener('click',e=>{e.stopPropagation();post({tipo:'quitar',i:number(card)});});card.append(b);});
let st=null,names={};
addEventListener('message',e=>{if(e.origin===location.origin&&e.data?.tipo==='ajustes'){st=e.data.ajustes;names=e.data.nombres||{};}});
post({tipo:'listo'});
const pop=document.createElement('div');pop.id='sb-colores';pop.hidden=true;document.body.append(pop);
const value=key=>/^color/.test(key)?st.colores[Number(key.slice(5))-1]:st.pagina[key];
document.addEventListener('click',e=>{
  if(pop.contains(e.target))return;
  const link=e.target.closest('a[href]');if(link&&!link.getAttribute('href').startsWith('#'))e.preventDefault();
  if(!st||e.target.closest('button,input,select,textarea,label,.modebar,.sb-asa,.legend,.filters')){pop.hidden=true;return;}
  const card=e.target.closest('.grid>.panel');if(card)post({tipo:'tarjeta',i:number(card)});
  let keys,title;
  if(e.target.closest('.chart')){keys=['color1','color2','color3','color4'];title='Colores de las gráficas, en su orden';}
  else if(e.target.closest('.topbar,.report-head')){keys=['color1','texto'];title='La barra y la cabecera';}
  else if(e.target.closest('.panel,.kpi')){keys=['tarjeta','texto'];title='Las tarjetas';}
  else{keys=['pagina'];title='La página';}
  pop.replaceChildren();const close=document.createElement('button');close.type='button';close.textContent='×';close.title='Cerrar';
  close.addEventListener('click',()=>{pop.hidden=true;});const head=document.createElement('b');head.textContent=title;pop.append(close,head);
  keys.forEach(key=>{const label=document.createElement('label'),input=document.createElement('input');input.type='color';
    input.value=value(key).toLowerCase();input.addEventListener('change',()=>post({tipo:'color',clave:key,valor:input.value}));
    label.append(input,document.createTextNode(' '+(names[key]||key)));pop.append(label);});
  pop.hidden=false;const w=pop.offsetWidth,h=pop.offsetHeight;
  pop.style.left=Math.min(e.clientX+8,innerWidth-w-8)+'px';pop.style.top=Math.min(e.clientY+8,innerHeight-h-8)+'px';
},true);
});"""


def inject(page: str) -> str:
    """The sample page of the editor's preview with the editing script; any other page stays as it is."""
    position = page.rfind("</body>")
    if position < 0 or 'id="sofibot-vista"' not in page:
        return page
    addition = (f"<style>{arrastrar.CSS}{PREVIEW_CSS}</style>"
                f"<script>{arrastrar.JS}{PREVIEW_JS}</script>")
    return page[:position] + addition + page[position:]


def page(*, template_id: str, template: dict, brand: dict, settings: dict, guide_text: str, csrf: str,
         message: str = "", bad: bool = False, versions: list[dict] | None = None, example_guide: str = "",
         tab: str = "ajustes", when=str) -> str:
    """The whole editor page (its own layout: the preview needs the width of the screen)."""
    token = escape(csrf)
    colours = "".join(f'<label class="color"><input type="color" name="color{i + 1}" value="{escape(c.lower())}"> {escape(n)}</label>'
                      for i, (c, n) in enumerate(zip(settings["colores"], COLOUR_NAMES)))
    page_colours = "".join(f'<label class="color"><input type="color" name="{key}" value="{escape(settings["pagina"][key].lower())}"> '
                           f'{escape(name)}</label>' for key, name in PAGE_NAMES.items())
    places = "".join(f'<label><input type="radio" name="lugar" value="{key}"{" checked" if key == settings["logo"] else ""}> {escape(text)}</label>'
                     for key, text in marca.PLACES.items())
    fonts = "".join(f'<option value="{key}"{" selected" if key == settings["letra"] else ""}>{escape(label)}</option>'
                    for key, (label, _, _) in marca.FONTS.items())
    remove_logo = ('<label><input type="checkbox" name="quitar_logo" value="1"> Quitar el logo</label>'
                   if brand["logo"] is not None else "")
    names = {f"color{i + 1}": n for i, n in enumerate(COLOUR_NAMES)} | PAGE_NAMES
    data = {"ajustes": settings, "csrf": csrf, "borrador": f"/informes/estilo/{template_id}/borrador",
            "tipos": {key: name for key, (name, _) in ajustes.TYPES.items()}, "anchos": {k: v.capitalize() for k, v in ajustes.WIDTHS.items()},
            "graficas": sorted(ajustes.CHART_TYPES), "max_para": ajustes.MAX_PURPOSE, "nombres": names, "pestana": tab,
            "inicial": ajustes.DASHBOARD, "modelos": {"cuadro de mando": ajustes.DASHBOARD, "Datasofi": ajustes.DATASOFI}}
    state = "<b>En uso</b> en todos los informes." if template["en_uso"] else "Guardada, sin usar."
    use = "" if template["en_uso"] else '<button class="boton" form="usar">Usar en los informes</button>'
    # Forms cannot go inside the editor's form: the buttons point at forms after it
    outside = ("" if template["en_uso"] else
               f'<form method="post" action="/informes/estilo/{template_id}/usar" id="usar"><input type="hidden" name="csrf" value="{token}"></form>')
    items = ""
    for number, version in enumerate(versions or []):
        outside += (f'<form method="post" action="/informes/estilo/{template_id}/recuperar" id="recuperar-{number}">'
                    f'<input type="hidden" name="csrf" value="{token}"><input type="hidden" name="version" value="{escape(version["version"])}"></form>')
        items += (f'<li><b>{escape(version["nombre"])}</b><br><span class="meta">guardada el {when(version["fecha"])}'
                  f'{" por " + escape(version["por"]) if version["por"] else ""}; cambiada el {when(version["hasta"])}</span>'
                  f'<br><button class="boton" form="recuperar-{number}">Recuperar</button></li>')
    history = (f'<ul class="historial">{items}</ul>' if items else
               '<p class="meta">Todavía no hay versiones anteriores: aparecen aquí cada vez que guardas.</p>')
    outcome = f'<p class="resultado {"mal" if bad else "bien"}" role="status">{escape(message)}</p>' if message else ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(template["nombre"])} · Estilo de los informes</title><style>{CSS}</style></head><body>
<aside>
<header><a href="/informes/estilo/plantillas">← Plantillas</a><h1>{escape(template["nombre"])}</h1><p>{state}</p></header>
<nav class="pestanas" aria-label="Partes de la plantilla"><button type="button" data-tab="ajustes">Ajustes</button>
<button type="button" data-tab="tarjetas">Tarjetas</button><button type="button" data-tab="markdown">Markdown<span class="marca" id="marca-avisos" hidden></span></button>
<button type="button" data-tab="historial">Historial</button></nav>
<form method="post" action="/informes/estilo/{template_id}" id="marca">
<input type="hidden" name="csrf" value="{token}"><input type="hidden" name="logo" value=""><input type="hidden" name="fichero_letra" value="">
<input type="hidden" name="esquema" value="">
<div class="pestana" id="p-ajustes">
<label>Nombre de la plantilla<input type="text" name="plantilla" required maxlength="80" value="{escape(template["nombre"], quote=True)}"></label>
<p class="meta">Lo que cambies aquí, en las tarjetas o en la vista previa también cambia en el bloque de ajustes del Markdown, y al revés.
La vista previa se rehace sola; nada se guarda hasta que pulses «Guardar».</p>
<h2>Empresa y logo</h2>
<label>Nombre de la empresa<input type="text" name="empresa" maxlength="80" value="{escape(settings["empresa"], quote=True)}" placeholder="El que se lee si el logo no carga"></label>
<label>Logo (PNG o JPG, hasta {marca.LOGO_MAX_BYTES // 1000} KB)<input type="file" id="fichero-logo" accept="image/png,image/jpeg"></label>
{remove_logo}
<fieldset><legend>Dónde va el logo</legend>{places}</fieldset>
<h2>Letra</h2>
<label>Tipo de letra<select name="letra">{fonts}</select></label>
<div class="own-font"><label>Fichero de la letra de la empresa (.woff2, .woff, .ttf u .otf)<input type="file" id="fichero-letra" accept=".woff2,.woff,.ttf,.otf"></label>
<p class="meta">{"Ya hay una guardada. " if brand["fichero_letra"] else ""}Va dentro de cada informe: usad una letra cuya licencia lo permita.</p></div>
<h2>Colores de las gráficas, en su orden</h2>{colours}
<h2>La página</h2>{page_colours}
<p class="meta">Con tarjetas oscuras el informe es oscuro: elige un texto claro. Si el texto no se lee sobre las tarjetas, la vista previa lo avisa y no se guarda.</p>
</div>
<div class="pestana" id="p-tarjetas" hidden>
<p class="meta">La distribución de la página: qué tarjetas, de qué tamaño, en qué orden y para qué. La IA pone en cada una los datos
del informe que le pidan. También en la vista previa: arrastra ⠿ para mover, los bordes para el tamaño y × para quitar.</p>
<div id="tarjetas"></div>
</div>
<div class="pestana" id="p-markdown" hidden>
<p class="meta">Las <b>instrucciones para la IA</b>. Arriba, entre las dos líneas <code>---</code>, los ajustes: son los mismos que los de las
otras pestañas, cámbialos donde quieras. Debajo, el texto libre: tono, nombres, qué gráfica para cada cosa, números, Excel.
Habla de los colores por su orden («el segundo color»): si la guía contradice los ajustes, no se guarda.</p>
<div class="herramientas"><label class="boton" for="importar-guia">Importar Markdown…</label>
<input type="file" id="importar-guia" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden>
<button type="button" class="boton" id="cargar-ejemplo">Texto de ejemplo de Datasofi</button>
<a class="boton" href="/informes/estilo/{template_id}/guia.md" style="text-decoration:none;color:inherit;padding:8px 12px;border:1px solid #c5cedc;border-radius:6px">Descargar</a></div>
<p class="meta" id="importada" role="status"></p>
<ul class="avisos" id="avisos"></ul>
<textarea id="guia-ejemplo" hidden aria-hidden="true">{escape(example_guide)}</textarea>
<label for="guia" class="meta">Guía de estilo en Markdown</label>
<textarea id="guia" name="guia" spellcheck="true" maxlength="24000">{escape(guide_text)}</textarea>
</div>
<div class="pestana" id="p-historial" hidden>
<p class="meta">Cada vez que guardas, la versión anterior queda aquí. Recuperar una no borra nada: la actual pasa al historial.</p>
{history}</div>
<footer class="acciones">{outcome}<button class="boton principal" name="accion" value="guardar">Guardar</button>
<button class="boton" name="accion" value="nueva">Guardar como nueva</button>{use}</footer>
</form>{outside}
</aside>
<main><div class="barra-vista"><b>Vista previa en vivo</b><span class="meta">Datos inventados. Arrastra ⠿ para mover una tarjeta y
sus bordes para cambiar el tamaño; haz clic en la cabecera, una gráfica, una tarjeta o el fondo para cambiar sus colores.</span><span class="estado" id="estado" role="status"></span></div>
<div class="lienzo"><iframe id="vista" title="Vista previa de la plantilla"></iframe></div></main>
<script type="application/json" id="datos">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
<script>{SCRIPT}</script>
</body></html>"""
