'use strict';
const R={segments:[],regions:[],editing:null,preview:null,history:[],future:[],tab:'overview',editingMarker:null,segmentDraft:false,eventDraft:false};
const kindNames={subtask:'子任务',phase:'动作阶段',state:'场景状态',quality:'数据质量',custom:'自定义'};
const outcomeNames={unknown:'未知',success:'成功',partial:'部分成功',failure:'失败'};
const kindColors={subtask:'#49a6ff',phase:'#a395ff',state:'#42d7bd',quality:'#ffa567',custom:'#e991df'};
function reviewButton(label,action,cls='text-button'){const b=document.createElement('button');b.type='button';b.className=cls;b.textContent=label;b.onclick=action;return b;}
function reviewEmpty(container,message){if(!container.children.length){const empty=document.createElement('p');empty.className='helper empty-hint';empty.textContent=message;container.append(empty);}}
function reviewTab(tab){R.tab=tab;document.querySelectorAll('[data-annotation-tab]').forEach(b=>{const on=b.dataset.annotationTab===tab;b.classList.toggle('selected',on);b.setAttribute('aria-selected',String(on));});document.querySelectorAll('[data-annotation-pane]').forEach(p=>p.hidden=p.dataset.annotationPane!==tab);if(tab!=='spatial')$('drawRegionToggle').checked=false;renderRegions();}
function reviewSnapshot(){return structuredClone({segments:R.segments,regions:R.regions,markers:S.markers});}
function reviewMutate(action){R.history.push(reviewSnapshot());if(R.history.length>50)R.history.shift();R.future=[];action();markDirty();renderReview();}
function reviewUndo(redo=false){const source=redo?R.future:R.history,dest=redo?R.history:R.future;if(!source.length)return;dest.push(reviewSnapshot());const v=source.pop();R.segments=v.segments;R.regions=v.regions;S.markers=v.markers;resetSegment();markDirty();renderReview();}
function invalidateExport(){R.preview=null;if($('exportPreview'))text('exportPreview','筛选或标注已变更，请重新预览。');}
function loadReview(entry){
  entry=entry||{};R.editingMarker=null;R.segmentDraft=false;R.eventDraft=false;resetMarker();R.segments=structuredClone(entry.segments||[]);R.regions=structuredClone(entry.regions||[]);R.history=[];R.future=[];
  const task=entry.task||{};
  for(const [id,value] of Object.entries({annotationTaskName:task.name||'',annotationInstruction:task.instruction||'',annotationGoal:task.goal||'',annotationObjects:task.objects||'',annotationOutcome:entry.outcome||'unknown',annotationSplit:entry.split||'unassigned',annotationGroup:entry.group||'',annotationAttributes:JSON.stringify(entry.attributes||{},null,2)}))$(id).value=value;
  resetSegment();$('drawRegionToggle').checked=false;invalidateExport();
  $('exportCameras').replaceChildren();
  for(const camera of S.dataset?.cameras||[]){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.value=camera;input.checked=true;input.onchange=invalidateExport;label.append(input,document.createTextNode(shortName(camera)));$('exportCameras').append(label);}
  renderReview();
}
function getReviewPayload(){
  if(R.segmentDraft||R.eventDraft)throw new Error('请先添加／更新正在编辑的区间或事件，或取消编辑，再保存全部标注');
  let attributes;try{attributes=JSON.parse($('annotationAttributes').value||'{}');}catch{throw new Error('扩展属性不是有效 JSON，请检查引号和逗号');}
  if(!attributes||Array.isArray(attributes)||typeof attributes!=='object')throw new Error('扩展属性必须是 JSON 对象');
  return {task:{name:$('annotationTaskName').value,instruction:$('annotationInstruction').value,goal:$('annotationGoal').value,objects:$('annotationObjects').value},outcome:$('annotationOutcome').value,split:$('annotationSplit').value,group:$('annotationGroup').value,attributes,segments:R.segments,regions:R.regions};
}
function resetSegment(){R.editing=null;R.segmentDraft=false;for(const id of ['segmentLabel','segmentEntity','segmentValue'])$(id).value='';$('segmentStart').value=S.frame||0;$('segmentEnd').value=S.episode?Math.min(S.episode.length,(S.frame||0)+1):1;$('segmentParent').value='';$('segmentCertainty').value='observed';$('segmentOutcome').value='unknown';text('addSegmentBtn','添加区间');$('cancelSegmentBtn').hidden=true;}
function editSegment(item){R.segmentDraft=false;reviewTab('segments');R.editing=item.id;renderParentOptions();for(const [id,value] of Object.entries({segmentKind:item.kind,segmentLabel:item.label,segmentStart:item.start,segmentEnd:item.end,segmentParent:item.parent_id||'',segmentEntity:item.entity||'',segmentValue:item.value||'',segmentCertainty:item.certainty||'observed',segmentOutcome:item.outcome||'unknown'}))$(id).value=value;text('addSegmentBtn','更新区间');$('cancelSegmentBtn').hidden=false;}
function renderParentOptions(){const value=$('segmentParent').value;$('segmentParent').replaceChildren(new Option('无父级',''));for(const s of R.segments)if(s.id!==R.editing)$('segmentParent').add(new Option(`${s.label} [${s.start}, ${s.end})`,s.id));$('segmentParent').value=value;}
function addSegment(){
  if(!S.episode)throw new Error('请先加载 episode');
  const start=Number($('segmentStart').value),end=Number($('segmentEnd').value),label=$('segmentLabel').value.trim(),parent=$('segmentParent').value;
  if(!label)throw new Error('请填写区间标签');
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<=start||end>S.episode.length)throw new Error('区间应为有效的 [起始帧, 结束帧)，结束帧不含');
  const p=R.segments.find(s=>s.id===parent);if(p&&!(p.start<=start&&end<=p.end))throw new Error('子区间必须完整位于父区间内');
  const old=R.segments.find(s=>s.id===R.editing);
  if(old){for(const child of R.segments.filter(s=>s.parent_id===old.id))if(!(start<=child.start&&child.end<=end))throw new Error('更新后会超出已有子区间，请先调整子区间');let node=p;const seen=new Set([old.id]);while(node){if(seen.has(node.id))throw new Error('父子区间不能形成循环');seen.add(node.id);node=R.segments.find(s=>s.id===node.parent_id);}}
  const item={...old,id:old?.id||crypto.randomUUID(),kind:$('segmentKind').value,label,start,end,parent_id:parent,entity:$('segmentEntity').value,value:$('segmentValue').value,certainty:$('segmentCertainty').value,outcome:$('segmentOutcome').value,attributes:old?.attributes||{}};
  reviewMutate(()=>{if(old)R.segments[R.segments.indexOf(old)]=item;else R.segments.push(item);});resetSegment();renderParentOptions();toast(old?'区间已更新，记得保存':'区间已添加，记得保存');
}
function deleteSegment(item){if(R.segments.some(s=>s.parent_id===item.id)&&!confirm('此区间有子区间。删除父级后，子区间会保留并解除父级关系，继续吗？'))return;reviewMutate(()=>{R.segments=R.segments.filter(s=>s.id!==item.id);for(const s of R.segments)if(s.parent_id===item.id)s.parent_id='';});if(R.editing===item.id)resetSegment();}
function renderReview(){
  if(!S.episode)return;renderParentOptions();
  const list=$('segmentList');list.replaceChildren();
  for(const s of [...R.segments].sort((a,b)=>a.start-b.start||b.end-a.end)){
    const item=document.createElement('div');item.className='annotation-item';item.style.setProperty('--track-color',kindColors[s.kind]);
    const head=document.createElement('div');head.className='annotation-item-head';head.append(reviewButton(s.label,()=>{pause();setFrame(s.start);editSegment(s);},'annotation-title'));
    const meta=document.createElement('span');meta.className='micro-label';meta.textContent=kindNames[s.kind];head.append(meta);
    const info=document.createElement('p');info.textContent=`[${s.start}, ${s.end}) · ${outcomeNames[s.outcome||'unknown']}${s.entity?' · '+s.entity:''}${s.parent_id?' · 有父级':''}`;
    const actions=document.createElement('div');actions.className='annotation-actions';actions.append(reviewButton('编辑',()=>editSegment(s)),reviewButton('删除',()=>deleteSegment(s),'text-button danger-text'));item.append(head,info,actions);list.append(item);
  }
  reviewEmpty(list,'还没有区间。可先标子任务，再在其内部标动作阶段。');
  const markers=$('markerList'),ticks=$('timelineMarkers');markers.replaceChildren();ticks.replaceChildren();
  S.markers.forEach((m,index)=>{const item=document.createElement('div');item.className='marker-item';const label=document.createElement('span');label.textContent=m.label+(m.entity?' · '+m.entity:'');item.append(reviewButton(String(m.frame),()=>{pause();setFrame(m.frame);}),label,reviewButton('编辑',()=>editMarker(m)),reviewButton('删除',()=>reviewMutate(()=>S.markers.splice(index,1)),'text-button danger-text'));markers.append(item);const tick=reviewButton('',()=>{pause();setFrame(m.frame);});tick.style.left=`${100*m.frame/Math.max(1,S.episode.length-1)}%`;tick.title=`${m.label} · 帧 ${m.frame}`;tick.setAttribute('aria-label',tick.title);ticks.append(tick);});
  reviewEmpty(markers,'还没有事件。暂停视频后可在当前帧添加。');
  renderTracks();renderRegions();
  const suggestions=new Set(['接近','抓取','抬起','搬运','释放','撤离','人工干预','画面丢失','时间异常']);
  for(const entry of Object.values(S.annotation?.episodes||{}))for(const s of entry.segments||[])suggestions.add(s.label);for(const s of R.segments)suggestions.add(s.label);
  $('annotationLabelSuggestions').replaceChildren(...[...suggestions].map(v=>new Option(v,v)));
  $('undoAnnotationBtn').disabled=!R.history.length;$('redoAnnotationBtn').disabled=!R.future.length;
}
function resetMarker(){R.editingMarker=null;R.eventDraft=false;for(const id of ['markerLabel','markerEntity','markerValue'])$(id).value='';$('markerCertainty').value='observed';text('addMarkerBtn','在当前帧添加事件');if($('cancelMarkerBtn'))$('cancelMarkerBtn').hidden=true;}
function editMarker(item){pause();setFrame(item.frame);reviewTab('events');R.editingMarker=item.id;R.eventDraft=false;for(const [id,value] of Object.entries({markerLabel:item.label,markerEntity:item.entity||'',markerValue:item.value||'',markerCertainty:item.certainty||'observed'}))$(id).value=value;text('addMarkerBtn','在当前帧更新事件');$('cancelMarkerBtn').hidden=false;}
function renderTracks(){
  const host=$('annotationTracks');host.replaceChildren();if(!S.episode)return;
  for(const kind of Object.keys(kindNames)){
    const items=R.segments.filter(s=>s.kind===kind);if(!items.length)continue;
    const row=document.createElement('div');row.className='track-row';const name=document.createElement('span');name.className='track-name';name.textContent=kindNames[kind];const lane=document.createElement('div');lane.className='track-lane';
    // Separate bars keep concurrent/nested intervals individually selectable.
    const levels=[];for(const s of [...items].sort((a,b)=>a.start-b.start)){let level=levels.findIndex(end=>end<=s.start);if(level<0)level=levels.length;levels[level]=s.end;const b=reviewButton(s.label,()=>{pause();setFrame(s.start);editSegment(s);},'track-bar');b.style.left=`${100*s.start/S.episode.length}%`;b.style.width=`${100*(s.end-s.start)/S.episode.length}%`;b.style.top=`${level*25}px`;b.style.setProperty('--track-color',kindColors[kind]);b.title=`${s.label} [${s.start}, ${s.end})`;lane.append(b);}
    lane.style.height=Math.max(25,levels.length*25)+'px';const cursor=document.createElement('i');cursor.className='track-cursor';cursor.style.left=`${100*S.frame/S.episode.length}%`;lane.append(cursor);row.append(name,lane);host.append(row);
  }
}
function regionOverlay(i){
  const image=window.WorkbenchTransport?.replayElement(i)||$('replayImage'+i),parent=image.parentElement;let svg=$('regionOverlay'+i);
  if(!svg){svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.id='regionOverlay'+i;svg.classList.add('region-overlay');svg.setAttribute('viewBox','0 0 1000 1000');svg.setAttribute('preserveAspectRatio','none');svg.setAttribute('aria-label','图像目标框标注层');parent.append(svg);installRegionDrawing(svg,i);}
  const pw=parent.clientWidth,ph=parent.clientHeight,ratio=(image.videoWidth||image.naturalWidth||640)/(image.videoHeight||image.naturalHeight||480);let w=pw,h=w/ratio;if(h>ph){h=ph;w=h*ratio;}Object.assign(svg.style,{left:(pw-w)/2+'px',top:(ph-h)/2+'px',width:w+'px',height:h+'px'});return svg;
}
function renderRegions(){
  const list=$('regionList');if(!list)return;list.replaceChildren();
  for(const item of R.regions){const row=document.createElement('div');row.className='annotation-item';const info=document.createElement('span');info.textContent=`${item.label} · ${shortName(item.camera)} · 帧 ${item.frame}`;row.append(info,reviewButton('定位',()=>{pause();$('replayCamera0').value=item.camera;S.lastImageStamp='';setFrame(item.frame);}),reviewButton('删除',()=>reviewMutate(()=>R.regions.splice(R.regions.indexOf(item),1)),'text-button danger-text'));list.append(row);}
  reviewEmpty(list,'还没有目标框。目标框使用图像内归一化坐标保存。');
  for(let i=0;i<2;i++){
    const image=window.WorkbenchTransport?.replayElement(i)||$('replayImage'+i),svg=regionOverlay(i),camera=$('replayCamera'+i).value;svg.replaceChildren();const ready=!image.hidden&&image.dataset.frame===String(S.frame)&&image.dataset.camera===camera;
    svg.hidden=!ready;svg.classList.toggle('drawing',ready&&R.tab==='spatial'&&$('drawRegionToggle').checked&&!S.playing);
    for(const item of R.regions.filter(r=>r.frame===S.frame&&r.camera===camera)){
      const rect=document.createElementNS(svg.namespaceURI,'rect');const [x,y,w,h]=item.bbox;for(const [k,v] of Object.entries({x:x*1000,y:y*1000,width:w*1000,height:h*1000}))rect.setAttribute(k,v);rect.classList.add('region-box');svg.append(rect);
      const label=document.createElementNS(svg.namespaceURI,'text');label.setAttribute('x',x*1000+5);label.setAttribute('y',Math.max(20,y*1000+25));label.textContent=item.label;svg.append(label);
    }
  }
}
function installRegionDrawing(svg,i){
  let start=null,draft=null,lockedFrame=null,lockedCamera=null;
  const point=e=>{const r=svg.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];};
  svg.onpointerdown=e=>{if(e.button!==0||!svg.classList.contains('drawing'))return;if(!$('regionLabel').value.trim())return toast('先填写目标标签',true);e.preventDefault();start=point(e);lockedFrame=S.frame;lockedCamera=$('replayCamera'+i).value;svg.setPointerCapture(e.pointerId);draft=document.createElementNS(svg.namespaceURI,'rect');draft.classList.add('region-box');svg.append(draft);};
  svg.onpointermove=e=>{if(!start)return;const p=point(e);for(const [k,v] of Object.entries({x:Math.min(p[0],start[0])*1000,y:Math.min(p[1],start[1])*1000,width:Math.abs(p[0]-start[0])*1000,height:Math.abs(p[1]-start[1])*1000}))draft.setAttribute(k,v);};
  svg.onpointerup=e=>{if(!start)return;const p=point(e),a=start;start=null;draft?.remove();if(lockedFrame!==S.frame||lockedCamera!==$('replayCamera'+i).value||S.playing)return;const box=[Math.min(a[0],p[0]),Math.min(a[1],p[1]),Math.abs(a[0]-p[0]),Math.abs(a[1]-p[1])];if(box[2]<.005||box[3]<.005)return;reviewMutate(()=>R.regions.push({id:crypto.randomUUID(),label:$('regionLabel').value.trim(),entity:$('regionEntity').value,certainty:$('regionCertainty').value,value:'',attributes:{},frame:lockedFrame,camera:lockedCamera,bbox:box}));};
  svg.onpointercancel=()=>{start=null;draft?.remove();};
}
function exportOptions(){const checked=id=>[...$(id).querySelectorAll('input:checked')].map(x=>x.value);return {preset:$('exportPreset').value,scope:$('exportScope').value,segment_label:$('exportSegmentLabel').value,outcomes:checked('exportOutcomes'),splits:checked('exportSplits'),cameras:checked('exportCameras'),prompt:$('exportPrompt').value,exclude_quality:$('exportExcludeQuality').value.split(/[,，]/).map(x=>x.trim()).filter(Boolean),context:Number($('exportContext').value),horizon:Number($('exportHorizon').value),stride:Number($('exportStride').value)};}
async function previewExport(){if(!S.dataset)throw new Error('请先加载数据集');if(S.dirty)throw new Error('请先保存当前标注');R.preview=await api('/api/export/preview',{dataset:S.dataset.id,options:exportOptions()});const p=R.preview;text('exportPreview',`${p.episodes} 个连续片段 · ${p.frames.toLocaleString()} 帧${p.windows?' · '+p.windows.toLocaleString()+' 个时序窗口':''}\n训练 ${p.splits.train} / 验证 ${p.splits.val} / 测试 ${p.splits.test} / 未划分 ${p.splits.unassigned}${p.warnings.length?'\n'+p.warnings.join('\n'):''}`);return p;}
function setExportPreset(){const preset=$('exportPreset').value;$('worldWindowFields').hidden=preset!=='world_model';const messages={act:'成功示范用于行为克隆；旧数据的“未知”结果可手动排除。子任务可从失败的整段示范中独立筛选。',vla:'使用明确任务指令；保留两路相机和通用动作字段。模型专用映射与归一化仍需在训练端配置。',world_model:'保留合格的成功和失败经历。排除质量区间后保持连续，不跨 episode／切口构造窗口。',custom:'自行组合范围、结果、划分、相机和任务文字。所有分层标注均另存，避免误作模型输入。'};text('exportPresetHint',messages[preset]);for(const box of $('exportOutcomes').querySelectorAll('input'))box.checked=preset==='world_model'||preset==='custom'||['success','unknown'].includes(box.value);for(const box of $('exportSplits').querySelectorAll('input'))box.checked=preset==='custom'||['train','unassigned'].includes(box.value);$('exportPrompt').value=preset==='vla'?'instruction':'original';invalidateExport();}
function initReview(){
  const tools=document.createElement('div');tools.className='annotation-history';tools.append(reviewButton('撤销',()=>reviewUndo()),reviewButton('重做',()=>reviewUndo(true)));tools.children[0].id='undoAnnotationBtn';tools.children[1].id='redoAnnotationBtn';$('annotationRevision').parentElement.after(tools);
  document.querySelectorAll('[data-annotation-tab]').forEach(b=>b.onclick=()=>reviewTab(b.dataset.annotationTab));
  for(const id of ['annotationTaskName','annotationInstruction','annotationGoal','annotationObjects','annotationOutcome','annotationSplit','annotationGroup','annotationAttributes'])$(id).addEventListener('input',markDirty);
  $('addSegmentBtn').onclick=safe(addSegment);$('cancelSegmentBtn').onclick=()=>{resetSegment();renderParentOptions();};
  $('segmentInBtn').onclick=()=>{pause();$('segmentStart').value=S.frame;};$('segmentOutBtn').onclick=()=>{pause();$('segmentEnd').value=S.frame+1;};
  const cancelMarker=reviewButton('取消事件编辑',resetMarker,'subtle-button full');cancelMarker.id='cancelMarkerBtn';cancelMarker.hidden=true;$('addMarkerBtn').after(cancelMarker);
  for(const element of document.querySelectorAll('[data-annotation-pane=segments] input,[data-annotation-pane=segments] select'))element.addEventListener('input',()=>{R.segmentDraft=true;markDirty();});
  for(const id of ['markerLabel','markerEntity','markerValue','markerCertainty'])$(id).addEventListener('input',()=>{R.eventDraft=true;markDirty();});
  $('addMarkerBtn').onclick=safe(()=>{if(!S.episode)throw new Error('请先加载片段');if(S.playing||S.renderedFrame!==S.frame)throw new Error('请暂停并等待当前帧加载完成');const label=$('markerLabel').value.trim();if(!label)throw new Error('请填写事件名称');const old=S.markers.find(m=>m.id===R.editingMarker);const item={...old,id:old?.id||crypto.randomUUID(),frame:S.frame,label,entity:$('markerEntity').value,value:$('markerValue').value,certainty:$('markerCertainty').value,attributes:old?.attributes||{}};reviewMutate(()=>{if(old)S.markers[S.markers.indexOf(old)]=item;else S.markers.push(item);});resetMarker();});
  $('drawRegionToggle').onchange=()=>{pause();renderRegions();};
  for(let i=0;i<2;i++)$('replayImage'+i).addEventListener('load',renderRegions);
  window.addEventListener('resize',renderRegions);
  for(const el of document.querySelectorAll('.export-panel input,.export-panel select'))el.addEventListener('input',invalidateExport);
  $('exportPreset').onchange=setExportPreset;$('exportScope').onchange=()=>{if($('exportScope').value==='episodes'&&$('exportPrompt').value==='segment')$('exportPrompt').value='original';invalidateExport();};
  $('previewExportBtn').onclick=safe(previewExport);
  $('exportBtn').onclick=safe(async()=>{if(!S.dataset)throw new Error('请先加载数据集');if(S.dirty)throw new Error('请先保存标注');if(!/^[a-zA-Z0-9_-]{1,80}$/.test($('exportName').value))throw new Error('新数据集名称使用 1–80 位字母、数字、下划线或短横线');if(!R.preview){await previewExport();toast('预览已生成，请核对后再次点击确认导出');return;}const result=await api('/api/export',{dataset:S.dataset.id,name:$('exportName').value,options:exportOptions(),plan_hash:R.preview.plan_hash});S.job=result.job;$('exportBtn').disabled=true;$('exportProgress').hidden=false;text('exportProgress','导出任务已启动，正在生成新数据集…');});
  document.addEventListener('keydown',e=>{if(S.page==='live')return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();safe(saveAnnotation)();return;}if(isTyping(e.target))return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();reviewUndo(e.shiftKey);}if(e.key==='['){pause();$('segmentStart').value=S.frame;reviewTab('segments');}if(e.key===']'){pause();$('segmentEnd').value=S.frame+1;reviewTab('segments');}});
  setExportPreset();
}
