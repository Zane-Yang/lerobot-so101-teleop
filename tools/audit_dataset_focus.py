#!/usr/bin/env python3
"""Sample wrist focus for triage; preserve raw data and never reject by score alone."""
import argparse
import json
from pathlib import Path
import sys

import av
import cv2
import numpy as np
from PIL import Image,ImageDraw

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'vla_workbench'))
from data_store import Dataset,atomic_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--report-dir',type=Path,required=True)
    args=parser.parse_args();ds=Dataset(args.root);out=args.report_dir;out.mkdir(parents=True,exist_ok=True)
    camera='observation.images.wrist'
    if camera not in ds.cameras:raise ValueError('No wrist camera in dataset')
    results=[]
    for eid,episode in sorted(ds.episodes.items()):
        n=int(episode['length']);indices=sorted(set(int(i) for i in np.linspace(.1,.9,9)*(n-1)))
        start=float(episode['videos/'+camera+'/from_timestamp']);fps=ds.info['fps']
        scores=[];thumbs=[];position=0
        with av.open(str(ds.video_path(eid,camera))) as container:
            for frame in container.decode(video=0):
                if position>=len(indices):break
                stamp=float(frame.pts*frame.time_base)
                if stamp < start+indices[position]/fps-.51/fps:continue
                if abs(stamp-(start+indices[position]/fps))>.51/fps:raise ValueError('Missing sampled aligned image')
                gray=frame.to_ndarray(format='gray');h,w=gray.shape
                center=gray[int(h*.2):int(h*.8),int(w*.2):int(w*.8)]
                full=float(cv2.Laplacian(gray,cv2.CV_64F).var());crop=float(cv2.Laplacian(center,cv2.CV_64F).var())
                scores.append({'frame':indices[position],'laplacian':full,'center_laplacian':crop})
                tile=Image.fromarray(frame.to_ndarray(format='rgb24'));tile.thumbnail((200,150));thumbs.append(tile)
                position+=1
        if len(scores)!=len(indices):raise ValueError('Sample EOF')
        strip=Image.new('RGB',(1800,180),'#111827');draw=ImageDraw.Draw(strip)
        for col,(tile,score) in enumerate(zip(thumbs,scores)):
            strip.paste(tile,(col*200,28));draw.text((col*200+3,4),f'ep={eid:03d} f={score["frame"]} L={score["center_laplacian"]:.1f}',fill='white')
        (out/'strips').mkdir(exist_ok=True);strip.save(out/'strips'/f'{eid:06d}.jpg',quality=85)
        centers=[s['center_laplacian'] for s in scores]
        results.append({'episode':eid,'median_center_laplacian':float(np.median(centers)),'p20_center_laplacian':float(np.quantile(centers,.2)),'scores':scores})
        if (eid+1)%32==0:print(f'focus {eid+1}/{len(ds.episodes)}',flush=True)
    ranking=sorted(results,key=lambda r:r['median_center_laplacian'])
    # Visual review both low whole-episode sharpness and transient low samples.
    candidates=list(dict.fromkeys([r['episode'] for r in ranking[:12]]+
                   [r['episode'] for r in sorted(results,key=lambda r:r['p20_center_laplacian'])[:8]]))
    for batch in range((len(candidates)+3)//4):
        subset=candidates[batch*4:batch*4+4];canvas=Image.new('RGB',(1800,180*len(subset)),'#111827')
        for row,eid in enumerate(subset):
            with Image.open(out/'strips'/f'{eid:06d}.jpg') as strip:canvas.paste(strip,(0,row*180))
        canvas.save(out/f'candidates_{batch+1}.jpg',quality=90)
    atomic_json(out/'focus_audit.json',{'source_root':str(ds.root),'source_fingerprint':ds.fingerprint,'samples_per_episode':9,
        'results':results,'lowest_median_episode_ids':[r['episode'] for r in ranking[:12]],'visual_review_candidates':candidates,
        'limits':'Laplacian depends on texture, distance, motion and lighting. Candidate ranking is not a universal blur threshold. No annotation or data changed.'})
    current=Dataset(ds.root);assert current.fingerprint==ds.fingerprint;current.close();ds.close()


if __name__=='__main__':main()
