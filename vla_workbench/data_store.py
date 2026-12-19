"""Read LeRobot v3 locally; store review sidecars without altering source data."""
import hashlib
import json
import os
from collections import OrderedDict
from pathlib import Path
import threading
import time
import uuid

from annotations import validate_entry

import av
import cv2
import numpy as np
import pyarrow.parquet as pq


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    with tmp.open('w') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, path)


class Dataset:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.info = json.loads((self.root / 'meta/info.json').read_text())
        if not str(self.info.get('codebase_version', '')).startswith('v3'):
            raise ValueError('当前工作台读取 LeRobot v3；v2 请先用框架迁移工具转换为副本')
        self.cameras = [k for k, v in self.info['features'].items() if v['dtype'] == 'video']
        self.episodes = {}
        for path in sorted(self.root.glob('meta/episodes/*/*.parquet')):
            for ep in pq.read_table(path).to_pylist():
                eid = int(ep['episode_index'])
                if eid in self.episodes:
                    raise ValueError(f'episode {eid} 元数据重复，请先修复副本')
                self.episodes[eid] = ep
        if not self.episodes:
            raise ValueError('未找到 meta/episodes/*/*.parquet')
        fingerprint = hashlib.sha256((self.root / 'meta/info.json').read_bytes())
        for path in sorted(self.root.rglob('*')):
            if path.is_file() and path.suffix in ('.parquet', '.mp4'):
                stat = path.stat()
                fingerprint.update(f'{path.relative_to(self.root)}:{stat.st_size}:{stat.st_mtime_ns}'.encode())
        self.fingerprint = fingerprint.hexdigest()
        self.id = hashlib.sha256(str(self.root).encode()).hexdigest()[:16]
        self.lock = threading.RLock()
        self.cache = OrderedDict()
        self.video_cache = OrderedDict()

    def summary(self):
        return {'id': self.id, 'root': str(self.root), 'name': self.root.name,
                'fps': self.info['fps'], 'total_frames': self.info['total_frames'],
                'total_episodes': len(self.episodes), 'cameras': self.cameras,
                'fingerprint': self.fingerprint,
                'episodes': [{'id': eid, 'length': int(ep['length']), 'tasks': ep.get('tasks', [])}
                             for eid, ep in sorted(self.episodes.items())]}

    def episode(self, eid):
        eid = int(eid)
        if eid not in self.episodes:
            raise ValueError('episode 不存在')
        with self.lock:
            if eid in self.cache:
                self.cache.move_to_end(eid)
                return self.cache[eid]
            pieces = []
            for path in sorted(self.root.glob('data/*/*.parquet')):
                table = pq.read_table(path, filters=[('episode_index', '=', eid)])
                if len(table):
                    pieces.extend(table.to_pylist())
            rows = sorted(pieces, key=lambda r: (r['frame_index'], r['index']))
            if not rows:
                raise ValueError('此 episode 没有实际帧')
            ep = self.episodes[eid]
            warnings = []
            if len(rows) != int(ep['length']):
                warnings.append(f"元数据 {ep['length']} 帧，实际 {len(rows)} 帧")
            if [r['frame_index'] for r in rows] != list(range(len(rows))):
                warnings.append('frame_index 有重复或缺失；禁止直接导出')
            if [r['index'] for r in rows] != list(range(int(ep['dataset_from_index']), int(ep['dataset_to_index']))):
                warnings.append('全局 index 与元数据区间不一致')
            for camera in self.cameras:
                prefix = 'videos/' + camera
                if abs(float(ep[prefix+'/to_timestamp']) - float(ep[prefix+'/from_timestamp']) - len(rows)/self.info['fps']) > 1/self.info['fps'] + 1e-4:
                    warnings.append(camera + ' 视频区间与帧数不符')
            value = (rows, warnings)
            self.cache[eid] = value
            if len(self.cache) > 4:
                self.cache.popitem(last=False)
            return value

    def video_path(self, eid, camera):
        if camera not in self.cameras:
            raise ValueError('相机不在数据特征中')
        ep = self.episodes[int(eid)]
        prefix = 'videos/' + camera
        path = (self.root / self.info['video_path'].format(video_key=camera,
                chunk_index=int(ep[prefix+'/chunk_index']), file_index=int(ep[prefix+'/file_index']))).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('视频路径超出数据目录')
        return path

    def image(self, eid, frame, camera, rgb=False):
        rows, _ = self.episode(eid)
        if not 0 <= frame < len(rows):
            raise ValueError('帧位置越界')
        ep = self.episodes[int(eid)]
        stamp = float(ep['videos/'+camera+'/from_timestamp']) + float(rows[frame]['timestamp'])
        end = float(ep['videos/'+camera+'/to_timestamp'])
        if stamp >= end + 1e-4:
            raise ValueError('源视频区间不覆盖该帧，请检查数据索引')
        path = self.video_path(eid, camera)
        # Keep one decoder per source video and seek by presentation timestamp.
        with self.lock:
            if path not in self.video_cache:
                self.video_cache[path] = av.open(str(path))
            self.video_cache.move_to_end(path)
            while len(self.video_cache) > 3:
                _, old = self.video_cache.popitem(last=False)
                old.close()
            container = self.video_cache[path]
            stream = container.streams.video[0]
            container.seek(max(0, int(stamp / stream.time_base)), stream=stream, backward=True)
            best = None
            for decoded in container.decode(stream):
                if decoded.pts is None:
                    continue
                pts = float(decoded.pts * stream.time_base)
                if abs(pts - stamp) <= 0.51 / self.info['fps']:
                    best = decoded
                    break
                if pts > stamp + 0.51 / self.info['fps']:
                    break
            if best is None:
                raise ValueError(f'无法按时间戳定位 {stamp:.4f}s，源视频可能缺帧')
            image = best.to_ndarray(format='rgb24')
        if rgb:
            return image
        ok, encoded = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            raise ValueError('JPEG 编码失败')
        return encoded.tobytes()

    def close(self):
        with self.lock:
            for container in self.video_cache.values():
                container.close()
            self.video_cache.clear()


