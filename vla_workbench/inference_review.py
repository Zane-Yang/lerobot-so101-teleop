"""Read recorded policy traces without assuming legacy 'action' means sent or predicted."""
import json
from pathlib import Path
import time
import numpy as np


def trace_metadata(root):
    root=Path(root).resolve()
    path=(root/'inference_trace.json').resolve()
    if not path.is_relative_to(root):raise ValueError('推理元信息路径超出源目录')
    if not path.exists():return {}
    if path.stat().st_size>200000:raise ValueError('推理元信息文件过大')
    result=json.loads(path.read_text())
    if not isinstance(result,dict):raise ValueError('推理元信息应为对象')
    return result


def episode_signals(dataset,rows):
    meta=trace_metadata(dataset.root)
    state_names=dataset.info['features']['observation.state'].get('names')
    if isinstance(state_names,dict):state_names=None
    def signal(key,valid_key=None):
        if key not in dataset.info['features']:return None
        names=dataset.info['features'][key].get('names')
        order=None
        if state_names and isinstance(names,list) and len(names)==len(state_names) and set(names)==set(state_names):
            order=[names.index(n) for n in state_names]
        elif state_names and isinstance(names,list) and names!=state_names:
            return None
        result=[]
        for row in rows:
            values=np.asarray(row.get(key,[]),dtype=float).reshape(-1)
            valid=not valid_key or valid_key not in dataset.info['features'] or bool(np.asarray(row.get(valid_key,[False])).reshape(-1)[0])
            if not valid or len(values)!=len(row['observation.state']) or not np.isfinite(values).all():result.append(None)
            else:result.append(values[order].tolist() if order is not None else values.tolist())
        return result if any(v is not None for v in result) else None
    def scalar(row,key):
        values=np.asarray(row.get(key,[]),dtype=float).reshape(-1)
        return float(values[0]) if len(values) and np.isfinite(values[0]) else None
    units=meta.get('joint_units',[])
    if state_names and meta.get('action_names') and set(meta['action_names'])==set(state_names):
        units=[units[meta['action_names'].index(n)] if meta['action_names'].index(n)<len(units) else 'unknown' for n in state_names]
    return {'metadata':meta,'policy':signal('policy.action','trace.policy_valid'),
            'command':signal('command.action','trace.command_valid'),
            'reference':signal('action'),'units':units,
            'observation_times':[scalar(r,'trace.observation_time') for r in rows],
            'send_times':[scalar(r,'trace.send_time') for r in rows],
            'has_verified_trace':meta.get('kind')=='policy_rollout',
            'note':'观测在本帧命令之前读取；命令与后续观测比较存在控制延迟。'}


def live_snapshot(root):
    root=Path(root).resolve()
    path=(root/'workbench_live/state.json').resolve()
    if not path.is_relative_to(root):raise ValueError('推理直播路径超出源目录')
    if not path.exists():raise ValueError('未发现推理直播记录；请使用更新后的 infer-record 启动策略录制')
    if path.stat().st_size>200000:raise ValueError('推理状态文件过大')
    value=json.loads(path.read_text())
    age=max(0,time.time()-float(value['time']))
    value['age_seconds']=round(age,2)
    value['online']=age<3 and value.get('status')=='running'
    return value
