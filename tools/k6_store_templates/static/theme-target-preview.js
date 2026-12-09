/* Shared Designer target-preview adapter.
 * Native K6 K6T artwork remains a 128x64 mono source. For RGB565 portrait
 * targets, reflow semantic widget roles (not a 90-degree/stretch of K6)
 * and apply a preview-only semantic palette. No install/flash path here.
 * SPDX-License-Identifier: MIT */
(function (root) {
'use strict';
const NS='http://www.w3.org/2000/svg';
const ROLES=['background','foreground','accent','muted','signal','waterfall','warning'];
function create(editor,layout) {
  const q=s=>editor.querySelector(s);
  const select=q('[data-target-preview-select]'),view=q('[data-target-preview-view]');
  const screen=q('[data-target-preview-screen]'),heading=q('[data-target-preview-heading]');
  const evidence=q('[data-target-preview-evidence]'),status=q('[data-target-preview-status]');
  const badge=q('[data-target-preview-badge]');
  const profiles=Object.fromEntries((root.FluxThemeProfiles||[]).map(p=>[p.id,p]));
  const defaults=root.FluxThemeDefaultPalette||{};
  const inputs=Object.fromEntries(ROLES.map(r=>[r,q('[data-theme-color-role="'+r+'"]')]));
  const storageKey='flux-responsive-theme-palette-v1';
  let palette={...defaults};
  try {
    const saved=JSON.parse(localStorage.getItem(storageKey)||'null');
    if(saved && ROLES.every(r=>typeof saved[r]==='string'&&/^#[0-9a-f]{6}$/i.test(saved[r])))
      palette=Object.fromEntries(ROLES.map(r=>[r,saved[r].toLowerCase()]));
  }catch(_){/* private-mode/localStorage failure: preview still works */}
  for(const r of ROLES)inputs[r].value=palette[r];
  function element(tag,attributes={},text) {
    const e=document.createElementNS(NS,tag);
    for(const [key,value] of Object.entries(attributes))e.setAttribute(key,String(value));
    if(text!==undefined)e.textContent=text;
    return e;
  }
  function rect(x,y,w,h,color) {
    if(w>0&&h>0)screen.append(element('rect',{x,y,width:w,height:h,fill:color}));
  }
  function label(x,y,value,color=palette.foreground,size=7) {
    screen.append(element('text',{x,y,fill:color,'font-size':size,
      'font-family':'monospace','font-weight':'600'},String(value)));
  }
  function centerFrequency() {
    const active=q('[data-preview-active]')?.value||'a';
    const raw=q('[data-preview-frequency="'+active+'"]')?.value||'439.500';
    const hz=Number(raw);
    return Number.isFinite(hz)&&hz>0&&hz<999?hz:439.5;
  }
  function cloneWidget(group,x,y,scaleY,color) {
    const clone=group.cloneNode(true);
    clone.setAttribute('transform','translate('+x+' '+y+') scale(1 '+scaleY+')');
    clone.querySelectorAll('[fill],[stroke]').forEach(node=>{
      if(node.hasAttribute('fill')&&!['none','transparent'].includes(node.getAttribute('fill')))
        node.setAttribute('fill',color);
      if(node.hasAttribute('stroke')&&!['none','transparent'].includes(node.getAttribute('stroke')))
        node.setAttribute('stroke',color);
      node.setAttribute('pointer-events','none');
    });
    clone.setAttribute('pointer-events','none');
    screen.append(clone);
  }
  function absolute(nodes,id) {
    let x=0,y=0,n=nodes.find(v=>v.id===id),guard=0;
    while(n&&guard++<nodes.length){x+=n.x;y+=n.y;n=n.parent?nodes.find(v=>v.id===n.parent):null;}
    return {x,y};
  }
  function family(nodes,n) {
    for(let t=n; t; t=t.parent?nodes.find(v=>v.id===t.parent):null){
      if(['status','vfo-a','vfo-b','signal'].includes(t.id))return t.id;
    }
    return null;
  }
  function renderNativeK6() {
    const source=q('[data-editor-screen]');
    if(!source)return;
    // Copy the native editor's actual layout and graphics. Only recolor
    // ink/paper as the K6's physical panel is monochrome.
    for(const sel of ['[data-editor-bg]','[data-editor-overlay]',
                      '[data-editor-focus]','[data-editor-protected]',
                      '[data-editor-content]']){
      const original=source.querySelector(sel);
      if(!original)continue;
      const clone=original.cloneNode(true);
      clone.removeAttribute('data-layout-widgets');
      clone.setAttribute('pointer-events','none');
      screen.append(clone);
    }
  }
  function renderPortraitVfo() {
    const snapshot=layout.snapshot(),nodes=snapshot.nodes;
    rect(0,0,128,160,palette.background);
    rect(0,0,128,20,palette.accent);
    // Use readable text/icons at the phone's native portrait orientation.
    label(3,8,'FLUX',palette.background,8);
    label(4,18,'RX  ·  VFO',palette.background,7);
    label(3,26,'A',palette.accent,8);
    rect(0,64,128,1,palette.muted);
    label(3,76,'SIGNAL',palette.muted,7);
    rect(0,93,128,1,palette.muted);
    label(3,105,'B',palette.accent,8);
    rect(0,143,128,1,palette.muted);
    const nodeMap=new Map(nodes.map(n=>[n.id,n]));
    const groups=q('[data-layout-widgets]');
    if(groups)for(const group of groups.querySelectorAll(':scope > [data-widget]')){
      const n=nodeMap.get(group.getAttribute('data-widget'));
      if(!n||nodes.some(c=>c.parent===n.id))continue;
      const original=absolute(nodes,n.id);
      const region=family(nodes,n);
      if(!region)continue;
      let x=original.x,y=original.y,scale=1;
      if(region==='status') {
        // Battery and callsign retain 128-pixel width, below header icon.
        y=original.y+10;
        if(n.id==='callsign')continue; // FLUX/title owns this small strip.
      } else if(region==='vfo-a') {
        y=original.y-8+32;scale=1.12;
      } else if(region==='signal') {
        y=original.y-32+80;
      } else if(region==='vfo-b') {
        y=original.y-40+110;scale=1.12;
      }
      if(y<0||y>=143)continue;
      const color=n.id.includes('frequency')?palette.foreground:
        n.id==='meter'||n.id==='rssi'?palette.signal:
        n.id.includes('marker')?palette.accent:palette.muted;
      cloneWidget(group,x,y,scale,color);
    }
    label(4,154,centerFrequency().toFixed(3)+' MHz',palette.foreground,8);
    label(97,154,'FM RX',palette.accent,7);
  }
  function heat(a,b,t) {
    const hex=v=>parseInt(v.slice(1),16);
    const va=hex(a),vb=hex(b);
    let result='#';
    for(const shift of [16,8,0]){
      const n=Math.round(((va>>shift)&255)*(1-t)+((vb>>shift)&255)*t);
      result+=n.toString(16).padStart(2,'0');
    }
    return result;
  }
  function renderSurf(height,mono) {
    const w=128;
    rect(0,0,w,height,mono?'#b7c8a1':palette.background);
    const ink=mono?'#172211':palette.foreground;
    const signal=mono?ink:palette.signal;
    const muted=mono?ink:palette.muted;
    const barBase=mono?39:82,barTop=mono?12:27;
    const historyTop=mono?46:99,historyBottom=height-7;
    label(3,mono?8:10,'FLUX  SURF',ink,8);
    if(!mono)label(3,20,'HORIZONTAL SPECTRUM · DEMO',palette.accent,6);
    rect(1,barBase,126,1,muted);
    const floor=Number(q('[data-preview-signal]')?.value||8);
    const amplitudes=[];
    for(let i=0;i<63;i++){
      const peak=Math.exp(-Math.pow((i-(mono?40:39))/3.2,2));
      const secondary=Math.exp(-Math.pow((i-17)/6,2))*.42;
      const noisy=(i*17%11)*.55+4+Math.round(floor*.3);
      const strength=Math.max(1,Math.min(barBase-barTop,
        Math.round(noisy+peak*(barBase-barTop-8)+secondary*(barBase-barTop-8))));
      amplitudes.push(strength);
      rect(1+i*2,barBase-strength,2,strength,signal);
    }
    label(2,mono?45:93,'-',muted,7);
    label(53,mono?45:93,'│',muted,7);
    label(121,mono?45:93,'+',muted,7);
    const rows=Math.max(0,historyBottom-historyTop);
    // Synthetic illustration, aligned with the same frequency bins. Never
    // mistaken for measured IQ or a captured spectrum from user's radio.
    for(let y=0;y<rows;y++){
      for(let i=0;i<63;i++){
        const v=Math.max(0,Math.min(1,(amplitudes[i]-3)/(barBase-barTop)));
        const temporal=.83+.17*Math.sin(y*.32+i*.12);
        const color=mono?(v*temporal>.42?ink:'#b7c8a1'):
          heat(palette.background,palette.waterfall,Math.min(1,v*temporal*.95));
        rect(1+2*i,historyTop+y,2,1,color);
      }
    }
    label(2,height-1,centerFrequency().toFixed(3)+' MHz',ink,6);
  }
  function render(){
    const p=profiles[select.value]||profiles['k6-fd6818b'];
    if(!p)return;
    const w=p.display.width,h=p.display.height;
    // Render only known physical panel profiles; reject unexpected size or
    // profile data rather than drawing a misleading 128x64 copy.
    if(w!==128||![64,160].includes(h))throw Error('Unsupported preview geometry');
    screen.setAttribute('viewBox','0 0 '+w+' '+h);
    screen.setAttribute('width',String(w));
    screen.setAttribute('height',String(h));
    screen.setAttribute('aria-label',p.label+' '+view.value+' design preview');
    screen.replaceChildren();
    heading.textContent=p.label+' · '+w+' × '+h+' '+p.display.format;
    badge.textContent=h===64?'Native mono source':'RGB565 design preview';
    evidence.textContent=(p.services?.display||'preview')+' · '+p.evidence;
    status.textContent=h===64?
      'K6 native design preview. Export .fluxtheme only for a compatible K6 Designer installation.':
      'UV-21 responsive '+view.value.toUpperCase()+' preview; horizontal SURF frequency. '+
      'No UV-21 theme installer or physical theme rendering is validated.';
    if(view.value==='surf'){renderSurf(h,h===64);return;}
    if(h===64) {
      rect(0,0,w,h,'#b7c8a1');
      renderNativeK6();
    } else renderPortraitVfo();
  }
  function setPalette(incoming){
    if(!incoming||ROLES.some(r=>typeof incoming[r]!=='string'||
      !/^#[0-9a-fA-F]{6}$/.test(incoming[r])))throw Error('Invalid RGB palette');
    palette=Object.fromEntries(ROLES.map(r=>[r,incoming[r].toLowerCase()]));
    for(const r of ROLES)inputs[r].value=palette[r];
    savePalette();
    render();
  }
  function savePalette(){
    try{localStorage.setItem(storageKey,JSON.stringify(palette));}catch(_){}
  }
  for(const r of ROLES)inputs[r].addEventListener('input',()=>{
    palette[r]=inputs[r].value.toLowerCase();savePalette();render();
  });
  select.addEventListener('change',render);
  view.addEventListener('change',render);
  return {render, palette:()=>({...palette}),setPalette,
          target:()=>select.value,view:()=>view.value};
}
root.FluxTargetPreview={create};
if(typeof module!=='undefined'&&module.exports)module.exports={create};
})(typeof window!=='undefined'?window:globalThis);
