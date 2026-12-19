#!/usr/bin/env python3
"""Refresh presentation screenshots from a running DEMO server, never hardware."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
from urllib.parse import urlparse
from urllib.request import build_opener,ProxyHandler

from browser_driver import Firefox

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base-url',default='http://127.0.0.1:8765');a=p.parse_args()
    if urlparse(a.base_url).hostname not in ['127.0.0.1','localhost']:raise ValueError('Only localhost demo servers are accepted')
    with build_opener(ProxyHandler({})).open(a.base_url+'/api/state') as response:state=json.load(response)
    if state['source']!='demo' or state['cameras_active']:raise ValueError('Use a demo server with physical cameras closed')
    out=ROOT/'showcase/assets';out.mkdir(exist_ok=True)
    handler=partial(SimpleHTTPRequestHandler,directory=str(ROOT/'showcase'))
    web=ThreadingHTTPServer(('127.0.0.1',0),handler)
    thread=threading.Thread(target=web.serve_forever,daemon=True);thread.start()
    checks=[]
    try:
        with tempfile.TemporaryDirectory(prefix='so101-showcase-browser-') as temp:
            profile=Path(temp)/'profile';profile.mkdir()
            with (Path(temp)/'firefox.log').open('w') as log:
                f=Firefox(profile,log)
                try:
                    f.command('WebDriver:SetWindowRect',{'width':1600,'height':1050})
                    f.command('WebDriver:Navigate',{'url':a.base_url})
                    f.wait("return document.getElementById('datasetSelect').options.length>1")
                    f.execute("document.getElementById('armBtn').click();return true")
                    time.sleep(.4)
                    for _ in range(6):
                        f.execute("document.dispatchEvent(new KeyboardEvent('keydown',{key:'d',code:'KeyD',bubbles:true}));document.dispatchEvent(new KeyboardEvent('keyup',{key:'d',code:'KeyD',bubbles:true}));return true")
                        time.sleep(.14)
                    f.execute("document.getElementById('stopBtn').click();return true")
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    f.screenshot(out/'studio-live.png');checks.append('demo_live_schematic_and_control')
                    f.execute("document.querySelector('[data-page=review]').click();return true")
                    f.wait("return document.getElementById('replayImage0').naturalWidth===640")
                    f.execute("document.getElementById('timelineSlider').value=65;document.getElementById('timelineSlider').dispatchEvent(new Event('input'));document.querySelector('[data-annotation-tab=segments]').click();return true")
                    f.wait("return [0,1].every(i=>{const e=document.getElementById('replayImage'+i);return !e.hidden && e.complete && e.naturalWidth===640 && e.dataset.frame==='65'})")
                    actual=f.execute("const p=document.getElementById('datasetPath');const v=p.value;p.value='demo://studio_demo';return v")
                    f.screenshot(out/'studio-review.png')
                    f.execute('document.getElementById("datasetPath").value='+json.dumps(actual)+';return true')
                    checks.append('synthetic_video_timeline_annotations')
                    f.execute("document.querySelector('[data-page=inference]').click();return true")
                    f.wait("return document.querySelector('[data-page=inference]').classList.contains('active') && !document.getElementById('datasetSelect').disabled")
                    f.execute("const s=document.getElementById('datasetSelect');s.selectedIndex=1;s.dispatchEvent(new Event('change'));return true")
                    f.wait("return document.getElementById('inferenceSourceNote').textContent.includes('合成演示')")
                    f.execute("document.getElementById('timelineSlider').value=65;document.getElementById('timelineSlider').dispatchEvent(new Event('input'));return true")
                    f.wait("return [0,1].every(i=>{const e=document.getElementById('replayImage'+i);return !e.hidden && e.complete && e.naturalWidth===640 && e.dataset.frame==='65'})")
                    f.execute("document.getElementById('datasetPath').value='demo://studio_demo';return true")
                    f.screenshot(out/'studio-inference.png');checks.append('synthetic_policy_command_feedback')
                    f.command('WebDriver:Navigate',{'url':'http://127.0.0.1:'+str(web.server_port)})
                    f.wait("return document.getElementById('frameInfo').textContent==='FRAME 036'")
                    f.execute("document.getElementById('plus').click();document.querySelector('[data-tab=review]').click();document.getElementById('mark').click();return true")
                    assert '36' in f.execute("return document.getElementById('markStatus').textContent")
                    f.execute("document.querySelector('[data-tab=inference]').click();return true")
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    f.screenshot(out/'presentation.png');checks.append('static_preview_tabs_jog_marker')
                    f.command('WebDriver:SetWindowRect',{'width':420,'height':860})
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    checks.append('mobile_preview_no_overflow')
                finally:f.close()
    finally:web.shutdown();web.server_close();thread.join()
    print(json.dumps({'checks':checks,'hardware_connected':False,'experiment_files_used':False},ensure_ascii=False))


if __name__=='__main__':main()
