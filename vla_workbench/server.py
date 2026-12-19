#!/usr/bin/env python3
"""Local-only SO101 collection / review service. No cloud access or auto-connect."""
import argparse
import contextlib
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener

BASE = Path(__file__).resolve().parent
if os.environ.get('LEROBOT_SRC'):
    sys.path.insert(0, os.environ['LEROBOT_SRC'])

import cv2
import numpy as np

from data_store import Dataset, Store, atomic_json
from devices import Cameras, Engine, SPEED_PROFILES, camera_usb_path
from kinematics import JOINTS, Kinematics, calibration_fingerprint, reference_mapping
from recording import export_review
from exporting import export_plan
from inference_review import episode_signals, live_snapshot
from inference_manager import InferenceManager
from leader_calibration import LeaderCalibration


def clean_name(name):
    name = str(name)
    if not re.fullmatch(r'[a-zA-Z0-9_\-]{1,80}', name):
        raise ValueError('名称仅使用字母、数字、下划线或短横线，长度 1–80')
    return name


class Application:
    def __init__(self, config):
        # Older saved settings had no FOURCC. Normalize before constructing
        # cameras, so a legacy config cannot silently restore YUYV each restart.
        for camera in config['cameras']:
            camera.setdefault('fourcc','MJPG')
            camera.setdefault('dynamic_fps',False)
            if not camera.get('device_path'):
                camera['device_path'] = camera_usb_path(camera['index'])
            elif Path(camera['device_path']).exists():
                match=re.fullmatch(r'video(\d+)',Path(camera['device_path']).resolve().name)
                if match:camera['index']=int(match.group(1))
        self.config = config
        self.store = Store(BASE, config)
        self.token = secrets.token_urlsafe(32)
        self.config_path = BASE / 'config.json'
        self.jobs = {}
        self.job_lock = threading.Lock()
        self.kin_error = ''
        self.calibration_capture = None
        self.record_annotation = None
        try:
            self.kin = Kinematics(config['kinematics'], BASE) if config['kinematics'].get('enabled', True) else None
        except Exception as exc:
            self.kin = None
            self.kin_error = str(exc)
        self.engine = Engine(config, self.kin)
        self.engine.recorder.on_stop = self._finalize_record_annotation
        self.inference_manager = InferenceManager(BASE,self.store,self.engine)
        self.leader_calibration = LeaderCalibration(BASE)

    def _finalize_record_annotation(self, report):
        try:
            self.store.finish_append_annotation(report['root'], self.record_annotation)
        finally:
            self.record_annotation = None

    def post(self, path, body):
        # Keep device mutations atomic with rollout release/launch: a separate
        # request must not reopen the camera after release but before launch.
        with self.inference_manager.lock:
            return self._post(path, body)

    def _post(self, path, body):
        engine = self.engine
        if self.leader_calibration.active() and path in ('/api/connect','/api/disconnect','/api/arm','/api/mode','/api/settings','/api/record/start','/api/inference/start'):
            raise ValueError('主臂标定正在进行，请先完成或取消标定')
        if path == '/api/leader-calibration/start':
            with engine.lock:
                if engine.robot or engine.adapter or engine.recorder.writer is not None or self.inference_manager.active():
                    raise ValueError('请先保存录制、停止推理，并在设备设置中断开机械臂，再开始主臂标定')
                engine.halt()
                return self.leader_calibration.start(self.config['leader'])
        elif path == '/api/leader-calibration/answer':
            return self.leader_calibration.answer(body.get('action'))
        elif path == '/api/leader-calibration/stop':
            self.leader_calibration.close()
            return self.leader_calibration.status()
        if self.inference_manager.active() and path in ('/api/connect','/api/disconnect','/api/arm','/api/mode','/api/settings','/api/speed','/api/record/start','/api/cameras','/api/kinematics/capture','/api/kinematics/save'):
            raise ValueError('推理进程正在独占机械臂和相机；请先停止推理并等待保存')
        if path == '/api/inference/start':
            return self.inference_manager.start(body)
        elif path == '/api/inference/stop':
            return self.inference_manager.stop()
        elif path == '/api/inference/trash':
            root = self.store.allowed(body['root'])
            with self.job_lock:
                if any(j['status']=='running' and j.get('source_root')==str(root) for j in self.jobs.values()):
                    raise ValueError('该来源有正在运行的导出任务，请等待完成')
            return self.inference_manager.trash(str(root))
        elif path == '/api/inference/restore':
            return self.inference_manager.restore(body['id'])
        elif path == '/api/connect':
            engine.connect(body['source'])
        elif path == '/api/disconnect':
            engine.disconnect()
        elif path == '/api/mode':
            engine.set_mode(body['mode'])
        elif path == '/api/arm':
            if not re.fullmatch(r'[a-zA-Z0-9-]{8,80}', str(body.get('client', ''))):
                raise ValueError('无效客户端 ID')
            engine.arm(body['client'])
        elif path == '/api/stop':
            if self.inference_manager.active():
                self.inference_manager.stop()
            engine.halt()
        elif path == '/api/heartbeat':
            engine.beat(body.get('client'), body.get('lease'))
        elif path == '/api/speed':
            import copy
            profile = body.get('profile')
            updates = {}
            kin_updates = {}
            if profile == 'custom':
                import math
                fields = {
                    'max_joint_speed':(1,180,40), 'joint_step':(.1,5,2),
                    'mouse_sensitivity':(.01,.5,.12),
                    'tcp_step_mm':(.1,5,2), 'rotation_step_deg':(.1,3,1)}
                for name,(low,high,default) in fields.items():
                    try:
                        value = float(body.get(name,default))
                    except (TypeError,ValueError):
                        raise ValueError(f'{name} 必须是数值') from None
                    if isinstance(body.get(name),bool) or not math.isfinite(value) or not low <= value <= high:
                        raise ValueError(f'{name} 范围为 {low}–{high}')
                    (kin_updates if name in ('tcp_step_mm','rotation_step_deg') else updates)[name] = value
                speed = updates['max_joint_speed']
                updates.update(relative_target_limit=min(8.0,max(2.0,speed/8)),
                               target_lead=min(12.0,max(5.0,speed/5)),
                               input_repeat_ms=max(25, min(200, round(1000*updates['joint_step']/speed))))
            elif profile in SPEED_PROFILES:
                updates = dict(SPEED_PROFILES[profile])
            else:
                raise ValueError('速度档位应为 precision、normal、fast、high 或 custom')
            with engine.lock:
                if engine.recorder.writer is not None:
                    raise ValueError('请先结束录制再切换速度档位')
                engine.halt()
                settings = copy.deepcopy(self.config)
                settings['robot'].update(updates,speed_profile=profile)
                settings['kinematics'].update(kin_updates)
                atomic_json(self.config_path,settings)
                self.config = engine.config = self.store.config = settings
                if engine.robot:
                    engine.robot.config.max_relative_target = float(settings['robot']['relative_target_limit'])
            return {'config':settings,'state':engine.snapshot()}
        elif path == '/api/jog':
            engine.jog(body)
        elif path == '/api/tcp/target':
            engine.tcp_target(body)
        elif path == '/api/kinematics/capture':
            with engine.lock:
                if engine.source != 'hardware' or engine.robot is None or self.kin is None:
                    raise ValueError('请先连接真机并保持关节步进模式')
                if engine.error:
                    raise ValueError('先解决设备错误再读取参考姿态：'+engine.error)
                if engine.recorder.writer is not None or engine.mode != 'joints':
                    raise ValueError('结束录制并切到关节步进后再校验')
                engine.halt()
                capture = {'token':secrets.token_hex(16), 'q':engine.q.tolist(),
                    'robot_id':self.config['robot']['id'], 'model_hash':self.kin.model_hash,
                    'site':self.kin.config['site'],
                    'calibration_fingerprint':calibration_fingerprint(engine.robot),
                    'captured_monotonic':time.monotonic()}
                self.calibration_capture = capture
                return {k:v for k,v in capture.items() if k != 'captured_monotonic'}
        elif path == '/api/kinematics/save':
            import copy
            with engine.lock:
                capture = self.calibration_capture
                if not capture or not secrets.compare_digest(str(body.get('capture_token','')),capture['token']):
                    raise ValueError('请先读取当前参考姿态')
                if time.monotonic()-capture['captured_monotonic'] > 300:
                    raise ValueError('参考姿态已过期，请重新读取')
                if engine.robot is None or engine.source != 'hardware' or engine.armed or engine.recorder.writer is not None:
                    raise ValueError('请保持真机已连接、停止控制并结束录制')
                if engine.error:
                    raise ValueError('先解决设备错误再保存：'+engine.error)
                if engine.mode != 'joints':
                    raise ValueError('校验时需要关节步进模式')
                if (capture['robot_id'] != self.config['robot']['id']
                    or capture['calibration_fingerprint'] != calibration_fingerprint(engine.robot)
                    or capture['model_hash'] != self.kin.model_hash):
                    raise ValueError('设备、舵机标定或模型已改变，请重新读取参考姿态')
                if np.max(np.abs(engine.q[:5]-np.asarray(capture['q'][:5]))) > .5:
                    raise ValueError('读取后关节位置发生变化，请重新读取')
                checks = body.get('checks',{})
                if not all(checks.get(key) is True for key in ('pose','directions','tcp')):
                    raise ValueError('请确认参考姿态、每个关节的正方向和 TCP 参考点')
                settings = copy.deepcopy(self.config)
                kin_config = reference_mapping(settings['kinematics'],capture['q'][:5],body['signs'])
                profile = {k:v for k,v in capture.items() if k not in ('token','captured_monotonic')}
                profile.update(method='manual-zero-reference', model_reference_deg=[0]*5,
                    joint_signs=kin_config['joint_signs'],joint_offsets_deg=kin_config['joint_offsets_deg'],
                    verified_at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                    precision='人工姿态对齐；未经外部测量，TCP 为模型估算', checks=checks)
                kin_config['verification'] = profile
                settings['kinematics'] = kin_config
                kin = Kinematics(kin_config, BASE)
                atomic_json(BASE/'data/calibration'/(time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(3)+'.json'),kin_config)
                atomic_json(self.config_path,settings)
                self.config = engine.config = self.store.config = settings
                self.kin = engine.kin = kin
                engine.halt()
                self.calibration_capture = None
                return {'config':settings,'state':engine.snapshot()}
        elif path == '/api/settings':
            with engine.lock:
                if engine.robot or engine.recorder.writer is not None:
                    raise ValueError('保存设备设置前请断开真机、结束录制')
                import copy
                settings = copy.deepcopy(self.config)
                for kind in ('robot', 'leader'):
                    for field in ('port', 'id'):
                        value = str(body[kind][field]).strip()
                        if not value or len(value) > 200:
                            raise ValueError('串口及标定 ID 不能为空或过长')
                        if field == 'port' and not value.startswith('/dev/'):
                            raise ValueError('Linux 串口路径应以 /dev/ 开头')
                        if field == 'id' and not re.fullmatch(r'[a-zA-Z0-9_-]+', value):
                            raise ValueError('标定 ID 只允许字母、数字、下划线、短横线')
                        settings[kind][field] = value
                cameras = body['cameras']
                if len(cameras) != 2:
                    raise ValueError('当前预留 global / wrist 两路相机')
                for i, name in enumerate(('global', 'wrist')):
                    index = int(cameras[i]['index'])
                    if not 0 <= index <= 99:
                        raise ValueError('相机编号需在 0–99 之间')
                    fourcc = cameras[i].get('fourcc',settings['cameras'][i].get('fourcc','MJPG'))
                    if fourcc not in ('MJPG','YUYV',None):
                        raise ValueError('相机视频格式应为 MJPG、YUYV 或自动')
                    previous=settings['cameras'][i]
                    if index != previous['index'] or not previous.get('device_path') or not Path(previous['device_path']).exists():
                        previous['device_path']=camera_usb_path(index)
                    previous.update(name=name, index=index, enabled=bool(cameras[i]['enabled']),fourcc=fourcc)
                engine.halt()
                engine.cameras.close()
                atomic_json(self.config_path, settings)
                self.config = engine.config = self.store.config = settings
                engine.cameras = Cameras(settings['cameras'])
            return settings
        elif path == '/api/cameras':
            if engine.recorder.writer is not None:
                raise ValueError('录制中不可切换相机')
            if body.get('enabled'):
                engine.cameras.start()
            else:
                engine.cameras.close()
        elif path == '/api/record/start':
            name = clean_name(body.get('name') or time.strftime('session_%Y%m%d_%H%M%S'))
            with engine.lock:
                engine.halt()
                images = dict(engine.latest_images)
                if engine.source == 'hardware':
                    required = {camera['name'] for camera in self.config['cameras'] if camera['enabled']}
                    if not required or not required.issubset(images):
                        raise ValueError('请先打开所有启用的真实相机并确认图像，再开始录制')
                root = BASE / 'data/raw' / name
                if root.resolve().parent != (BASE/'data/raw').resolve() or root.is_symlink():
                    raise ValueError('采集目录不可使用指向其他路径的符号链接')
                annotation = self.store.prepare_append_annotation(root)
                engine.recorder.start(root, self.config['robot']['fps'], body.get('task', ''), images, engine.source)
                self.record_annotation = annotation
                self.store.invalidate(root)
            return {'root': str(root), 'name': name, 'state': engine.snapshot()}
        elif path == '/api/record/stop':
            with engine.lock:
                engine.halt()
                report = engine.recorder.stop(discard=bool(body.get('discard', False)))
            return report
        elif path == '/api/datasets/load':
            source = self.store.allowed(body['root'])
            if engine.recorder.writer is not None and engine.recorder.root.resolve() == source:
                raise ValueError('该数据集正在采集，请保存结束后再加载审核')
            if self.inference_manager.active() and Path(self.inference_manager.run['root']).resolve() == source:
                raise ValueError('推理仍在运行或保存，请使用在线监看，完成后再离线回放')
            dataset = self.store.load(body['root'])
            return {'dataset': dataset.summary(), 'annotation': self.store.annotation(dataset)}
        elif path == '/api/annotations':
            return self.store.annotate(self.store.get(body['dataset']), body)
        elif path == '/api/export/preview':
            dataset = self.store.get(body['dataset'])
            return export_plan(dataset,self.store.annotation(dataset),body.get('options'))
        elif path == '/api/export':
            dataset = self.store.get(body['dataset'])
            document = self.store.annotation(dataset)
            if document.get('stale'):
                raise ValueError('标注已过期')
            if not any(e['status'] == 'accepted' for e in document['episodes'].values()):
                raise ValueError('请至少审核通过一条 episode')
            options = body.get('options')
            plan = export_plan(dataset,document,options)
            if body.get('plan_hash') and body['plan_hash'] != plan['plan_hash']:
                raise ValueError('导出预览已过期，请重新预览')
            output = BASE / 'data/clean' / clean_name(body['name'])
            if output.exists():
                raise ValueError('输出目录已存在，拒绝覆盖')
            with self.job_lock:
                if any(j['status'] == 'running' for j in self.jobs.values()):
                    raise ValueError('已有导出任务正在运行')
                job_id = secrets.token_hex(8)
                self.jobs[job_id] = {'id': job_id, 'status': 'running', 'done': 0, 'total': 0, 'root': str(output), 'source_root': str(dataset.root)}
            def export():
                source = None
                try:
                    source = Dataset(dataset.root)
                    def progress(**values):
                        with self.job_lock:
                            self.jobs[job_id].update(values)
                    result = export_review(source, document, output, progress, options, plan['plan_hash'])
                    with self.job_lock:
                        self.jobs[job_id].update(status='succeeded', result=result)
                except Exception as exc:
                    with self.job_lock:
                        self.jobs[job_id].update(status='failed', error=str(exc))
                finally:
                    if source:
                        source.close()
            threading.Thread(target=export, daemon=True).start()
            return {'job': job_id}
        else:
            raise ValueError('未知 API')
        return engine.snapshot()

    def episode(self, params):
        dataset = self.store.get(params['dataset'])
        eid = int(params['episode'])
        rows, warnings = dataset.episode(eid)
        if len(rows) > 25000:
            raise ValueError('单条超过 25,000 帧，暂不载入浏览器，请先分段')
        q = [row['observation.state'] for row in rows]
        tcp = [self.kin.telemetry(row) for row in q] if self.kin and all(len(row) == 6 for row in q) else []
        signals = episode_signals(dataset,rows)
        if params.get('view') == 'inference' and self.kin and len(signals['units']) == 6 and all(u == 'degree' for u in signals['units'][:5]):
            for key in ('policy','command','reference'):
                signals[key+'_tcp'] = [self.kin.telemetry(q) if q is not None and len(q) == 6 else None for q in signals[key]] if signals[key] else None
        return {'id': eid, 'length': len(rows), 'fps': dataset.info['fps'], 'warnings': warnings,
            'q': q, 'action': [row['action'] for row in rows], 'tcp': tcp,
            'timestamps': [row['timestamp'] for row in rows],
            'joint_names': dataset.info['features']['observation.state'].get('names'),
            'inference': signals}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    @property
    def app(self):
        return self.server.application

    def send(self, data, status=200, content_type='application/json; charset=utf-8'):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        host = self.headers.get('Host', '')
        return host in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

    def do_GET(self):
        if not self.valid_host():
            self.send({'error': '仅接受 localhost 请求'}, 403)
            return
        url = urlsplit(self.path)
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == '/api/bootstrap':
                self.send({'token': self.app.token, 'config': self.app.config,
                    'datasets': self.app.store.discover(), 'kinematics_error': self.app.kin_error,
                    'joint_names': JOINTS})
            elif url.path == '/api/state':
                self.send(self.app.engine.snapshot())
            elif url.path == '/api/cameras/status':
                self.send(self.app.engine.cameras.preview_status())
            elif url.path == '/api/leader-calibration':
                self.send(self.app.leader_calibration.status())
            elif url.path == '/api/datasets':
                self.send(self.app.store.discover())
            elif url.path == '/api/record/datasets':
                found = []
                for root in sorted((BASE/'data/raw').glob('*/')):
                    if root.is_symlink() or root.name.startswith('.'):
                        continue
                    try:
                        session = json.loads((root/'workbench_session.json').read_text())
                        info = json.loads((root/'meta/info.json').read_text())
                        if session.get('session_kind') == 'teleoperation':
                            found.append({'name':root.name, 'episodes':info['total_episodes'], 'source':session['source']})
                    except (OSError, ValueError, KeyError):
                        continue
                self.send(found)
            elif url.path == '/api/episode':
                self.send(self.app.episode(params))
            elif url.path == '/api/kinematics/reference':
                if self.app.kin is None:
                    raise ValueError('模型不可用：'+self.app.kin_error)
                self.send(self.app.kin.reference())
            elif url.path == '/api/inference/models':
                self.send(self.app.inference_manager.models())
            elif url.path == '/api/inference/status':
                self.send(self.app.inference_manager.snapshot())
            elif url.path == '/api/inference/live':
                root = self.app.store.allowed(params['root'])
                self.send(live_snapshot(root))
            elif url.path == '/api/inference/image':
                root = self.app.store.allowed(params['root'])
                value = live_snapshot(root)
                camera = next((c for c in value.get('cameras',[]) if c['key'] == params.get('camera')),None)
                if not camera or not re.fullmatch(r'[a-f0-9]{16}\.jpg',camera['file']):
                    raise ValueError('推理相机帧不存在')
                image_path = (root/'workbench_live'/camera['file']).resolve()
                if not image_path.is_relative_to(root):
                    raise ValueError('推理图像路径超出源目录')
                self.send(image_path.read_bytes(),content_type='image/jpeg')
            elif url.path == '/api/image':
                if params.get('dataset'):
                    image = self.app.store.get(params['dataset']).image(int(params['episode']), int(params['frame']), params['camera'])
                else:
                    engine = self.app.engine
                    name = params.get('camera','global')
                    image = engine.cameras.snapshot().get(name)
                    # Preview never waits on leader/follower serial I/O. Demo
                    # images are atomically published by replacing the dict.
                    if image is None and engine.source == 'demo' and not engine.cameras.threads:
                        image = engine.latest_images.get(name)
                    if image is None:
                        raise ValueError('暂无相机帧')
                    ok, buffer = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if not ok:
                        raise ValueError('图像编码失败')
                    image = buffer.tobytes()
                self.send(image, content_type='image/jpeg')
            elif url.path == '/api/jobs':
                with self.app.job_lock:
                    self.send(list(self.app.jobs.values()))
            elif url.path == '/api/manifest':
                dataset = self.app.store.get(params['dataset'])
                self.send(self.app.store.annotation(dataset))
            else:
                routes = {'/': ('index.html', 'text/html; charset=utf-8'),
                          '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
                          '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                          '/model_view.js': ('model_view.js', 'text/javascript; charset=utf-8'),
                          '/review.js': ('review.js', 'text/javascript; charset=utf-8'),
                          '/inference.js': ('inference.js', 'text/javascript; charset=utf-8'),
                          '/style.css': ('style.css', 'text/css; charset=utf-8')}
                if url.path not in routes:
                    self.send({'error': 'Not found'}, 404)
                    return
                name, content_type = routes[url.path]
                self.send((BASE / 'static' / name).read_bytes(), content_type=content_type)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, KeyError, OSError, IndexError) as exc:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.send({'error': str(exc)}, 400)
        except Exception as exc:
            self.log_error('%s', exc)
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.send({'error': str(exc)}, 500)

    def do_POST(self):
        if not self.valid_host():
            self.send({'error': 'Invalid host'}, 403)
            return
        origin = self.headers.get('Origin')
        expected = {'http://'+self.headers.get('Host', '')}
        if (origin and origin not in expected) or not secrets.compare_digest(self.headers.get('X-Workbench-Token', ''), self.app.token):
            self.send({'error': '请求令牌或来源无效，请刷新本地页面'}, 403)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            limit = 2_000_000 if urlsplit(self.path).path == '/api/annotations' else 65536
            if not 0 < length <= limit:
                self.close_connection = True
                raise ValueError(f'请求大小无效，上限 {limit} 字节')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('JSON 请求必须为对象')
            result = self.app.post(urlsplit(self.path).path, body)
            self.send(result)
        except (ValueError, KeyError, OSError, TypeError) as exc:
            self.send({'error': str(exc)}, 400)
        except Exception as exc:
            self.log_error('%s', exc)
            self.send({'error': str(exc)}, 500)

    def log_message(self, fmt, *args):
        if '/api/state' not in str(args) and '/api/image' not in str(args) and '/api/heartbeat' not in str(args):
            super().log_message(fmt, *args)


