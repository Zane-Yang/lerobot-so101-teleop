"""Versioned, task-agnostic review labels. All ranges use source frames [start,end)."""
from copy import deepcopy
import json
import math
import uuid

KINDS = ('subtask', 'phase', 'state', 'quality', 'custom')
OUTCOMES = ('unknown', 'success', 'partial', 'failure')
SPLITS = ('unassigned', 'train', 'val', 'test')
CERTAINTIES = ('observed', 'inferred', 'unknown')


def integer(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(name+' 必须为整数')
    return value


def text(value, name, limit=2000):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{name} 必须为不超过 {limit} 字的文本')
    return value.strip()


def choice(value, values, name):
    if value not in values:
        raise ValueError(name+' 无效')
    return value


def attributes(value):
    if not isinstance(value, dict):
        raise ValueError('扩展属性必须是 JSON 对象')
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError('扩展属性只能包含有限的 JSON 数据') from None
    if len(encoded) > 20000:
        raise ValueError('扩展属性过长')
    return deepcopy(value)


def span(start, end, length):
    start, end = integer(start,'起始帧'),integer(end,'结束帧')
    if not 0 <= start < end <= length:
        raise ValueError('区间必须满足 0 ≤ start < end ≤ 帧数，end 不含')
    return start,end


def common(item):
    return {'id':text(item.get('id') or uuid.uuid4().hex,'标注 ID',100),
            'label':text(item.get('label',''),'标签',200),
            'entity':text(item.get('entity',''),'对象',200),
            'value':text(item.get('value',''),'状态值',1000),
            'certainty':choice(item.get('certainty','observed'),CERTAINTIES,'确定性'),
            'attributes':attributes(item.get('attributes',{}))}


def validate_entry(body, length, cameras):
    start,end = span(body['start'],body['end'],length)
    task = body.get('task',{})
    if not isinstance(task,dict):
        raise ValueError('任务信息必须是对象')
    result = {'start':start,'end':end,
              'status':choice(body.get('status','pending'),('pending','accepted','rejected'),'审核状态'),
              'outcome':choice(body.get('outcome','unknown'),OUTCOMES,'任务结果'),
              'split':choice(body.get('split','unassigned'),SPLITS,'数据划分'),
              'group':text(body.get('group',''),'隔离分组',200),
              'notes':text(body.get('notes',''),'备注',4000),
              'task':{key:text(task.get(key,''),'任务 '+key,4000) for key in ('name','instruction','goal','objects')},
              'attributes':attributes(body.get('attributes',{}))}
    for key in ('segments','markers','regions'):
        if not isinstance(body.get(key,[]),list) or len(body.get(key,[]))>2000:
            raise ValueError(key+' 必须是最多 2000 项的列表')
        if any(not isinstance(item,dict) for item in body.get(key,[])):
            raise ValueError(key+' 每项必须是对象')
    segments = []
    for item in body.get('segments',[]):
        value = common(item)
        if not value['label']:
            raise ValueError('区间标签不能为空')
        a,b = span(item['start'],item['end'],length)
        value.update(start=a,end=b,kind=choice(item.get('kind','subtask'),KINDS,'区间类型'),
                     parent_id=text(item.get('parent_id',''),'父级 ID',100),
                     outcome=choice(item.get('outcome','unknown'),OUTCOMES,'区间结果'))
        segments.append(value)
    indexed = {s['id']:s for s in segments}
    if len(indexed)!=len(segments):
        raise ValueError('区间 ID 重复')
    for segment in segments:
        seen={segment['id']};current=segment
        while current['parent_id']:
            parent=indexed.get(current['parent_id'])
            if parent is None or parent['id'] in seen:
                raise ValueError('父级区间不存在或形成循环')
            if not parent['start']<=current['start']<current['end']<=parent['end']:
                raise ValueError('子区间必须位于父区间内')
            seen.add(parent['id']);current=parent
    result['segments']=segments
    markers=[]
    for item in body.get('markers',[]):
        value=common(item);frame=integer(item['frame'],'事件帧')
        if not 0<=frame<length or not value['label']:
            raise ValueError('事件帧越界或标签为空')
        value.update(frame=frame);markers.append(value)
    result['markers']=markers
    regions=[]
    for item in body.get('regions',[]):
        value=common(item);frame=integer(item['frame'],'目标框帧')
        box=item.get('bbox',[])
        if not 0<=frame<length or item.get('camera') not in cameras:
            raise ValueError('目标框帧或相机无效')
        if not value['label'] or len(box)!=4 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in box):
            raise ValueError('目标框需要标签和四个有限坐标')
        x,y,w,h=box
        if not (0<=x<1 and 0<=y<1 and w>0 and h>0 and x+w<=1.000001 and y+h<=1.000001):
            raise ValueError('目标框必须位于图像内，使用归一化 x/y/宽/高')
        value.update(frame=frame,camera=item['camera'],bbox=list(map(float,box)));regions.append(value)
    result['regions']=regions
    return result


def clip_entry(entry, start, end):
    """Rebase labels to an exported contiguous clip; keep source lineage elsewhere."""
    value=deepcopy(entry);value.update(start=0,end=end-start)
    value['segments']=[]
    for item in entry.get('segments',[]):
        if item['start']<end and item['end']>start:
            segment=deepcopy(item)
            segment.update(start=max(start,item['start'])-start,end=min(end,item['end'])-start)
            value['segments'].append(segment)
    ids={s['id'] for s in value['segments']}
    for item in value['segments']:
        if item.get('parent_id') and item['parent_id'] not in ids:
            item['source_parent_id']=item['parent_id'];item['parent_id']=''
    for key in ('markers','regions'):
        value[key]=[{**deepcopy(item),'frame':item['frame']-start} for item in entry.get(key,[]) if start<=item['frame']<end]
    return value
