#!/usr/bin/env python3
"""Print a native LeRobot training command; training requires explicit --execute."""
import argparse
from pathlib import Path
import shlex
import subprocess
import sys


def command(args):
    module='tools.smolvla_train' if args.policy=='smolvla' else 'lerobot.scripts.lerobot_train'
    cmd=[sys.executable,'-m',module,
         '--dataset.repo_id='+args.repo_id,'--dataset.root='+str(args.dataset_root.resolve()),
         '--dataset.video_backend=pyav','--policy.type='+args.policy,'--policy.device='+args.device,
         '--policy.push_to_hub=false','--output_dir='+str(args.output.resolve()),
         '--batch_size='+str(args.batch_size),'--steps='+str(args.steps),'--save_freq='+str(args.save_freq),
         '--wandb.enable=false']
    if args.policy=='smolvla':
        if args.pretrained is None:raise ValueError('SmolVLA requires --pretrained pointing to your local base policy')
        cmd+=['--policy.path='+str(args.pretrained.resolve()),'--policy.train_expert_only=true','--policy.freeze_vision_encoder=true']
    return cmd


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--policy',choices=['act','smolvla'],required=True)
    p.add_argument('--dataset-root',type=Path,required=True);p.add_argument('--repo-id',default='local/so101_task')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--pretrained',type=Path)
    p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--batch-size',type=int,default=2)
    p.add_argument('--steps',type=int,default=30000);p.add_argument('--save-freq',type=int,default=5000)
    p.add_argument('--execute',action='store_true');args=p.parse_args()
    if min(args.batch_size,args.steps,args.save_freq)<1:p.error('Batch size, steps and save frequency must be positive')
    cmd=command(args);print(shlex.join(cmd),flush=True)
    if args.execute:subprocess.run(cmd,check=True)
    else:print('Preview only. Add --execute to train in your compatible LeRobot environment.')


if __name__=='__main__':main()
