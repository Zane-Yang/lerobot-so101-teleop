'use strict';
const $ = id => document.getElementById(id);
const colors = ['#4ba8ff','#eebc59','#43d9c0','#f08f91','#aa9cff','#91c6f8'];
const jointTitles = ['底座旋转','肩关节','肘关节','腕部俯仰','腕部旋转','夹爪'];
const jointKeys = [['a','d'],['s','w'],['j','l'],['k','i'],['u','o'],['b','m']];
const S = {page:'live', token:'', config:null, client:crypto.randomUUID(), seq:0, state:null,
  liveHistory:[], liveChart:'joint', replayChart:'joint', datasets:[], dataset:null, episode:null,
  annotation:null, annotationStatus:'pending', markers:[], frame:0, playing:false, dirty:false,
  liveImageBusy:false, replayImageBusy:false, replayVersion:0, loadingEpisode:false, cameraOn:false,
  activeJog:null, dragging:false, mouseDelta:[0,0], lastJog:0, job:null, replayImageTime:0,
  modeChanging:false, sourceEdited:false, sourceConnecting:false, sourceError:'',
  controlLease:null, controlPending:false, localStopReason:'', focusTimer:null,
  calibrationReference:null, calibrationCapture:null, calibrationGhost:-1,
  speedChanging:false,lastMouseJog:0,mouseBusy:false,recordPending:false,recordOperation:null};
