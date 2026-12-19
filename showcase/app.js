'use strict';
const $=id=>document.getElementById(id);
let frame=36,playing=false,mode='capture',offset=0,last=0;
const signal=t=>24*Math.sin(t*1.15)+8*Math.sin(t*.4);
function scene(canvas,wrist){
  const c=canvas.getContext('2d'),w=640,h=480,t=frame/30;
  c.fillStyle='#0d1b2d';c.fillRect(0,0,w,h);c.strokeStyle='#23436366';c.lineWidth=1;
  for(let x=0;x<w;x+=40){c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke();}
  for(let y=0;y<h;y+=40){c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke();}
  c.fillStyle='#214258';c.fillRect(100,260,430,115);c.strokeStyle='#70b7eb';c.lineWidth=3;c.strokeRect(432,235,105,98);
  const angle=(signal(t)+offset)*Math.PI/180;
  const points=wrist?[[140,425],[225,285],[320+60*Math.sin(t),175]]:[[90,370],[205,215],[315+90*Math.sin(angle),145+40*Math.cos(angle)],[400+45*Math.sin(t),235-25*Math.sin(t)]];
  c.lineCap='round';c.strokeStyle='#6bc5ed';c.lineWidth=14;c.beginPath();c.moveTo(...points[0]);points.slice(1).forEach(p=>c.lineTo(...p));c.stroke();
  for(const p of points){c.beginPath();c.arc(...p,10,0,Math.PI*2);c.fillStyle='#193b57';c.fill();c.strokeStyle='#8be0ed';c.lineWidth=2;c.stroke();}
  c.fillStyle='#e56380';c.beginPath();c.arc(wrist?355:230+frame*1.4,wrist?235:290-40*Math.sin(t),18,0,Math.PI*2);c.fill();
  if(mode==='review'){c.strokeStyle='#61e0d0';c.lineWidth=2;c.strokeRect(180,175,170,145);c.fillStyle='#142b42cc';c.fillRect(180,151,170,24);c.fillStyle='#9ce4df';c.font='12px monospace';c.fillText('DEMO OBJECT',190,168);}
  c.fillStyle='#85b4d7';c.font='12px monospace';c.fillText('SYNTHETIC / NO PHYSICAL CAMERA',20,30);c.fillText((wrist?'WRIST':'GLOBAL')+'   FRAME '+String(frame).padStart(3,'0'),20,455);
}
function chart(){const canvas=$('chart'),c=canvas.getContext('2d'),w=1100,h=220;
  c.fillStyle='#0d1b2d';c.fillRect(0,0,w,h);c.font='11px monospace';
  for(let y=35;y<h;y+=40){c.strokeStyle='#29405b';c.beginPath();c.moveTo(42,y);c.lineTo(w-20,y);c.stroke();c.fillStyle='#7e9ab9';c.fillText(String(60-y*.4),8,y+4);}
  const lines=mode==='inference'?[[0,'#b499ff',true],[.14,'#6daaff',false],[.28,'#67dac9',false]]:[[0,'#6daaff',false],[.16,'#67dac9',true]];
  lines.forEach(([delay,color,dashed])=>{c.strokeStyle=color;c.lineWidth=2;c.setLineDash(dashed?[7,4]:[]);c.beginPath();for(let i=0;i<120;i++){const x=44+i*8.55,y=115-(signal(i/30-delay)+offset)*2.3;if(i)c.lineTo(x,y);else c.moveTo(x,y);}c.stroke();});
  c.setLineDash([]);c.strokeStyle='#b7d9ff66';c.beginPath();c.moveTo(44+frame*8.55,20);c.lineTo(44+frame*8.55,205);c.stroke();
}
function render(){scene($('globalCanvas'),false);scene($('wristCanvas'),true);chart();$('seek').value=frame;$('frameInfo').textContent='FRAME '+String(frame).padStart(3,'0');$('jointValue').textContent=(signal(frame/30)+offset).toFixed(1)+'°';}
document.querySelectorAll('[data-tab]').forEach(button=>button.addEventListener('click',()=>{mode=button.dataset.tab;document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b===button));['capture','review','inference'].forEach(m=>$(m+'Panel').hidden=m!==mode);$('modeTitle').textContent={capture:'采集与控制',review:'数据审核',inference:'推理执行分析'}[mode];$('chartLegend').textContent=mode==='inference'?'策略 / 发送 / 反馈 · 全部为合成示例':'底座旋转 / 示意值';render();}));
$('play').onclick=()=>{playing=!playing;$('play').textContent=playing?'暂停':'播放示意';};
$('seek').oninput=()=>{playing=false;$('play').textContent='播放示意';frame=Number($('seek').value);render();};
function jog(n){offset=Math.max(-35,Math.min(35,offset+n));render();}
$('minus').onclick=()=>jog(-2);$('plus').onclick=()=>jog(2);
$('mark').onclick=()=>{$('markStatus').textContent='已在本页标记第 '+frame+' 帧（刷新后清除）';};
document.addEventListener('keydown',e=>{if(['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)||e.ctrlKey||e.metaKey||mode!=='capture')return;if(e.key.toLowerCase()==='a')jog(-2);if(e.key.toLowerCase()==='d')jog(2);});
function tick(now){if(playing&&now-last>1000/30){frame=(frame+1)%120;render();last=now;}requestAnimationFrame(tick);}render();requestAnimationFrame(tick);
