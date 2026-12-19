#!/usr/bin/env python3
"""Read-only LeRobot v3 media/row audit; no model or hardware is loaded."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import av
import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'vla_workbench'))
from data_store import Dataset, atomic_json


def audit(root, report_dir):
    dataset = Dataset(root)
    root = dataset.root
    frames = []
    for path in sorted(root.glob('data/*/*.parquet')):
        frames.extend(pq.read_table(path).to_pylist())
    by_episode = {}
    for row in frames:
        by_episode.setdefault(int(row['episode_index']), []).append(row)
    global_errors = []
    if len(frames) != dataset.info['total_frames']:
        global_errors.append('info total_frames differs from actual rows')
    if sorted(int(r['index']) for r in frames) != list(range(len(frames))):
        global_errors.append('global index missing or duplicated')
    if len(dataset.episodes) != dataset.info['total_episodes']:
        global_errors.append('info total_episodes differs from metadata')
    if set(by_episode) != set(dataset.episodes):
        global_errors.append('data and episode metadata IDs differ')
    references = Counter(dataset.video_path(eid, camera) for eid in dataset.episodes for camera in dataset.cameras)
    videos = {}
    results = []
    for eid, ep in sorted(dataset.episodes.items()):
        rows = sorted(by_episode.get(eid, []), key=lambda r: r['frame_index'])
        errors = []
        warnings = []
        n = len(rows)
        if n != int(ep['length']) or n == 0:
            errors.append('episode metadata length differs from rows or is empty')
        if [int(r['frame_index']) for r in rows] != list(range(n)):
            errors.append('frame_index missing or duplicated')
        if [int(r['index']) for r in rows] != list(range(int(ep['dataset_from_index']), int(ep['dataset_to_index']))):
            errors.append('episode global row boundaries differ')
        if not np.allclose([r['timestamp'] for r in rows], np.arange(n)/dataset.info['fps'], atol=1e-4, rtol=0):
            errors.append('row timestamps do not match nominal FPS')
        for key in ('action', 'observation.state'):
            array = np.asarray([r[key] for r in rows])
            if array.shape != (n, *dataset.info['features'][key]['shape']) or not np.isfinite(array).all():
                errors.append(key+' shape or nonfinite values')
        cameras = {}
        for camera in dataset.cameras:
            path = dataset.video_path(eid, camera)
            if path not in videos:
                pts = []; black = []; near_black = []; repeated = []; runs = []
                previous = None; repeat_start = None; decode_error = None
                try:
                    with av.open(str(path)) as container:
                        for index, frame in enumerate(container.decode(video=0)):
                            pts.append(float(frame.pts*frame.time_base) if frame.pts is not None else None)
                            gray = frame.reformat(width=160, height=120, format='gray').to_ndarray()
                            # Compression of a camera's black placeholder may have nonzero noise.
                            if float(np.mean(gray < 8)) > .995: black.append(index)
                            elif float(np.mean(gray)) < 8: near_black.append(index)
                            tiny = gray[::2, ::2]
                            same = previous is not None and np.array_equal(tiny, previous)
                            if same and repeat_start is None: repeat_start=index-1
                            if not same and repeat_start is not None:
                                if index-repeat_start >= 15: runs.append([repeat_start,index])
                                repeat_start=None
                            previous=tiny.copy()
                        if repeat_start is not None and len(pts)-repeat_start >= 15:runs.append([repeat_start,len(pts)])
                    if not pts:decode_error='empty video'
                except Exception as exc:decode_error=str(exc)
                valid = np.array([p for p in pts if p is not None])
                videos[path]={'frames':len(pts),'pts':pts,'black_frames':black,'near_black_frames':near_black,
                    'identical_runs_15frames':runs,'decode_error':decode_error,
                    'nonmonotonic_pts':bool(len(valid)!=len(pts) or np.any(np.diff(valid)<=0)),
                    'pts_gaps_over_1_5frames':int(np.sum(np.diff(valid)>1.5/dataset.info['fps']))}
            value=videos[path]
            report={k:v for k,v in value.items() if k!='pts'}
            report['path']=str(path.relative_to(root))
            start=float(ep['videos/'+camera+'/from_timestamp']);end=float(ep['videos/'+camera+'/to_timestamp'])
            expected=start+np.arange(n)/dataset.info['fps']
            actual=np.array([p for p in value['pts'] if p is not None and start-1e-5<=p<end-1e-5])
            matched=len(actual)==n and np.allclose(actual,expected,atol=.51/dataset.info['fps'],rtol=0)
            report['interval_frames']=len(actual);report['timestamps_match_rows']=bool(matched)
            if value['decode_error'] or value['nonmonotonic_pts'] or not matched:
                errors.append(camera+': decode or frame/timestamp alignment failure')
            if references[path]==1 and abs(start)<1e-5 and value['frames']!=n:
                errors.append(camera+': video frame count differs from state/action count')
            if value['black_frames']:errors.append(camera+': black frames detected')
            if value['near_black_frames']:warnings.append(camera+': very dark frames; inspect lighting')
            if value['identical_runs_15frames']:warnings.append(camera+': identical image run; static scene or stalled capture')
            cameras[camera]=report
        timing_path=root/'workbench_episodes'/f'{eid:06d}.json'
        timing=json.loads(timing_path.read_text()) if timing_path.exists() else None
        if timing:
            if timing.get('frames')!=n:errors.append('recording timing frame count differs')
            if timing.get('slow_intervals',0):warnings.append('capture loop slow intervals recorded')
        result={'episode':eid,'frames':n,'errors':errors,'warnings':warnings,'cameras':cameras,'recording_timing':timing}
        results.append(result)
        if (eid+1)%8==0:print(f'audited {eid+1}/{len(dataset.episodes)} episodes',flush=True)
    current=Dataset(root)
    if current.fingerprint!=dataset.fingerprint:raise RuntimeError('Source changed during audit; stop recording and retry')
    report={'source_root':str(root),'source_fingerprint':dataset.fingerprint,'episodes':len(results),'frames':len(frames),
        'global_errors':global_errors,'good_episodes':[r['episode'] for r in results if not r['errors']],
        'quarantined_episodes':[r['episode'] for r in results if r['errors']],
        'limits':'Stored frame counts and PTS plus recorder timing are checked. Hardware camera frame IDs/timestamps are absent; physical exposure synchronization and semantic action/image latency cannot be proved.',
        'results':results}
    atomic_json(Path(report_dir)/'media_audit.json',report)
    dataset.close();current.close()
    print(json.dumps({k:v for k,v in report.items() if k!='results'},ensure_ascii=False,indent=2),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True);p.add_argument('--report-dir',required=True)
    a=p.parse_args();audit(a.root,a.report_dir)
