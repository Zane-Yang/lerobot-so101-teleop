import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import av
from PIL import Image

from tools.build_showcase import build

ROOT=Path(__file__).resolve().parents[1]
SAMPLE=ROOT/'showcase/recordings/rollout_20261128_133107_214ae2'


class PublicReplayTests(unittest.TestCase):
    def test_full_real_trace_has_no_machine_paths_or_weights(self):
        manifest=json.loads((SAMPLE/'manifest.json').read_text())
        episode=json.loads((SAMPLE/'episode.json').read_text())
        self.assertEqual(episode['length'],1207)
        self.assertEqual(manifest['provenance']['readme_excerpt_seconds'],[0,11])
        self.assertEqual(manifest['provenance']['process_status'],'failed')
        self.assertEqual(manifest['provenance']['returncode'],-6)
        self.assertFalse(manifest['provenance']['finalized'])
        for key in ['q','action','timestamps']:
            self.assertEqual(len(episode[key]),1207)
        trace=episode['inference']
        self.assertTrue(trace['has_verified_trace'])
        self.assertEqual(trace['metadata']['kind'],'policy_rollout')
        for key in ['policy','command','reference','observation_times','send_times']:
            self.assertEqual(len(trace[key]),1207)
        self.assertEqual(trace['observation_times'][0],0)
        self.assertTrue(all(a<b for a,b in zip(trace['observation_times'],trace['observation_times'][1:])))
        for file in SAMPLE.glob('*.json'):
            content=file.read_text()
            for private in ['/home/','/dev/','anaconda','inference_runs','log_tail']:
                self.assertNotIn(private,content)
        self.assertEqual({p.name for p in SAMPLE.iterdir()},{'manifest.json','episode.json','global.mp4','wrist.mp4'})

    def test_browser_videos_retain_all_frame_timestamps(self):
        manifest=json.loads((SAMPLE/'manifest.json').read_text())
        for key,name in manifest['videos'].items():
            path=SAMPLE/name
            check=next(c for c in manifest['provenance']['source_record_checks'] if c['camera']==key)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),check['public_sha256'])
            with av.open(str(path)) as container:
                self.assertEqual(container.streams.video[0].codec_context.name,'h264')
                frames=list(container.decode(video=0))
            self.assertEqual(len(frames),1207)
            self.assertTrue(all(abs(frame.time-i/30)<.001 for i,frame in enumerate(frames)))

    def test_pages_build_reuses_local_frontend_without_api_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            output=build(Path(temp)/'site')
            for name in ['app.js','review.js','inference.js','model_view.js','style.css']:
                self.assertEqual((output/name).read_bytes(),(ROOT/'vla_workbench/static'/name).read_bytes())
            html=(output/'index.html').read_text()
            self.assertIn('src="./public.js"',html)
            self.assertNotIn('src="/',html)
            self.assertNotIn('href="/',html)
            self.assertFalse((output/'server.py').exists())
            self.assertTrue((output/'recordings'/SAMPLE.name/'global.mp4').exists())
        with self.assertRaises(ValueError):build(ROOT)

    def test_readme_gif_is_continuous_eleven_seconds_and_loops(self):
        with Image.open(ROOT/'media/duck-rollout.gif') as gif:
            self.assertEqual(gif.size,(400,300))
            self.assertEqual(gif.info['loop'],0)
            self.assertEqual(gif.n_frames,110)
            duration=0
            for i in range(gif.n_frames):
                gif.seek(i);duration+=gif.info['duration']
            self.assertEqual(duration,11000)
        self.assertLess((ROOT/'media/duck-rollout.gif').stat().st_size,5_000_000)


if __name__=='__main__':unittest.main()
