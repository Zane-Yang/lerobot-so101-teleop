"""One hardware owner, bounded jogs, watchdog, camera workers and input adapters."""
import contextlib
import logging
import threading
import time
import secrets
import subprocess
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from kinematics import JOINTS, calibration_fingerprint
from recording import Recorder

logger = logging.getLogger(__name__)


def camera_device(camera):
    """Pin camera identity to its USB port rather than a volatile video number."""
    return camera.get('device_path') or camera['index']


def camera_usb_path(index):
    device = Path(f'/dev/video{index}')
    if device.exists():
        for link in sorted(Path('/dev/v4l/by-path').glob('*-video-index0')):
            if link.resolve() == device.resolve():
                return str(link)
    return None

SPEED_PROFILES = {
    'precision': {'max_joint_speed':20.0,'relative_target_limit':2.0,'target_lead':5.0,'input_repeat_ms':180},
    'normal': {'max_joint_speed':40.0,'relative_target_limit':5.0,'target_lead':8.0,'input_repeat_ms':70},
    'fast': {'max_joint_speed':60.0,'relative_target_limit':8.0,'target_lead':12.0,'input_repeat_ms':50},
    'high': {'max_joint_speed':180.0,'relative_target_limit':8.0,'target_lead':12.0,'input_repeat_ms':25},
}


def follower_config(config):
    from lerobot.robots.so_follower.config_so_follower import SOFollowerRobotConfig
    # Dataclass construction does not coerce int -> float. LeRobot's
    # ensure_safe_goal_position explicitly requires float or a joint dictionary.
    return SOFollowerRobotConfig(port=config['port'], id=config['id'], cameras={},
                                 use_degrees=True, max_relative_target=float(config.get('relative_target_limit',2.0)))


