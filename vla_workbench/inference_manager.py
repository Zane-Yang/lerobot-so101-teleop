"""Own one local rollout process; transfer devices explicitly and trash only inference runs."""
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time

from data_store import atomic_json
from devices import camera_device


class InferenceManager:
    def __init__(self, base, store, engine, popen=None):
        self.base=Path(base);self.store=store;self.engine=engine
        self.popen=popen or subprocess.Popen
        self.lock=threading.RLock();self.process=None;self.run=None;self.watcher=None
        self.folder=self.base/'data/inference_runs'
        self.trash_folder=self.base/'data/trash'

    def active(self):
        with self.lock:return self.process is not None and (self.process.poll() is None or (self.run is not None and not self.run.get('finalized',False)))

    def policy_python(self, policy_type):
        """Select the policy runtime independently from the web server runtime."""
        configured=self.store.config.get('policy_pythons',{}).get(policy_type)
        if policy_type=='smolvla':
            candidate=os.environ.get('SMOLVLA_PYTHON') or configured or sys.executable
        else:
            candidate=configured or sys.executable
        path=Path(candidate).expanduser()
        if not path.is_file() or not os.access(path,os.X_OK):
            raise ValueError(f'{policy_type} 推理环境不可用：{path}；请配置 policy_pythons 或 SMOLVLA_PYTHON')
        return str(path)

    def models(self):
        found=[];seen=set()
        for root in self.store.config.get('model_roots',['data/models']):
            folder=self.store.allowed(root)
            if not folder.exists():continue
            for config in folder.rglob('config.json'):
                parent=config.parent.resolve()
                if parent in seen:continue
                try:info=self.model(parent)
                except (ValueError,OSError,json.JSONDecodeError):continue
                seen.add(parent);found.append(info)
                if len(found)>=300:return found
        return found

    def model(self,path):
        path=self.store.allowed(path)
        if not (path/'config.json').is_file():
            raise ValueError('请选择包含 config.json 和模型权重的本地 pretrained_model 目录')
        config=json.loads((path/'config.json').read_text())
        full_weights=any((path/name).is_file() for name in ('model.safetensors','model.safetensors.index.json','pytorch_model.bin'))
        adapter_weights=(path/'adapter_config.json').is_file() and (path/'adapter_model.safetensors').is_file() and config.get('use_peft') is True
        if not full_weights and not adapter_weights:
            raise ValueError('请选择包含完整模型权重或 LoRA 适配器的 pretrained_model 目录')
        if not config.get('type'):raise ValueError('模型配置缺少策略 type')
        return {'path':str(path),'name':str(path.relative_to(self.base.parent)) if path.is_relative_to(self.base.parent) else path.name,
                'type':config['type'],'chunk_size':config.get('chunk_size',50),'cameras':[key for key,value in config.get('input_features',{}).items() if value.get('type') in ('VISUAL','visual')]}

    def snapshot(self):
        with self.lock:
            result=dict(self.run) if self.run else {'status':'idle'}
            result['active']=self.active()
            if self.run:
                path=Path(self.run['log'])
                if path.exists():
                    with path.open('rb') as f:
                        f.seek(max(0,path.stat().st_size-8000));result['log_tail']=f.read().decode(errors='replace')
                if result['active'] and (Path(self.run['root'])/'workbench_live/state.json').exists():result['status']='running'
            return result

    def start(self,body):
        with self.lock:
            if self.active():raise ValueError('已有推理进程，请先停止')
            model=self.model(body['model'])
            policy_python=self.policy_python(model['type'])
            duration=float(body.get('duration',30))
            if not 1<=duration<=600:raise ValueError('推理时长需在 1–600 秒之间')
            task=str(body.get('task','')).strip()
            if not task or len(task)>4000:raise ValueError('请填写有效的推理任务指令')
            compute_device=body.get('device','cuda')
            if compute_device not in ('cpu','cuda'):raise ValueError('推理设备应为 cpu 或 cuda')
            execution=body.get('execution','auto')
            if execution=='auto':execution='smolvla_rtc' if model['type']=='smolvla' else 'checkpoint'
            overrides=[]
            execution_settings={'mode':execution}
            if execution not in ('checkpoint','act_temporal','smolvla_rtc','smolvla_rtc_aligned','smolvla_rtc_fast','smolvla_rtc_experimental','smolvla_rtc_experimental_fast'):
                raise ValueError('动作执行方式无效')
            if execution in ('smolvla_rtc','smolvla_rtc_aligned','smolvla_rtc_fast','smolvla_rtc_experimental','smolvla_rtc_experimental_fast'):
                if model['type']!='smolvla':raise ValueError('SmolVLA RTC 仅适用于 SmolVLA 模型')
                chunk_size=int(model['chunk_size'])
                if chunk_size<2:raise ValueError('RTC 需要至少两个动作的预测块')
                horizon=min(30,chunk_size-1)
                overrides=['--inference.type=rtc',f'--inference.queue_threshold={horizon}',
                           f'--inference.rtc.execution_horizon={horizon}',
                           '--inference.rtc.max_guidance_weight=10.0','--policy.use_amp=true',
                           '--interpolation_multiplier=1']
                execution_settings.update(backend='rtc',queue_threshold=horizon,execution_horizon=horizon,
                                          max_guidance_weight=10.0,interpolation_multiplier=1)
                if execution != 'smolvla_rtc':
                    steps=5 if execution.endswith('_fast') else 10
                    overrides.extend(['--inference.rtc.delay_mode=consumed',f'--policy.num_steps={steps}'])
                    execution_settings.update(delay_mode='consumed',num_steps=steps)
                    if execution.startswith('smolvla_rtc_experimental'):
                        overrides.extend(['--target_smoothing_alpha=0.65','--target_smoothing_max_speed=120'])
                        execution_settings.update(target_smoothing_alpha=.65,target_smoothing_max_speed=120)
            if execution=='act_temporal':
                if model['type']!='act':raise ValueError('时间集成选项仅适用于 ACT 模型')
                coefficient=body.get('temporal_coefficient',.01)
                try:coefficient=float(coefficient)
                except (TypeError,ValueError):raise ValueError('时间集成系数必须为 0–1 的数值') from None
                if isinstance(body.get('temporal_coefficient'),bool) or not math.isfinite(coefficient) or not 0<=coefficient<=1:
                    raise ValueError('时间集成系数必须为 0–1 的数值')
                overrides=['--policy.n_action_steps=1',f'--policy.temporal_ensemble_coeff={coefficient}']
                execution_settings.update(n_action_steps=1,temporal_ensemble_coeff=coefficient)
            names=body.get('cameras',['global'])
            cameras={c['name']:{'type':'opencv','index_or_path':camera_device(c),'width':c['width'],'height':c['height'],'fps':c['fps'],**({'fourcc':c['fourcc']} if c.get('fourcc') else {})}
                     for c in self.store.config['cameras'] if c['name'] in names}
            if not cameras or set(cameras)!=set(names):raise ValueError('至少选择一路已配置的相机')
            for name,camera in cameras.items():
                camera_path=camera['index_or_path']
                if isinstance(camera_path,str) and not Path(camera_path).exists():
                    raise ValueError(f'{name} 相机已断开或 USB 端口已改变：{camera_path}；请检查连接并在设置中重新选择编号')
            rename=body.get('rename_map',{})
            if not isinstance(rename,dict) or len(rename)>20 or any(not isinstance(k,str) or not isinstance(v,str) or len(k)>200 or len(v)>200 for k,v in rename.items()):raise ValueError('相机重命名映射必须为 JSON 字符串对象')
            with self.engine.lock:
                if self.engine.recorder.writer is not None:raise ValueError('请先结束采集录制')
                if self.engine.armed:raise ValueError('请先暂停采集控制')
                if self.engine.robot is None or self.engine.source!='hardware':raise ValueError('请先在网页连接真实机械臂')
                robot=dict(self.store.config['robot'])
                # Preview workers own independent VideoCapture handles. Finish
                # releasing them before the rollout child opens either camera.
                self.engine.cameras.close()
                self.engine.disconnect()
            identity=time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(3)
            root=self.base/'data/inference'/('rollout_'+identity)
            root.parent.mkdir(parents=True,exist_ok=True);self.folder.mkdir(parents=True,exist_ok=True)
            log=self.folder/(identity+'.log')
            args=[policy_python,'-m','lerobot.scripts.lerobot_rollout',f'--policy.path={model["path"]}',
                  '--robot.type=so101_follower',f'--robot.port={robot["port"]}',f'--robot.id={robot["id"]}',
                  '--robot.use_degrees=true',f'--robot.max_relative_target={float(robot.get("relative_target_limit",2))}',
                  '--robot.cameras='+json.dumps(cameras),'--strategy.type=episodic','--strategy.reset_to_initial_position=false',
                  '--return_to_initial_position=false',f'--device={compute_device}',f'--fps={robot["fps"]}',
                  f'--dataset.repo_id=local/rollout_{identity}',f'--dataset.root={root}',
                  f'--dataset.single_task={task}',f'--task={task}','--dataset.num_episodes=1',
                  f'--dataset.episode_time_s={duration}','--dataset.reset_time_s=0',f'--dataset.fps={robot["fps"]}',
                  '--dataset.push_to_hub=false','--play_sounds=false','--keyboard_control=false','--display_data=false',
                  '--rename_map='+json.dumps(rename)]
            args.extend(overrides)
            env=dict(os.environ);env['PYTHONUNBUFFERED']='1'
            if env.get('LEROBOT_SRC'):env['PYTHONPATH']=env['LEROBOT_SRC']+os.pathsep+env.get('PYTHONPATH','')
            self.run={'id':identity,'root':str(root),'model':model['path'],'python':policy_python,'task':task,'execution':execution_settings,'status':'starting','log':str(log),'started_at':time.time(),'stop_requested':False,'finalized':False}
            try:
                with log.open('wb') as output:
                    self.process=self.popen(args,cwd=str(self.base.parent),env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
            except Exception:
                self.run['status']='failed';self.run['finalized']=True;self.run['error']='无法启动推理进程';atomic_json(self.folder/(identity+'.json'),self.run);raise
            self.run['pid']=self.process.pid;atomic_json(self.folder/(identity+'.json'),self.run)
            self.watcher=threading.Thread(target=self._watch,args=(self.process,self.run),daemon=True)
            self.watcher.start()
            return self.snapshot()

    def _watch(self,process,run):
        code=process.wait()
        with self.lock:
            run.update(returncode=code,finished_at=time.time(),status='stopped' if run['stop_requested'] else 'completed' if code==0 else 'failed')
            try:
                root=Path(run['root'])
                if root.exists():atomic_json(root/'workbench_run.json',run)
            except OSError as error:
                run.update(status='failed',error='保存执行记录失败：'+str(error))
            finally:
                run['finalized']=True
                try:atomic_json(self.folder/(run['id']+'.json'),run)
                except OSError as error:run['error']='保存进程状态失败：'+str(error)

    def stop(self):
        with self.lock:
            if self.active() and not self.run['stop_requested']:
                self.run['stop_requested']=True;self.run['status']='stopping'
                if self.process.poll() is None:self.process.send_signal(signal.SIGINT)
            return self.snapshot()

    def trash(self,path):
        root=self.store.allowed(path)
        if not (root/'meta/info.json').is_file():raise ValueError('仅可移除完整的推理结果目录')
        if self.active() and Path(self.run['root']).resolve()==root:raise ValueError('正在推理的结果不可删除，请先停止并等待保存')
        known=(root/'workbench_run.json').is_file()
        if (root/'inference_trace.json').exists():known=known or json.loads((root/'inference_trace.json').read_text()).get('kind')=='policy_rollout'
        if not known:raise ValueError('此目录没有明确的推理来源标记，不能作为推理结果删除')
        if root==self.base.resolve() or self.base.resolve().is_relative_to(root):raise ValueError('不能移除工作台或其父目录')
        identity=time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(4)
        destination=self.trash_folder/identity
        with self.store.lock:
            for key,value in list(self.store.datasets.items()):
                if value.root==root:value.close();self.store.datasets.pop(key)
        self.trash_folder.mkdir(parents=True,exist_ok=True)
        shutil.move(str(root),str(destination))
        record={'id':identity,'original':str(root),'destination':str(destination),'deleted_at':time.time(),'restored':False,'previous_status':self.run.get('status') if self.run and Path(self.run['root']).resolve()==root else None}
        if self.run and Path(self.run['root']).resolve()==root:
            self.run['status']='trashed'
            atomic_json(self.folder/(self.run['id']+'.json'),self.run)
        atomic_json(self.trash_folder/(identity+'.json'),record)
        return record

    def restore(self,identity):
        if not isinstance(identity,str) or not all(c.isalnum() or c=='_' for c in identity) or len(identity)>80:raise ValueError('回收记录 ID 无效')
        record_path=self.trash_folder/(identity+'.json')
        record=json.loads(record_path.read_text())
        root=self.store.allowed(record['original']);source=self.trash_folder/identity
        if record['restored'] or root.exists():raise ValueError('原路径已存在或已经恢复')
        shutil.move(str(source),str(root));record['restored']=True;atomic_json(record_path,record)
        if self.run and Path(self.run['root']).resolve()==root:
            self.run['status']=record.get('previous_status') or 'completed'
            atomic_json(self.folder/(self.run['id']+'.json'),self.run)
        return record

    def close(self):
        self.stop()
        if self.process is not None and self.process.poll() is None:
            try:self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:pass
        if self.watcher is not None and self.watcher is not threading.current_thread():
            self.watcher.join(timeout=3)