class Store:
    def __init__(self, base, config):
        self.base = Path(base)
        self.config = config
        self.lock = threading.RLock()
        self.datasets = OrderedDict()

    def allowed(self, path):
        path = Path(path).expanduser()
        if not path.is_absolute():
            path = self.base / path
        path = path.resolve()
        allowed = [(self.base / root).resolve() for root in self.config['browse_roots']]
        if not any(path.is_relative_to(root) for root in allowed):
            raise ValueError('路径不在 config.json 的 browse_roots 内')
        return path

    def load(self, path):
        path = self.allowed(path)
        identity = hashlib.sha256(str(path).encode()).hexdigest()[:16]
        with self.lock:
            if identity not in self.datasets:
                self.datasets[identity] = Dataset(path)
            self.datasets.move_to_end(identity)
            while len(self.datasets) > 4:
                _, old = self.datasets.popitem(last=False)
                old.close()
            return self.datasets[identity]

    def get(self, identity):
        with self.lock:
            if identity not in self.datasets:
                raise ValueError('数据集尚未加载或已从缓存移除，请重新打开路径')
            self.datasets.move_to_end(identity)
            return self.datasets[identity]

    def invalidate(self, path):
        identity = hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()[:16]
        with self.lock:
            old = self.datasets.pop(identity, None)
            if old is not None:
                old.close()

    def prepare_append_annotation(self, path):
        """Snapshot a valid annotation before our controlled append transaction."""
        identity = hashlib.sha256(str(Path(path).resolve()).encode()).hexdigest()[:16]
        annotation_path = self.base/'data/annotations'/(identity+'.json')
        with self.lock:
            if not annotation_path.exists():
                return None
            self.invalidate(path)
            document = self.annotation(self.load(path))
            if document['stale']:
                raise ValueError('已有标注的源指纹过期，请先处理旧标注再追加采集')
            document.pop('stale', None)
            return document

    def finish_append_annotation(self, path, document):
        """Existing episode indices/frames remain unchanged by LeRobot resume."""
        with self.lock:
            self.invalidate(path)
            if document is None:
                return
            dataset = self.load(path)
            annotation_path = self.base/'data/annotations'/(dataset.id+'.json')
            if json.loads(annotation_path.read_text()) != document:
                raise ValueError('采集期间标注文件发生变化，已保留原文件；请手工核查指纹')
            atomic_json(annotation_path.with_suffix('.pre-append.json'), document)
            document = {**document, 'source_fingerprint':dataset.fingerprint,
                        'revision':document['revision']+1}
            atomic_json(annotation_path, document)

    def discover(self):
        found = []
        seen = set()
        for root in self.config['dataset_roots']:
            path = self.allowed(root)
            candidates = [path] if (path / 'meta/info.json').exists() else sorted(path.glob('*/'))
            for candidate in candidates:
                if candidate.name.startswith('.') or candidate.is_symlink():
                    continue
                canonical = candidate.resolve()
                if canonical in seen:
                    continue
                if (candidate / 'meta/info.json').is_file():
                    try:
                        info = json.loads((candidate / 'meta/info.json').read_text())
                        found.append({'root': str(candidate), 'name': candidate.name,
                                      'episodes': info['total_episodes'], 'frames': info['total_frames']})
                        seen.add(canonical)
                    except (ValueError, KeyError, OSError):
                        continue
        return found

    def annotation(self, dataset):
        path = self.base / 'data/annotations' / (dataset.id + '.json')
        if path.exists():
            result = json.loads(path.read_text())
            result['stale'] = result['source_fingerprint'] != dataset.fingerprint
            return result
        return {'version': 2, 'source_root': str(dataset.root), 'source_fingerprint': dataset.fingerprint,
                'episodes': {}, 'revision': 0, 'stale': False}

    def annotate(self, dataset, body):
        with self.lock:
            document = self.annotation(dataset)
            if document['stale']:
                raise ValueError('源数据已改变，标注指纹过期；请先备份并迁移旧标注')
            if int(body.get('revision', -1)) != document['revision']:
                raise ValueError('标注已被其他页面修改，请重新加载后再保存')
            eid = int(body['episode'])
            rows, _ = dataset.episode(eid)
            previous = document['episodes'].get(str(eid),{})
            entry = validate_entry({**previous,**body},len(rows),dataset.cameras)
            entry['updated_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            document['version'] = 2
            document['episodes'][str(eid)] = entry
            document['revision'] += 1
            document.pop('stale', None)
            atomic_json(self.base / 'data/annotations' / (dataset.id+'.json'), document)
            return document
