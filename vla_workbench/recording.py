"""Record/append raw v3 episodes; review exports always create new datasets."""
import fcntl
import json
import logging
from pathlib import Path
import time

import numpy as np

from data_store import atomic_json
from kinematics import JOINTS

logger = logging.getLogger(__name__)


def create_writer(root, fps, features, repo_id, streaming_encoding=False):
    # Lazy: review/playback does not import the training stack.
    from lerobot.datasets import LeRobotDataset
    from lerobot.configs.video import RGBEncoderConfig
    if Path(root).exists():
        raise ValueError('输出目录已存在，拒绝覆盖；请更换一个新名称')
    return LeRobotDataset.create(repo_id=repo_id, fps=int(fps), features=features, root=str(root),
        robot_type='so_follower', use_videos=True, image_writer_threads=4,
        video_backend='pyav', rgb_encoder=RGBEncoderConfig(vcodec='h264', video_backend='pyav'),
        metadata_buffer_size=1, streaming_encoding=streaming_encoding)


def live_features(images):
    features = {key: {'dtype': 'float32', 'shape': (6,), 'names': [j+'.pos' for j in JOINTS]}
                for key in ('observation.state', 'action')}
    features.update({'observation.images.'+name: {'dtype': 'video', 'shape': tuple(image.shape),
        'names': ['height', 'width', 'channels']} for name, image in images.items()})
    return features


