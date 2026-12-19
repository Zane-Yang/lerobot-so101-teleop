'use strict';
// Orthographic 3D projection of XML/MuJoCo FK points; no WebGL or CDN.
class RobotLineView {
  constructor(canvas){
    this.canvas=canvas;this.geometry=null;this.reset();this.pointer=null;
    canvas.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();this.pointer=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId);};
    canvas.onpointermove=e=>{if(!this.pointer)return;this.azimuth+=(e.clientX-this.pointer[0])*.008;this.elevation=Math.max(.05,Math.min(1.45,this.elevation+(e.clientY-this.pointer[1])*.008));this.pointer=[e.clientX,e.clientY];this.draw();};
    for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,()=>this.pointer=null);
    canvas.addEventListener('wheel',e=>{e.preventDefault();this.zoom=Math.max(.6,Math.min(2,this.zoom*Math.exp(-e.deltaY*.001)));this.draw();},{passive:false});
    new ResizeObserver(()=>this.draw()).observe(canvas);
  }
  reset(){this.azimuth=-.8;this.elevation=.45;this.zoom=1;this.draw();}
  update(geometry){this.geometry=geometry;this.draw();}
  draw(){
    const c=this.canvas;if(c.hidden||!c.clientWidth)return;
    const w=c.clientWidth,h=c.clientHeight,dpr=devicePixelRatio||1;
    if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);}
    const ctx=c.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);
    const bg=ctx.createLinearGradient(0,0,0,h);bg.addColorStop(0,'#0b192a');bg.addColorStop(1,'#102941');ctx.fillStyle=bg;ctx.fillRect(0,0,w,h);
    const scale=Math.min(w/650,h/440)*this.zoom,az=this.azimuth,el=this.elevation;
    const project=p=>{const x=p[0]-170,y=p[1],z=p[2]-130;const u=x*Math.cos(az)+y*Math.sin(az),v=-x*Math.sin(az)+y*Math.cos(az);return [w/2+u*scale,h/2+(v*Math.sin(el)-z*Math.cos(el))*scale];};
    const line=(a,b,color,width=1)=>{ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(...project(a));ctx.lineTo(...project(b));ctx.stroke();};
    for(let i=-300;i<=500;i+=50){line([i,-250,0],[i,250,0],'#335f8955');line([-300,i,0],[500,i,0],'#335f8955');}
    ctx.lineCap='round';
    const axisColors=['#ba6655','#4a956c','#588bb4'];
    [[70,0,0],[0,70,0],[0,0,70]].forEach((p,i)=>{line([0,0,0],p,axisColors[i],2);const [x,y]=project(p);ctx.fillStyle=axisColors[i];ctx.font='11px monospace';ctx.fillText(['X','Y','Z'][i],x+4,y);});
    const geometry=this.geometry;
    if(geometry){
      const points=geometry.points_mm;
      for(let i=1;i<points.length;i++){line(points[i-1],points[i],'#50aaff20',11);line(points[i-1],points[i],i<3?'#50adf2':'#82d9f0',6);}
      points.slice(0,-1).forEach((p,i)=>{const [x,y]=project(p);ctx.beginPath();ctx.arc(x,y,i===0?9:5,0,Math.PI*2);ctx.fillStyle='#102d48';ctx.fill();ctx.strokeStyle='#6bc7ff';ctx.lineWidth=2;ctx.stroke();});
      const tip=points.at(-1);geometry.axes_mm.forEach((p,i)=>line(tip,p,axisColors[i],2));
      const [x,y]=project(tip);ctx.fillStyle='#a4defd';ctx.font='11px monospace';ctx.fillText('TCP',x+8,y-10);
      // Symbolic gripper opening (not a mesh or collision envelope).
      const axis=geometry.axes_mm[1].map((v,i)=>(v-tip[i])/40),length=6+Math.max(0,Math.min(100,geometry.gripper))*.12;
      line(tip.map((v,i)=>v-axis[i]*length),tip.map((v,i)=>v+axis[i]*length),'#62e3d4',4);
    }else{ctx.fillStyle='#87aacc';ctx.font='12px sans-serif';ctx.textAlign='center';ctx.fillText('等待 XML 运动学数据',w/2,h/2);ctx.textAlign='left';}
    ctx.fillStyle='#7b9dbc';ctx.font='10px sans-serif';ctx.fillText('XML / FK 连杆示意 · 拖动旋转 · 滚轮缩放',16,h-32);
  }
}
