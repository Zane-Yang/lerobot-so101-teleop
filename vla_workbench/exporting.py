"""Deterministic export plans: quality cuts, group splits and contiguous world-model windows."""
from copy import deepcopy
import hashlib
import json
from annotations import OUTCOMES, SPLITS, span

PRESETS=('act','vla','world_model','custom')


def normalize_options(dataset, options):
    o=deepcopy(options or {})
    preset=o.get('preset','custom')
    if preset not in PRESETS:
        raise ValueError('未知导出用途')
    scope=o.get('scope','episodes')
    if scope not in ('episodes','subtasks','phases'):
        raise ValueError('导出范围无效')
    outcomes=o.get('outcomes',list(OUTCOMES))
    splits=o.get('splits',list(SPLITS))
    if not isinstance(outcomes,list) or not outcomes or any(x not in OUTCOMES for x in outcomes):
        raise ValueError('至少选择一种有效的任务结果')
    if not isinstance(splits,list) or not splits or any(x not in SPLITS for x in splits):
        raise ValueError('至少选择一种有效的数据划分')
    cameras=o.get('cameras',dataset.cameras)
    if not isinstance(cameras,list) or len(set(cameras))!=len(cameras) or any(x not in dataset.cameras for x in cameras):
        raise ValueError('导出相机无效')
    if not isinstance(o.get('segment_label',''),str) or len(o.get('segment_label',''))>200:
        raise ValueError('区间筛选标签无效')
    prompt=o.get('prompt','original')
    if prompt not in ('original','instruction','segment') or (prompt=='segment' and scope=='episodes'):
        raise ValueError('子任务指令仅用于区间导出')
    exclude=o.get('exclude_quality',[])
    if not isinstance(exclude,list) or len(exclude)>100 or any(not isinstance(x,str) or len(x)>200 for x in exclude):
        raise ValueError('质量排除标签无效')
    result={'preset':preset,'scope':scope,'outcomes':sorted(set(outcomes)),
            'splits':sorted(set(splits)),'cameras':cameras,'prompt':prompt,
            'segment_label':o.get('segment_label','').strip(),'exclude_quality':exclude,
            'context':o.get('context',8),'horizon':o.get('horizon',8),'stride':o.get('stride',4)}
    for name in ('context','horizon','stride'):
        v=result[name]
        if isinstance(v,bool) or not isinstance(v,int) or not 1<=v<=10000:
            raise ValueError('时序窗口参数必须为 1–10000 的整数')
    return result


def subtract(start,end,cuts):
    ranges=[(start,end)]
    for a,b in sorted(cuts):
        next_ranges=[]
        for lo,hi in ranges:
            if b<=lo or a>=hi:
                next_ranges.append((lo,hi));continue
            if lo<a:next_ranges.append((lo,a))
            if b<hi:next_ranges.append((b,hi))
        ranges=next_ranges
    return ranges


def export_plan(dataset, document, options=None):
    if dataset.fingerprint!=document['source_fingerprint'] or document.get('stale'):
        raise ValueError('源数据指纹不一致，拒绝导出')
    o=normalize_options(dataset,options)
    groups={};clips=[];skipped=0
    # A group must have one assignment, even when only one split is requested.
    for eid,entry in document.get('episodes',{}).items():
        group=entry.get('group') or f'{dataset.id}:{eid}'
        split=entry.get('split','unassigned')
        if split not in SPLITS:
            raise ValueError('标注包含无效数据划分')
        previous=groups.setdefault(group,split)
        if previous!=split:
            raise ValueError(f'隔离分组 {group} 跨多个数据划分，请统一后导出')
    for eid,entry in sorted(document.get('episodes',{}).items(),key=lambda item:int(item[0])):
        if entry.get('status')!='accepted' or entry.get('split','unassigned') not in o['splits']:
            continue
        rows,warnings=dataset.episode(int(eid))
        if warnings:
            raise ValueError(f'episode {eid} 有结构异常，拒绝导出：'+ '; '.join(warnings))
        lo,hi=span(entry['start'],entry['end'],len(rows))
        if o['scope']=='episodes':
            candidates=[{'start':lo,'end':hi,'label':'','id':'','outcome':entry.get('outcome','unknown')}]
        else:
            kind='subtask' if o['scope']=='subtasks' else 'phase'
            candidates=[s for s in entry.get('segments',[]) if s['kind']==kind and (not o['segment_label'] or s['label']==o['segment_label'])]
        cuts=[(s['start'],s['end']) for s in entry.get('segments',[]) if s['kind']=='quality' and s['label'] in o['exclude_quality']]
        for candidate in candidates:
            if candidate.get('outcome','unknown') not in o['outcomes']:
                skipped+=1;continue
            start,end=max(lo,candidate['start']),min(hi,candidate['end'])
            if start>=end:continue
            task=entry.get('task',{}).get('instruction','').strip()
            if o['prompt']=='instruction' and not task:
                raise ValueError(f'episode {eid} 缺少完整任务指令')
            for a,b in subtract(start,end,cuts):
                windows=max(0,1+(b-a-o['context']-o['horizon'])//o['stride']) if o['preset']=='world_model' else 0
                if o['preset']=='world_model' and not windows:
                    skipped+=1;continue
                clips.append({'source_episode':int(eid),'start':a,'end':b,
                              'segment_id':candidate.get('id',''),'label':candidate.get('label',''),
                              'outcome':candidate.get('outcome','unknown'),
                              'split':entry.get('split','unassigned'),
                              'group':entry.get('group') or f'{dataset.id}:{eid}',
                              'instruction':candidate['label'] if o['prompt']=='segment' else task if o['prompt']=='instruction' else None,
                              'windows':windows})
    if not clips:
        raise ValueError('没有符合条件的连续片段；请检查审核、结果、划分和区间标签')
    digest={'source':dataset.fingerprint,'revision':document['revision'],'options':o,'clips':clips}
    result={'options':o,'clips':clips,'episodes':len(clips),'frames':sum(c['end']-c['start'] for c in clips),
            'windows':sum(c['windows'] for c in clips),'skipped':skipped,
            'splits':{s:sum(c['split']==s for c in clips) for s in SPLITS},
            'plan_hash':hashlib.sha256(json.dumps(digest,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            'warnings':[]}
    if result['splits']['unassigned']:
        result['warnings'].append('存在未划分片段；训练前请按源 episode／隔离分组分配数据，不能随机拆相邻帧。')
    if result['splits']['val'] or result['splits']['test']:
        result['warnings'].append('包含验证／测试样本；LeRobot 不会自动读取划分 JSON。训练集请单独导出，或在训练端显式按清单过滤并使用训练集统计。')
    if o['preset']=='world_model':
        result['warnings'].append('输出 LeRobot 连续片段和窗口 JSONL 索引；尚需模型数据适配器。时间戳来源为原数据，不代表传感器硬同步。')
    if o['preset']=='vla':
        result['warnings'].append('输出通用 LeRobot 数据；π 等模型仍需相机键、动作单位和归一化适配。')
    return result
