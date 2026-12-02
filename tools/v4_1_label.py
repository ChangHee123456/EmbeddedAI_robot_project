import os,shutil,glob,sys
from ultralytics import YOLO
from PIL import Image,ImageDraw
S=sys.argv[1]; OUT='data/collect/v4_1'
SETS=[  # (name, src dir, class id, drop list)
 ('dentball',f'{S}/balls',4,[9,11,13,18]),
 ('ball',f'{S}/nball',1,[9,25]),
 ('zero_high1',f'{S}/zero',2,[1,2,3,7,11,12,15]),
 ('zero_look',f'{S}/zero_look',2,[n for n in range(1,19)]),
 ('zero_high2',f'{S}/zero_high2',2,[4,5,12,15]),
]
EMPTY={('ball',5)}
def main():
    m=YOLO('runs_v2/v4/weights/best.pt')
    os.makedirs(f'{OUT}/images',exist_ok=True);os.makedirs(f'{OUT}/labels',exist_ok=True);os.makedirs(f'{OUT}/check',exist_ok=True)
    for name,src,cls,drop in SETS:
        tiles=[]
        for f in sorted(glob.glob(src+'/*.jpg')):
            n=int(os.path.basename(f)[:6])
            if n in drop: continue
            stem=f'v4_1_{name}_{n:03d}'
            boxes=[]
            if (name,n) not in EMPTY:
                r=m.predict(f,conf=0.25,iou=0.5,agnostic_nms=True,verbose=False,max_det=(1 if name.startswith("zero") else 300))[0]
                for b in r.boxes.xywhn.tolist(): boxes.append(b)
            shutil.copy(f,f'{OUT}/images/{stem}.jpg')
            open(f'{OUT}/labels/{stem}.txt','w').write(''.join(f'{cls} {x:.6f} {y:.6f} {w:.6f} {h:.6f}\n' for x,y,w,h in boxes))
            im=Image.open(f).convert('RGB');d=ImageDraw.Draw(im);W,H=im.size
            for x,y,w,h in boxes: d.rectangle([(x-w/2)*W,(y-h/2)*H,(x+w/2)*W,(y+h/2)*H],outline=(0,255,0),width=5)
            d.rectangle([0,0,170,34],fill='black');d.text((6,8),f'{n:02d} n={len(boxes)}',fill='yellow')
            tiles.append(im.resize((320,240)))
        for k in range(0,len(tiles),15):
            part=tiles[k:k+15];sh=Image.new('RGB',(5*320,((len(part)+4)//5)*240))
            for i,t in enumerate(part): sh.paste(t,((i%5)*320,(i//5)*240))
            sh.save(f'{OUT}/check/{name}_{k//15}.jpg')
        print(name,len(tiles))
if __name__=='__main__': main()