let toastTimer;
const modelView=new RobotLineView($('modelCanvas'));
$('resetModelViewBtn').onclick=()=>modelView.reset();
function toast(message, error=false) { const el=$('toast'); el.textContent=message; el.classList.toggle('error',error); el.hidden=false; clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.hidden=true,error?7500:4000); }
async function api(path, body) {
  if(window.WorkbenchTransport)return window.WorkbenchTransport.api(path,body);
  const options = body===undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json','X-Workbench-Token':S.token},body:JSON.stringify(body)};
  const response=await fetch(path,options); const result=await response.json();
  if(!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
  return result;
}
function safe(fn) { return async (...args)=>{try{await fn(...args);}catch(error){toast(error.message,true);}}; }
function text(el, value){$(el).textContent=value;}
function shortName(camera){const key=camera.replace('observation.images.','');return {global:'全局相机（global）',wrist:'腕部相机（wrist）'}[key]||key;}
function currentEntry(){return S.annotation?.episodes?.[String(S.episode?.id)];}
function isTyping(target){return target?.closest?.('input,textarea,select,[contenteditable="true"],dialog');}
function ownControl(){return S.state?.armed && S.state.owner===S.client;}
function stopLocal(){$('viewPad')?.classList.remove('dragging');S.activeJog=null; S.dragging=false; S.mouseDelta=[0,0]; document.querySelectorAll('.jog-button').forEach(b=>b.classList.remove('pressed'));}
async function halt(reason='已手动暂停控制；重新启用后可继续操作。'){
  stopLocal();S.controlLease=null;S.localStopReason=reason;
  renderState(await api('/api/stop',{}));
}
function pause(){window.WorkbenchTransport?.pause();S.playing=false;text('playBtn','▶');if(S.episode)annotationFrameReady();}

async function changePage(page){
  if(page===S.page) return;
  if(S.dirty&&!confirm('当前标注尚未保存，切换页面将丢弃编辑。继续吗？')) return;
  const transitionControls=[...document.querySelectorAll('.nav'),$('datasetPath'),$('loadDatasetBtn'),$('datasetSelect')];
  transitionControls.forEach(el=>el.disabled=true);
  try{
  await halt(); pause(); S.page=page; S.dirty=false;window.scrollTo({top:0,behavior:'instant'});
  document.querySelectorAll('.nav').forEach(b=>b.classList.toggle('active',b.dataset.page===page));
  $('livePage').hidden=page!=='live'; $('reviewPage').hidden=page==='live';
  const copy={live:['采集工作台','看见每一次动作，让示范成为数据。','LIVE CAPTURE'],review:['数据审核室','逐帧观察、标注与筛选，留下值得学习的示范。','DATA REVIEW'],inference:['推理回放室','重看策略的每一次决策，从观测与动作中找到线索。','POLICY PLAYBACK']};
  const [title,description,breadcrumb]=copy[page];
  $('pageTitle').replaceChildren(document.createTextNode(title),Object.assign(document.createElement('span'),{className:'title-dot',textContent:'.'}));
  text('pageDescription',description);text('breadcrumb',breadcrumb); $('inferenceHint').hidden=page!=='inference';setInferencePage(page);
  if(page!=='live'){
    await refreshDatasets();
    const previousRoot=localStorage.getItem('vla.path.'+page);
    if(previousRoot){$('datasetPath').value=previousRoot;await loadDataset(previousRoot);}
    else if(page==='review'&&!S.dataset&&S.datasets.length){$('datasetPath').value=S.datasets[0].root;await loadDataset(S.datasets[0].root);}
    else if(page==='inference'){S.dataset=null;S.episode=null;S.annotation=null;$('datasetPath').value='';$('episodeList').replaceChildren();text('episodeTitle','选择推理记录');$('replayImage0').hidden=true;$('replayImage1').hidden=true;$('replayEmpty0').hidden=false;$('replayEmpty1').hidden=false;renderInference();}
    else if(S.episode) applyAnnotation();
  }
  requestAnimationFrame(drawAll);
  }finally{transitionControls.forEach(el=>el.disabled=false);}
}

function buildControls(){
  $('jointButtons').replaceChildren();
  jointTitles.forEach((title,index)=>{
    const row=document.createElement('div');row.className='joint-row';
    const name=document.createElement('div');name.className='joint-name';name.textContent=title;
    const small=document.createElement('small');small.textContent=S.config.robot[index===5?'gripper_step':'joint_step']+(index===5?' / 0–100':'° / step');name.append(small);
    const buttons=document.createElement('div');buttons.className='jog-buttons';
    [-1,1].forEach((direction,i)=>buttons.append(jogButton(direction<0?'−':'+',jointKeys[index][i],{joint:index,direction,kind:'joint'})));
    row.append(name,buttons);$('jointButtons').append(row);
  });
  $('tcpButtons').replaceChildren();
  [['X 平移','a','d'],['Y 平移','s','w'],['Z 平移','q','e'],['Roll','j','l'],['Pitch','k','i'],['Yaw','u','o']].forEach(([name,minus,plus],axis)=>{
    const row=document.createElement('div');row.className='joint-row';const title=document.createElement('div');title.className='joint-name';title.textContent=name;
    const buttons=document.createElement('div');buttons.className='jog-buttons';
    [-1,1].forEach((direction,i)=>buttons.append(jogButton(direction<0?'−':'+',i?plus:minus,{axis,direction,kind:'tcp'})));
    row.append(title,buttons);$('tcpButtons').append(row);
  });
  const grip=document.createElement('div');grip.className='joint-row';const name=document.createElement('span');name.textContent='夹爪';grip.append(name);
  const buttons=document.createElement('div');buttons.className='jog-buttons';buttons.append(jogButton('−','b',{kind:'gripper',joint:5,direction:-1}),jogButton('+','m',{kind:'gripper',joint:5,direction:1}));grip.append(buttons);$('tcpButtons').append(grip);
  $('jointCards').replaceChildren();
  jointTitles.forEach((title,i)=>{const card=document.createElement('div');card.className='joint-card';const label=document.createElement('div');const dot=document.createElement('i');dot.className='color-dot';dot.style.backgroundColor=colors[i];label.append(dot,document.createTextNode(title));const strong=document.createElement('strong');strong.id='q'+i;strong.textContent='—';const small=document.createElement('small');small.textContent=i===5?'%':'°';card.append(label,strong,small);$('jointCards').append(card);});
  text('targetFps',S.config.robot.fps);text('leaderPort',S.config.leader.port+' / '+S.config.leader.id);
  $('tcpPoseInputs').replaceChildren();
  ['X mm','Y mm','Z mm','Roll °','Pitch °','Yaw °'].forEach((label,i)=>{const field=document.createElement('label');field.textContent=label;const input=document.createElement('input');input.type='number';input.step='0.1';input.id='tcpPose'+i;input.setAttribute('aria-label','目标 '+label);field.append(input);$('tcpPoseInputs').append(field);});
}
function jogButton(label,key,command){
  const button=document.createElement('button');button.className='jog-button';button.type='button';button.setAttribute('aria-label',`${key} ${label}`);
  button.append(document.createTextNode(label+' '),Object.assign(document.createElement('kbd'),{textContent:key.toUpperCase()}));
  if(Number.isInteger(command.joint)){button.dataset.jogJoint=command.joint;button.dataset.jogDirection=command.direction;}
  button.addEventListener('pointerdown',event=>{event.preventDefault();if(!ownControl()){toast('先点击“启用本页面控制”');return;}button.setPointerCapture(event.pointerId);button.classList.add('pressed');S.activeJog=command;sendJog(command);});
  for(const kind of ['pointerup','pointercancel','lostpointercapture']) button.addEventListener(kind,()=>{S.activeJog=null;button.classList.remove('pressed');});
  return button;
}
async function sendJog(command){
  if(!ownControl()||S.page!=='live')return;
  const body={client:S.client,lease:S.state.lease,seq:++S.seq};
  if(command.kind==='joint'||command.kind==='gripper')Object.assign(body,command);
  else if(command.kind==='tcp'){
    const translation=[0,0,0],angular=[0,0,0];
    (command.axis<3?translation:angular)[command.axis%3]=command.direction*(command.axis<3?S.config.kinematics.tcp_step_mm:S.config.kinematics.rotation_step_deg);
    Object.assign(body,{translation,angular});
  }else if(command.kind==='view')Object.assign(body,command);
  try {await api('/api/jog',body);}catch(error){stopLocal();toast(error.message,true);}
}
function fillMotionSettings(){
  const r=S.config.robot,k=S.config.kinematics;
  for(const [id,value] of Object.entries({jointSpeedInput:r.max_joint_speed,mouseSensitivityInput:r.mouse_sensitivity??.12,jointStepInput:r.joint_step,tcpStepInput:k.tcp_step_mm,rotationStepInput:k.rotation_step_deg}))$(id).value=value;
  text('tcpStepLabel',k.tcp_step_mm);text('rotationStepLabel',k.rotation_step_deg);
}
function takeMouseIncrement(){
  const gain=S.config.robot.mouse_sensitivity??.12;
  if(S.shift)S.mouseDelta[1]=0;
  const [dx,dy]=S.mouseDelta;
  const norm=Math.hypot(dx,dy)*gain,fraction=norm>0?Math.min(1,3/norm):0;
  S.mouseDelta=S.mouseDelta.map(x=>x*(1-fraction));
  return S.shift?[dx*gain*fraction,0,0]:[0,dy*gain*fraction,dx*gain*fraction];
}
let leaderCalibrationTimer=null,leaderCalibrationBusy=false,leaderCalibrationActive=false;
function renderLeaderCalibration(value){
  leaderCalibrationActive=value.active;
  text('leaderCalibrationDevice',value.device?`主臂：${value.device.port} · ID：${value.device.id}`:`主臂：${S.config.leader.port} · ID：${S.config.leader.id}`);
  text('leaderCalibrationLog',value.log||'尚未启动');
  const labels={existing:'已找到标定文件：仅当确认属于这台主臂时恢复；新主臂请选择重新标定。',middle:'托住主臂，将各关节摆到各自活动范围中间，再点击继续。',ranges:'依次缓慢活动底座、肩、肘、腕俯仰和夹爪，覆盖允许的完整行程；腕旋转无需采集。完成后点击保存。'};
  text('leaderCalibrationStep',value.active?(labels[value.waiting]||'程序正在处理，请等待提示…'):value.returncode===0?'主臂标定已保存。关闭此窗口，连接从臂并选择主臂遥操作即可。':value.returncode!=null?'标定已取消或失败，请查看程序输出，确认设备后重试。':'点击开始后按提示手动操作主臂。');
  $('startLeaderCalibrationBtn').hidden=value.active;
  $('restoreLeaderCalibrationBtn').hidden=$('newLeaderCalibrationBtn').hidden=!(value.active&&value.waiting==='existing');
  $('continueLeaderCalibrationBtn').hidden=!(value.active&&['middle','ranges'].includes(value.waiting));
  text('continueLeaderCalibrationBtn',value.waiting==='ranges'?'范围采集完成，保存':'摆位完成，继续');
  $('stopLeaderCalibrationBtn').hidden=!value.active;
}
async function pollLeaderCalibration(){if(leaderCalibrationBusy)return;leaderCalibrationBusy=true;try{renderLeaderCalibration(await api('/api/leader-calibration'));}finally{leaderCalibrationBusy=false;}}
async function leaderCalibrationAction(path,body){
  for(const id of ['startLeaderCalibrationBtn','restoreLeaderCalibrationBtn','newLeaderCalibrationBtn','continueLeaderCalibrationBtn','stopLeaderCalibrationBtn'])$(id).disabled=true;
  try{renderLeaderCalibration(await api(path,body));}finally{for(const id of ['startLeaderCalibrationBtn','restoreLeaderCalibrationBtn','newLeaderCalibrationBtn','continueLeaderCalibrationBtn','stopLeaderCalibrationBtn'])$(id).disabled=false;}
}
function renderCaptureControls(){
  const recording=Boolean(S.state?.recording),pending=S.recordPending;
  $('recordBtn').hidden=recording;$('recordActions').hidden=!recording;
  for(const id of ['recordBtn','saveRecordBtn','discardRecordBtn'])$(id).disabled=pending||!S.state;
  $('recordBtn').textContent=S.recordOperation==='start'?'正在准备…':'开始记录';
  $('saveRecordBtn').textContent=S.recordOperation==='stop'?'正在保存…':'保存并结束';
  $('discardRecordBtn').textContent=S.recordOperation==='discard'?'正在丢弃…':'丢弃片段';
  $('sessionName').disabled=$('taskInput').disabled=$('captureDatasetSelect').disabled=recording||pending;
  $('armBtn').disabled=S.controlPending||pending;
  text('captureBadge',pending?(S.recordOperation==='start'?'正在准备':'正在结束'):recording?`第 ${Number(S.state.record_episode??0)+1} 条 · ${S.state.recorded_frames} 帧`:S.state?.record_dataset=== $('sessionName').value?`已保存 ${S.state.record_total_episodes??0} 条`:'待录制');
  $('captureBadge').className='badge '+(recording?'capture-recording':'');
  $('captureToolbar').classList.toggle('is-recording',recording);$('captureToolbar').setAttribute('aria-busy',String(pending));
  const task=$('taskInput').value.trim(),name=$('sessionName').value.trim();text('captureTaskPreview',(name?'数据集：'+name+' · ':'')+(task?'任务：'+task:'尚未填写任务描述'));$('captureTaskPreview').title=(name?name+' · ':'')+task;
  text('captureArmBtn',ownControl()?'暂停控制':'启用控制');$('captureArmBtn').disabled=S.controlPending||pending||Boolean(S.state?.armed&&!ownControl());
}
async function startRecording(){
  if(S.recordPending||S.state?.recording)return;
  if(!S.state)throw new Error('请等待工作台状态加载完成');
  if(!$('taskInput').value.trim()){$('captureSettings').open=true;$('taskInput').focus();throw new Error('请先填写任务描述');}
  S.recordPending=true;S.recordOperation='start';$('captureSettings').open=false;renderCaptureControls();
  try{const result=await api('/api/record/start',{name:$('sessionName').value,task:$('taskInput').value});$('sessionName').value=result.name||result.root.split('/').pop();renderState(result.state);toast(ownControl()?'已开始录制；Ctrl+Enter 保存并结束':'已开始录制；可在上方启用控制，Ctrl+Enter 保存并结束');}
  finally{S.recordPending=false;S.recordOperation=null;renderCaptureControls();}
}
async function finishRecording(discard=false){
  if(S.recordPending||!S.state?.recording)return;
  S.recordPending=true;S.recordOperation=discard?'discard':'stop';renderCaptureControls();
  try{await halt('录制结束，控制已暂停；下一条可在录制栏重新启用。');const result=await api('/api/record/stop',{discard});renderState(await api('/api/state'));toast((result.discarded?'已丢弃当前片段':`已保存第 ${result.episode_index+1} 条 · ${result.frames} 帧`)+` · 数据集共 ${result.total_episodes} 条`);refreshCaptureDatasets().catch(error=>toast(error.message,true));if(result.annotation_warning)toast(result.annotation_warning,true);if(!discard&&result.slow_intervals)toast(`已保存，检测到 ${result.slow_intervals} 个慢采样间隔，请审核 workbench_timing.json`,true);}
  finally{S.recordPending=false;S.recordOperation=null;renderCaptureControls();}
}
async function refreshCaptureDatasets(){const items=await api('/api/record/datasets');$('captureDatasetSelect').replaceChildren(new Option('选择已有数据集…',''));for(const d of items)$('captureDatasetSelect').add(new Option(`${d.name} · ${d.episodes} 条 · ${d.source==='hardware'?'真机':'演示'}`,d.name));$('captureDatasetSelect').value=$('sessionName').value;}
async function toggleRecording(){if(S.recordPending)return;if(S.state?.recording)await finishRecording(false);else await startRecording();}

function renderState(state){
  // A slow GET from before /arm or /stop must not undo the newer response.
  if(S.state&&Number.isFinite(state.time)&&Number.isFinite(S.state.time)&&state.time<S.state.time)return;
  const firstState=S.state===null;
  const wasOwnControl=ownControl();
  const changedMode=S.state?.mode!==state.mode;S.state=state;
  if(S.controlLease&&(!state.armed||state.owner!==S.client||state.lease!==S.controlLease))S.controlLease=null;
  if(wasOwnControl&&!state.armed&&!state.error&&!S.localStopReason)S.localStopReason='控制已被暂停；可能有其他页面发送了停止请求，请重新启用。';
  if(firstState&&!S.sourceEdited&&$('sourceSelect').value!==state.source)$('sourceSelect').value=state.source;
  renderSourceStatus();
  text('fpsValue',state.fps.toFixed(1));text('recordFrames',state.recorded_frames);
  text('recordStatus',state.recording?'正在写入当前片段':'准备好下一条示范');$('recordDot').style.backgroundColor=state.recording?'#c3704d':'#54a67b';
  renderCaptureControls();
  if(S.page!=='inference'){text('connectionBadge',state.source==='demo'?'演示模式':'真实 SO101');$('connectionBadge').className='badge '+(state.source==='demo'?'amber':'green');}else renderInferenceBadge();
  $('armBadge').className='badge '+(state.armed?'green':'');text('armBadge',state.armed?(state.owner===S.client?'本页面控制中':'其他页面控制中'):'未启用控制');
  text('armBtn',ownControl()?'暂停本页面控制':'启用本页面控制 ');$('armBtn').classList.toggle('armed',ownControl());document.body.classList.toggle('motion-armed',ownControl());
  $('armBtn').disabled=S.controlPending||S.recordPending;
  const status=$('controlStatus');status.classList.toggle('error',Boolean(state.error));
  status.textContent=state.error?'已停控：'+state.error:ownControl()?'控制已启用 · 请保持网页获得焦点，使用键盘或关节 −/+ 按钮。':state.armed?'其他页面正在控制设备。':S.localStopReason||'尚未启用；请选择控制方式后启用本页面控制。';
  const names={joints:'关节步进',tcp:'TCP 增量',view:'工具视角',leader:'主臂遥操作'};text('inputValue',names[state.mode]);text('inputSub',state.mode==='leader'?'外部适配器 · SO101 Leader':'键盘 · 鼠标');
  // Avoid rewriting native selects during telemetry refresh: it can interfere
  // with open popups or overwrite a pending choice. Update only on a real change.
  if(!S.modeChanging&&document.activeElement?.tagName!=='SELECT'&&$('modeSelect').value!==state.mode){
    $('modeSelect').value=state.mode;
  }
  $('jointControls').hidden=state.mode!=='joints';$('tcpControls').hidden=state.mode!=='tcp';$('viewControls').hidden=state.mode!=='view';$('leaderControls').hidden=state.mode!=='leader';
  if(state.tcp)text('tcpValue',state.tcp.slice(0,3).map(x=>x.toFixed(1)).join(' / '));
  text('tcpNote',(state.tcp_verified?'FK · 已验证映射':'FK · 待验证映射')+(state.ik?` · IK 残差 ${state.ik.position_mm} mm / ${state.ik.orientation_deg}°`:'')+(state.tcp_tracking_mm!=null?` · 编码器估算跟踪差 ${state.tcp_tracking_mm} mm`:''));
  state.q.forEach((q,i)=>text('q'+i,q.toFixed(1)));
  if(state.joint_limits){
    document.querySelectorAll('[data-jog-joint]').forEach(button=>{
      const joint=Number(button.dataset.jogJoint),direction=Number(button.dataset.jogDirection);
      const [lower,upper]=state.joint_limits;
      const atLimit=direction<0?state.q[joint]<=lower[joint]+.1:state.q[joint]>=upper[joint]-.1;
      button.disabled=ownControl()&&atLimit;
      button.title=(state.limits_source==='servo_calibration'?'舵机标定':'模型')+`范围 [${lower[joint].toFixed(1)}, ${upper[joint].toFixed(1)}]`+(atLimit?'；此方向已到限位':'');
    });
  }
  const speed=state.speed_profile||S.config.robot.speed_profile||'precision';
  if(!S.speedChanging&&document.activeElement!==$('controlSpeedSelect')&&$('controlSpeedSelect').value!==speed)$('controlSpeedSelect').value=speed;
  const labels={precision:'精细',normal:'标准',fast:'快速',high:'高速',custom:'自定义'};
  text('speedHint',`${labels[speed]}档 · 目标速度上限 ${S.config.robot.max_joint_speed}°/s；鼠标 ${S.config.robot.mouse_sensitivity??.12}°/像素；轻点小步，长按连续移动。`);
  if($('calibrationDialog').open){
    for(let i=0;i<5;i++)if($('calibrationQ'+i))text('calibrationQ'+i,state.q[i].toFixed(2)+'°');
    text('calibrationArmBtn',ownControl()?'暂停摆位控制':'启用关节摆位');
    $('saveReferenceBtn').disabled=state.armed;
  }
  renderCameraState(state);
  if(typeof renderInferenceRunner==='function')renderInferenceRunner();
  if(changedMode){
    stopLocal();setLiveChart(['tcp','view'].includes(state.mode)?'tcp':'joint');
    document.body.classList.remove('view-expanded');$('expandViewBtn').setAttribute('aria-expanded','false');
  }
  renderLiveValues();
  const error=state.q.map((q,i)=>Math.abs((state.commanded||state.target)[i]-q));
  const lag=error.slice(0,5).map((value,i)=>({value,i})).filter(item=>item.value>=3);
  const history=S.liveHistory.filter(row=>row.time>performance.now()/1000-1);
  const sustained=(ownControl()?lag:[]).filter(item=>history.length>=5&&history.every(row=>Math.abs((row.commanded||row.q)[item.i]-row.q[item.i])>=3));
  text('trackingStatus',sustained.length?'跟踪偏差较大：'+sustained.map(item=>`${jointTitles[item.i]} ${item.value.toFixed(1)}°`).join(' / ')+'。请暂停并检查负载、供电、机械干涉及舵机设置；网页速度档不改变扭矩。':ownControl()?`已发送目标与实测最大偏差 ${Math.max(...error.slice(0,5)).toFixed(1)}° · 关节图虚线可对照目标`:'启控后显示目标跟踪情况；速度上限不等于舵机实际速度或扭矩。');
  $('trackingStatus').classList.toggle('warning',Boolean(sustained.length));
  window.WorkbenchTransport?.decorate();
}
function renderCameraState(state){
  S.cameraOn=Boolean(state.cameras_active);text('cameraBtn',S.cameraOn?'关闭真实相机 ':'打开真实相机 ');
  const cameraReal=state.image_sources?.global==='camera'||Boolean(state.cameras_active&&state.camera_status?.global);
  const showModel=state.source==='demo'&&!cameraReal;
  $('modelCanvas').hidden=!showModel;$('resetModelViewBtn').hidden=!showModel;
  const globalDelayed=renderLiveCameraSlot('liveGlobal','globalEmpty','global',showModel);
  if(showModel)modelView.update(state.model_view); text('liveCameraLabel',cameraReal?'真实相机':(state.source==='demo'?(state.model_view?.schematic?'简化连杆示意':'3D 连杆 / XML'):'等待相机'));
  text('globalCaption',cameraReal?(globalDelayed?'画面延迟 · 显示上一帧':'全局相机 · RGB OBSERVATION'):(state.source==='demo'?'MODEL 3D · 非真机画面':'等待真实相机'));
  text('cameraHint',Object.keys(state.camera_errors).length?Object.entries(state.camera_errors).map(([k,v])=>`${k}: ${v}`).join('；'):(state.source==='demo'?'演示机械臂 · 不驱动真实设备':'真机已连接')+(Object.entries(state.camera_status||{}).map(([name,value])=>` · ${shortName(name)}: 实测 ${value.fps} FPS / 设备报告 ${value.reported_fps??'?'} FPS / ${value.format||'未知格式'}（请求 ${value.requested_format||'未记录'}） / 帧龄 ${value.age_ms} ms / 取帧 ${value.read_ms??'?'} ms${value.age_ms>=500?'（帧已过期）':''}${value.rate_control_warning?' · '+value.rate_control_warning:''}`).join('')));
}
let cameraStatusBusy=false;
async function pollCameraState(){
  if(S.page!=='live'||!S.state||cameraStatusBusy)return;
  cameraStatusBusy=true;
  try{const value=await api('/api/cameras/status');
    // In demo mode, no real streams means the model keeps its synthetic slot.
    S.state.camera_status=value.camera_status||{};S.state.camera_errors=value.camera_errors||{};
    S.state.cameras_active=value.cameras_active;
    if(value.cameras_active||S.state.source!=='demo')S.state.cameras=value.cameras||[];
    renderCameraState(S.state);
  }catch(error){text('cameraHint','相机状态读取失败：'+error.message);}
  finally{cameraStatusBusy=false;}
}
function renderSourceStatus(){
  const source=$('sourceSelect').value;
  document.querySelectorAll('[data-device-source]').forEach(button=>{
    const selected=button.dataset.deviceSource===source;
    button.classList.toggle('selected',selected);
    button.setAttribute('aria-pressed',String(selected));
    button.disabled=S.sourceConnecting;
  });
  const connected=S.state?.source==='hardware'&&S.state.connected;
  const button=$('connectBtn');button.disabled=S.sourceConnecting;
  text('connectBtn',S.sourceConnecting?'处理中…':connected?'断开机械臂':'连接');
  const detail=$('sourceDetail');detail.classList.toggle('connection-error',Boolean(S.sourceError));
  if(S.sourceError){detail.textContent='设备操作失败：'+S.sourceError;return;}
  if(S.sourceConnecting){detail.textContent='正在连接／断开设备，请稍候…';return;}
  if(connected){detail.textContent=`服务已连接真机 · ${S.config.robot.port} · ${S.config.robot.id}；启用控制后才发送运动指令。`;return;}
  detail.textContent=source==='hardware'?`已选择真机，尚未连接。确认串口 ${S.config.robot.port} 后点击“连接”。`:'当前为演示设备，不驱动真实机械臂。';
}
let polling=false,lastError='';
async function pollState(){
  if(polling)return;polling=true;
  try{const state=await api('/api/state');renderState(state);if(S.page==='live'){
    S.liveHistory.push({time:performance.now()/1000,q:state.q,tcp:state.tcp,commanded:state.commanded||state.target});const now=performance.now()/1000;
    S.liveHistory=S.liveHistory.filter(row=>row.time>now-20);drawLiveChart();
    if(state.error&&state.error!==lastError){toast(state.error,true);lastError=state.error;}
  }}catch(error){stopLocal();text('connectionBadge','服务连接中断');$('connectionBadge').className='badge red';if(S.state)S.state.armed=false;}finally{polling=false;}
}
function renderLiveCameraSlot(imageId,emptyId,name,showModel=false){
  const image=$(imageId),empty=$(emptyId),state=S.state;
  const fresh=state?.cameras.includes(name),running=Boolean(state?.cameras_active&&state?.camera_status?.[name]);
  const cached=Boolean(image.dataset.objectUrl),visible=!showModel&&cached&&(fresh||running);
  image.hidden=!visible;empty.hidden=showModel||visible;
  image.classList.toggle('stale-frame',visible&&!fresh);
  return visible&&!fresh;
}
async function paintImage(id,url,emptyId,valid=()=>true){
  const image=$(id),empty=$(emptyId);
  const controller=new AbortController(),timer=['liveGlobal','liveWrist'].includes(id)?setTimeout(()=>controller.abort(),2000):null;
  try{const response=await fetch(url,{signal:controller.signal});if(!response.ok){const error=await response.json();throw new Error(error.error);}
    const blob=await response.blob();if(!valid())return false;const object=URL.createObjectURL(blob);
    const previous=image.dataset.objectUrl;const next=new Image();next.src=object;try{await next.decode();}catch(error){URL.revokeObjectURL(object);throw error;}if(!valid()){URL.revokeObjectURL(object);return false;}image.src=object;image.dataset.objectUrl=object;image.dataset.displayedAt=String(performance.now());image.title='';image.hidden=false;empty.hidden=true;
    if(previous)URL.revokeObjectURL(previous);return true;
  }catch(error){if(valid()){const retain=image.dataset.objectUrl&&((['liveGlobal','liveWrist'].includes(id)&&S.state?.cameras_active)||(id==='calibrationGlobal'&&performance.now()-Number(image.dataset.displayedAt)<1500));if(retain){image.hidden=false;empty.hidden=true;image.title='图像更新失败，保留上一帧：'+error.message;}else{image.hidden=true;empty.hidden=false;empty.textContent=error.message;}}return false;}finally{if(timer!==null)clearTimeout(timer);}
}
async function liveImages(){
  if(S.page!=='live'||S.liveImageBusy||!S.state)return;
  S.liveImageBusy=true;
  try{const available=S.state.cameras;const tasks=[];
    if(available.includes('global')&&$('modelCanvas').hidden)tasks.push(paintImage('liveGlobal','/api/image?camera=global&t='+Date.now(),'globalEmpty'));
    else{renderLiveCameraSlot('liveGlobal','globalEmpty','global',!$('modelCanvas').hidden);}
    if(available.includes('wrist')){tasks.push(paintImage('liveWrist','/api/image?camera=wrist&t='+Date.now(),'wristEmpty'));text('wristLabel','真实相机');}
    else{const delayed=renderLiveCameraSlot('liveWrist','wristEmpty','wrist');text('wristLabel',delayed?'画面延迟 · 上一帧':'预留通道');}
    if($('calibrationDialog').open&&available.includes('global'))tasks.push(paintImage('calibrationGlobal','/api/image?camera=global&t='+Date.now(),'calibrationCameraEmpty'));
    await Promise.all(tasks);
  }finally{S.liveImageBusy=false;}
}

async function refreshDatasets(){S.datasets=await api('/api/datasets');$('datasetSelect').replaceChildren(new Option('选择本地数据集…',''));S.datasets.forEach(d=>$('datasetSelect').add(new Option(`${d.name} · ${d.episodes} 条`,d.root)));if(S.dataset)$('datasetSelect').value=S.dataset.root;}
async function loadDataset(root){
  if(S.dirty&&!confirm('当前标注未保存，继续加载？'))return;
  if(S.loadingDataset)return;S.loadingDataset=true;document.body.classList.add('dataset-loading');
  try{
  pause();const result=await api('/api/datasets/load',{root});S.dataset=result.dataset;S.annotation=result.annotation;S.dirty=false;
  localStorage.setItem('vla.path.'+S.page,root);$('datasetPath').value=S.dataset.root;$('datasetSelect').value=S.dataset.root;
  text('episodeCount',String(S.dataset.total_episodes).padStart(2,'0'));
  text('librarySummary',`${S.dataset.total_episodes} 条 · ${S.dataset.total_frames.toLocaleString()} 帧（元数据）`);
  text('annotationRevision','REV '+S.annotation.revision);renderEpisodes();
  if(S.annotation.stale)toast('标注的源数据指纹过期，导出和保存将被阻止',true);
  if(S.dataset.episodes.length)await loadEpisode(S.dataset.episodes[0].id);
  }finally{S.loadingDataset=false;document.body.classList.remove('dataset-loading');}
}
function renderEpisodes(){
  const list=$('episodeList');list.replaceChildren();const filter=$('episodeFilter').value;
  (S.dataset?.episodes||[]).forEach(ep=>{const entry=S.annotation?.episodes?.[String(ep.id)],status=entry?.status||'pending';if(filter!=='all'&&status!==filter)return;
    const button=document.createElement('button');button.className='episode-item'+(S.episode?.id===ep.id?' active':'');button.dataset.episode=ep.id;
    const number=document.createElement('div');number.className='episode-number';number.textContent=String(ep.id).padStart(3,'0');
    const name=document.createElement('div');const strong=document.createElement('strong');strong.textContent='Episode '+String(ep.id).padStart(3,'0');const small=document.createElement('small');small.textContent=`${ep.length} 帧 · ${(ep.length/S.dataset.fps).toFixed(1)} s`;name.append(strong,small);
    const badge=document.createElement('span');badge.className='episode-status '+status;badge.textContent={pending:'○',accepted:'✓',rejected:'×'}[status];button.append(number,name,badge);button.onclick=safe(()=>loadEpisode(ep.id));list.append(button);
  });
  if(!list.children.length)list.append(Object.assign(document.createElement('div'),{className:'empty-state',textContent:'没有符合筛选条件的片段'}));
}
async function loadEpisode(eid){
  if(S.loadingEpisode)return;
  if(S.dirty&&!confirm('当前标注未保存，切换片段将丢弃编辑。继续吗？'))return;
  pause();S.loadingEpisode=true;document.body.classList.add('dataset-loading');
  try{const result=await api('/api/episode?'+new URLSearchParams({dataset:S.dataset.id,episode:eid,view:S.page}));S.episode=result;S.frame=0;S.renderedFrame=null;S.replayVersion++;S.lastImageStamp='';S.dirty=false;
    text('episodeTitle','Episode '+String(eid).padStart(3,'0'));text('episodeTask',S.dataset.episodes.find(e=>e.id===eid)?.tasks?.[0]||'');
    text('replayBadge',`${result.fps} FPS · ${result.length} 帧`);$('replayBadge').className='badge '+(result.warnings.length?'amber':'green');
    $('replayWarning').hidden=!result.warnings.length;text('replayWarning',result.warnings.join('；'));
    $('timelineSlider').max=result.length-1;text('totalFrame',String(result.length-1).padStart(4,'0'));
    for(let i=0;i<2;i++){
      const select=$('replayCamera'+i);select.replaceChildren(new Option(i?'未采集 / 不显示':'选择相机',''));
      S.dataset.cameras.forEach(camera=>select.add(new Option(shortName(camera),camera)));select.value=S.dataset.cameras[i]||'';
    }
    applyAnnotation();renderEpisodes();renderReplayLegend();setFrame(0);if(S.page==='inference')renderInference();
  }finally{S.loadingEpisode=false;if(!S.loadingDataset)document.body.classList.remove('dataset-loading');}
}
function applyAnnotation(){
  if(!S.episode)return;const entry=currentEntry();S.annotationStatus=entry?.status||'pending';S.markers=structuredClone(entry?.markers||[]);
  $('trimStart').value=entry?.start??0;$('trimEnd').value=entry?.end??S.episode.length;$('trimEnd').max=S.episode.length;$('trimStart').max=S.episode.length-1;
  $('notesInput').value=entry?.notes||'';loadReview(entry);S.dirty=false;renderAnnotation();text('annotationSaveStatus','源数据保持只读');
}
function renderAnnotation(){
  document.querySelectorAll('[data-status]').forEach(button=>button.classList.toggle('selected',button.dataset.status===S.annotationStatus));
  const start=Number($('trimStart').value),end=Number($('trimEnd').value);text('keepRangeLabel',`保留 [${start}, ${end}) · ${Math.max(0,end-start)} 帧`);
  renderReview();drawReplayChart();
}
function markDirty(){S.dirty=true;text('annotationSaveStatus','有未保存修改');invalidateExport();}
function setFrame(value){if(!S.episode)return;S.frame=Math.max(0,Math.min(S.episode.length-1,Math.round(value)));$('timelineSlider').value=S.frame;text('currentFrame',String(S.frame).padStart(4,'0'));text('frameSeconds',(S.frame/S.episode.fps).toFixed(2)+' s');annotationFrameReady();renderTracks();renderRegions();drawReplayChart();if(S.page==='inference')renderInference();}
function annotationFrameReady(){const ready=!S.playing&&S.renderedFrame===S.frame;for(const id of ['setInBtn','setOutBtn','addMarkerBtn'])$(id).disabled=!ready;}
async function replayImages(){
  if(window.WorkbenchTransport)return window.WorkbenchTransport.replayImages();
  if(S.page==='live'||!S.episode||S.replayImageBusy)return;const stamp=`${S.replayVersion}:${S.dataset.id}:${S.episode.id}:${S.frame}:${$('replayCamera0').value}:${$('replayCamera1').value}`;
  if(S.lastImageStamp===stamp)return;S.lastImageStamp=stamp;S.replayImageBusy=true;
  const requestVersion=S.replayVersion,frame=S.frame,dataset=S.dataset.id,episode=S.episode.id;
  try{await Promise.all([0,1].map(async i=>{const camera=$('replayCamera'+i).value;if(!camera){$('replayImage'+i).hidden=true;$('replayEmpty'+i).hidden=false;return;}
    const ok=await paintImage('replayImage'+i,'/api/image?'+new URLSearchParams({dataset,episode,frame,camera}),'replayEmpty'+i,()=>requestVersion===S.replayVersion);
    if(ok){$('replayImage'+i).dataset.frame=frame;$('replayImage'+i).dataset.camera=camera;renderRegions();let caption=$('replayFrameLabel'+i);if(!caption){caption=document.createElement('span');caption.id='replayFrameLabel'+i;caption.className='image-caption';$('replayImage'+i).parentElement.append(caption);}caption.textContent='FRAME '+String(frame).padStart(4,'0');if(i===0)S.renderedFrame=frame;}
  }));annotationFrameReady();}finally{S.replayImageBusy=false;if(requestVersion!==S.replayVersion)S.lastImageStamp='';}
}
let playStart=0,playBase=0;
function togglePlay(){if(window.WorkbenchTransport){window.WorkbenchTransport.togglePlay();return;}if(!S.episode)return;if(S.playing){pause();return;}if(S.frame>=S.episode.length-1)setFrame(0);S.playing=true;playStart=performance.now();playBase=S.frame;annotationFrameReady();text('playBtn','Ⅱ');}
function animation(now){if(window.WorkbenchTransport){window.WorkbenchTransport.animate();requestAnimationFrame(animation);return;}if(S.playing&&S.episode){const speed=Number($('speedSelect').value);const frame=Math.floor(playBase+(now-playStart)/1000*S.episode.fps*speed);if(frame>=S.episode.length-1){setFrame(S.episode.length-1);pause();}else if(frame!==S.frame)setFrame(frame);}requestAnimationFrame(animation);}
async function saveAnnotation(){
  if(!S.dataset||!S.episode)throw new Error('请先加载片段');
  S.annotation=await api('/api/annotations',{dataset:S.dataset.id,episode:S.episode.id,revision:S.annotation.revision,
    ...getReviewPayload(),start:Number($('trimStart').value),end:Number($('trimEnd').value),status:S.annotationStatus,notes:$('notesInput').value,markers:S.markers});
  loadReview(currentEntry());S.dirty=false;text('annotationSaveStatus','已保存 · 原始数据未改写');text('annotationRevision','REV '+S.annotation.revision);renderEpisodes();toast('标注已保存');
}

function drawChart(canvas,series,options={}){
  if(!canvas||canvas.closest('[hidden]'))return;
  const width=canvas.clientWidth,height=canvas.clientHeight;if(width<1)return;
  const dpr=window.devicePixelRatio||1;if(canvas.width!==Math.round(width*dpr)||canvas.height!==Math.round(height*dpr)){canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);}
  const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,width,height);
  const p={l:45,r:18,t:17,b:27},pw=width-p.l-p.r,ph=height-p.t-p.b;ctx.font='12px Consolas, monospace';
  const finite=series.flatMap(s=>s.values.filter(Number.isFinite));let lo=Infinity,hi=-Infinity;for(const value of finite){lo=Math.min(lo,value);hi=Math.max(hi,value);}if(!finite.length){lo=-1;hi=1;}
  if(hi-lo<5){lo-=5;hi+=5;}const margin=(hi-lo)*.12;lo-=margin;hi+=margin;
  const count=Math.max(2,...series.map(s=>s.values.length));const x=i=>p.l+(options.times?(options.times[i]-(performance.now()/1000-20))/20:i/(count-1))*pw,y=v=>p.t+ph-(v-lo)/(hi-lo)*ph;
  for(let i=0;i<=4;i++){const yy=p.t+ph*i/4;ctx.strokeStyle='#1c304b';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(p.l,yy);ctx.lineTo(width-p.r,yy);ctx.stroke();ctx.fillStyle='#8fa6bf';ctx.textAlign='right';ctx.fillText((hi-(hi-lo)*i/4).toFixed(0),p.l-9,yy+3);}
  for(let i=0;i<=4;i++){const xx=p.l+pw*i/4;ctx.fillStyle='#8fa6bf';ctx.textAlign='center';const n=(count-1)*i/4;ctx.fillText(options.live?`${(-20+20*i/4).toFixed(0)}s`:options.fps?(n/options.fps).toFixed(1)+'s':String(Math.round(n)),xx,height-9);}
  if(options.trim){const [start,end]=options.trim;ctx.fillStyle='#0b1729a0';ctx.fillRect(p.l,p.t,Math.max(0,x(start)-p.l),ph);ctx.fillRect(x(Math.max(0,end-1)),p.t,Math.max(0,width-p.r-x(end-1)),ph);}
  ctx.save();ctx.beginPath();ctx.rect(p.l,p.t,pw,ph);ctx.clip();
  for(const s of series){ctx.strokeStyle=s.color;ctx.lineWidth=s.dashed?1.15:1.6;ctx.setLineDash(s.dashed?[4,3]:[]);ctx.beginPath();let started=false;s.values.forEach((value,i)=>{if(!Number.isFinite(value)){started=false;return;}if(started)ctx.lineTo(x(i),y(value));else{ctx.moveTo(x(i),y(value));started=true;}});ctx.stroke();}
  ctx.setLineDash([]);if(Number.isFinite(options.cursor)){const xx=x(options.cursor);ctx.strokeStyle='#78b8ff99';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(xx,p.t);ctx.lineTo(xx,p.t+ph);ctx.stroke();ctx.fillStyle='#54afff';ctx.beginPath();ctx.arc(xx,p.t+3,3,0,Math.PI*2);ctx.fill();}
  ctx.restore();
  if(!finite.length){ctx.fillStyle='#91aac4';ctx.textAlign='center';ctx.fillText('等待数据 / WAITING FOR TELEMETRY',width/2,height/2);}
}
function renderLiveValues(){
  const tcp=S.liveChart==='tcp', values=tcp?S.state?.tcp:S.state?.q;
  const names=tcp?['X','Y','Z','Roll','Pitch','Yaw']:jointTitles;
  document.querySelectorAll('#jointCards .joint-card').forEach((card,i)=>{
    card.firstChild.lastChild.textContent=names[i];card.querySelector('.color-dot').style.backgroundColor=colors[tcp?i%3:i];
    text('q'+i,Number.isFinite(values?.[i])?values[i].toFixed(1):'—');
    card.lastChild.textContent=tcp?(i<3?'mm':'°'):(i===5?'%':'°');
  });
}
function setLiveChart(kind){
  S.liveChart=kind;const tcp=kind==='tcp';
  for(const button of $('liveChartType').children)button.classList.toggle('selected',button.dataset.chart===kind);
  text('liveChartUnit',tcp?'TCP 位置 · X / Y / Z（mm，基座坐标系）':'角度 ° · 夹爪 0–100');
  $('tcpOrientationBlock').hidden=!tcp;
  text('liveChartNote',tcp?'位置与姿态分轴显示 · FK 模型估算；真机映射未校验时仅供参考 · 姿态角在 ±180° 处可能跳变':'实线：关节实测 · 同色虚线：已发送目标 · 夹爪为 0–100');
  $('liveLegend').replaceChildren();
  (tcp?['X / Roll','Y / Pitch','Z / Yaw']:jointTitles).forEach((name,i)=>{
    const item=document.createElement('span'),dot=document.createElement('i');dot.className='legend-color';dot.style.backgroundColor=colors[i];item.append(dot,document.createTextNode(name));$('liveLegend').append(item);
  });
  renderLiveValues();drawLiveChart();
}
function drawLiveChart(){
  const tcp=S.liveChart==='tcp',rows=S.liveHistory;
  const series=Array.from({length:tcp?3:6},(_,i)=>({values:rows.map(row=>row[tcp?'tcp':'q']?.[i]??NaN),color:colors[i]}));
  if(!tcp)for(let i=0;i<6;i++)series.push({values:rows.map(row=>row.commanded?.[i]??NaN),color:colors[i],dashed:true});
  const times=rows.map(row=>row.time);
  drawChart($('liveChart'),series,{live:true,times});
  if(tcp)drawChart($('liveOrientationChart'),Array.from({length:3},(_,i)=>({values:rows.map(row=>row.tcp?.[i+3]??NaN),color:colors[i]})),{live:true,times});
}
function drawReplayChart(){if(S.page==='inference'){renderInference();return;}const ep=S.episode;if(!ep){drawChart($('replayChart'),[]);return;}
  const rows=S.replayChart==='tcp'?ep.tcp:ep.q;
  const series=Array.from({length:6},(_,i)=>({values:rows.map(row=>row?.[i]??NaN),color:colors[i]}));
  if(S.replayChart==='action')for(let i=0;i<6;i++)series.push({values:ep.action.map(row=>row?.[i]??NaN),color:colors[i],dashed:true});
  drawChart($('replayChart'),series,{cursor:S.frame,trim:[Number($('trimStart').value),Number($('trimEnd').value)]});
}
function renderReplayLegend(){const names=S.replayChart==='tcp'?['X mm','Y mm','Z mm','Roll °','Pitch °','Yaw °']:jointTitles;$('replayLegend').replaceChildren();names.forEach((name,i)=>{const label=document.createElement('span'),color=document.createElement('i');color.className='legend-color';color.style.backgroundColor=colors[i];label.append(color,document.createTextNode(name));$('replayLegend').append(label);});if(S.replayChart==='action')$('replayLegend').append(document.createTextNode('实线：观测 · 虚线：动作'));}
function drawAll(){drawLiveChart();drawReplayChart();}

