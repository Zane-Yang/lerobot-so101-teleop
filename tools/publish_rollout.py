"""Prepare ONE explicitly selected rollout for public, weight-free browser replay.

Reads the source without changing it. Publishes an allowlist of numeric signals,
sanitized metadata and browser-compatible videos, never the whole run folder.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'vla_workbench'))
from data_store import Dataset
from inference_review import episode_signals
from annotations import validate_entry


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')


def prepare(source, target):
    if source.name != 'rollout_20261128_133107_214ae2':
        raise ValueError('This publication recipe is restricted to the explicitly authorized rollout')
    if target.exists():
        raise ValueError('Output already exists; review it before choosing a new path')
    data = Dataset(source)
    try:
        if len(data.episodes) != 1:
            raise ValueError('Public sample must contain exactly one episode')
        eid = next(iter(data.episodes))
        rows, warnings = data.episode(eid)
        if warnings:
            raise ValueError('; '.join(warnings))
        if not all(r['frame_index'] == i for i, r in enumerate(rows)):
            raise ValueError('Non-contiguous frames')
        target.mkdir(parents=True)
        trace = episode_signals(data, rows)
        trace['metadata']['model'] = 'SmolVLA · dual-task joint LoRA r16 · checkpoint 030000'
        # Only trace semantics are public; no machine paths, logs, ports or PIDs.
        trace['metadata'] = {k: trace['metadata'][k] for k in (
            'version', 'kind', 'model', 'fps', 'joint_units', 'action_names',
            'policy_semantics', 'reference_semantics', 'command_semantics',
            'observation_semantics') if k in trace['metadata']}
        # Preserve timing intervals while dropping the process's absolute clock.
        origin = next((t for t in trace['observation_times'] if t is not None), 0)
        for key in ('observation_times', 'send_times'):
            trace[key] = [None if t is None else t - origin for t in trace[key]]
        fps = data.info['fps']
        episode = {'id': eid, 'length': len(rows), 'fps': fps, 'warnings': [],
                   'q': [r['observation.state'] for r in rows],
                   'action': [r['action'] for r in rows], 'tcp': [],
                   'timestamps': [r['timestamp'] for r in rows],
                   'joint_names': data.info['features']['observation.state'].get('names'),
                   'inference': trace}
        task = data.episodes[eid]['tasks'][0]
        identity = 'rollout_20261128_133107_214ae2'
        summary = {'id': identity, 'root': 'public://' + identity,
                   'name': 'SmolVLA · 鸭子取出 · 真实推理记录', 'fps': fps,
                   'total_frames': len(rows), 'total_episodes': 1,
                   'cameras': data.cameras, 'episodes': [{'id': eid, 'length': len(rows), 'tasks': [task]}]}
        videos = {}
        checks = []
        import av
        for camera in data.cameras:
            short = camera.removeprefix('observation.images.')
            if short not in ('global', 'wrist'):
                raise ValueError('Unexpected camera')
            source_video = data.video_path(eid, camera)
            with av.open(str(source_video)) as container:
                count = sum(1 for _ in container.decode(video=0))
            if count != len(rows):
                raise ValueError(f'{camera}: {count} video frames versus {len(rows)} rows')
            output = target / (short + '.mp4')
            with av.open(str(source_video)) as original, av.open(str(output), 'w', options={'movflags': '+faststart'}) as encoded:
                stream = encoded.add_stream('libx264', rate=fps)
                stream.width, stream.height = 640, 480
                stream.pix_fmt = 'yuv420p'
                stream.options = {'crf': '23', 'preset': 'medium', 'g': '30'}
                for index, frame in enumerate(original.decode(video=0)):
                    image = av.VideoFrame.from_ndarray(frame.to_ndarray(format='rgb24'), format='rgb24')
                    image.pts = index
                    from fractions import Fraction
                    image.time_base = Fraction(1, fps)
                    for packet in stream.encode(image): encoded.mux(packet)
                for packet in stream.encode(): encoded.mux(packet)
            with av.open(str(output)) as container:
                stamps = [f.time for f in container.decode(video=0)]
            if len(stamps) != len(rows) or any(abs(t - i/fps) > .001 for i, t in enumerate(stamps)):
                raise ValueError('Transcode changed frame alignment')
            videos[camera] = output.name
            checks.append({'camera': camera, 'frames': count,
                           'source_sha256': hashlib.sha256(source_video.read_bytes()).hexdigest(),
                           'public_sha256': hashlib.sha256(output.read_bytes()).hexdigest()})
        fingerprint = hashlib.sha256(json.dumps(episode, sort_keys=True).encode()).hexdigest()
        summary['fingerprint'] = fingerprint
        entry = validate_entry({'start': 0, 'end': len(rows), 'status': 'accepted',
            'outcome': 'unknown', 'notes': '公开回放样例，不作为训练集。开头已处于抓取阶段；约 9 秒释放到垫子，后续有重复动作，约 28 秒有人手调整。进程最终异常退出。',
            'task': {'name': '鸭子取出', 'instruction': task},
            'segments': [
                {'id': 'excerpt', 'kind': 'phase', 'label': 'README 连续片段 · 取出与释放', 'start': 0, 'end': 330},
                {'id': 'intervention', 'kind': 'quality', 'label': '人工调整 · 约 28 秒', 'start': 810, 'end': 900}],
            'markers': [{'id': 'release', 'label': '可见释放到垫子', 'frame': 270},
                        {'id': 'hand', 'label': '有人手调整物体', 'frame': 840}]}, len(rows), data.cameras)
        annotation = {'version': 2, 'source_root': summary['root'], 'source_fingerprint': fingerprint,
                      'revision': 0, 'stale': False, 'episodes': {str(eid): entry}}
        run = json.loads((source/'workbench_run.json').read_text())
        manifest = {'version': 1, 'dataset': summary, 'episode_file': 'episode.json',
                    'videos': videos, 'annotation': annotation,
                    'provenance': {'source_id': identity, 'kind': 'real_robot_policy_rollout',
                        'video_duration_seconds': len(rows)/fps, 'process_status': run['status'],
                        'returncode': run['returncode'], 'finalized': run['finalized'],
                        'note': entry['notes'], 'readme_excerpt_seconds': [0, 11],
                        'playback_speed': 1, 'source_record_checks': checks,
                        'publication': 'Only this selected run, no weights, logs or machine-specific paths.'}}
        write_json(target/'episode.json', episode)
        write_json(target/'manifest.json', manifest)
        return manifest
    finally:
        data.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.source.resolve(), args.output.resolve())
    print(json.dumps(result['provenance'], ensure_ascii=False, indent=2))
