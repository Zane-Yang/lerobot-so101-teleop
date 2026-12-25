"""Check the real public replay at a GitHub-Pages-style subpath, no hardware."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time

from browser_driver import Firefox
from build_showcase import build, ROOT


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass


def main():
    checks=[]
    with tempfile.TemporaryDirectory(prefix='studio-public-check-') as temp:
        base=Path(temp);site=build(base/'lerobot-so101-teleop')
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(QuietHandler,directory=str(base)))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        profile=base/'profile';profile.mkdir()
        try:
            with (base/'firefox.log').open('w') as log:
                f=Firefox(profile,log)
                try:
                    f.command('WebDriver:SetWindowRect',{'width':1600,'height':1050})
                    address=f'http://127.0.0.1:{server.server_port}/lerobot-so101-teleop/'
                    f.command('WebDriver:Navigate',{'url':address})
                    f.wait("return window.WorkbenchTransport?.inspect&&window.WorkbenchTransport.inspect().episode?.length===1207&&[0,1].every(i=>document.getElementById('publicReplayVideo'+i)?.readyState>=2)")
                    checks.append('real_dual_camera_at_pages_subpath')
                    f.wait("return window.WorkbenchTransport.inspect().playing && window.WorkbenchTransport.inspect().frame>3")
                    f.execute("document.querySelectorAll('video').forEach(v=>v.currentTime=10.85);return true")
                    f.wait("return window.WorkbenchTransport.inspect().playing && document.querySelector('video').currentTime<3")
                    f.execute("pause();setFrame(91);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===91")
                    f.screenshot(ROOT/'showcase/assets/studio-replay.png')
                    f.command('WebDriver:SetWindowRect',{'width':390,'height':820})
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    f.command('WebDriver:SetWindowRect',{'width':1600,'height':1050})
                    f.execute("document.getElementById('publicFull').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().playing && document.getElementById('publicClip').getAttribute('aria-pressed')==='false'")
                    f.execute("document.getElementById('publicFocus').click();return true")
                    assert not f.execute("return window.WorkbenchTransport.inspect().playing")
                    checks.append('compact_autoplay_to_workbench')
                    assert f.execute("return window.WorkbenchTransport.inspect().episode.inference.has_verified_trace&&window.WorkbenchTransport.inspect().episode.inference.policy.length===1207&&window.WorkbenchTransport.inspect().episode.inference.command.length===1207")
                    assert f.execute("return document.getElementById('inferenceAnalysisNote').textContent.includes('SmolVLA')")
                    checks.append('policy_command_observation_curves')
                    f.execute("document.getElementById('timelineSlider').value=270;document.getElementById('timelineSlider').dispatchEvent(new Event('input'));return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===270&&[0,1].every(i=>Math.abs(document.getElementById('publicReplayVideo'+i).currentTime-9)<.04)")
                    f.execute("document.getElementById('nextFrameBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===271")
                    f.execute("document.getElementById('prevFrameBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===270")
                    checks.append('seek_and_single_frame_steps')
                    f.execute("document.getElementById('playBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().playing&&window.WorkbenchTransport.inspect().frame>300")
                    f.execute("document.getElementById('playBtn').click();return true")
                    assert f.execute("return !window.WorkbenchTransport.inspect().playing&&[0,1].every(i=>document.getElementById('publicReplayVideo'+i).paused)")
                    checks.append('native_video_clock_play_pause')
                    f.execute("pause();document.getElementById('replayCamera0').value='observation.images.wrist';document.getElementById('replayCamera0').dispatchEvent(new Event('change'));document.getElementById('replayCamera1').value='observation.images.global';document.getElementById('replayCamera1').dispatchEvent(new Event('change'));setFrame(90);return true")
                    f.wait("return [0,1].every(i=>document.getElementById('publicReplayVideo'+i).dataset.frame==='90')&&document.getElementById('publicReplayVideo0').dataset.camera==='observation.images.wrist'")
                    f.execute("document.getElementById('replayCamera0').value='';document.getElementById('replayCamera0').dispatchEvent(new Event('change'));setFrame(95);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===95&&document.getElementById('publicReplayVideo0').hidden")
                    f.execute("document.getElementById('replayCamera0').value='observation.images.global';document.getElementById('replayCamera0').dispatchEvent(new Event('change'));document.getElementById('replayCamera1').value='observation.images.wrist';document.getElementById('replayCamera1').dispatchEvent(new Event('change'));setFrame(1200);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===1200")
                    f.execute("document.getElementById('speedSelect').value='2';document.getElementById('playBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().frame===1206&&!window.WorkbenchTransport.inspect().playing")
                    f.execute("document.getElementById('speedSelect').value='1';return true")
                    checks.append('camera_swap_single_view_speed_and_end')
                    f.execute("pause();setFrame(285);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===285")
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    assert not f.execute("return document.querySelector('#toast.error')?.textContent")
                    f.screenshot(ROOT/'showcase/assets/studio-inference.png')
                    f.execute("document.querySelector('[data-page=review]').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().page==='review'&&!window.WorkbenchTransport.inspect().loadingDataset")
                    f.execute("document.querySelector('[data-annotation-tab=segments]').click();setFrame(285);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===285")
                    f.screenshot(ROOT/'showcase/assets/studio-review.png')
                    f.execute("document.getElementById('trimStart').value=5;document.getElementById('saveAnnotationBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().annotation.revision===1")
                    f.command('WebDriver:Navigate',{'url':address})
                    f.wait("return window.WorkbenchTransport?.inspect&&window.WorkbenchTransport.inspect().episode?.length===1207&&window.WorkbenchTransport.inspect().annotation?.episodes['0']?.start===5")
                    f.execute("document.querySelector('[data-page=review]').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().page==='review'&&!window.WorkbenchTransport.inspect().loadingDataset")
                    f.execute("document.querySelector('[data-annotation-tab=events]').click();pause();setFrame(100);return true")
                    f.wait("return window.WorkbenchTransport.inspect().renderedFrame===100")
                    f.execute("document.getElementById('markerLabel').value='浏览器标注检查';document.getElementById('addMarkerBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().markers.some(m=>m.label==='浏览器标注检查'&&m.frame===100)")
                    f.execute("document.getElementById('saveAnnotationBtn').click();return true")
                    f.wait("return window.WorkbenchTransport.inspect().annotation.revision===2")
                    checks.append('review_labels_events_browser_persistence')
                    assert f.execute("return document.getElementById('trashInferenceBtn').disabled&&document.getElementById('connectInferenceRobotBtn').disabled&&document.getElementById('exportBtn').disabled")
                    checks.append('hardware_and_server_exports_disabled')
                    f.command('WebDriver:SetWindowRect',{'width':420,'height':860})
                    time.sleep(.3)
                    assert not f.execute('return document.documentElement.scrollWidth>innerWidth')
                    checks.append('mobile_workbench_no_overflow')
                except Exception:
                    print('Browser diagnostic:',f.execute("return {toast:document.getElementById('toast')?.textContent,page:!window.WorkbenchTransport?.inspect?null:window.WorkbenchTransport.inspect().page,frame:!window.WorkbenchTransport?.inspect?null:window.WorkbenchTransport.inspect().frame,videos:[0,1].map(i=>{const v=document.getElementById('publicReplayVideo'+i);return v?{ready:v.readyState,time:v.currentTime,error:v.error?.message}:null})}"))
                    raise
                finally:f.close()
        finally:server.shutdown();server.server_close();thread.join()
    print(json.dumps({'checks':checks,'hardware_connected':False},ensure_ascii=False))


if __name__=='__main__':main()