function drawCalibrationReference(){
  const reference=S.calibrationReference;if(!reference)return;
  const tipPose=reference.points_mm.at(-1);text('referencePoseInfo',`当前 XML 零位的 TCP 位置约为 X ${tipPose[0].toFixed(1)} / Y ${tipPose[1].toFixed(1)} / Z ${tipPose[2].toFixed(1)} mm（基座坐标系）；数值用于理解模型，不是让你直接发送这个绝对目标。`);
  const canvas=$('referenceCanvas'),width=canvas.clientWidth||420,height=250,dpr=devicePixelRatio||1;
  canvas.width=width*dpr;canvas.height=height*dpr;const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.fillStyle='#0c1c2e';ctx.fillRect(0,0,width,height);
  const scale=(width-65)/440;
  const project=point=>[35+(point[0]-.35*point[1])*scale,height-24-(point[2]+.22*point[1])*scale];
  const line=(a,b)=>{const p=project(a),q=project(b);ctx.beginPath();ctx.moveTo(...p);ctx.lineTo(...q);ctx.stroke();};
  ctx.strokeStyle='#26435e';ctx.lineWidth=1;
  for(let x=0;x<=400;x+=50)line([x,-60,0],[x,70,0]);
  for(let y=-50;y<=50;y+=50)line([0,y,0],[420,y,0]);
  const chain=(points,color,dashed=false)=>{ctx.strokeStyle=color;ctx.lineWidth=dashed?3:10;ctx.lineCap='round';ctx.setLineDash(dashed?[5,4]:[]);for(let i=1;i<points.length;i++)line(points[i-1],points[i]);ctx.setLineDash([]);for(const p of points){const xy=project(p);ctx.fillStyle=dashed?'#6de2d0':'#73c5f5';ctx.beginPath();ctx.arc(...xy,dashed?3:5,0,Math.PI*2);ctx.fill();}};
  chain(reference.points_mm,'#82c9ea');
  if(S.calibrationGhost>=0)chain(reference.positive_samples_mm[S.calibrationGhost],'#6de2d0',true);
  const tip=reference.points_mm.at(-1);['#bb5c4b','#4f9867','#5c8eae'].forEach((color,i)=>{ctx.strokeStyle=color;ctx.lineWidth=2;line(tip,reference.tool_axes_mm[i]);});
  if(S.calibrationGhost>=0&&reference.positive_tool_axes_mm){
    const tip=reference.positive_samples_mm[S.calibrationGhost].at(-1);ctx.setLineDash([3,3]);
    ['#bb5c4b','#4f9867','#5c8eae'].forEach((color,i)=>{ctx.strokeStyle=color;ctx.lineWidth=2;line(tip,reference.positive_tool_axes_mm[S.calibrationGhost][i]);});ctx.setLineDash([]);
  }
  ctx.font='10px sans-serif';ctx.fillStyle='#8fb6da';ctx.fillText('底座',20,height-8);
  const endpoint=project(tip);ctx.fillText('TCP',endpoint[0]-10,endpoint[1]-12);
  ctx.fillText('+X / 前方',width-77,height-8);
  text('referenceLabel',S.calibrationGhost<0?'MODEL / 0°':jointTitles[S.calibrationGhost]+' / 模型 +10°');
}

