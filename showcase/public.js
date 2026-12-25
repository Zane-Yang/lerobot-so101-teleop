/* Static data transport for the UNMODIFIED workbench UI. No robot/model backend. */
'use strict';
(() => {
  const sample = 'recordings/rollout_20261128_133107_214ae2/';
  const storageKey = 'so101.public.annotations.v1';
  const nativeFetch = window.fetch.bind(window);
  let manifest, episode, config, annotation, busy = false, starting = false, looping = false;
  const videos = [];
  const clone = value => structuredClone(value);
  const read = async path => {
    const r = await nativeFetch(new URL(path, document.baseURI));
    if (!r.ok) throw new Error('公开样例加载失败：' + r.status);
    return r.json();
  };
  const initialized = (async () => {
    [manifest, config] = await Promise.all([read(sample + 'manifest.json'), read('config.json')]);
    episode = await read(sample + manifest.episode_file);
    annotation = clone(manifest.annotation);
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey));
      if (saved?.source_fingerprint === annotation.source_fingerprint) annotation = saved;
    } catch (_) { /* Browser storage unavailable: edits remain in this tab. */ }
  })();
  function state() {
    // Offline controls are unavailable; these placeholders never describe live hardware.
    return {source:'demo', connected:false, mode:'joints', armed:false, owner:null, lease:null,
      q:[0,0,0,0,0,0], target:[0,0,0,0,0,0], commanded:[0,0,0,0,0,0], tcp:null,
      model_view:null, tcp_verified:false, fps:0, error:'', cameras:[], camera_errors:{},
      camera_status:{}, cameras_active:false, recording:false, recorded_frames:0,
      record_total_episodes:0, record_episode:0, speed_profile:'precision'};
  }
  function download(value, name) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(value,null,2)], {type:'application/json'}));
    const a = document.createElement('a'); a.href=url; a.download=name; a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function validate(entry) {
    const span = (a,b) => Number.isInteger(a)&&Number.isInteger(b)&&a>=0&&a<b&&b<=episode.length;
    if (!span(entry.start,entry.end)) throw new Error('保留区间越界');
    for (const item of entry.segments||[]) if (!span(item.start,item.end)) throw new Error('标注区间越界');
    for (const item of [...entry.markers||[],...entry.regions||[]])
      if (!Number.isInteger(item.frame)||item.frame<0||item.frame>=episode.length) throw new Error('标注帧越界');
    for (const r of entry.regions||[]) {
      const [x,y,w,h]=r.bbox;
      if (!manifest.dataset.cameras.includes(r.camera)||![x,y,w,h].every(Number.isFinite)||x<0||y<0||w<=0||h<=0||x+w>1.000001||y+h>1.000001) throw new Error('目标框无效');
    }
  }
  const blocked = '此功能需要本地 Python 服务／设备；公开网页只回放记录，不运行模型或控制机械臂。';
  async function api(path, body) {
    await initialized;
    const url = new URL(path, document.baseURI), route=url.pathname.slice(url.pathname.indexOf('/api/'));
    if (route==='/api/bootstrap') return {token:'static-public',config:clone(config),datasets:list(),kinematics_error:null};
    if (route==='/api/state'||route==='/api/stop') return state();
    if (route==='/api/datasets') return list();
    if (route==='/api/record/datasets'||route==='/api/inference/models'||route==='/api/jobs') return [];
    if (route==='/api/inference/status') return {status:'idle',active:false};
    if (route==='/api/cameras/status') return {cameras:[],cameras_active:false,camera_status:{},camera_errors:{}};
    if (route==='/api/datasets/load') {
      if (body.root!==manifest.dataset.root) throw new Error('在线版只包含这条公开记录；其他路径请在本地工作台打开。');
      return {dataset:clone(manifest.dataset),annotation:clone(annotation)};
    }
    if (route==='/api/episode') {
      if(url.searchParams.get('dataset')!==manifest.dataset.id||Number(url.searchParams.get('episode'))!==episode.id) throw new Error('公开片段不存在');
      return clone(episode);
    }
    if (route==='/api/annotations') {
      if(body.dataset!==manifest.dataset.id||body.episode!==episode.id) throw new Error('标注来源不匹配');
      if(body.revision!==annotation.revision) throw new Error('标注版本已变化，请重新加载');
      const entry=Object.fromEntries(Object.entries(body).filter(([key])=>!['dataset','episode','revision'].includes(key)));
      validate(entry);
      const next={...clone(annotation),revision:annotation.revision+1}; next.episodes[String(episode.id)]=entry;
      try { localStorage.setItem(storageKey,JSON.stringify(next)); } catch (_) { throw new Error('浏览器无法保存标注，请允许本站本地存储。'); }
      annotation=next; return clone(annotation);
    }
    if (route==='/api/export'||route==='/api/export/preview') throw new Error('在线版可下载标注 JSON；生成训练数据／导出规划需要本地 Python 服务。');
    throw new Error(blocked);
  }
  function list() {return [{root:manifest.dataset.root,name:manifest.dataset.name,episodes:1,frames:episode.length}];}
  function element(index) {return videos[index]||null;}
  function createVideo(index) {
    if(videos[index])return videos[index];
    const image=$('replayImage'+index), v=document.createElement('video');
    v.id='publicReplayVideo'+index; v.className='public-replay-video';
    v.muted=true;v.playsInline=true;v.preload='auto';v.hidden=true;
    v.setAttribute('aria-label',index?'腕部相机录像':'全局相机录像');
    image.after(v);videos[index]=v;
    v.addEventListener('error',()=>{text('replayEmpty'+index,'录像加载失败；请检查网络或使用支持 H.264 的浏览器。');$('replayEmpty'+index).hidden=false;});
    return v;
  }
  function eventOrTimeout(v, name) {
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{cleanup();reject(new Error('视频加载超时，请重试 ('+name+')'));},15000);
      const cleanup=()=>{clearTimeout(timer);v.removeEventListener(name,done);v.removeEventListener('error',fail);};
      const done=()=>{cleanup();resolve();},fail=()=>{cleanup();reject(new Error('视频无法解码'));};
      v.addEventListener(name,done,{once:true});v.addEventListener('error',fail,{once:true});
    });
  }
  async function loadVideo(index,camera) {
    const v=createVideo(index);
    if(!camera){v.pause();v.hidden=true;return null;}
    const src=manifest.videos[camera];
    if(!src)throw new Error('相机记录不存在');
    if(v.dataset.camera!==camera){
      v.pause();const loaded=eventOrTimeout(v,'loadeddata');
      v.src=new URL(sample+src,document.baseURI).href;v.dataset.camera=camera;v.load();await loaded;
    }else if(v.readyState===0)await eventOrTimeout(v,'loadedmetadata');
    v.hidden=false;$('replayImage'+index).hidden=true;$('replayEmpty'+index).hidden=true;
    return v;
  }
  async function seek(v,frame) {
    const time=(frame+.25)/episode.fps;
    if(Math.abs(v.currentTime-time)>.1/episode.fps){
      const done=eventOrTimeout(v,'seeked');v.currentTime=time;await done;
    }
    v.dataset.frame=String(frame);
  }
  async function replayImages(forPlayback=false) {
    if(S.page==='live'||!S.episode||busy||(starting&&!forPlayback))return;
    busy=true;const frame=S.frame,version=S.replayVersion;
    try {
      await Promise.all([0,1].map(async i=>{
        const v=await loadVideo(i,$('replayCamera'+i).value);
        if(!v){$('replayEmpty'+i).hidden=false;return;}
        if(!S.playing)await seek(v,frame);
        else if(v.paused){v.playbackRate=Number($('speedSelect').value);await seek(v,frame);await v.play();}
        if(version===S.replayVersion&&!S.playing){v.dataset.frame=String(frame);if(i===0||!$('replayCamera0').value)S.renderedFrame=frame;}
      }));
      if(version===S.replayVersion){annotationFrameReady();renderRegions();}
    }catch(error){toast(error.message,true);}finally{busy=false;}
  }
  function pauseVideos(){setLoop(false);for(const v of videos)v.pause();}
  async function togglePlay(){
    if(!S.episode||starting)return;
    if(S.playing){pause();return;}
    starting=true;
    try{
      if(S.frame>=S.episode.length-1)setFrame(0);
      while(busy)await new Promise(resolve=>setTimeout(resolve,16));
      if(S.page==='live')return;
      await replayImages(true);
      const active=videos.filter(v=>!v.hidden);
      if(!active.length)throw new Error('请至少选择一路相机');
      for(const v of active){v.playbackRate=Number($('speedSelect').value);await seek(v,S.frame);}
      await Promise.all(active.map(v=>v.play()));S.playing=true;annotationFrameReady();text('playBtn','Ⅱ');
    }catch(error){pause();toast(error.message,true);}finally{starting=false;}
  }
  function animate(){
    if(!S.playing||!S.episode)return;
    const active=videos.filter(v=>!v.hidden),primary=active[0];if(!primary)return pause();
    const rate=Number($('speedSelect').value);for(const v of active)v.playbackRate=rate;
    // Native video is the clock. Chart/timeline follow it, rather than seeking on every tick.
    const frame=Math.max(0,Math.min(S.episode.length-1,Math.floor(primary.currentTime*S.episode.fps)));
    for(const v of active){if(v!==primary&&Math.abs(v.currentTime-primary.currentTime)>.07)v.currentTime=primary.currentTime;v.dataset.frame=String(frame);}
    S.renderedFrame=frame;if(frame!==S.frame)setFrame(frame);
    if(primary.ended){pause();setFrame(S.episode.length-1);}
    if(looping && primary.currentTime>=11){
      for(const v of active)v.currentTime=0;
      setFrame(0);
    }
  }
  function setLoop(value){
    looping=value;
    $('publicClip')?.setAttribute('aria-pressed',String(value));
  }
  async function playFromStart(loop){
    if(starting||!S.episode||S.page!=='inference')return;
    pause();setFrame(0);setLoop(loop);
    await togglePlay();
  }
  function decorate(){
    document.body.dataset.publicPage=S.page;
    for(const id of ['armBtn','captureArmBtn','recordBtn','saveRecordBtn','discardRecordBtn','connectBtn','cameraBtn','calibrationBtn','applyTcpBtn','applyMotionBtn','connectInferenceRobotBtn','startInferenceBtn','stopInferenceBtn','startInferenceLiveBtn','stopInferenceLiveBtn','trashInferenceBtn','restoreInferenceBtn','saveSettingsBtn','disconnectBtn','previewExportBtn','exportBtn']){
      const el=$(id);if(el){el.disabled=true;el.title=blocked;}
    }
    document.querySelectorAll('.jog-button,[data-device-source]').forEach(el=>{el.disabled=true;el.title=blocked;});
    if(S.page==='live'){
      text('connectionBadge','在线展览 · 无设备');text('controlStatus',blocked);
      text('recordStatus','采集功能请在本地运行');text('sourceDetail','这里只展示本地采集界面的布局，没有设备连接。');
      text('liveChartNote','在线版没有实时设备数据；请切到推理回放查看真实记录。');
    }
    if(S.page==='review'){text('connectionBadge','真实记录审核');$('stopBtn').hidden=true;}
    const tcp=$('inferenceSpace').querySelector('option[value=tcp]');
    if(tcp){tcp.disabled=true;tcp.textContent='TCP（公开样例无已校验 FK）';}
    const tcpChart=$('replayChartType').querySelector('[data-chart=tcp]');if(tcpChart){tcpChart.disabled=true;tcpChart.title='公开样例没有已校验的 FK 模型';}
    for(const select of [$('replayChartType')].filter(Boolean)){
      const option=select.querySelector('option[value=tcp]');if(option)option.disabled=true;
    }
  }
  async function ready(){
    await initialized;document.body.classList.add('public-mode');
    const bar=document.createElement('section');bar.className='public-banner';
    bar.innerHTML=`
      <div class="public-title"><div><span>SO-101 &nbsp; / &nbsp; SMOLVLA &nbsp; · &nbsp; RTC</span>
        <strong>从笔袋取出玩具鸭，放到垫子上</strong></div>
        <div class="public-actions">
          <button id="publicClip" class="subtle-button" aria-pressed="false">循环片段 · 11 s</button>
          <button id="publicFull" class="subtle-button">完整回放 · 40 s</button>
          <button id="publicFocus" class="primary-button">打开完整工作台</button>
        </div></div>
      <p>真机录像 · 30 FPS · 1,207 帧　约 9 秒松爪。后续有重复动作、人工调整，进程异常结束。</p>`;
    document.querySelector('main').prepend(bar);
    document.body.classList.add('public-video-first','public-focus');
    $('publicClip').onclick=()=>playFromStart(true);
    $('publicFull').onclick=()=>playFromStart(false);
    $('publicFocus').onclick=()=>{
      const focus=document.body.classList.toggle('public-focus');
      text('publicFocus',focus?'打开完整工作台':'精简回放');
      if(!focus)pause();
      window.dispatchEvent(new Event('resize'));
    };
    const links=document.createElement('div');links.className='public-actions public-tools';
    const add=(label,action)=>{const b=document.createElement('button');b.type='button';b.className='subtle-button';b.textContent=label;b.onclick=action;links.append(b);};
    add('相机／分析优先',()=>document.body.classList.toggle('public-video-first'));
    add('下载我的标注 JSON',()=>download(annotation,'rollout-public-annotations.json'));
    add('下载完整动作 JSON',()=>download(episode,'rollout-episode.json'));
    const a=document.createElement('a');a.href='https://github.com/Zane-Yang/lerobot-so101-teleop';a.textContent='源码与本地运行 ↗';a.target='_blank';a.rel='noopener';links.append(a);
    bar.append(links);
    document.querySelector('.side-note').innerHTML='<a href="https://github.com/Zane-Yang/lerobot-so101-teleop">GitHub ↗</a><p>公开录像回放<br>标注保存在浏览器</p>';
    document.querySelector('.local-label').textContent='PUBLIC REPLAY';
    document.querySelector('.brand div span').textContent='STUDIO / PUBLIC';
    document.querySelector('.brand').href='./';
    for(const page of ['review','inference'])localStorage.removeItem('vla.path.'+page);
    await changePage('inference');await loadDataset(manifest.dataset.root);await replayImages();
    const help=document.createElement('p');help.className='small-notice';
    help.textContent='在线标注仅保存在你的浏览器；可下载 JSON，不改动公开样例。真正导出 LeRobot 训练数据需要本地 Python 服务。';
    document.querySelector('.annotation-panel').prepend(help);
    $('datasetPath').readOnly=true;
    text('exportProgress','在线版支持下载标注；数据重编码与训练集导出在本地完成。');$('exportProgress').hidden=false;
    const online=$('inferenceMode').querySelector('[data-inference-mode=online]');online.disabled=true;online.title=blocked;
    const note2=document.createElement('p');note2.className='small-notice';note2.textContent='完整记录：有重复动作／人工调整，结束状态 failed（returncode -6）。公开视频为 H.264 转码，保留 1207 帧和源时间轴；未上传模型权重。';
    $('inferencePanel').append(note2);
    const reset=document.createElement('button');reset.type='button';reset.className='text-button';reset.textContent='恢复公开样例标注';
    reset.onclick=async()=>{if(!confirm('清除本浏览器的编辑，恢复公开样例标注？'))return;pause();localStorage.removeItem(storageKey);annotation=clone(manifest.annotation);S.dirty=false;await loadDataset(manifest.dataset.root);};
    document.querySelector('.annotation-panel').prepend(reset);
    decorate();setInterval(decorate,250);
    // Respect motion preferences and let manual navigation cancel pending autoplay.
    if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
      const autoplay=setInterval(()=>{
        if(busy)return;
        clearInterval(autoplay);
        if(!S.playing && S.frame===0 && S.page==='inference')playFromStart(true);
      },100);
      const cancel=()=>clearInterval(autoplay);
      for(const event of ['pointerdown','keydown'])window.addEventListener(event,cancel,{once:true});
      setTimeout(cancel,15000);
    }
  }
  function inspect(){return {page:S.page,frame:S.frame,renderedFrame:S.renderedFrame,
    playing:S.playing,loadingDataset:S.loadingDataset,annotation:S.annotation,markers:S.markers,
    episode:S.episode?{length:S.episode.length,inference:{has_verified_trace:S.episode.inference.has_verified_trace,
      policy:{length:S.episode.inference.policy?.length},command:{length:S.episode.inference.command?.length}}}:null};}
  window.WorkbenchTransport={api,ready,replayImages,replayElement:element,pause:pauseVideos,togglePlay,animate,inspect,decorate};
})();
