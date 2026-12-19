#!/usr/bin/env python3
"""Create a deterministic, synthetic LeRobot-v3 reader fixture, never robot data."""
import json
from pathlib import Path
import sys

import av
import cv2
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']


def frame(index, camera, total):
    image = np.full((480, 640, 3), [13, 25, 40], np.uint8)
    for x in range(0, 640, 40): cv2.line(image, (x, 0), (x, 480), (24, 45, 65), 1)
    for y in range(0, 480, 40): cv2.line(image, (0, y), (640, y), (24, 45, 65), 1)
    t=index/(total-1);x=int(140+300*t);y=int(290-90*np.sin(np.pi*t))
    if camera=='wrist': x=int(240+90*np.sin(t*4));y=int(270-100*t)
    cv2.rectangle(image,(420,235),(565,350),(90,170,220),3)
    cv2.line(image,(85,380),(x,y),(65,160,225),14,cv2.LINE_AA)
    cv2.circle(image,(x,y),22,(235,75,95),-1,cv2.LINE_AA)
    cv2.putText(image,'DEMO / SYNTHETIC DATA',(24,36),cv2.FONT_HERSHEY_SIMPLEX,.65,(85,220,205),1,cv2.LINE_AA)
    cv2.putText(image,f'{camera.upper()}   FRAME {index:03d}',(24,450),cv2.FONT_HERSHEY_SIMPLEX,.55,(165,185,205),1,cv2.LINE_AA)
    return image


def create(root):
    root=Path(root)
    if (root/'meta/info.json').is_file():return root
    if root.exists():raise ValueError('Incomplete demo directory; move it aside before regenerating: '+str(root))
    fps,total=30,120
    (root/'meta/episodes/chunk-000').mkdir(parents=True)
    (root/'data/chunk-000').mkdir(parents=True)
    features={key:{'dtype':'float32','shape':[6],'names':[name+'.pos' for name in JOINTS]}
              for key in ['observation.state','action','policy.action','command.action']}
    features.update({key:{'dtype':'bool','shape':[1],'names':None} for key in ['trace.policy_valid','trace.command_valid']})
    features.update({key:{'dtype':'float64','shape':[1],'names':None} for key in ['trace.observation_time','trace.send_time']})
    ep={'episode_index':0,'length':total,'tasks':['DEMO: move the token toward the tray'],
        'dataset_from_index':0,'dataset_to_index':total,'data/chunk_index':0,'data/file_index':0}
    for camera in ['global','wrist']:
        key='observation.images.'+camera
        features[key]={'dtype':'video','shape':[480,640,3],'names':['height','width','channels']}
        folder=root/'videos'/key/'chunk-000';folder.mkdir(parents=True)
        with av.open(str(folder/'file-000.mp4'),'w') as container:
            stream=container.add_stream('libx264',rate=fps);stream.width=640;stream.height=480;stream.pix_fmt='yuv420p'
            for i in range(total):
                picture=av.VideoFrame.from_ndarray(frame(i,camera,total),format='rgb24')
                for packet in stream.encode(picture):container.mux(packet)
            for packet in stream.encode():container.mux(packet)
        prefix='videos/'+key
        ep.update({prefix+'/chunk_index':0,prefix+'/file_index':0,prefix+'/from_timestamp':0.,prefix+'/to_timestamp':total/fps})
    rows=[]
    for i in range(total):
        t=i/fps;q=[25*np.sin(t),-20+12*np.sin(t*.8),35+15*np.sin(t*.7),12*np.cos(t),8*np.sin(t*1.3),50+25*np.sin(t)]
        policy=[x+2*np.cos(t) for x in q];command=[x+.7*np.cos(t) for x in q]
        rows.append({'episode_index':0,'frame_index':i,'index':i,'task_index':0,'timestamp':t,
            'observation.state':q,'action':policy,'policy.action':policy,'command.action':command,
            'trace.policy_valid':[True],'trace.command_valid':[True],
            'trace.observation_time':[t],'trace.send_time':[t+.003]})
    pq.write_table(pa.Table.from_pylist(rows),root/'data/chunk-000/file-000.parquet')
    pq.write_table(pa.Table.from_pylist([ep]),root/'meta/episodes/chunk-000/file-000.parquet')
    info={'codebase_version':'v3.0','robot_type':'synthetic_demo','fps':fps,'features':features,
        'total_episodes':1,'total_frames':total,'total_tasks':1,'total_videos':2,
        'data_path':'data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet',
        'video_path':'videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4',
        'demo_only':True,'description':'Deterministic UI reader fixture, not physical observations or training demonstrations.'}
    (root/'meta/info.json').write_text(json.dumps(info,indent=2)+'\n')
    metadata={'version':1,'kind':'synthetic_demo','model':'synthetic UI fixture / no policy loaded',
        'action_names':[j+'.pos' for j in JOINTS],'joint_units':['degree']*5+['0..100'],
        'policy_semantics':'synthetic selected target','command_semantics':'synthetic sent target',
        'observation_semantics':'synthetic delayed feedback; no physical sensors'}
    (root/'inference_trace.json').write_text(json.dumps(metadata,indent=2)+'\n')
    (root/'README.txt').write_text('SYNTHETIC UI FIXTURE. No robot, camera, policy, or user experiment is included.\n')
    return root


if __name__=='__main__':
    root=create(ROOT/'vla_workbench/data/demo/studio_demo')
    sys.path.insert(0,str(ROOT/'vla_workbench'))
    from data_store import Dataset,Store
    config=json.loads((ROOT/'configs/studio.example.json').read_text())
    store=Store(ROOT/'vla_workbench',config);dataset=Dataset(root)
    try:
        if store.annotation(dataset)['revision']==0:
            store.annotate(dataset,{'episode':0,'revision':0,'start':0,'end':120,
                'status':'accepted','outcome':'unknown','split':'unassigned',
                'task':{'name':'合成界面示例','instruction':'DEMO: move the token toward the tray'},
                'segments':[{'id':'approach','kind':'phase','label':'接近（演示）','start':0,'end':40},
                            {'id':'move','kind':'subtask','label':'移动物体（演示）','start':40,'end':90},
                            {'id':'release','kind':'phase','label':'释放（演示）','start':90,'end':120}],
                'markers':[{'frame':90,'label':'演示事件','certainty':'observed'}]})
    finally:dataset.close()