async function openCalibration(){
  if(S.state?.source!=='hardware'||!S.state.connected)throw new Error('请先连接真实 SO101，再打开参考姿态校验');
  if(S.state.mode!=='joints'||S.state.recording)throw new Error('请结束录制，并切换到关节步进模式');
  await halt('正在校验 TCP：请对照模型参考姿态摆位。');
  S.calibrationReference=await api('/api/kinematics/reference');S.calibrationCapture=null;S.calibrationGhost=-1;
  for(const id of ['calibrationPoseCheck','calibrationDirectionCheck','calibrationTcpCheck'])$(id).checked=false;
  text('referenceCaptureStatus','尚未读取；请先用关节步进对齐实物与参考图。');text('calibrationSaveStatus','尚未保存；不要在姿态不符时直接读取并确认。');
  $('calibrationJointButtons').replaceChildren();
  jointTitles.slice(0,5).forEach((name,i)=>{
    const row=document.createElement('div');row.className='joint-row';
    const title=document.createElement('div');title.className='joint-name';title.textContent=name;
    const angle=document.createElement('small');angle.id='calibrationQ'+i;angle.textContent=S.state.q[i].toFixed(2)+'°';title.append(angle);
    const sign=document.createElement('select');sign.id='calibrationSign'+i;sign.setAttribute('aria-label',name+'模型方向');sign.add(new Option('+1','1'));sign.add(new Option('−1','-1'));sign.value=String(S.config.kinematics.joint_signs[i]);
    const model=document.createElement('button');model.type='button';model.className='text-button';model.textContent='模型 +10°';model.onclick=()=>{S.calibrationGhost=S.calibrationGhost===i?-1:i;drawCalibrationReference();};
    row.append(title,model,sign,jogButton('−','',{kind:'joint',joint:i,direction:-1}),jogButton('+','',{kind:'joint',joint:i,direction:1}));$('calibrationJointButtons').append(row);
  });
  $('calibrationDialog').showModal();requestAnimationFrame(drawCalibrationReference);
}