def running_workbench_url(host, port):
    url = f'http://{host}:{port}'
    try:
        with build_opener(ProxyHandler({})).open(url+'/api/bootstrap',timeout=2) as response:
            body = json.load(response)
        if (isinstance(body.get('token'),str)
            and all(key in body.get('config',{}) for key in ('robot','cameras','kinematics'))):
            return url
    except Exception:
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(BASE/'config.json'))
    parser.add_argument('--port', type=int)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    if config['host'] != '127.0.0.1':
        parser.error('机械臂服务仅绑定 127.0.0.1；不对局域网/公网开放控制接口')
    port = args.port or config['port']
    try:
        server = ThreadingHTTPServer((config['host'],port), Handler)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        url = running_workbench_url(config['host'],port)
        if url:
            print(f'工作台已在运行：{url}/',flush=True)
            print('请直接打开以上地址，无需重复启动；刷新页面即可加载更新后的前端。',flush=True)
            return
        parser.exit(2,f'端口 {port} 已被其他服务占用；请确认占用进程，或使用 --port 指定空闲端口。\n')
    try:
        application = Application(config)
    except BaseException:
        server.server_close()
        raise
    application.config_path = Path(args.config).resolve()
    server.application = application
    server.daemon_threads = True
    print(f'VLA Workbench → http://127.0.0.1:{server.server_port}', flush=True)
    print('默认演示模式；不会自动连接或移动真机。Ctrl+C 关闭。', flush=True)
    try:
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        application.leader_calibration.close()
        application.inference_manager.close()
        application.engine.close()
        for dataset in application.store.datasets.values():
            dataset.close()


if __name__ == '__main__':
    main()
