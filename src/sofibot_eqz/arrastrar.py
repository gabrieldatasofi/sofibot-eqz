"""Moving and resizing a report's cards with the mouse, on a page made by html.Report: drag the grip to
move a card, its right edge to change its width (a third, half, two thirds or the whole width) and its
bottom edge to make a chart one or two rows high. Used in two places, both only in the portal's copy of
a page, never in a published report: the template editor's live preview (estilo.py) and the review bar
(barra_revision.py). The page changes at once; what was done goes to the callbacks, which save it.
"""

CSS = """
.grid>.panel.sb-tarjeta{position:relative}
.grid>.panel.sb-tarjeta:hover{outline:2px dashed rgba(209,107,27,.55);outline-offset:3px}
.sb-asa{position:absolute;z-index:5;opacity:0;transition:opacity .15s}
.grid>.panel.sb-tarjeta:hover .sb-asa,.sb-moviendo .sb-asa{opacity:1}
.sb-mover{top:6px;left:6px;width:26px;height:26px;border-radius:6px;border:1px solid #D16B1B;background:#fff;color:#D16B1B;
  font:700 15px/24px Roboto,Arial,sans-serif;text-align:center;cursor:grab;touch-action:none}
.sb-ancho{top:20%;bottom:20%;right:-7px;width:12px;cursor:ew-resize;touch-action:none}
.sb-alto{left:20%;right:20%;bottom:-7px;height:12px;cursor:ns-resize;touch-action:none}
.sb-ancho::after,.sb-alto::after{content:"";position:absolute;background:#D16B1B;border-radius:3px}
.sb-ancho::after{left:4px;top:0;bottom:0;width:4px}.sb-alto::after{top:4px;left:0;right:0;height:4px}
.sb-moviendo{opacity:.75;outline:2px solid #D16B1B!important;outline-offset:3px;z-index:20}
.sb-medida{position:absolute;top:8px;right:12px;z-index:6;background:#D16B1B;color:#fff;font:600 12px Roboto,Arial,sans-serif;
  padding:3px 8px;border-radius:10px;pointer-events:none}
@media print{.sb-asa,.sb-medida{display:none}}
"""

JS = r"""
function sofibotDrag(opts){  // opts: {canMove, canSize, rows(card) -> bool, onOrder(ids), onWidth(card, width), onRows(card, rows)}
  const WIDTHS=[['third',1/3,'Un tercio'],['half',1/2,'La mitad'],['two_thirds',2/3,'Dos tercios'],['full',1,'Ancho entero']];
  const CLASSES={third:'w-third',half:'',two_thirds:'w-two',full:'wide'};
  const grid=document.querySelector('.grid');if(!grid)return;
  const idOf=card=>card.id||card.querySelector('.chart')?.id||'';
  const cards=()=>[...grid.children].filter(c=>c.classList.contains('panel')&&idOf(c)).map((c,i)=>[c,i])
    .sort((a,b)=>((Number(a[0].style.order)||0)-(Number(b[0].style.order)||0))||(a[1]-b[1])).map(p=>p[0]);
  const resize=card=>card.querySelectorAll('.chart').forEach(c=>{if(c.data&&window.Plotly)Plotly.Plots.resize(c);});
  const label=(card,text)=>{let m=card.querySelector('.sb-medida');if(!text){m?.remove();return;}
    if(!m){m=document.createElement('span');m.className='sb-medida';card.append(m);}m.textContent=text;};
  const drag=(handle,card,move,done)=>handle.addEventListener('pointerdown',e=>{e.preventDefault();e.stopPropagation();
    handle.setPointerCapture(e.pointerId);card.classList.add('sb-moviendo');
    const onMove=ev=>move(ev);const onUp=ev=>{handle.removeEventListener('pointermove',onMove);handle.removeEventListener('pointerup',onUp);
      handle.removeEventListener('pointercancel',onUp);card.classList.remove('sb-moviendo');label(card,'');done(ev);};
    handle.addEventListener('pointermove',onMove);handle.addEventListener('pointerup',onUp);handle.addEventListener('pointercancel',onUp);});
  const asa=(card,cls,title,text)=>{const h=document.createElement('div');h.className='sb-asa '+cls;h.title=title;h.textContent=text||'';
    h.setAttribute('aria-hidden','true');card.append(h);return h;};
  cards().forEach(card=>{
    card.classList.add('sb-tarjeta');
    if(opts.canMove){  // the grip: drop the card before or after the one under the pointer
      const grip=asa(card,'sb-mover','Arrastra para mover la tarjeta','⠿');
      drag(grip,card,ev=>{card.style.pointerEvents='none';
        const over=document.elementFromPoint(ev.clientX,ev.clientY)?.closest('.grid>.panel');card.style.pointerEvents='';
        if(!over||over===card||!over.classList.contains('sb-tarjeta'))return;
        const list=cards().filter(c=>c!==card),box=over.getBoundingClientRect();
        const after=(ev.clientY>box.bottom-box.height/3)||(ev.clientX>box.left+box.width/2&&ev.clientY>box.top+box.height/3);
        list.splice(list.indexOf(over)+(after?1:0),0,card);list.forEach((c,i)=>{c.style.order=String(i);});
      },()=>opts.onOrder(cards().map(idOf)));
    }
    if(opts.canSize){  // the right edge: the width snaps to a third, half, two thirds or the whole width
      const edge=asa(card,'sb-ancho','Arrastra para cambiar el ancho');let chosen=null;
      drag(edge,card,ev=>{const g=grid.getBoundingClientRect(),c=card.getBoundingClientRect();
        const share=Math.max(0.15,(ev.clientX-c.left)/g.width);
        const best=WIDTHS.reduce((a,b)=>Math.abs(b[1]-share)<Math.abs(a[1]-share)?b:a);
        if(chosen!==best[0]){chosen=best[0];card.classList.remove('wide','w-third','w-two');if(CLASSES[chosen])card.classList.add(CLASSES[chosen]);resize(card);}
        label(card,best[2]);
      },()=>{if(chosen)opts.onWidth(card,chosen);chosen=null;});
      if(opts.rows(card)){  // the bottom edge: one or two rows high
        const foot=asa(card,'sb-alto','Arrastra para cambiar el alto');let rows=null;
        drag(foot,card,ev=>{const c=card.getBoundingClientRect(),now=card.classList.contains('tall')?2:1;
          const one=now===2?(c.height-18)/2:c.height;const want=(ev.clientY-c.top)>one*1.5?2:1;
          if(want!==rows){rows=want;card.classList.toggle('tall',want===2);const chart=card.querySelector('.chart');
            if(chart&&chart.dataset.oneRow){chart.style.height=(want===2?Number(chart.dataset.oneRow)*2+88:Number(chart.dataset.oneRow))+'px';}
            resize(card);}
          label(card,want===2?'Dos filas':'Una fila');
        },()=>{if(rows)opts.onRows(card,rows);rows=null;});
      }
    }
  });
}
"""
