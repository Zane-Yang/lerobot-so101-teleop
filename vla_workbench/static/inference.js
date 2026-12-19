'use strict';
const I={mode:'offline',active:false,busy:false,root:'',latest:null,history:[],lastTime:0,models:[],run:null,runBusy:false,runPolling:false,lastTrash:null};
function renderInferenceBadge(){text('connectionBadge',I.mode==='online'?(I.active&&I.latest?.online?'推理在线':'推理监看'):'离线分析');$('connectionBadge').className='badge '+(I.active&&I.latest?.online&&I.mode==='online'?'green':'');}
function setInferencePage(page){const on=page==='inference';$('inferencePanel').hidden=!on;document.querySelector('.annotation-panel').hidden=on;document.querySelector('.export-panel').hidden=on;document.querySelector('.replay-chart-panel').hidden=on;$('stopBtn').hidden=on;document.querySelector('.review-layout').classList.toggle('inference-layout',on);if(!on){I.active=false;document.querySelector('.review-layout').hidden=false;document.querySelector('.library-toolbar').hidden=false;}else setInferenceMode(I.mode);}
function setInferenceMode(mode){I.mode=mode;document.querySelector('.inference-runner').hidden=mode!=='online';document.querySelector('.library-toolbar').hidden=mode==='online';$('swapInferenceViewsBtn').hidden=mode!=='online';for(const b of $('inferenceMode').children)b.classList.toggle('selected',b.dataset.inferenceMode===mode);$('inferenceLiveControls').hidden=mode!=='online';$('inferenceLiveCameras').hidden=mode!=='online';document.querySelector('.review-layout').hidden=mode==='online';if(mode==='offline')I.active=false;renderInference();}
function inferenceRows(){
  if(I.mode==='online'){
    const rows=I.history;return {q:rows.map(r=>r.q),policy:rows.map(r=>r.policy),command:rows.map(r=>r.command),reference:rows.map(r=>r.reference),units:I.latest?.metadata?.joint_units||[],metadata:I.latest?.metadata||{},fps:5,verified:Boolean(I.latest?.metadata),tcp:false};
  }
  const ep=S.episode,trace=ep?.inference||{},tcp=$('inferenceSpace').value==='tcp';
  return {q:tcp?ep?.tcp:ep?.q,policy:trace[tcp?'policy_tcp':'policy'],command:trace[tcp?'command_tcp':'command'],reference:trace[tcp?'reference_tcp':'reference'],units:trace.units||[],metadata:trace.metadata||{},fps:ep?.fps||30,verified:trace.has_verified_trace,tcp};
}
function errorMetric(a,b,lag=0,rmse=false){if(!a||!b)return null;let total=0,count=0;const axis=Number($('inferenceAxis').value);for(let t=0;t+lag<b.length&&t<a.length;t++){const x=a[t]?.[axis],y=b[t+lag]?.[axis];if(Number.isFinite(x)&&Number.isFinite(y)){let d=x-y;if($('inferenceSpace').value==='tcp'&&axis>=3)d=((d+180)%360+360)%360-180;total+=rmse?d*d:Math.abs(d);count++;}}return count?(rmse?Math.sqrt(total/count):total/count):null;}
function renderInference(){
  if(S.page!=='inference')return;renderInferenceBadge();
  const tcp=$('inferenceSpace').value==='tcp';if(tcp&&(I.mode==='online'||!(S.episode?.inference?.units?.length===6&&S.episode.inference.units.slice(0,5).every(u=>u==='degree')))){$('inferenceSpace').value='joint';fillInferenceAxes();return;}
  const data=inferenceRows(),axis=Number($('inferenceAxis').value)||0;
  const has=key=>data[key]?.some(row=>row?.some(Number.isFinite));
  text('inferencePolicyStatus',has('policy')?'已记录':'未记录');text('inferenceCommandStatus',has('command')?'已记录':'未记录');
  const degree=data.units[axis]==='degree',unit=data.tcp?(axis<3?'mm':'°'):degree?'°':data.units[axis]==='0..100'?'0–100':'原始单位';
  const lag=Math.max(0,Math.min(30,Number($('inferenceLag').value)||0));
  const clamp=errorMetric(data.reference,data.command,0,false),tracking=I.mode==='online'?null:errorMetric(data.command,data.q,lag,true);
  const format=v=>v===null?'—':`${v.toFixed(2)} ${unit}`;
  text('inferenceClampError',format(clamp));text('inferenceTrackingError',format(tracking));
  text('inferenceChartUnit',`${$('inferenceAxis').selectedOptions[0]?.textContent||'关节'} · ${unit}${data.tcp?' · 当前模型映射的 FK 估算':''}`);
  const colors={policy:'#b39bff',command:'#4ba8ff',q:'#4de0c3',reference:'#eebc59'};
  const series=[];for(const key of ['policy','command','q','reference'])if(data[key])series.push({values:data[key].map(row=>row?.[axis]??NaN),color:colors[key],dashed:key==='policy'||key==='reference'});
  drawChart($('inferenceChart'),series,I.mode==='online'?{live:true,times:I.history.map(r=>r.localTime)}:{cursor:S.frame,fps:data.fps});
  const model=data.metadata.model?`模型：${data.metadata.model}`:'';
  text('inferenceSourceNote',data.metadata.kind==='synthetic_demo'?'合成演示信号 · 非真实策略运行':I.mode==='online'?(I.latest?.online?'推理进程在线 · 仅监看':'等待／推理已停止'):data.verified?'已识别策略执行记录':'未提供明确推理标记');
  text('inferenceFrameNote',I.mode==='online'?`最近 20 秒 · ${I.latest?.frame??0} 帧`:'点击曲线定位回放帧');
  text('inferenceAnalysisNote',(model?model+'。':'')+(data.metadata.kind==='synthetic_demo'?'本页信号由程序生成，仅展示策略目标、发送目标与反馈的数据结构，不代表真实运行。':data.verified?'策略目标为动作还原后的选中目标，可能来自动作队列；实际发送目标为驱动返回值，不代表已到位。':'旧数据 action 仅作为“记录参考”显示，不能据此认定是模型输出或最终发送目标。')+` 观测在命令之前读取；跟踪 RMSE 使用后移 ${lag} 帧的观测，仅供诊断，不代表精确时延或任务成功率。`+(I.mode==='online'?' 在线快照不是逐控制帧采样；跟踪 RMSE 留待离线逐帧记录计算。':'')+(data.tcp?' TCP 是当前模型和角度映射的估算，未测量真实末端位置。':''));
}
async function pollInferenceLive(){
  if(S.page!=='inference'||I.mode!=='online'||!I.active||I.busy)return;I.busy=true;
  try{
    const root=I.root;const value=await api('/api/inference/live?'+new URLSearchParams({root}));if(!I.active||I.root!==root)return;if(I.latest&&(I.latest.episode!==value.episode||value.frame<I.latest.frame))I.history=[];I.latest=value;
    text('inferenceLiveStatus',`${value.online?'在线':'已停止／等待更新'} · episode ${value.episode} · 帧 ${value.frame} · 更新距今 ${value.age_seconds}s。网页仅监看；策略启停在推理终端操作。`);
    if(value.time!==I.lastTime){I.lastTime=value.time;I.history.push({...value,localTime:performance.now()/1000});I.history=I.history.filter(r=>r.localTime>performance.now()/1000-20);
      await Promise.all([0,1].map(async index=>{const camera=value.cameras?.[index];if(!camera){$('inferenceLiveImage'+index).hidden=true;$('inferenceLiveEmpty'+index).hidden=false;return;}text('inferenceCameraLabel'+index,shortName(camera.key));await paintImage('inferenceLiveImage'+index,'/api/inference/image?'+new URLSearchParams({root:I.root,camera:camera.key,t:Date.now()}),'inferenceLiveEmpty'+index);}));
    }
    renderInference();
  }catch(error){if(I.latest)I.latest.online=false;renderInferenceBadge();text('inferenceLiveStatus',error.message);text('inferenceSourceNote','尚未接入推理进程');}finally{I.busy=false;}
}
function fillInferenceAxes(){const tcp=$('inferenceSpace').value==='tcp',value=$('inferenceAxis').value;$('inferenceAxis').replaceChildren(...(tcp?['X','Y','Z','Roll','Pitch','Yaw']:jointTitles).map((name,i)=>new Option(name,String(i))));$('inferenceAxis').value=value||'0';renderInference();}
function renderInferenceRunner(){
  const active=Boolean(I.run?.active),connected=S.state?.source==='hardware'&&S.state.connected;
  $('startInferenceBtn').disabled=active||I.runBusy||!connected;
  $('connectInferenceRobotBtn').disabled=active||I.runBusy;
  $('stopInferenceBtn').disabled=!active||Boolean(I.run?.stop_requested);
  text('inferenceDeviceStatus',active?'设备由推理进程独占 · 采集控制已锁定':connected?'真实 SO101 已连接 · 启动推理时自动交接相机与机械臂':'设备未连接');
  const labels={idle:'待启动',starting:'加载／启动中',running:'策略运行中',stopping:'正在停止并保存',completed:'已完成',stopped:'已停止',failed:'启动／执行失败',trashed:'已移入回收站'};
  text('inferenceRunBadge',labels[I.run?.status]||'待启动');
  $('inferenceRunBadge').className='badge '+(I.run?.status==='failed'?'red':active?'green':'');
  if(I.run?.root)text('inferenceRunStatus',`${labels[I.run.status]||I.run.status} · 结果目录：${I.run.root}${I.run.status==='starting'?' · 正在加载模型或连接设备，尚未收到首帧。':''}`);
  if(I.run?.log_tail)text('inferenceRunLog',I.run.log_tail);
  window.WorkbenchTransport?.decorate();
}
async function refreshInferenceModels(){
  const values=await api('/api/inference/models');I.models=Array.isArray(values)?values:[];
  const current=$('inferenceModelSelect').value;
  $('inferenceModelSelect').replaceChildren(new Option('选择本地模型…',''));
  for(const model of I.models)$('inferenceModelSelect').add(new Option(`${model.type.toUpperCase()} · ${model.name}`,model.path));
  $('inferenceModelSelect').value=current;
}
async function pollInferenceRun(){if(S.page!=='inference'||I.runPolling)return;I.runPolling=true;try{const before=I.run;I.run=await api('/api/inference/status');if(before?.active&&!I.run.active){await refreshDatasets();if(I.mode==='online'&&I.run.root)text('inferenceLiveStatus','推理已结束并保存。可切到离线回放，加载上方结果目录。');}renderInferenceRunner();}catch(error){text('inferenceRunStatus',error.message);}finally{I.runPolling=false;}}
function renderInferenceExecution(){
  const temporal=$('inferenceExecution').value==='act_temporal';
  $('inferenceTemporalField').hidden=!temporal;
  const mode=$('inferenceExecution').value;
  if(mode==='smolvla_rtc_aligned'||mode==='smolvla_rtc_fast'){
    text('inferenceExecutionHint','实验配置：按实际消耗动作衔接，不增加目标滤波，保持 30 Hz 和原限幅。'+(mode==='smolvla_rtc_fast'?'使用 5 步去噪，需对比速度与成功率。':'保留 10 步去噪，用于单独比较动作衔接。')+'可随时选回原 RTC；模型权重不变。');return;
  }
  if(mode==='smolvla_rtc_experimental'||mode==='smolvla_rtc_experimental_fast'){
    text('inferenceExecutionHint','实验配置：按实际消耗动作衔接，关节轻量平滑并限速 120°/s；夹爪不平滑，保持 30 Hz。'+(mode.endsWith('_fast')?'使用 5 步去噪，需对比速度与成功率。':'保留 10 步去噪。')+'可随时选回原 RTC；模型权重不变。');return;
  }
  text('inferenceExecutionHint',temporal?'仅适用于 ACT：每步重新预测并融合重叠动作，执行步数设为 1；不需重训。系数先用 0.01，需观察实时频率能否保持 30 Hz。':mode==='smolvla_rtc'?'后台提前计算下一动作块，按推理延迟衔接剩余动作；不需重训。':mode==='auto'?'SmolVLA 自动使用 RTC 异步执行；其他策略按模型原配置执行。':'同步执行原动作块，可能在重新计算时短暂停顿；用于对照，不修改模型文件。');
}
function initInference(){
  $('inferenceExecution').onchange=renderInferenceExecution;renderInferenceExecution();
  for(const camera of S.config.cameras){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.value=camera.name;input.checked=camera.enabled;label.append(input,document.createTextNode(shortName(camera.name)));$('inferenceRunCameras').append(label);}
  $('inferenceModelSelect').onchange=()=>{const model=I.models.find(m=>m.path===$('inferenceModelSelect').value);if(!model)return;$('inferenceModelPath').value=model.path;$('inferenceExecution').value=model.type==='smolvla'?'smolvla_rtc':model.type==='act'?'act_temporal':'checkpoint';renderInferenceExecution();for(const input of $('inferenceRunCameras').querySelectorAll('input'))input.checked=model.cameras.length?model.cameras.includes('observation.images.'+input.value):input.value==='global';};
  $('refreshInferenceModelsBtn').onclick=safe(refreshInferenceModels);
  $('connectInferenceRobotBtn').onclick=safe(async()=>{I.runBusy=true;renderInferenceRunner();try{if(!(S.state?.source==='hardware'&&S.state.connected))renderState(await api('/api/connect',{source:'hardware'}));toast('SO101 已连接，选择模型并填写任务后可开始推理');}finally{I.runBusy=false;renderInferenceRunner();}});
  $('startInferenceBtn').onclick=safe(async()=>{if(!$('inferenceDuration').reportValidity()||($('inferenceExecution').value==='act_temporal'&&!$('inferenceTemporalCoefficient').reportValidity()))return;let rename;try{rename=JSON.parse($('inferenceRenameMap').value||'{}');}catch{throw new Error('相机键映射不是有效的 JSON');}const model=$('inferenceModelPath').value.trim(),task=$('inferenceTask').value.trim();if(!model||!task)throw new Error('请选择模型并填写推理任务');I.runBusy=true;renderInferenceRunner();try{I.run=await api('/api/inference/start',{model,task,device:$('inferenceDevice').value,duration:Number($('inferenceDuration').value),cameras:[...$('inferenceRunCameras').querySelectorAll('input:checked')].map(x=>x.value),rename_map:rename,execution:$('inferenceExecution').value,temporal_coefficient:Number($('inferenceTemporalCoefficient').value)});I.root=I.run.root;$('inferenceLiveRoot').value=I.root;I.active=false;setInferenceMode('online');text('inferenceLiveStatus','推理正在启动。收到首帧后可点“开始监看”；不监看也会继续录制。');toast('已启动推理进程，点击停止推理可结束并保存记录');}finally{I.runBusy=false;renderInferenceRunner();}});
  $('stopInferenceBtn').onclick=safe(async()=>{I.run=await api('/api/inference/stop',{});renderInferenceRunner();});
  $('trashInferenceBtn').onclick=safe(async()=>{const root=I.mode==='online'?I.root:S.dataset?.root;if(!root)throw new Error('请先选择要移除的推理结果');if(!confirm(`将整个推理结果目录移入本地回收站？\n${root}\n可以恢复；正在运行的结果不能移除。`))return;I.lastTrash=await api('/api/inference/trash',{root});I.active=false;I.latest=null;I.history=[];if(S.dataset?.root===root){S.dataset=null;S.episode=null;S.annotation=null;S.replayVersion++;S.renderedFrame=null;$('episodeList').replaceChildren();$('replayImage0').hidden=true;$('replayImage1').hidden=true;$('datasetPath').value='';}text('inferenceSourceNote','结果已移入回收站');$('restoreInferenceBtn').hidden=false;await refreshDatasets();renderInference();toast('已移入本地回收站，原路径已移除');});
  $('restoreInferenceBtn').onclick=safe(async()=>{if(!I.lastTrash)return;const result=await api('/api/inference/restore',{id:I.lastTrash.id});$('restoreInferenceBtn').hidden=true;await refreshDatasets();if(I.mode==='offline'){$('datasetPath').value=result.original;await loadDataset(result.original);}toast('已恢复：'+result.original);});
  refreshInferenceModels().catch(error=>text('inferenceRunStatus','模型列表暂不可用：'+error.message));
  renderInferenceRunner();setInterval(pollInferenceRun,800);
  fillInferenceAxes();$('inferenceLiveRoot').value=localStorage.getItem('vla.inference.liveRoot')||'';
  for(const button of $('inferenceMode').children)button.onclick=()=>setInferenceMode(button.dataset.inferenceMode);
  $('inferenceAxis').onchange=renderInference;$('inferenceSpace').onchange=fillInferenceAxes;$('inferenceLag').oninput=renderInference;
  $('startInferenceLiveBtn').onclick=safe(async()=>{const root=$('inferenceLiveRoot').value.trim();if(!root)throw new Error('请填写正在录制的推理输出目录');I.root=root;I.active=true;I.latest=null;I.history=[];I.lastTime=0;localStorage.setItem('vla.inference.liveRoot',root);await pollInferenceLive();});
  $('stopInferenceLiveBtn').onclick=()=>{I.active=false;text('inferenceLiveStatus','已停止网页监看；终端中的策略执行不受影响。');};
  $('inferenceChart').onclick=event=>{if(I.mode!=='offline'||!S.episode)return;pause();const r=$('inferenceChart').getBoundingClientRect();setFrame((event.clientX-r.left-45)/(r.width-63)*(S.episode.length-1));};
  $('swapInferenceViewsBtn').onclick=()=>{const grid=$('inferenceLiveCameras');grid.append(grid.firstElementChild);};
  $('swapLiveViewsBtn').onclick=()=>{const grid=document.querySelector('.camera-panel .camera-grid');grid.append(grid.firstElementChild);localStorage.setItem('vla.live.swap',grid.firstElementChild.contains($('liveWrist'))?'1':'0');};
  if(localStorage.getItem('vla.live.swap')==='1'){const grid=document.querySelector('.camera-panel .camera-grid');grid.append(grid.firstElementChild);}
  setInterval(pollInferenceLive,250);
}