async function captureReference(){
  await halt('已读取 TCP 参考姿态，保持机械臂不动后保存。');
  S.calibrationCapture=await api('/api/kinematics/capture',{});
  text('referenceCaptureStatus','已读取：'+S.calibrationCapture.q.slice(0,5).map(v=>v.toFixed(2)+'°').join(' / '));
}

async function saveReference(){
  if(!S.calibrationCapture)throw new Error('请先将实物与模型参考图对齐，再读取当前关节');
  const checks={pose:$('calibrationPoseCheck').checked,directions:$('calibrationDirectionCheck').checked,tcp:$('calibrationTcpCheck').checked};
  if(!Object.values(checks).every(Boolean))throw new Error('请完成参考姿态、关节方向和 TCP 点三项人工确认');
  const result=await api('/api/kinematics/save',{capture_token:S.calibrationCapture.token,signs:Array.from({length:5},(_,i)=>Number($('calibrationSign'+i).value)),checks});
  S.config=result.config;renderState(result.state);S.calibrationCapture=null;
  text('calibrationSaveStatus','参考映射已保存。关闭向导，选择 TCP 或工具视角后重新启控；首次请小步检查实际方向。');
  toast('人工参考映射已保存，TCP 已解锁；精度仍需实测核对');
}

function openSettings(){
  const c=S.config;$('settingsPort').value=c.robot.port;$('settingsRobotId').value=c.robot.id;$('settingsLeaderPort').value=c.leader.port;$('settingsLeaderId').value=c.leader.id;
  $('settingsCameras').replaceChildren();c.cameras.forEach((camera,i)=>{
    const row=document.createElement('div');row.className='setting-camera';const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.checked=camera.enabled;check.id='cameraEnabled'+i;label.append(check,document.createTextNode(shortName(camera.name)));
    const fields=document.createElement('div');fields.className='inline-fields';fields.append(document.createTextNode('设备编号'));const index=document.createElement('input');index.type='number';index.min=0;index.max=99;index.id='cameraIndex'+i;index.value=camera.index;index.setAttribute('aria-label',shortName(camera.name)+'编号');fields.append(index,document.createTextNode(`${camera.width} × ${camera.height} / ${camera.fps} FPS`));const formatLabel=document.createElement('label');formatLabel.textContent='视频格式';const format=document.createElement('select');format.id='cameraFormat'+i;format.setAttribute('aria-label',shortName(camera.name)+'视频格式');format.add(new Option('MJPEG（推荐）','MJPG'));format.add(new Option('YUYV（未压缩）','YUYV'));format.add(new Option('自动协商','auto'));format.value=camera.fourcc===null?'auto':camera.fourcc||'MJPG';formatLabel.append(format);fields.append(formatLabel);row.append(label,fields);$('settingsCameras').append(row);
    if(camera.device_path){const note=document.createElement('small');note.textContent='已绑定固定 USB 端口；修改设备编号可重新选择相机。';note.title=camera.device_path;row.append(note);}
  });halt().catch(()=>{});$('settingsDialog').showModal();
}
async function saveSettings(){
  const body={robot:{port:$('settingsPort').value,id:$('settingsRobotId').value},leader:{port:$('settingsLeaderPort').value,id:$('settingsLeaderId').value},cameras:S.config.cameras.map((camera,i)=>({...camera,index:Number($('cameraIndex'+i).value),enabled:$('cameraEnabled'+i).checked,fourcc:$('cameraFormat'+i).value==='auto'?null:$('cameraFormat'+i).value}))};
  S.config=await api('/api/settings',body);S.cameraOn=false;buildControls();$('settingsDialog').close();toast('设置已保存；可重新连接设备或开启相机');
}
async function pollJobs(){if(!S.job)return;try{const jobs=await api('/api/jobs');const job=jobs.find(j=>j.id===S.job);if(!job)return;const el=$('exportProgress');el.hidden=false;if(job.status==='running')el.textContent=`导出中 ${job.done} / ${job.total||'…'} 帧`;
  else{S.job=null;$('exportBtn').disabled=false;el.textContent=job.status==='succeeded'?`已导出 ${job.result.episodes} 条 / ${job.result.frames} 帧：${job.result.root}`:`导出失败：${job.error}。部分输出保留用于排查，请用新名称重试。`;if(job.status==='succeeded')await refreshDatasets();}}
  catch(error){toast(error.message,true);}}

