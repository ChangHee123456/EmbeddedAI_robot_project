import os,re,shutil,glob,json,numpy as np
from PIL import Image
SRC=r"C:/Users/js033/OneDrive/바탕 화면/비전_추가촬영_라벨링"
V3=r"C:/Users/js033/EmbeddedAI_robot_project/data/v3"
OUT=r"C:/Users/js033/EmbeddedAI_robot_project/data/v4"
REMAP={0:0,1:1,2:2,3:3,4:4,5:6}
SPL={'train':'train','valid':'val','test':'test'}
def thumb(p):
    a=np.asarray(Image.open(p).convert('L').resize((32,32)),dtype=np.float32).ravel()
    a-=a.mean(); return a/(np.linalg.norm(a)+1e-6)
assert not os.path.exists(OUT)
# 1) copy v3
for d in ['images','labels']:
    shutil.copytree(f"{V3}/{d}",f"{OUT}/{d}")
v3imgs=sorted(glob.glob(f"{V3}/images/*/*"))
T3=np.stack([thumb(p) for p in v3imgs])
stats={'v3':{s:len(os.listdir(f"{V3}/images/{s}")) for s in ['train','val','test']},'added':{},'dup_old':[],'boxes_from_poly':0}
for s,ds in SPL.items():
    n=0
    for f in sorted(os.listdir(f"{SRC}/{s}/images")):
        base=re.sub(r'_(jpg|jpeg|png)\.rf\..*','',f)
        ip=f"{SRC}/{s}/images/{f}"
        if not re.match(r'^0000\d\d$',base):
            sim=float((T3@thumb(ip)).max())
            if sim>0.95: stats['dup_old'].append((f,round(sim,3))); continue
        lines=[]
        for l in open(f"{SRC}/{s}/labels/{os.path.splitext(f)[0]}.txt").read().splitlines():
            p=l.split()
            if not p: continue
            c=REMAP[int(p[0])]; v=list(map(float,p[1:]))
            if len(v)==4: x,y,w,h=v
            else:
                xs,ys=v[0::2],v[1::2]; stats['boxes_from_poly']+=1
                x1,x2,y1,y2=max(0,min(xs)),min(1,max(xs)),max(0,min(ys)),min(1,max(ys))
                x,y,w,h=(x1+x2)/2,(y1+y2)/2,x2-x1,y2-y1
            lines.append(f"{c} {x:.6f} {y:.6f} {w:.6f} {h:.6f}")
        nm="rf4_"+os.path.splitext(f)[0]
        shutil.copy(ip,f"{OUT}/images/{ds}/{nm}.jpg")
        open(f"{OUT}/labels/{ds}/{nm}.txt","w").write("\n".join(lines)+("\n" if lines else ""))
        n+=1
    stats['added'][ds]=n
open(f"{OUT}/data.yaml","w").write(f"path: {OUT}\ntrain: images/train\nval: images/val\ntest: images/test\nnames: ['AA', 'bball', 'bita500', 'cup', 'defective', 'eraser', 'square']\n".replace("'bball'","'ball'"))
stats['dup_old_count']=len(stats['dup_old'])
json.dump(stats,open(f"{OUT}/counts.json","w"),ensure_ascii=False,indent=1)
print({k:v for k,v in stats.items() if k!='dup_old'})
import collections
for ds in ['train','val','test']:
    c=collections.Counter(int(l.split()[0]) for f in glob.glob(f"{OUT}/labels/{ds}/*.txt") for l in open(f) if l.strip())
    print(ds,len(os.listdir(f"{OUT}/images/{ds}")),dict(sorted(c.items())))