class Recorder:
    def __init__(self):
        self.writer = None
        self.frames = 0
        self.task = ''
        self.root = None
        self.durations = []
        self.previous = None
        self.camera_names = []
        self.episode_index = None
        self.total_episodes = 0
        self._lock_file = None
        self.on_stop = None

    def _unlock(self):
        if self._lock_file is not None:
            self._lock_file.close()
            self._lock_file = None

    def start(self, root, fps, task, images, source):
        if self.writer is not None:
            raise ValueError('已有正在录制的 episode')
        if not images:
            raise ValueError('请先开启至少一路相机；演示模式可使用演示图像')
        if not str(task).strip():
            raise ValueError('请填写任务描述')
        root = Path(root)
        features = live_features(images)
        session_path = root / 'workbench_session.json'
        existing = root.exists()
        # Only this recorder's raw teleoperation datasets may be appended.
        # Never turn an arbitrary dataset/export into an append target.
        session = None
        if existing:
            if not session_path.is_file() or not (root/'meta/info.json').is_file():
                raise ValueError('已有目录不是完整的工作台采集数据集，请选择其他数据集名称')
            session = json.loads(session_path.read_text())
            info = json.loads((root/'meta/info.json').read_text())
            if session.get('session_kind') != 'teleoperation' or not str(info.get('codebase_version','')).startswith('v3'):
                raise ValueError('仅支持向工作台采集的 LeRobot v3 原始数据集追加')
            if session.get('source') != source:
                raise ValueError('演示与真机数据不能追加到同一个数据集')
            if info['fps'] != fps:
                raise ValueError('已有数据集 FPS 不一致，请恢复原采集频率或新建数据集')
            reserved = {'timestamp','frame_index','episode_index','index','task_index'}
            stored = {k:v for k,v in info['features'].items() if k not in reserved}
            def schema(items):
                return {k:(v['dtype'],tuple(v['shape']),v.get('names')) for k,v in items.items()}
            if schema(stored) != schema(features):
                raise ValueError('已有数据集的相机名称、分辨率或关节特征不一致，请恢复原配置或新建数据集')
        # Lock next to the dataset: creating the target before create() is forbidden.
        root.parent.mkdir(parents=True, exist_ok=True)
        lock_file = (root.parent / ('.'+root.name+'.record.lock')).open('a')
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_file.close()
            raise ValueError('该数据集正在被另一个采集进程使用') from None
        self._lock_file = lock_file
        try:
            if existing and info['total_episodes'] == 0 and info['total_frames'] == 0:
                # LeRobot resume requires saved task/episode parquet metadata.
                # A discarded first take has none. Preserve its diagnostics,
                # then create a fresh empty writer under the same public name.
                if any((root/'meta/episodes').rglob('*.parquet')) or any((root/'data').rglob('*.parquet')):
                    raise ValueError('数据集计数为零但已有数据文件，请先检查目录完整性')
                root.rename(root.with_name('.'+root.name+'.empty.'+str(time.time_ns())))
                existing = False
                session = None
            if existing:
                from lerobot.datasets import LeRobotDataset
                from lerobot.configs.video import RGBEncoderConfig
                writer = LeRobotDataset.resume(repo_id='local/'+root.name, root=str(root),
                    image_writer_threads=4, video_backend='pyav',
                    rgb_encoder=RGBEncoderConfig(vcodec='h264', video_backend='pyav'))
            else:
                writer = create_writer(root, fps, features, 'local/'+root.name)
        except BaseException:
            self._unlock()
            raise
        self.writer = writer
        self.episode_index = writer.meta.total_episodes
        self.total_episodes = writer.meta.total_episodes
        self.root, self.task = root, str(task).strip()
        self.frames, self.previous, self.durations = 0, None, []
        self.camera_names = list(images)
        if session is None:
            atomic_json(root / 'workbench_session.json', {'source': source, 'task': task,
                'fps': fps, 'recorded_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                'joint_units': ['degree']*5+['0..100'], 'tcp': 'model estimate; see config kinematics',
                'format': 'LeRobot v3', 'session_kind': 'teleoperation'})

    def add(self, observation, action, images):
        if self.writer is None:
            return
        missing = set(self.camera_names) - set(images)
        if missing:
            raise ValueError('录制中相机帧丢失：'+', '.join(missing))
        frame = {'observation.state': np.asarray(observation, dtype=np.float32),
                 'action': np.asarray(action, dtype=np.float32), 'task': self.task}
        for camera in self.camera_names:
            frame['observation.images.'+camera] = images[camera]
        self.writer.add_frame(frame)
        now = time.monotonic()
        if self.previous is not None:
            self.durations.append(now-self.previous)
        self.previous = now
        self.frames += 1

    def stop(self, discard=False):
        if self.writer is None:
            raise ValueError('没有正在录制的数据')
        writer, self.writer = self.writer, None
        try:
            try:
                if discard or self.frames == 0:
                    writer.clear_episode_buffer()
                else:
                    writer.save_episode()
            finally:
                writer.finalize()
            self.total_episodes = writer.meta.total_episodes
            fps = writer.meta.fps
            report = {'frames': self.frames, 'discarded': discard or self.frames == 0,
                      'nominal_fps': fps, 'root': str(self.root),
                      'measured_fps': round(1/np.mean(self.durations), 2) if self.durations else None,
                      'slow_intervals': sum(d > 1.5/fps for d in self.durations)}
            report.update(episode_index=self.episode_index, total_episodes=self.total_episodes)
            if not report['discarded']:
                atomic_json(self.root / 'workbench_episodes' / f'{self.episode_index:06d}.json',
                            {**report, 'task': self.task, 'recorded_at': time.strftime('%Y-%m-%dT%H:%M:%S%z')})
            # All stop paths (HTTP, error discard, service shutdown) synchronize
            # annotations before releasing the dataset's append lock.
            if self.on_stop is not None:
                try:
                    self.on_stop(report)
                except Exception as exc:
                    report['annotation_warning'] = str(exc)
                    logger.exception('录制已结束，但标注指纹同步失败：%s', exc)
            atomic_json(self.root / 'workbench_timing.json', report)
            return report
        finally:
            self._unlock()