function bind(){
  $('openLeaderCalibrationBtn').onclick=safe(async()=>{$('settingsDialog').close();await halt();$('leaderCalibrationDialog').showModal();await pollLeaderCalibration();clearInterval(leaderCalibrationTimer);leaderCalibrationTimer=setInterval(()=>pollLeaderCalibration().catch(error=>text('leaderCalibrationStep',error.message)),500);});
  $('startLeaderCalibrationBtn').onclick=safe(()=>leaderCalibrationAction('/api/leader-calibration/start',{}));
  $('restoreLeaderCalibrationBtn').onclick=safe(()=>leaderCalibrationAction('/api/leader-calibration/answer',{action:'restore'}));
  $('newLeaderCalibrationBtn').onclick=safe(()=>leaderCalibrationAction('/api/leader-calibration/answer',{action:'recalibrate'}));
  $('continueLeaderCalibrationBtn').onclick=safe(()=>leaderCalibrationAction('/api/leader-calibration/answer',{action:'continue'}));
  $('stopLeaderCalibrationBtn').onclick=safe(()=>leaderCalibrationAction('/api/leader-calibration/stop',{}));
  $('closeLeaderCalibrationBtn').onclick=safe(async()=>{if(leaderCalibrationActive)await leaderCalibrationAction('/api/leader-calibration/stop',{});$('leaderCalibrationDialog').close();});
  $('leaderCalibrationDialog').addEventListener('cancel',event=>{event.preventDefault();$('closeLeaderCalibrationBtn').click();});
  $('leaderCalibrationDialog').addEventListener('close',()=>clearInterval(leaderCalibrationTimer));
  document.querySelectorAll('[data-page]').forEach(button=>button.onclick=safe(()=>changePage(button.dataset.page)));
  $('stopBtn').onclick=safe(()=>halt());$('armBtn').onclick=safe(async()=>{
    if(ownControl()){await halt();return;}
    S.controlPending=true;$('armBtn').disabled=true;
    try{
      S.seq=0;S.localStopReason='';
      const state=await api('/api/arm',{client:S.client});
      S.controlLease=state.lease;
      renderState(state);
      api('/api/heartbeat',{client:S.client,lease:S.controlLease}).catch(()=>{});
      // Release focus from buttons/selects so keyboard jogs are not treated as form edits.
      document.activeElement?.blur();
    }catch(error){S.localStopReason='启用失败：'+error.message;text('controlStatus',S.localStopReason);throw error;}
    finally{S.controlPending=false;$('armBtn').disabled=false;renderCaptureControls();}
  });
  document.querySelectorAll('[data-device-source]').forEach(button=>button.onclick=()=>{
    $('sourceSelect').value=button.dataset.deviceSource;S.sourceEdited=true;S.sourceError='';renderSourceStatus();
  });
  $('connectBtn').onclick=safe(async()=>{
    if(S.sourceConnecting)return;
    const source=$('sourceSelect').value;
    const disconnect=S.state?.source==='hardware'&&S.state.connected;
    if(disconnect&&S.state.recording)throw new Error('请先保存或丢弃当前录制，再断开机械臂');
    S.sourceConnecting=true;S.sourceError='';renderSourceStatus();
    try{await halt();renderState(await api(disconnect?'/api/disconnect':'/api/connect',disconnect?{}:{source}));S.sourceEdited=false;toast(disconnect?'机械臂已断开':source==='demo'?'演示设备已就绪':'SO101 已连接，默认主臂控制；启用后才开始跟随');}
    catch(error){S.sourceError=error.message;throw error;}
    finally{S.sourceConnecting=false;renderSourceStatus();}
  });
  $('modeSelect').onchange=safe(async()=>{
    const requested=$('modeSelect').value;
    if(['tcp','view'].includes(requested)&&S.state?.source==='hardware'&&!S.state.tcp_verified&&S.state.mode==='joints'){
      $('modeSelect').value='joints';
      await openCalibration();
      return;
    }
    S.modeChanging=true;stopLocal();
    try{renderState(await api('/api/mode',{mode:requested}));}
    catch(error){$('modeSelect').value=S.state.mode;S.localStopReason=error.message;text('controlStatus',error.message);throw error;}
    finally{S.modeChanging=false;}
  });
  fillMotionSettings();
  $('applyMotionBtn').onclick=safe(async()=>{
    const ids=['jointSpeedInput','mouseSensitivityInput','jointStepInput','tcpStepInput','rotationStepInput'];
    for(const id of ids)if(!$(id).reportValidity())return;
    await halt('自定义设置已应用，请重新启用控制。');
    const result=await api('/api/speed',{profile:'custom',max_joint_speed:Number($('jointSpeedInput').value),mouse_sensitivity:Number($('mouseSensitivityInput').value),joint_step:Number($('jointStepInput').value),tcp_step_mm:Number($('tcpStepInput').value),rotation_step_deg:Number($('rotationStepInput').value)});
    S.config=result.config;buildControls();fillMotionSettings();renderState(result.state);setLiveChart(S.liveChart);toast('自定义设置已保存，请重新启用控制');
  });
  $('controlSpeedSelect').onchange=safe(async()=>{
    const profile=$('controlSpeedSelect').value;if(profile==='custom'){$('motionSettings').open=true;fillMotionSettings();return;}S.speedChanging=true;
    try{await halt('速度档位已切换，重新启用后可继续操作。');const result=await api('/api/speed',{profile});S.config=result.config;fillMotionSettings();renderState(result.state);toast('速度档位已保存，请重新启用控制');}
    catch(error){$('controlSpeedSelect').value=S.state.speed_profile||'precision';throw error;}
    finally{S.speedChanging=false;}
  });
  $('cameraBtn').onclick=safe(async()=>{await api('/api/cameras',{enabled:!S.cameraOn});S.cameraOn=!S.cameraOn;text('cameraBtn',S.cameraOn?'关闭真实相机 ':'打开真实相机 ');});
  $('settingsBtn').onclick=openSettings;$('addCameraBtn').onclick=openSettings;$('saveSettingsBtn').onclick=safe(saveSettings);$('disconnectBtn').onclick=safe(async()=>{await api('/api/disconnect',{});toast('机械臂已断开');});
  $('calibrationBtn').onclick=safe(openCalibration);$('captureReferenceBtn').onclick=safe(captureReference);$('saveReferenceBtn').onclick=safe(saveReference);
  $('calibrationArmBtn').onclick=()=>$('armBtn').click();
  $('calibrationDialog').addEventListener('close',()=>{if(ownControl())halt('已关闭参考姿态校验，控制暂停。').catch(()=>{});});
  $('fillTcpBtn').onclick=()=>{if(S.state?.tcp)S.state.tcp.forEach((value,i)=>$('tcpPose'+i).value=value.toFixed(3));};
  $('applyTcpBtn').onclick=safe(async()=>{const pose=Array.from({length:6},(_,i)=>{if($('tcpPose'+i).value==='')throw new Error('请先读取当前位姿，再填写就近目标');return Number($('tcpPose'+i).value);});await api('/api/tcp/target',{client:S.client,lease:S.state.lease,pose});toast('TCP 就近目标已接受');});
  $('recordBtn').onclick=safe(startRecording);
  $('saveRecordBtn').onclick=safe(()=>finishRecording(false));$('discardRecordBtn').onclick=safe(()=>finishRecording(true));
  $('captureArmBtn').onclick=()=>$('armBtn').click();
  $('taskInput').addEventListener('input',renderCaptureControls);
  $('sessionName').addEventListener('input',()=>{$('captureDatasetSelect').value=$('sessionName').value;renderCaptureControls();});
  $('captureDatasetSelect').onchange=()=>{if($('captureDatasetSelect').value)$('sessionName').value=$('captureDatasetSelect').value;renderCaptureControls();};
  $('loadDatasetBtn').onclick=safe(()=>loadDataset($('datasetPath').value.trim()));$('datasetSelect').onchange=safe(()=>{if($('datasetSelect').value)return loadDataset($('datasetSelect').value);});$('refreshDatasetsBtn').onclick=safe(refreshDatasets);$('episodeFilter').onchange=renderEpisodes;
  $('timelineSlider').oninput=()=>{pause();setFrame(Number($('timelineSlider').value));};$('prevFrameBtn').onclick=()=>{pause();setFrame(S.frame-1);};$('nextFrameBtn').onclick=()=>{pause();setFrame(S.frame+1);};$('playBtn').onclick=togglePlay;$('speedSelect').onchange=()=>{if(S.playing){playStart=performance.now();playBase=S.frame;}};
  for(let i=0;i<2;i++)$('replayCamera'+i).onchange=()=>S.lastImageStamp='';
  document.querySelectorAll('[data-status]').forEach(button=>button.onclick=()=>{S.annotationStatus=button.dataset.status;markDirty();renderAnnotation();});
  for(const id of ['trimStart','trimEnd','notesInput'])$(id).oninput=()=>{markDirty();renderAnnotation();};
  $('setInBtn').onclick=()=>{if(S.episode){$('trimStart').value=S.frame;markDirty();renderAnnotation();}};
  $('setOutBtn').onclick=()=>{if(S.episode){$('trimEnd').value=S.frame+1;markDirty();renderAnnotation();}};
  $('addMarkerBtn').onclick=()=>{if(!S.episode)return;S.markers.push({frame:S.frame,label:$('markerLabel').value.trim()||'标记'});S.markers.sort((a,b)=>a.frame-b.frame);$('markerLabel').value='';markDirty();renderAnnotation();};
  $('saveAnnotationBtn').onclick=safe(saveAnnotation);
  $('exportBtn').onclick=safe(async()=>{if(!S.dataset)throw new Error('请先加载数据集');if(S.dirty)throw new Error('请先保存当前标注');const result=await api('/api/export',{dataset:S.dataset.id,name:$('exportName').value});S.job=result.job;$('exportBtn').disabled=true;$('exportProgress').hidden=false;text('exportProgress','已启动导出任务…');});
  $('manifestBtn').onclick=safe(async()=>{if(!S.dataset)throw new Error('请先加载数据集');const doc=await api('/api/manifest?dataset='+S.dataset.id);const url=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=S.dataset.name+'_annotations.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
  $('liveChartType').onclick=event=>{const button=event.target.closest('button');if(button)setLiveChart(button.dataset.chart);};
  $('replayChartType').onclick=event=>{const button=event.target.closest('button');if(!button)return;S.replayChart=button.dataset.chart;for(const b of $('replayChartType').children)b.classList.toggle('selected',b===button);text('replayChartUnit',S.replayChart==='tcp'?'位置 mm / 姿态 ° · 按角度解释关节的模型估算':'观测关节 · 原始数据单位');renderReplayLegend();drawReplayChart();};
  $('replayChart').onclick=event=>{if(!S.episode)return;pause();const rect=$('replayChart').getBoundingClientRect();setFrame((event.clientX-rect.left-45)/(rect.width-63)*(S.episode.length-1));};
  $('expandViewBtn').onclick=()=>{stopLocal();const expanded=document.body.classList.toggle('view-expanded');$('expandViewBtn').setAttribute('aria-expanded',String(expanded));text('expandViewBtn',expanded?'收起操作区 ':'放大操作区 ');requestAnimationFrame(drawAll);};
  const pad=$('viewPad');pad.onpointerdown=event=>{if(event.button!==0)return;if(!ownControl())return toast('先启用本页面控制');event.preventDefault();pad.focus({preventScroll:true});pad.setPointerCapture(event.pointerId);S.dragging=true;pad.classList.add('dragging');};
  pad.onpointermove=event=>{if(!S.dragging||S.state.mode!=='view')return;S.mouseDelta[0]+=event.movementX;S.mouseDelta[1]+=event.movementY;const maxPixels=12/(S.config.robot.mouse_sensitivity??.12);const queued=Math.hypot(...S.mouseDelta);if(queued>maxPixels)S.mouseDelta=S.mouseDelta.map(x=>x*maxPixels/queued);S.shift=event.shiftKey;};
  for(const name of ['pointerup','pointercancel','lostpointercapture'])pad.addEventListener(name,()=>{S.dragging=false;S.mouseDelta=[0,0];pad.classList.remove('dragging');});
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'){document.body.classList.remove('view-expanded');$('expandViewBtn').setAttribute('aria-expanded','false');text('expandViewBtn','放大操作区 ');halt('已按 Esc 暂停控制；重新启用后可继续操作。').catch(()=>{});pause();return;}
    if((event.ctrlKey||event.metaKey)&&!event.altKey&&['Enter','NumpadEnter'].includes(event.code)&&S.page==='live'){
      if(event.isComposing||isTyping(event.target)||document.querySelector('dialog[open]'))return;
      event.preventDefault();event.stopPropagation();if(!event.repeat)safe(toggleRecording)();return;
    }
    if(isTyping(event.target)||event.isComposing)return;
    if(event.ctrlKey||event.metaKey||event.altKey)return;
    if(S.page!=='live'){
      if(event.code==='Space'){event.preventDefault();if(!event.repeat)togglePlay();}
      if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();pause();setFrame(S.frame+(event.key==='ArrowRight'?1:-1));}return;
    }
    const key=event.key.toLowerCase();if(!ownControl()||event.repeat)return;
    let command=null;
    if(S.state.mode==='joints')jointKeys.forEach((keys,joint)=>{if(keys.includes(key))command={kind:'joint',joint,direction:keys[1]===key?1:-1};});
    else if(key==='b'||key==='m')command={kind:'gripper',joint:5,direction:key==='m'?1:-1};
    else if(S.state.mode==='tcp'){
      const keys=[['a','d'],['s','w'],['q','e'],['j','l'],['k','i'],['u','o']];keys.forEach((pair,axis)=>{if(pair.includes(key))command={kind:'tcp',axis,direction:pair[1]===key?1:-1};});
    }else if(S.state.mode==='view'){
      const step=S.config.kinematics.tcp_step_mm;const mapping={w:[step,0,0],s:[-step,0,0],a:[0,step,0],d:[0,-step,0],q:[0,0,step],e:[0,0,-step]};if(mapping[key])command={kind:'view',translation:mapping[key],angular:[0,0,0]};
    }
    if(command){event.preventDefault();command.key=key;S.activeJog=command;sendJog(command);}
  });
  document.addEventListener('keyup',event=>{if(S.activeJog?.key===event.key.toLowerCase())S.activeJog=null;});
  window.addEventListener('blur',()=>{
    stopLocal();clearTimeout(S.focusTimer);
    // Embedded browsers/native popups may lose focus briefly while clicking.
    // Clear held input immediately; stop control if focus really stays outside.
    S.focusTimer=setTimeout(()=>{if((document.hidden||!document.hasFocus())&&ownControl())halt('网页失去焦点，已暂停控制；点击回网页后重新启用。').catch(()=>{});},100);
  });
  window.addEventListener('focus',()=>{clearTimeout(S.focusTimer);S.focusTimer=null;});
  document.addEventListener('visibilitychange',()=>{if(document.hidden){pause();stopLocal();if(ownControl())halt('网页进入后台，已暂停控制；返回后重新启用。').catch(()=>{});}});
  window.addEventListener('beforeunload',event=>{if(ownControl())fetch('/api/stop',{method:'POST',headers:{'Content-Type':'application/json','X-Workbench-Token':S.token},body:'{}',keepalive:true}).catch(()=>{});if(S.dirty||S.state?.recording){event.preventDefault();event.returnValue='';}});
  window.addEventListener('resize',drawAll);
}

