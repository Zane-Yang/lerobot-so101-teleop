import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'vla_workbench'))
from tools.create_demo_data import create
from tools.train_policy import command, main as training_main
from data_store import Dataset,Store
from annotations import validate_entry
from devices import Engine
from inference_review import episode_signals


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.base=Path(cls.temp.name)
        cls.root=create(cls.base/'fixture')
        cls.config=json.loads((ROOT/'configs/studio.example.json').read_text())

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_public_config_contains_no_live_hardware_mapping(self):
        self.assertFalse(self.config['kinematics']['enabled'])
        self.assertFalse(self.config['kinematics']['hardware_verified'])
        self.assertNotIn('verification',self.config['kinematics'])
        self.assertEqual([c['name'] for c in self.config['cameras']],['global','wrist'])
        self.assertTrue(all('device_path' not in c for c in self.config['cameras']))
        self.assertEqual(self.config['robot']['speed_profile'],'precision')

    def test_reader_video_timestamps_and_three_signal_semantics(self):
        data=Dataset(self.root)
        try:
            rows,warnings=data.episode(0)
            self.assertEqual(len(rows),120);self.assertEqual(warnings,[])
            self.assertTrue(data.info['demo_only'])
            self.assertEqual(data.image(0,40,'observation.images.global',rgb=True).shape,(480,640,3))
            signals=episode_signals(data,rows)
            self.assertIsNotNone(signals['policy']);self.assertIsNotNone(signals['command'])
            self.assertFalse(signals['has_verified_trace'])
            self.assertEqual(signals['metadata']['kind'],'synthetic_demo')
        finally:data.close()

    def test_annotations_write_sidecar_not_source(self):
        before=(self.root/'data/chunk-000/file-000.parquet').read_bytes()
        data=Dataset(self.root)
        try:
            store=Store(self.base,{'browse_roots':[str(self.base)],'dataset_roots':[]})
            doc=store.annotate(data,{'episode':0,'revision':0,'status':'accepted','outcome':'unknown',
                'start':5,'end':100,'segments':[{'id':'a','kind':'phase','label':'demo','start':10,'end':30}]})
            self.assertEqual(doc['revision'],1)
            self.assertEqual((self.root/'data/chunk-000/file-000.parquet').read_bytes(),before)
            with self.assertRaises(ValueError):
                store.annotate(data,{'episode':0,'revision':0,'start':0,'end':120})
            with self.assertRaises(ValueError):
                validate_entry({'start':0,'end':120,'segments':[{'id':'bad','kind':'phase','start':100,'end':130,'label':'bad'}]},120,data.cameras)
        finally:data.close()

    def test_demo_control_has_schematic_and_no_device_ownership(self):
        engine=Engine(deepcopy(self.config),None)
        try:
            self.assertIsNone(engine.robot);self.assertFalse(engine.armed)
            state=engine.snapshot();self.assertTrue(state['model_view']['schematic'])
            self.assertIsNone(state['tcp'])
            with engine.lock:
                engine.arm('demo-test')
                engine.jog({'client':'demo-test','lease':engine.lease,'seq':1,'kind':'joint','joint':0,'direction':1})
                self.assertGreater(engine.target[0],0)
                with self.assertRaises(ValueError):
                    engine.jog({'client':'other','lease':engine.lease,'seq':2,'kind':'joint','joint':0,'direction':1})
                engine.halt();self.assertFalse(engine.armed)
        finally:engine.close()

    def test_training_preview_does_not_execute(self):
        argv=['train_policy.py','--policy','act','--dataset-root',str(self.root),'--output',str(self.base/'new-run')]
        with patch.object(sys,'argv',argv),patch('subprocess.run') as run:
            training_main();run.assert_not_called()
        self.assertFalse((self.base/'new-run').exists())
        args=argparse.Namespace(policy='smolvla',repo_id='local/task',dataset_root=self.root,
            output=self.base/'run',device='cuda',batch_size=2,steps=100,save_freq=50,pretrained=None)
        with self.assertRaises(ValueError):command(args)


if __name__=='__main__':unittest.main()
