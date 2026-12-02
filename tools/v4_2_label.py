import os,shutil,glob,sys
from ultralytics import YOLO
from PIL import Image,ImageDraw
S=sys.argv[1]; OUT='data/collect/v4_2'
SETS=[
 ('zero_nocap',f'{S}/zero_nocap',4,[3,4,7,9,10,13,15,18,20]),
 ('yellow_nocap',f'{S}/yellow_nocap',4,[8,9,10,11,13,15,16,20]),
]
EMPTY=set()
def main():
    m=YOLO('runs_v2/v4/weights/best.pt')
    os.makedirs(f'{OUT}/images',exist_ok=True);os.makedirs(f'{OUT}/labels',exist_ok=True);os.makedirs(f'{OUT}/check',exist_ok=True)
    for name,src,cls,drop in SETS:
        tiles=[]
        for f in sorted(glob.glob(src+'/*.jpg')):
            n=int(os.path.basename(f)[:6])
            if n in drop: continue
            stem=f'v4_2_{name}_{n:03d}'
            boxes=[]
            if (name,n) not in EMPTY:
                r=m.predict(f,conf=0.25,iou=0.5,agnostic_nms=True,verbose=False,max_det=(1 if True else 300))[0]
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
