"""SO101 model FK and bounded damped least-squares IK, without a render context."""
from pathlib import Path
import threading
import hashlib
import json

import numpy as np

JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']


def rotation_vector(matrix):
    # quaternion extraction from MuJoCo handles the near-pi case robustly
    import mujoco
    quat = np.zeros(4)
    mujoco.mju_mat2Quat(quat, np.asarray(matrix, dtype=float).reshape(9))
    if quat[0] < 0:
        quat *= -1
    norm = np.linalg.norm(quat[1:])
    return quat[1:] * (2 * np.arctan2(norm, quat[0]) / norm) if norm > 1e-9 else 2 * quat[1:]


def axis_rotation(vector):
    vector = np.asarray(vector, dtype=float)
    angle = np.linalg.norm(vector)
    if angle < 1e-12:
        return np.eye(3)
    x, y, z = vector / angle
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * skew + (1 - np.cos(angle)) * (skew @ skew)


class Kinematics:
    def __init__(self, config, base):
        import mujoco
        self.mj = mujoco
        self.config = config
        self.lock = threading.RLock()
        self.model = mujoco.MjModel.from_xml_path(str((Path(base) / config['model']).resolve()))
        self.data = mujoco.MjData(self.model)
        self.jids = np.array([self.model.joint(n).id for n in JOINTS[:5]])
        self.qadr = self.model.jnt_qposadr[self.jids]
        self.dadr = self.model.jnt_dofadr[self.jids]
        self.site = self.model.site(config['site']).id
        self.signs = np.asarray(config['joint_signs'], float)
        self.offsets = np.asarray(config['joint_offsets_deg'], float)
        if self.signs.shape != (5,) or not np.all(np.abs(self.signs) == 1) or self.offsets.shape != (5,):
            raise ValueError('kinematics joint_signs 必须为五个 ±1，offsets 必须为五个数值')
        self.ranges = self.model.jnt_range[self.jids].copy()
        self.model_path = (Path(base) / config['model']).resolve()
        self.model_hash = hashlib.sha256(self.model_path.read_bytes()).hexdigest()

    def reference(self):
        """Fixed mechanical reference, independent of the current motor mapping."""
        with self.lock:
            self._set(np.zeros(5))
            names = ['base','shoulder','upper_arm','lower_arm','wrist','gripper']
            points = [self.data.xpos[self.model.body(name).id].copy()*1000 for name in names]
            points.append(self.data.site_xpos[self.site].copy()*1000)
            rot = self.data.site_xmat[self.site].reshape(3,3)
            axes = [(points[-1]+rot[:,i]*35).tolist() for i in range(3)]
            positive, positive_axes = [], []
            for index in range(5):
                q = np.zeros(5);q[index] = np.deg2rad(10)
                self._set(q)
                chain = [(self.data.xpos[self.model.body(name).id].copy()*1000).tolist() for name in names]
                chain.append((self.data.site_xpos[self.site].copy()*1000).tolist())
                positive.append(chain)
                basis = self.data.site_xmat[self.site].reshape(3,3)
                origin = np.asarray(chain[-1])
                positive_axes.append([(origin+basis[:,axis]*35).tolist() for axis in range(3)])
            return {'angles_deg':[0.0]*5, 'points_mm':[p.tolist() for p in points],
                    'names':names+['TCP'], 'tool_axes_mm':axes, 'model_hash':self.model_hash,
                    'site':self.config['site'], 'positive_samples_mm':positive,
                    'positive_tool_axes_mm':positive_axes}
    def _set(self, q):
        self.data.qpos[self.qadr] = q
        self.mj.mj_forward(self.model, self.data)

    def to_model(self, joints):
        return np.deg2rad(np.asarray(joints[:5]) * self.signs + self.offsets)

    def from_model(self, q, gripper):
        return np.r_[((np.rad2deg(q) - self.offsets) / self.signs), gripper]

    def pose(self, joints):
        with self.lock:
            self._set(self.to_model(joints))
            return self.data.site_xpos[self.site].copy(), self.data.site_xmat[self.site].reshape(3, 3).copy()

    def chain(self, joints):
        """3D line geometry in the model base frame; no renderer/GL required."""
        with self.lock:
            self._set(self.to_model(joints))
            names = ['base','shoulder','upper_arm','lower_arm','wrist','gripper']
            points = [(self.data.xpos[self.model.body(name).id]*1000).tolist() for name in names]
            tip = self.data.site_xpos[self.site]*1000
            rot = self.data.site_xmat[self.site].reshape(3,3)
            points.append(tip.tolist())
            return {'points_mm':points, 'axes_mm':[(tip+rot[:,i]*40).tolist() for i in range(3)],
                    'gripper':float(joints[5])}

    def telemetry(self, joints):
        pos, rot = self.pose(joints)
        # Intrinsic ZYX yaw/pitch/roll, exposed as roll,pitch,yaw degrees.
        pitch = np.arcsin(np.clip(-rot[2, 0], -1, 1))
        roll = np.arctan2(rot[2, 1], rot[2, 2])
        yaw = np.arctan2(rot[1, 0], rot[0, 0])
        return np.r_[pos * 1000, np.rad2deg([roll, pitch, yaw])].tolist()

    def solve(self, joints, position, rotation, joint_limits=None):
        with self.lock:
            q = self.to_model(joints)
            start = q.copy()
            position = np.asarray(position)
            rotation = np.asarray(rotation)
            self._set(q)
            initial_p = np.linalg.norm(position-self.data.site_xpos[self.site])*1000
            initial_r = np.rad2deg(np.linalg.norm(rotation_vector(rotation @ self.data.site_xmat[self.site].reshape(3,3).T)))
            # A 0.1 mm/degree jog must not pass as "accurate" without moving.
            p_tol = min(self.config['position_tolerance_mm'], max(.02, initial_p*.2))
            r_tol = min(self.config['orientation_tolerance_deg'], max(.1, initial_r*.2)) if initial_r > 1e-6 else self.config['orientation_tolerance_deg']
            lower = np.maximum(self.ranges[:,0], start-np.deg2rad(8))
            upper = np.minimum(self.ranges[:,1], start+np.deg2rad(8))
            if joint_limits is not None:
                a = self.to_model(joint_limits[0]); b = self.to_model(joint_limits[1])
                lower = np.maximum(lower,np.minimum(a,b))
                upper = np.minimum(upper,np.maximum(a,b))
            if np.any(lower > upper) or np.any(start < lower-1e-6) or np.any(start > upper+1e-6):
                raise ValueError('当前姿态超出 IK 模型与舵机共同限位，请先用关节模式回到有效范围')
            for _ in range(100):
                self._set(q)
                pos = self.data.site_xpos[self.site]
                rot = self.data.site_xmat[self.site].reshape(3, 3)
                error_p = position - pos
                error_r = rotation_vector(rotation @ rot.T)
                if np.linalg.norm(error_p)*1000 < min(.02,p_tol) and np.rad2deg(np.linalg.norm(error_r)) < min(.1,r_tol):
                    break
                jp, jr = np.zeros((3, self.model.nv)), np.zeros((3, self.model.nv))
                self.mj.mj_jacSite(self.model, self.data, jp, jr, self.site)
                weight = 0.02 if initial_p > 1e-6 and initial_r < 1e-6 else 0.06
                jac = np.vstack([jp[:, self.dadr], jr[:, self.dadr] * weight])
                error = np.r_[error_p, error_r * weight]
                dq = jac.T @ np.linalg.solve(jac @ jac.T + np.eye(6) * 0.00002, error)
                q = np.clip(q + np.clip(dq, -0.06, 0.06), lower, upper)
            self._set(q)
            p_error = np.linalg.norm(position - self.data.site_xpos[self.site]) * 1000
            r_error = np.linalg.norm(rotation_vector(rotation @ self.data.site_xmat[self.site].reshape(3, 3).T)) * 180 / np.pi
            if p_error > p_tol or r_error > r_tol:
                raise ValueError(f'IK 拒绝：位置残差 {p_error:.1f} mm，姿态残差 {r_error:.1f}°；SO101 为 5 轴，部分 6D 位姿不可达')
            return self.from_model(q, joints[5]), {'position_mm': round(p_error, 3), 'orientation_deg': round(r_error, 3)}

    def jog(self, joints, translation, angular, local=False, joint_limits=None):
        pos, rot = self.pose(joints)
        dp = np.asarray(translation, float) / 1000
        dr = np.deg2rad(angular)
        if np.linalg.norm(dp) > 5.01 or np.linalg.norm(dr) > np.deg2rad(3.01):
            raise ValueError('单次 TCP 增量上限 5 mm / 3°')
        target_pos = pos + (rot @ dp if local else dp)
        target_rot = rot @ axis_rotation(dr) if local else axis_rotation(dr) @ rot
        return self.solve(joints, target_pos, target_rot, joint_limits=joint_limits)


def calibration_fingerprint(robot):
    """Bind a mapping to this LeRobot calibration, not just an arbitrary ID."""
    from dataclasses import asdict
    value = {name:asdict(cal) for name,cal in robot.calibration.items()}
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def reference_mapping(kin_config, measured, signs):
    from copy import deepcopy
    measured, signs = np.asarray(measured,float), np.asarray(signs,float)
    if measured.shape!=(5,) or signs.shape!=(5,) or not np.isfinite(measured).all() or not np.all(np.abs(signs)==1):
        raise ValueError('需要五个有限关节角和五个 ±1 方向')
    result = deepcopy(kin_config)
    result['joint_signs'] = signs.tolist()
    result['joint_offsets_deg'] = (-signs*measured).tolist()
    result['hardware_verified'] = True
    return result