def export_review(dataset, document, root, progress=lambda **kw: None, options=None, expected_hash=None, streaming_encoding=False):
    from annotations import clip_entry
    from exporting import export_plan
    plan = export_plan(dataset,document,options)
    if expected_hash and expected_hash != plan['plan_hash']:
        raise ValueError('导出预览已过期，请重新预览')
    reserved = {'timestamp','frame_index','episode_index','index','task_index'}
    cameras = plan['options']['cameras']
    features = {key:value for key,value in dataset.info['features'].items()
                if key not in reserved and (value['dtype']!='video' or key in cameras)}
    # Keep original per-frame task text, including multi-task episodes.
    import pyarrow.parquet as pq
    task_path = dataset.root/'meta/tasks.parquet'
    tasks = {int(row['task_index']):str(row['task']) for row in pq.read_table(task_path).to_pylist()} if task_path.exists() else {}
    writer = create_writer(root,dataset.info['fps'],features,'local/'+Path(root).name,streaming_encoding=streaming_encoding)
    provenance=[];labels={};count=0;windows=0
    from contextlib import nullcontext
    window_path=Path(root)/'world_model_windows.jsonl'
    context=window_path.open('w') if plan['options']['preset']=='world_model' else nullcontext(None)
    try:
        with context as window_file:
            for out_eid,clip in enumerate(plan['clips']):
                eid,start,end=clip['source_episode'],clip['start'],clip['end']
                rows,_=dataset.episode(eid)
                for index in range(start,end):
                    row=rows[index];frame={}
                    for key,feature in features.items():
                        frame[key]=dataset.image(eid,index,key,rgb=True) if feature['dtype']=='video' else np.asarray(row[key],dtype=feature['dtype']).reshape(feature['shape'])
                    original=tasks.get(int(row.get('task_index',-1)))
                    if original is None:
                        original=(dataset.episodes[eid].get('tasks') or ['Recorded manipulation task'])[0]
                    frame['task']=clip['instruction'] if clip['instruction'] is not None else original
                    writer.add_frame(frame);count+=1
                    if count%10==0:progress(done=count,total=plan['frames'])
                writer.save_episode()
                entry=clip_entry(document['episodes'][str(eid)],start,end)
                if clip['instruction'] is not None:
                    entry.setdefault('task',{})['instruction']=clip['instruction']
                entry['outcome']=clip['outcome']
                labels[str(out_eid)]=entry
                provenance.append({'output_episode':out_eid,'source_episode':eid,
                    'source_start':start,'source_end_exclusive':end,'source_segment_id':clip['segment_id'],
                    'split':clip['split'],'group':clip['group'],'markers':entry['markers'],
                    'source_timestamps':[float(row['timestamp']) for row in rows[start:end]]})
                if window_file:
                    c,h,stride=[plan['options'][k] for k in ('context','horizon','stride')]
                    for offset in range(0,end-start-c-h+1,stride):
                        item={'episode':out_eid,'split':clip['split'],'group':clip['group'],
                              'context':[offset,offset+c],'future':[offset+c,offset+c+h],
                              'actions':[offset+c-1,offset+c+h-1],
                              'source_episode':eid,'source_start':start+offset}
                        window_file.write(json.dumps(item,ensure_ascii=False)+'\n');windows+=1
    finally:
        writer.finalize()
    atomic_json(Path(root)/'workbench_provenance.json',{'source':str(dataset.root),
        'source_fingerprint':dataset.fingerprint,'annotation_revision':document['revision'],
        'options':plan['options'],'plan_hash':plan['plan_hash'],'episodes':provenance})
    atomic_json(Path(root)/'workbench_annotations.json',{'version':2,'frame_coordinates':'output_episode',
        'source_root':str(dataset.root),'source_fingerprint':dataset.fingerprint,'episodes':labels})
    atomic_json(Path(root)/'dataset_splits.json',{s:[i for i,c in enumerate(plan['clips']) if c['split']==s]
                                              for s in ('unassigned','train','val','test')})
    progress(done=count,total=plan['frames'])
    return {'root':str(root),'episodes':len(provenance),'frames':count,'windows':windows,
            'preset':plan['options']['preset']}