class Cameras:
    def __init__(self, config):
        self.config = config
        self.lock = threading.Lock()
        self.images = {}
        self.frame_fps = {}
        self.capture_info = {}
        self.errors = {}
        self.stop = threading.Event()
        self.threads = []

    def start(self):
        if self.threads:
            if self.stop.is_set():
                raise ValueError('相机仍在释放中，请稍后重试；若持续无响应，请重启服务')
            return
        self.stop.clear()
        for camera in self.config:
            if camera['enabled']:
                thread = threading.Thread(target=self._read, args=(camera,), daemon=True)
                self.threads.append(thread)
                thread.start()

    def _read(self, camera):
        name = camera['name']
        device = camera_device(camera)
        cap = cv2.VideoCapture(device)
        try:
            fourcc = camera.get('fourcc')
            if fourcc:
                if not isinstance(fourcc,str) or len(fourcc)!=4:
                    raise ValueError('相机 fourcc 必须为四字符格式')
                if not cap.set(cv2.CAP_PROP_FOURCC,cv2.VideoWriter_fourcc(*fourcc)):
                    raise ValueError(f'相机拒绝视频格式 {fourcc}，请检查支持的格式')
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, camera['width'])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, camera['height'])
            cap.set(cv2.CAP_PROP_FPS, camera['fps'])
            if not cap.isOpened():
                raise ValueError('无法打开相机，检查编号及占用')
            code = int(cap.get(cv2.CAP_PROP_FOURCC))
            actual_format = ''.join(chr((code >> (8*i)) & 255) for i in range(4)).strip('\x00')
            if fourcc and actual_format != fourcc:
                raise ValueError(f'相机未采用请求的 {fourcc}，实际为 {actual_format}')
            rate_control = {}
            if camera.get('dynamic_fps') is False:
                # OpenCV's FPS property does not control UVC auto-exposure's
                # permission to slow down the stream. Apply after negotiation.
                try:
                    result = subprocess.run(['v4l2-ctl','-d',str(device) if isinstance(device,str) else f'/dev/video{device}',
                        '--set-ctrl=exposure_dynamic_framerate=0'],
                        capture_output=True,text=True,timeout=2)
                    if result.returncode == 0:
                        rate_control['dynamic_fps'] = False
                    else:
                        rate_control['rate_control_warning'] = '相机未接受关闭自动降帧：'+result.stderr.strip()[:180]
                except (OSError, subprocess.TimeoutExpired) as exc:
                    rate_control['rate_control_warning'] = '无法设置自动降帧：'+str(exc)[:180]
            with self.lock:
                self.capture_info[name] = {
                    **rate_control,
                    'device': device,
                    'format': actual_format,
                    'reported_fps': round(cap.get(cv2.CAP_PROP_FPS), 1),
                    'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                    'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                    'requested_fps': camera['fps']}
                self.capture_info[name]['requested_format'] = fourcc or 'auto'
            stamps = deque()
            failures = 0
            while not self.stop.is_set():
                read_start = time.monotonic()
                ok, image = cap.read()
                read_ms = (time.monotonic()-read_start)*1000
                if not ok:
                    failures += 1
                    with self.lock:
                        self.errors[name] = f'相机读取失败，重试 {failures}/10'
                    if failures >= 10:
                        raise ValueError('相机连续读取失败，请关闭并重开相机，检查 USB 连接与占用')
                    self.stop.wait(.05)
                    continue
                failures = 0
                # Conversion must not hold the shared camera lock: one slow
                # worker must not block the other camera or engine snapshots.
                image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
                now = time.monotonic()
                stamps.append(now)
                while len(stamps)>2 and stamps[1]<now-2:
                    stamps.popleft()
                with self.lock:
                    if len(stamps)>1:
                        self.frame_fps[name] = (len(stamps)-1)/max(stamps[-1]-stamps[0],1e-6)
                    self.capture_info[name]['read_ms'] = round(read_ms,1)
                    self.images[name] = (now, image)
                    self.errors.pop(name, None)
                self.stop.wait(0.002)
        except Exception as exc:
            with self.lock:
                self.errors[name] = str(exc)
        finally:
            cap.release()

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            return {name: image for name, (stamp, image) in self.images.items() if now-stamp < 0.5}

    def close(self):
        self.stop.set()
        deadline = time.monotonic() + 5
        for thread in self.threads:
            thread.join(timeout=max(0, deadline-time.monotonic()))
        # A blocked read still owns the device. Keep handles and stop event so
        # start cannot revive the worker or create duplicate camera readers.
        self.threads = [thread for thread in self.threads if thread.is_alive()]
        if self.threads:
            raise ValueError('相机读取线程未退出，设备尚未释放；请稍后重试，必要时重启服务')
        self.threads.clear()
        with self.lock:
            self.images.clear()
            self.frame_fps.clear()
            self.capture_info.clear()

    def status(self):
        with self.lock:
            now = time.monotonic()
            return {name:{**self.capture_info.get(name,{}),'age_ms':round((now-stamp)*1000), 'fps':round(self.frame_fps.get(name,0),1)}
                    for name,(stamp,_) in self.images.items()}

    def preview_status(self):
        """Camera-only status; never acquire the serial/control owner lock."""
        with self.lock:
            errors = dict(self.errors)
        return {'cameras':list(self.snapshot()), 'camera_status':self.status(),
                'camera_errors':errors, 'cameras_active':bool(self.threads),
                'capture_revision':'mjpeg-settings-v2'}


class LeaderAdapter:
    """Extension seam: other adapters implement read(observation) + close()."""
    def __init__(self, config):
        from lerobot.teleoperators.so_leader.config_so_leader import SOLeaderTeleopConfig
        from lerobot.teleoperators.so_leader.so_leader import SOLeader
        self.leader = SOLeader(SOLeaderTeleopConfig(port=config['port'], id=config['id'], use_degrees=True))
        if not self.leader.calibration:
            raise ValueError('主臂没有已保存标定，请先通过 CLI 标定主臂')
        try:
            self.leader.connect(calibrate=False)
            if not self.leader.is_calibrated:
                raise ValueError('主臂标定与舵机不一致，请通过 CLI 核对')
        except Exception:
            with contextlib.suppress(Exception):
                self.leader.disconnect()
            raise

    def read(self, observation):
        action = self.leader.get_action()
        return np.array([action[j+'.pos'] for j in JOINTS])

    def close(self):
        self.leader.disconnect()


