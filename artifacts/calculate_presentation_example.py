"""Recalculate one saved ball example; pure math only, no robot imports."""
from pathlib import Path
import math, json, hashlib, argparse
ROOT=Path(__file__).resolve().parents[1]
manifest=json.loads((ROOT/'presentations/dofbot_vision_sorting/main_100mm_source_manifest.json').read_text(encoding='utf-8'))
relative='jetson/ctrl/calib/calib.json'
default=ROOT/'main-latest'/relative
if not default.exists():default=ROOT/relative
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--calib',type=Path,default=default,help='Calibration JSON from the pinned main commit')
raw=parser.parse_args().calib.read_bytes()
blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
expected=next(f['git_blob_sha'] for f in manifest['files'] if f['path']==relative)
if blob!=expected:raise SystemExit('Calibration differs from pinned main. Supply its original calib.json with --calib.')
c=json.loads(raw)
H=c['H']; s=c['look_pose'];q2=90-s[1];q3=90-s[2];q4=90-s[3]
a2,a3,a4=map(math.radians,[q2,q2+q3,q2+q3+q4])
r=82.85*math.sin(a2)+82.85*math.sin(a3)+50*math.sin(a4)
cz=107.5+82.85*math.cos(a2)+82.85*math.cos(a3)+50*math.cos(a4)
yaw=math.radians(s[0]-90);cx,cy=r*math.cos(yaw),r*math.sin(yaw)
box=[204,198,380,379];u=(box[0]+box[2])/2;v=(box[1]+box[3])/2
def floor(u,v):
    p=[row[0]*u+row[1]*v+row[2] for row in H]
    return p[0]/p[2],p[1]/p[2]
px,py=floor(u,v);k=(cz-40/2)/cz
x,y=cx+(px-cx)*k,cy+(py-cy)*k
lx,ly=floor(box[0],v);rx,ry=floor(box[2],v)
width=math.hypot(rx-lx,ry-ly)*k
z=max(10,min(30,width/2))
rr=math.hypot(x,y);gx,gy=x+15*x/rr,y+15*y/rr
out={'basis':'Recalculation from pinned main constants and the saved pre-sort ball box, not a new measurement or new motion.',
     'source_main':manifest['source_commit'],'calibration_git_blob_sha':blob,
     'box_px':box,'look_pose':s,'camera_estimate_mm':[cx,cy,cz],'bbox_center_px':[u,v],
     'H_floor_projection_mm':[px,py],'height_factor':k,'height_corrected_xy_mm':[x,y],
     'width_estimate_mm':width,'grasp_z_mm':z,'round_forward_mm':15,
     'round_adjusted_xy_mm':[gx,gy],'CORR_mm':[15,0,8],'ik_target_after_CORR_mm':[gx+15,gy,z+8]}
(ROOT/'presentations/dofbot_vision_sorting/recalculated_ball_example.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False))