async function main(){
  const boot=await api('/api/bootstrap');S.token=boot.token;S.config=boot.config;S.datasets=boot.datasets;buildControls();bind();initReview();initInference();
  await refreshCaptureDatasets();
  if(boot.kinematics_error)toast('运动学暂不可用：'+boot.kinematics_error,true);
  await pollState();await refreshDatasets();drawAll();requestAnimationFrame(animation);
  if(window.WorkbenchTransport)await window.WorkbenchTransport.ready();
  setInterval(pollState,120);setInterval(liveImages,67);setInterval(pollCameraState,250);setInterval(replayImages,85);setInterval(pollJobs,1000);
  setInterval(()=>{if(S.controlLease&&S.page==='live'&&!document.hidden)api('/api/heartbeat',{client:S.client,lease:S.controlLease}).catch(()=>stopLocal());},120);
  setInterval(()=>{if(!ownControl())return;const now=performance.now();if(S.activeJog&&now-S.lastJog>=Number(S.config.robot.input_repeat_ms||180)){S.lastJog=now;sendJog(S.activeJog);}if(S.dragging&&!S.mouseBusy&&now-S.lastMouseJog>=40&&Math.hypot(...S.mouseDelta)>.01){
    S.lastMouseJog=now;
    const angular=takeMouseIncrement();if(Math.hypot(...angular)>0){S.mouseBusy=true;sendJog({kind:'view',translation:[0,0,0],angular}).finally(()=>S.mouseBusy=false);}
  }},25);
}
main().catch(error=>toast('启动失败：'+error.message,true));
