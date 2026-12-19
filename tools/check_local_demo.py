"""Local HTTP/image replay regression after adding the optional Pages transport."""
import json
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

from browser_driver import Firefox
from create_demo_data import create, ROOT


def main():
    with tempfile.TemporaryDirectory(prefix='studio-local-regression-') as temp:
        base=Path(temp);fixture=create(base/'fixture')
        config=json.loads((ROOT/'configs/studio.example.json').read_text())
        config['browse_roots']=[str(base)];config['dataset_roots']=[str(fixture)]
        with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        path=base/'config.json';path.write_text(json.dumps(config))
        with (base/'server.log').open('w') as server_log, (base/'firefox.log').open('w') as browser_log:
            process=subprocess.Popen([sys.executable,str(ROOT/'vla_workbench/server.py'),'--config',str(path),'--port',str(port)],cwd=ROOT,stdout=server_log,stderr=server_log)
            try:
                address=f'http://127.0.0.1:{port}'
                for _ in range(60):
                    if process.poll() is not None:raise RuntimeError((base/'server.log').read_text())
                    try:
                        with build_opener(ProxyHandler({})).open(address+'/api/bootstrap',timeout=.5):break
                    except OSError:time.sleep(.1)
                profile=base/'profile';profile.mkdir()
                f=Firefox(profile,browser_log)
                try:
                    f.command('WebDriver:Navigate',{'url':address})
                    f.wait("return document.getElementById('datasetSelect').options.length>1")
                    assert not f.execute('return Boolean(window.WorkbenchTransport)')
                    f.execute("document.getElementById('armBtn').click();return true")
                    f.wait("return document.getElementById('armBadge').textContent.includes('本页面控制中')")
                    f.execute("document.getElementById('stopBtn').click();return true")
                    f.execute("document.querySelector('[data-page=review]').click();return true")
                    f.wait("return document.getElementById('replayImage0').naturalWidth===640")
                    f.execute("document.getElementById('timelineSlider').value=65;document.getElementById('timelineSlider').dispatchEvent(new Event('input'));return true")
                    f.wait("return [0,1].every(i=>document.getElementById('replayImage'+i).dataset.frame==='65'&&!document.getElementById('replayImage'+i).hidden)")
                    f.execute("document.querySelector('[data-page=inference]').click();return true")
                    f.wait("return !document.getElementById('datasetSelect').disabled")
                    f.execute("const s=document.getElementById('datasetSelect');s.selectedIndex=1;s.dispatchEvent(new Event('change'));return true")
                    f.wait("return document.getElementById('inferenceSourceNote').textContent.includes('合成演示')")
                finally:f.close()
            finally:
                process.send_signal(signal.SIGINT)
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait()
    print('Local regression passed: HTTP backend, demo arm/stop, dual JPEG frame seek, inference page; no hardware.')


if __name__=='__main__':main()