class Engine:
    def __init__(self, config, kinematics):
        self.config = config
        self.kin = kinematics
        self.lock = threading.RLock()
        self.q = np.array([0., -15., 30., 15., 0., 40.])
        self.target = self.q.copy()
        self.commanded = self.q.copy()
        self.jog_directions = np.zeros(6,dtype=int)
        self.calibrated_limits = None
        self.robot = self.adapter = None
        self.mode, self.source = 'joints', 'demo'
        self.armed, self.owner = False, None
        self.lease = None
        self.heartbeat = 0
        self.last_seq = -1
        self.error, self.ik_result = '', None
        self.cameras = Cameras(config['cameras'])
        self.recorder = Recorder()
        self.tick_fps = 0
        self.latest_images = {}
        self.image_sources = {}
        self.closing = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def limits(self):
        if self.source == 'hardware' and self.calibrated_limits is not None:
            return self.calibrated_limits
        if self.kin:
            lo = (np.rad2deg(self.kin.ranges[:, 0])-self.kin.offsets)/self.kin.signs
            hi = (np.rad2deg(self.kin.ranges[:, 1])-self.kin.offsets)/self.kin.signs
            return np.r_[np.minimum(lo, hi), 0], np.r_[np.maximum(lo, hi), 100]
        return np.array([-100]*5+[0]), np.array([100]*5+[100])

    def connect(self, source):
        if source not in ('demo', 'hardware'):
            raise ValueError('未知设备来源')
        with self.lock:
            if self.recorder.writer is not None:
                raise ValueError('请先结束录制')
            if self.robot:
                raise ValueError('请先断开当前设备')
            if self.adapter:
                self.adapter.close()
                self.adapter = None
            self.armed, self.owner = False, None
            if source == 'hardware':
                from lerobot.robots.so_follower.so_follower import SOFollower
                robot = SOFollower(follower_config(self.config['robot']))
                if not robot.calibration:
                    raise ValueError('未找到标定文件，请先执行 CLI calibrate；网页不会启动交互标定')
                try:
                    robot.connect(calibrate=False)
                    if not robot.is_calibrated:
                        raise ValueError('标定不一致，请先在 CLI 校准')
                    observation = robot.get_observation()
                    self.q = np.array([observation[j+'.pos'] for j in JOINTS])
                    minimum = robot.bus._normalize({cal.id:cal.range_min for cal in robot.calibration.values()})
                    maximum = robot.bus._normalize({cal.id:cal.range_max for cal in robot.calibration.values()})
                    low = np.array([minimum[robot.calibration[j].id] for j in JOINTS])
                    high = np.array([maximum[robot.calibration[j].id] for j in JOINTS])
                    self.calibrated_limits = np.minimum(low,high),np.maximum(low,high)
                except Exception:
                    with contextlib.suppress(Exception):
                        robot.disconnect()
                    raise
                self.robot = robot
            self.source, self.target, self.error = source, self.q.copy(), ''
            self.commanded = self.q.copy()
            # Selecting the default input must not require a leader to be
            # present for camera preview or policy inference. Open it on arm().
            self.mode = 'leader' if source == 'hardware' else 'joints'
            if source == 'hardware':
                self.cameras.start()

    def tcp_verified(self):
        profile = self.config['kinematics'].get('verification')
        if not self.config['kinematics']['hardware_verified'] or not profile or not self.robot or not self.kin:
            return False
        return (profile.get('robot_id') == self.config['robot']['id']
                and profile.get('calibration_fingerprint') == calibration_fingerprint(self.robot)
                and profile.get('model_hash') == self.kin.model_hash
                and profile.get('site') == self.kin.config['site']
                and profile.get('joint_signs') == self.kin.config['joint_signs']
                and profile.get('joint_offsets_deg') == self.kin.config['joint_offsets_deg'])

    def disconnect(self):
        with self.lock:
            self.armed, self.owner = False, None
            if self.recorder.writer is not None:
                raise ValueError('请先保存或丢弃当前录制')
            if self.adapter:
                self.adapter.close()
                self.adapter = None
            if self.robot:
                self.robot.disconnect()
                self.robot = None
            self.source = 'demo'
            self.calibrated_limits = None
            self.target = self.q.copy()
            self.commanded = self.q.copy()
            self.jog_directions[:] = 0

    def set_mode(self, mode):
        if mode not in ('joints', 'tcp', 'view', 'leader'):
            raise ValueError('未知控制模式')
        with self.lock:
            if self.recorder.writer is not None:
                raise ValueError('录制中不可切换输入源')
            self.halt()
            if mode in ('tcp', 'view'):
                if not self.kin:
                    raise ValueError('运动学不可用，请安装 mujoco 并检查模型配置')
                if self.source == 'hardware' and not self.tcp_verified():
                    raise ValueError('真机 TCP 未校验：请切回关节步进，点击“TCP 参考姿态校验”，按图摆位并保存映射后再切换。')
            if self.adapter:
                self.adapter.close()
                self.adapter = None
            if mode == 'leader' and self.source == 'hardware':
                self.adapter = LeaderAdapter(self.config['leader'])
            self.mode = mode

    def halt(self):
        with self.lock:
            self.armed, self.owner = False, None
            self.lease = None
            self.target = self.q.copy()
            self.commanded = self.q.copy()
            self.jog_directions[:] = 0

    def arm(self, owner):
        with self.lock:
            if self.owner and self.owner != owner and time.monotonic()-self.heartbeat < 1:
                raise ValueError('另一页面正在控制设备')
            if self.source == 'hardware' and self.mode in ('tcp', 'view') and not self.tcp_verified():
                raise ValueError('真机 TCP 未校验：请先完成网页中的“TCP 参考姿态校验”。')
            if self.source == 'hardware' and self.mode == 'leader' and self.adapter is None:
                self.adapter = LeaderAdapter(self.config['leader'])
            self.owner, self.armed = owner, True
            self.lease = secrets.token_hex(16)
            self.heartbeat, self.last_seq = time.monotonic(), -1
            self.target, self.error = self.q.copy(), ''
            self.commanded = self.q.copy()
            self.jog_directions[:] = 0

    def beat(self, owner, lease):
        with self.lock:
            if self.owner == owner and self.lease == lease and self.armed:
                self.heartbeat = time.monotonic()

    def jog(self, body):
        with self.lock:
            if not self.armed or body.get('client') != self.owner or body.get('lease') != self.lease:
                raise ValueError('请先启用本页面控制')
            seq = int(body['seq'])
            if seq <= self.last_seq:
                raise ValueError('已丢弃过期控制包')
            self.last_seq = seq
            self.heartbeat = time.monotonic()
            if self.mode == 'leader':
                raise ValueError('主臂模式只监视主臂输入，不接收网页 jog')
            if self.mode == 'joints' or body.get('kind') == 'gripper':
                joint, direction = int(body['joint']), int(body['direction'])
                if not 0 <= joint < 6 or direction not in (-1, 1):
                    raise ValueError('关节/方向无效')
                if self.mode != 'joints' and joint != 5:
                    raise ValueError('当前模式仅允许夹爪关节增量')
                step = self.config['robot']['gripper_step' if joint == 5 else 'joint_step']
                if self.jog_directions[joint] != direction:
                    # Cancel the old direction's pending target immediately.
                    self.target[joint] = self.q[joint]
                    self.commanded[joint] = self.q[joint]
                lead = float(self.config['robot'].get('target_lead',5.0))
                candidate = float(np.clip(self.target[joint]+direction*step, self.q[joint]-lead, self.q[joint]+lead))
                lower, upper = self.limits()
                if self.q[joint] < lower[joint]:
                    if candidate < self.q[joint]:
                        raise ValueError('当前关节低于关节限位，仅允许向范围内小步恢复')
                    candidate = min(candidate, upper[joint])
                elif self.q[joint] > upper[joint]:
                    if candidate > self.q[joint]:
                        raise ValueError('当前关节高于关节限位，仅允许向范围内小步恢复')
                    candidate = max(candidate, lower[joint])
                else:
                    candidate = float(np.clip(candidate, lower[joint], upper[joint]))
                # Do not clamp uncommanded joints to the unverified model pose.
                self.target[joint] = candidate
                self.jog_directions[joint] = direction
            else:
                translation = np.asarray(body.get('translation', [0, 0, 0]), float)
                angular = np.asarray(body.get('angular', [0, 0, 0]), float)
                if translation.shape != (3,) or angular.shape != (3,) or not np.isfinite(np.r_[translation, angular]).all():
                    raise ValueError('TCP 增量必须为有限三维向量')
                target, result = self.kin.jog(self.target, translation, angular, local=self.mode == 'view', joint_limits=self.limits())
                if np.max(np.abs(target[:5]-self.q[:5])) > float(self.config['robot'].get('target_lead',5.0)):
                    raise ValueError('TCP 目标超前实测关节过多，请等待机械臂跟上，或检查负载与舵机跟踪')
                self.target, self.ik_result = target, result

    def tcp_target(self, body):
        from kinematics import axis_rotation, rotation_vector
        with self.lock:
            if not self.armed or body.get('client') != self.owner or body.get('lease') != self.lease or self.mode != 'tcp':
                raise ValueError('请先启用本页面 TCP 控制')
            values = np.asarray(body['pose'], float)
            if values.shape != (6,) or not np.isfinite(values).all():
                raise ValueError('TCP 位姿需要六个有限数值')
            position = values[:3] / 1000
            roll, pitch, yaw = np.deg2rad(values[3:])
            rotation = axis_rotation([0,0,yaw]) @ axis_rotation([0,pitch,0]) @ axis_rotation([roll,0,0])
            current_pos, current_rot = self.kin.pose(self.q)
            if np.linalg.norm(position-current_pos) > .0051 or np.linalg.norm(rotation_vector(rotation @ current_rot.T)) > np.deg2rad(3.1):
                raise ValueError('绝对目标仅接受距当前 TCP ≤5 mm、≤3° 的就近目标；较远位置请分步增量接近')
            self.target, self.ik_result = self.kin.solve(self.q, position, rotation, joint_limits=self.limits())
            self.heartbeat = time.monotonic()

    def demo_image(self):
        image = np.full((480, 640, 3), [19, 27, 38], dtype=np.uint8)
        for x in range(0, 640, 40):
            cv2.line(image, (x, 0), (x, 480), (32, 43, 57), 1)
        for y in range(0, 480, 40):
            cv2.line(image, (0, y), (640, y), (32, 43, 57), 1)
        pts = [(320, 385)]
        angle = -90
        for q, length in zip(self.q[1:4], [100, 92, 62]):
            angle += q
            previous = pts[-1]
            pts.append((int(previous[0]+length*np.cos(np.deg2rad(angle))), int(previous[1]+length*np.sin(np.deg2rad(angle)))))
        for a, b in zip(pts, pts[1:]):
            cv2.line(image, a, b, (224, 174, 74), 18, cv2.LINE_AA)
        for point in pts:
            cv2.circle(image, point, 13, (90, 219, 181), -1, cv2.LINE_AA)
        cv2.putText(image, 'DEMO / NO PHYSICAL CAMERA', (20, 35), cv2.FONT_HERSHEY_SIMPLEX, .6, (91, 220, 180), 1, cv2.LINE_AA)
        return image

    def loop(self):
        last = time.monotonic()
        while not self.closing.is_set():
            began = time.monotonic()
            dt = min(began-last, .1)
            last = began
            with self.lock:
                stage = '读取关节状态'
                try:
                    if self.robot:
                        obs = self.robot.get_observation()
                        self.q = np.array([obs[j+'.pos'] for j in JOINTS])
                    if self.armed and began-self.heartbeat > self.config['robot']['watchdog_seconds']:
                        self.halt()
                        self.error = '控制心跳超时，已停止发送运动目标'
                    action = self.q.copy()
                    if self.armed:
                        if self.adapter:
                            stage = '读取遥操作输入'
                            self.target = self.adapter.read(self.q)
                        elif self.mode == 'leader':
                            # No fabricated leader movement in demonstration mode.
                            self.target = self.q.copy()
                        if not np.isfinite(self.target).all():
                            raise ValueError('输入源输出了非有限目标')
                        if self.mode == 'leader':
                            self.target = np.clip(self.target, *self.limits())
                        step = self.config['robot']['max_joint_speed'] * dt
                        # Integrate from the last commanded target, not measured
                        # feedback. Otherwise each sub-deadband increment is reset
                        # every frame and a real servo can remain stationary forever.
                        action = self.commanded + np.clip(self.target-self.commanded, -step, step)
                        if self.robot:
                            stage = '发送关节目标'
                            command = {j+'.pos': float(value) for i, (j, value) in enumerate(zip(JOINTS, action))
                                       if abs(value-self.q[i]) > 0.05}
                            if command:
                                sent = self.robot.send_action(command)
                                action = np.array([sent.get(j+'.pos', self.q[i]) for i, j in enumerate(JOINTS)])
                        else:
                            self.q = action.copy()
                        self.commanded = action.copy()
                    stage = '读取相机图像'
                    images = self.cameras.snapshot()
                    image_sources = {name: 'camera' for name in images}
                    if self.source == 'demo' and not images:
                        images = {'global': self.demo_image()}
                        image_sources = {'global': 'demo'}
                    self.latest_images = images
                    self.image_sources = image_sources
                    stage = '记录数据'
                    self.recorder.add(self.q, action, images)
                    self.tick_fps = .9*self.tick_fps+.1/max(time.monotonic()-began, 1/self.config['robot']['fps'])
                except Exception as exc:
                    error = f'{stage}失败（{type(exc).__name__}）：{exc}'
                    if error != self.error:
                        logger.exception('控制循环异常：%s', error)
                    self.error = error
                    self.halt()
                    if self.recorder.writer is not None:
                        with contextlib.suppress(Exception):
                            self.recorder.stop(discard=True)
            # An over-budget serial cycle must yield before reacquiring the
            # owner lock, so heartbeat/stop/state requests are not starved.
            self.closing.wait(max(.001, 1/self.config['robot']['fps']-(time.monotonic()-began)))

    def snapshot(self):
        with self.lock:
            tracking = None
            if self.kin and self.mode in ('tcp','view'):
                measured,_ = self.kin.pose(self.q)
                desired,_ = self.kin.pose(self.target)
                tracking = round(float(np.linalg.norm(desired-measured)*1000),2)
            return {'source': self.source, 'connected': self.robot is not None or self.source == 'demo',
                'mode': self.mode, 'armed': self.armed, 'owner': self.owner, 'lease': self.lease, 'q': self.q.tolist(),
                'target': self.target.tolist(), 'commanded': self.commanded.tolist(), 'tcp': self.kin.telemetry(self.q) if self.kin else None,
                'model_view': self.kin.chain(self.q) if self.kin else (demo_chain(self.q) if self.source == 'demo' else None),
                'tcp_verified': self.tcp_verified(), 'ik': self.ik_result, 'tcp_tracking_mm':tracking,
                'fps': round(self.tick_fps, 1), 'time': time.time(), 'error': self.error,
                'cameras': list(self.latest_images), 'camera_errors': dict(self.cameras.errors), 'camera_status':self.cameras.status(),
                'cameras_active': bool(self.cameras.threads), 'image_sources': dict(self.image_sources),
                'joint_limits':[array.tolist() for array in self.limits()],
                'limits_source':'servo_calibration' if self.source=='hardware' and self.calibrated_limits is not None else 'model',
                'speed_profile':self.config['robot'].get('speed_profile','precision'),
                'recording': self.recorder.writer is not None, 'recorded_frames': self.recorder.frames,
                'record_dataset': self.recorder.root.name if self.recorder.root else None,
                'record_episode': self.recorder.episode_index,
                'record_total_episodes': self.recorder.total_episodes}

    def close(self):
        self.closing.set()
        self.thread.join(timeout=3)
        with self.lock:
            self.halt()
            if self.recorder.writer is not None:
                with contextlib.suppress(Exception):
                    self.recorder.stop(discard=False)
            with contextlib.suppress(Exception):
                self.disconnect()
        self.cameras.close()


def demo_chain(q):
    """Uncalibrated schematic for hardware-free UI exploration; not robot FK."""
    yaw=np.deg2rad(q[0]);angle=np.pi/2;points=[[0.,0.,0.],[0.,0.,55.]]
    x,z=0.,55.
    for joint,length in zip(q[1:4],[115.,125.,80.]):
        angle-=np.deg2rad(joint);x+=length*np.cos(angle);z+=length*np.sin(angle)
        points.append([x*np.cos(yaw),x*np.sin(yaw),z])
    tip=np.asarray(points[-1]);axes=[(tip+np.eye(3)[i]*35).tolist() for i in range(3)]
    return {'points_mm':points,'axes_mm':axes,'gripper':float(q[5]),'schematic':True}
