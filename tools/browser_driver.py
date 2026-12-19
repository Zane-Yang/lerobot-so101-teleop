"""Capture/check the published demo with installed Firefox, no added browser packages."""
import base64,json,shutil,socket,subprocess,tempfile,time
from pathlib import Path
class Firefox:
    def __init__(self, profile, log):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        preferences = {'marionette.port': port, 'marionette.enabled': True,
                       'browser.shell.checkDefaultBrowser': False,
                       'browser.startup.homepage': 'about:blank',
                       'browser.startup.homepage_override.mstone': 'ignore',
                       'datareporting.policy.dataSubmissionEnabled': False,
                       'toolkit.telemetry.enabled': False}
        (profile / 'user.js').write_text('\n'.join(
            f'user_pref({json.dumps(key)}, {json.dumps(value)});' for key, value in preferences.items()))
        executable = shutil.which('firefox')
        if not executable:
            raise RuntimeError('Firefox 未安装，浏览器检查不能执行')
        self.process = subprocess.Popen([executable, '--headless', '--no-remote', '--marionette',
                                         '--profile', str(profile)], stdout=log, stderr=log)
        self.socket, self.buffer, self.identity = None, b'', 0
        try:
            end = time.monotonic() + 30
            while time.monotonic() < end:
                if self.process.poll() is not None:
                    raise RuntimeError('Firefox 启动失败，请查看日志')
                try:
                    self.socket = socket.create_connection(('127.0.0.1', port), timeout=1)
                    break
                except OSError:
                    time.sleep(.2)
            if self.socket is None:
                raise RuntimeError('Firefox Marionette 启动超时')
            self.socket.settimeout(30)
            self.read()
            self.command('WebDriver:NewSession', {'capabilities': {'alwaysMatch': {'browserName': 'firefox'}}})
        except Exception:
            self.close()
            raise

    def read(self):
        while b':' not in self.buffer:
            data = self.socket.recv(65536)
            if not data:
                raise RuntimeError('Firefox connection closed')
            self.buffer += data
        size, remaining = self.buffer.split(b':', 1)
        length = int(size)
        while len(remaining) < length:
            data = self.socket.recv(65536)
            if not data:
                raise RuntimeError('Firefox connection closed')
            remaining += data
        self.buffer = remaining[length:]
        return json.loads(remaining[:length])

    def command(self, name, parameters):
        self.identity += 1
        message = json.dumps([0, self.identity, name, parameters]).encode()
        self.socket.sendall(str(len(message)).encode() + b':' + message)
        response = self.read()
        if response[2]:
            raise RuntimeError(json.dumps(response[2], ensure_ascii=False))
        return response[3]

    def execute(self, script):
        result = self.command('WebDriver:ExecuteScript', {'script': script, 'args': [],
            'newSandbox': True, 'sandbox': 'default', 'filename': 'lab_ui_check', 'line': 1})
        return result.get('value') if isinstance(result, dict) and 'value' in result else result

    def wait(self, script, timeout=25):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.execute(script):
                return
            time.sleep(.1)
        raise AssertionError('Browser wait timed out: ' + script)

    def screenshot(self, path):
        result = self.command('WebDriver:TakeScreenshot', {'id': None, 'highlights': [],
                              'full': True, 'scroll': False})
        value = result.get('value') if isinstance(result, dict) else result
        path.write_bytes(base64.b64decode(value))

    def close(self):
        if self.socket is not None:
            self.socket.close()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
