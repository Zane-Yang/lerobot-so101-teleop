"""Explicit, local leader calibration subprocess with bounded console output."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading


class LeaderCalibration:
    def __init__(self, base):
        self.base = Path(base)
        self.lock = threading.RLock()
        self.process = None
        self.log = ''
        self.pending = ''
        self.waiting = None
        self.device = None
        self.reader = None

    def active(self):
        with self.lock:
            return self.process is not None and self.process.poll() is None

    def status(self):
        with self.lock:
            return {'active': self.active(), 'waiting': self.waiting if self.active() else None,
                    'returncode': self.process.poll() if self.process else None,
                    'log': self.log, 'device': self.device}

    def start(self, config):
        with self.lock:
            if self.active():
                raise ValueError('主臂标定已在进行')
            if self.process is not None:
                self.process.stdout.close();self.process.stdin.close()
            command = [sys.executable, '-u', '-m', 'lerobot.scripts.lerobot_calibrate',
                       '--teleop.type=so101_leader', '--teleop.port='+config['port'],
                       '--teleop.id='+config['id']]
            self.log = self.pending = '';self.waiting = None
            self.device = dict(config)
            self.process = subprocess.Popen(command, cwd=self.base.parent,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True, env={**os.environ, 'PYTHONUNBUFFERED':'1'})
            self.reader = threading.Thread(target=self._read, args=(self.process,), daemon=True)
            self.reader.start()
            return self.status()

    def _read(self, process):
        while True:
            try:
                chunk = os.read(process.stdout.fileno(),4096)
            except (OSError, ValueError):
                break
            if not chunk:break
            with self.lock:
                if self.process is not process:return
                self.log = (self.log+chunk.decode('utf-8',errors='replace'))[-30000:]
                self.pending = (self.pending+chunk.decode('utf-8',errors='replace'))[-4000:]
                if 'Press ENTER to use provided calibration file' in self.pending:
                    self.waiting = 'existing'
                elif 'Recording positions. Press ENTER to stop' in self.pending:
                    self.waiting = 'ranges'
                elif 'range of motion and press ENTER' in self.pending:
                    self.waiting = 'middle'
        process.wait()

    def answer(self, action):
        with self.lock:
            if not self.active() or self.waiting is None:
                raise ValueError('当前没有等待确认的标定步骤')
            allowed = {'existing': {'restore':'\n','recalibrate':'c\n'},
                       'middle': {'continue':'\n'}, 'ranges': {'continue':'\n'}}
            if action not in allowed[self.waiting]:
                raise ValueError('当前步骤不能执行该操作')
            value = allowed[self.waiting][action]
            self.waiting = None;self.pending = ''
            self.process.stdin.write(value.encode());self.process.stdin.flush()
            return self.status()

    def close(self):
        with self.lock:
            process = self.process
            if process is None:return
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGINT)
                try:process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=2)
            self.waiting = None
        if self.reader is not None:
            self.reader.join(timeout=1)
        process.stdin.close();process.stdout.close()
