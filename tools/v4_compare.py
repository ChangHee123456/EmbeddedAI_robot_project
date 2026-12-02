import sys
from ultralytics import YOLO
def main():
    S=sys.argv[1]
    for d in ['all','new']:
        for m in ['v3','v4','v4_1','v4_2']:
            r=YOLO(f'runs_v2/{m}/weights/best.pt').val(data=f'{S}/cmp42/{d}.yaml',split='test',imgsz=640,batch=1,workers=0,verbose=False,plots=False,project=f'{S}/cmpruns42',name=f'{d}_{m}',exist_ok=True)
            ap={r.names[c]:round(float(r.box.ap50[k]),3) for k,c in enumerate(r.box.ap_class_index)}
            print(f'RES {d} {m} mAP50={r.box.map50:.3f} mAP50-95={r.box.map:.3f} P={r.box.mp:.3f} R={r.box.mr:.3f} {ap}',flush=True)
    for img in ['v4_sheet','v4_ball','v4_balls2','v4_newdent','v4_bottle_look','v4_bottle_high','v4_nocap']:
        out=[]
        for m in ['v3','v4','v4_1','v4_2']:
            r=YOLO(f'runs_v2/{m}/weights/best.pt').predict(f'{S}/{img}.jpg',conf=0.25,verbose=False)[0]
            out.append(m+':'+','.join(f'{r.names[int(c)]}{float(s):.2f}' for c,s in sorted(zip(r.boxes.cls.tolist(),r.boxes.conf.tolist()),key=lambda t:-t[1])))
        print('LIVE',img,' | '.join(out),flush=True)
if __name__=='__main__': main()
