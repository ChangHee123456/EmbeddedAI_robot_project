"""Detailed, editable engineering presentation with diagrams and real code.
All calculations are offline reproductions. No camera or robot access occurs.
"""
from pathlib import Path
base=Path(__file__).with_name('build_dofbot_main_100mm.py')
exec(compile(base.read_text(encoding='utf-8').split('# 01\n',1)[0],str(base),'exec'),globals())
import math, re
case=json.loads((OUT/'recalculated_ball_example.json').read_text(encoding='utf-8'))
history=json.loads((ROOT/'docs/deployments/calibration-history-verified-20261122.json').read_text(encoding='utf-8'))
run=json.loads((ROOT/'grasp_integration/pick_attempts/v3-live-sort-20261122.json').read_text(encoding='utf-8'))

# Measure text with the installed fonts before placing it. Keep body text >=14pt.
raw_text=text
fits=[]
def text(x,y,w,h,value,size=18,color=TEXT,bold=False,font=FONT,align=None):
    value=str(value).replace('−','-').replace('≈',' 약 ');initial=size
    filename=('consolab.ttf' if bold else 'consola.ttf') if font=='Consolas' else ('malgunbd.ttf' if bold else 'malgun.ttf')
    while True:
        f=ImageFont.truetype('C:/Windows/Fonts/'+filename,max(1,round(size*120/72)))
        n=0
        for paragraph in value.split('\n'):
            n+=1;buf=''
            for char in paragraph:
                if buf and f.getlength(buf+char)>(w-.04)*120:n+=1;buf=char
                else:buf+=char
        height=n*size*120/72*1.3*1.12+max(0,len(value.split('\n'))-1)*10
        if height<=(h-.04)*120+2:break
        size-=.5
        if size<(9 if initial<14 else 14):raise ValueError(('Text too dense',len(prs.slides),value[:70]))
    if size!=initial:fits.append({'slide':len(prs.slides),'text':value[:50],'from':initial,'to':size})
    return raw_text(x,y,w,h,value,size,color,bold,font,align)

def new(chapter,title,subtitle,source,notes,dark=False):
    global current
    current=prs.slides.add_slide(prs.slide_layouts[6]);current.background.fill.solid()
    current.background.fill.fore_color.rgb=rgb(NAVY if dark else BG)
    rect(0,0,.12,7.5,TEAL);rect(.6,.39,.35,.05,GOLD)
    text(1.05,.25,11.5,.34,chapter,11,'80D3D0' if dark else TEAL,True)
    text(.65,.85,12,.7,title,29,WHITE if dark else NAVY,True)
    text(.68,1.56,11.95,.43,subtitle,14,'C5D4E0' if dark else MUTED)
    line(.68,6.91,12.65,6.91,'42576C' if dark else LINE,.7)
    text(.68,7.02,11.45,.25,source,9,'B0C2D2' if dark else MUTED)
    text(12.18,7.0,.45,.3,f'{len(prs.slides):02}',11,'80D3D0' if dark else TEAL,True,align=PP_ALIGN.RIGHT)
    pages.append({'slide':len(prs.slides),'section':chapter,'title':title,'subtitle':subtitle,'source':source,'notes':notes})
    current.notes_slide.notes_text_frame.text=notes+'\n\n[근거] '+source
def panel(x,y,w,h,heading,body,accent=TEAL,size=18):
    rect(x,y,w,h,WHITE,radius=True);rect(x,y,.055,h,accent)
    if h<1.5:
        text(x+.18,y+.09,w-.36,.44,heading,18,accent,True)
        text(x+.18,y+.67,w-.36,h-.79,body,size)
    else:
        text(x+.18,y+.15,w-.36,.48,heading,20,accent,True)
        text(x+.18,y+.85,w-.36,h-.98,body,size)
def note(value,y=6.28,color=TEAL):
    rect(.7,y,11.95,.46,'E1F0EF' if color==TEAL else 'FFF0DA',radius=True)
    text(.88,y+.045,11.55,.34,value,13,color,True)
def circle(x,y,r,fill=WHITE,stroke=TEAL):
    s=current.shapes.add_shape(MSO_SHAPE.OVAL,Inches(x-r),Inches(y-r),Inches(r*2),Inches(r*2))
    s.fill.solid();s.fill.fore_color.rgb=rgb(fill);s.line.color.rgb=rgb(stroke);s.line.width=Pt(1.5);return s
def codebox(lines,x=.72,y=2.16,w=7.4,h=4.1,title='메인 코드 핵심 발췌',focus=(),size=15.5):
    rect(x,y,w,h,CODE,radius=True);text(x+.2,y+.12,w-.4,.32,title,10,'8ED2D0',True)
    step=min(.36,(h-.64)/len(lines))
    for i,value in enumerate(lines,1):
        yy=y+.56+(i-1)*step
        if i in focus:rect(x+.12,yy-.01,w-.24,step,'294B60',radius=True)
        text(x+.18,yy,.32,step,str(i),10,'78A2B9',font='Consolas')
        text(x+.6,yy,w-.8,step,value,size,'F1F5FA',font='Consolas')
def side(heading,body,y=2.16,h=4.1):panel(8.45,y,4.18,h,heading,body,size=17.5)
def label(x,y,w,value,color=TEXT,size=15):text(x,y,w,.4,value,size,color,True)

# 01: strong cover; the photo is an unmodified on-site frame.
new('DOFBOT / VISION TO ACTION','카메라가 찾은 물체를 실제로 잡고 분류하기','인식·위치 보정·역기구학·파지·분류를 연결한 구현 과정',
    'main 881ec17 · 100mm 배치 / 초기 마커 ID 1·2 · 현장 실행 기록',
    '이 프로젝트는 물체를 찾는 비전과 실제로 물체를 옮기는 제어를 연결한 작업입니다. 화면에서 ball을 검출해도 로봇이 바로 잡을 수는 없습니다. 화면 위치를 실제 위치로 바꾸고, 목표 위치를 관절각으로 바꾸고, 집게가 물체를 잡을 조건을 맞추어야 합니다. 발표에서는 각 단계에서 어떤 문제가 있었고 어떤 코드로 연결했는지 실제 근거와 함께 설명하겠습니다.',dark=True)
text(.78,2.5,5.7,2.0,'보이는 위치를\n움직일 수 있는 목표로',30,WHITE,True)
text(.8,4.7,5.5,.9,'시트 100mm · 두 마커의 모서리 8점\n메인 구현과 계산 재현 예시',19,'BBD2DF')
text(.8,6.12,5.5,.35,'팀명 / 발표자: __________________',14,'BBD2DF')
rect(6.9,2.2,5.7,4.35,'294155',radius=True)
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),7.03,2.28,5.44,4.08)

# 02
new('01 / 문제와 목표','검출 성공만으로 파지까지 되는 것은 아니다','프로젝트의 핵심은 “이름 → 위치 → 자세 → 접촉 → 목적지”를 연결하는 것입니다.',
    'main: control_guide.md §3 · detect_bridge.py · dofbot_arm.py · sort_l2.py',
    '우리는 정상 여섯 품목과 불량을 나눠 옮기려 했습니다. 비전은 물체 이름과 화면 상자를 알려주지만 실제 작업대 거리나 손목 자세는 알려주지 않습니다. 특히 카메라가 팔에 달려 있어 관측 자세가 달라지면 같은 물체도 다르게 보입니다. 물체 위치가 맞더라도 집게 중심이나 높이가 맞지 않으면 잡히지 않습니다. 그래서 이 연결을 단계별로 나눠 구현했습니다.')
for i,(heading,body) in enumerate([('무엇인가?','AA·탁구공·비타500·컵\n지우개·노랑 큐브 / defective'),('어디에 있는가?','픽셀 위치를 로봇 기준\n작업대 좌표(mm)로 변환'),('어떻게 잡고 놓는가?','접근·집게·운반을 실행\n정상 우측 / 불량 좌측')]):
    panel(.72+i*4.1,2.22,3.78,3.65,heading,body,size=19)
note('물체를 찾는 문제와 손끝을 정확히 보내는 문제를 나눠서 해결했습니다.')

# 03
new('02 / 시스템 구조','한 개의 비전 서버와 네 개의 제어 역할을 연결했다','각 단계가 주고받는 값을 명확히 하여 실패 지점을 추적합니다.',
    'main: APPLY_LATEST.md · detect_bridge.py · dofbot_kin.py · dofbot_arm.py · sort_l2.py',
    '현장 서버가 카메라와 TensorRT 엔진을 담당하고 공유 JSON에 검출 결과를 기록합니다. detect_bridge는 새 결과를 읽어 H와 높이 보정으로 실제 좌표를 구합니다. dofbot_kin은 역기구학을, dofbot_arm은 서보 명령과 파지 경로를 담당합니다. sort_l2가 후보 선택부터 목적지와 로그까지 전체 순서를 관리합니다. 제어기가 카메라나 엔진을 중복으로 실행하지 않는 것이 중요합니다.')
items=[('USB 카메라 + TensorRT','영상 → 상자·이름·신뢰도'),('detect_bridge','픽셀 → 높이 보정된 (x,y)'),('dofbot_kin / arm','(x,y,z) → 각도 → 파지 동작'),('sort_l2','후보·목적지 선택 → 기록·재관측')]
for i,(a,b) in enumerate(items):
    x=.75+(i%2)*6.14;y=2.18+(i//2)*2
    panel(x,y,5.75,1.75,a,b,size=17)
    if i%2==0:arrow(x+5.83,y+.7,.2,.24)
line(9.75,3.93,9.75,4.07);line(9.75,4.07,3.6,4.07);line(3.6,4.07,3.6,4.18)
note('데이터 흐름: 검출 JSON → 실제 좌표 → 파지 계획 → 서보 명령 → 실행 로그',y=6.38)

# 04
new('03 / 실제 환경의 비전','학습 환경과 로봇 환경의 차이부터 줄였다','초기 높은 지표를 그대로 믿지 않고 실제 로봇 카메라 사진으로 개선했습니다.',
    'main: vision_2nd_model_validation.md §1–4 · vision_3rd_model.md',
    '2차 보고서는 초기 모델의 높은 지표가 학습과 검증에 같은 사진을 쓴 결과였다고 설명합니다. 실제 로봇은 폰과 다른 카메라, 비스듬한 시점, 매트 배경을 사용했습니다. 파란 슬리브 지우개처럼 외형도 달랐습니다. 이후 실제 카메라를 고정하고 사람이 배치를 바꾸며 촬영했고 빈 배경과 사람 검토를 추가했습니다. 최신 v3 결과는 학습에 쓰지 않은 Test 54장 기준으로 제시되어 있습니다.')
panel(.72,2.2,3.5,3.8,'발견한 문제','폰·흰 종이 학습\n로봇·매트 환경과 차이\n물체 외형·잘림도 다름\n\n초기 지표만으로\n실사용 성능을 설명하기 어려움',accent=GOLD,size=18)
arrow(4.35,3.8,.42,.3)
panel(4.92,2.2,3.55,3.8,'데이터를 바꾼 방법','로봇 관측 자세 고정\n사람이 물체 배치·방향 변경\n배경·빈 장면 다양화\n\n사진만 보고 판단하기\n어려운 정답은 제외',size=18)
arrow(8.6,3.8,.42,.3)
panel(9.16,2.2,3.45,3.8,'최신 v3 근거','Train 566 / Val 71\nTest 54장 유지\n\nmAP50: 0.964\n비타500 AP50: 0.858\n비타500 Test는 5개뿐',size=18)
note('검출 지표는 로봇 파지 성공률과 구분합니다.',y=6.38)

# 05
new('04 / Jetson 실행 구조','학습 결과를 엔진으로 바꾸고 검출 결과를 공유했다','노트북에서 학습하고 Jetson에서 USB 카메라 영상을 처리합니다.',
    'main: vision_3rd_model.md · APPLY_LATEST.md · 현장 서버 보존 주의사항',
    'v3는 YOLO11n 기반으로 기존 v2c 가중치에서 이어 학습한 모델입니다. ONNX 파일을 Jetson에서 FP16 TensorRT 엔진으로 변환해 현장 서버가 사용합니다. 서버는 웹 화면과 검출 JSON을 동시에 제공합니다. 현장 서버에는 제어 연동용 내보내기가 추가되어 있어 저장소 기본 서버로 덮어쓰지 않습니다. H.npy와 calib.json도 현장 보정값이므로 배포 때 보존했습니다.')
for i,(a,b) in enumerate([('노트북','사진·정답 → 학습\nvision_v3.onnx'),('Jetson','trtexec FP16 변환\nv3.engine'),('현장 서버','웹 화면 + 검출 JSON\n제어기는 JSON만 읽음')]):
    panel(.72+i*4.1,2.23,3.78,2.18,a,b,size=18)
    if i<2:arrow(4.57+i*4.1,3.08,.19,.26)
codebox(['trtexec --onnx=vision_v3.onnx', '        --saveEngine=v3.engine --fp16'],.74,4.75,7.95,1.35,'실제 변환 명령의 핵심 옵션',size=15)
text(9.0,4.85,3.45,1.1,'카메라·엔진을\n제어기에서 다시 열지 않음',18,TEAL,True)

# 06
new('05 / 입력 데이터와 시간','상자·이름만 읽는 것이 아니라 새 프레임인지 확인한다','팔이 움직이는 동안의 오래된 결과를 다시 쓰지 않도록 시각을 확인합니다.',
    'main: detect_bridge.py read_dets()/detect()/enrich()',
    '검출 JSON에는 t,w,h,dets가 들어 있습니다. dets의 각 항목은 상자 네 좌표, 신뢰도, 이름입니다. read_dets는 지정 시각 after보다 새로운 결과를 기다립니다. 기본 0.5초 안정 대기 뒤 세 프레임 중 검출 수가 가장 많은 프레임을 선택합니다. 이는 물체 추적이나 프레임 간 투표가 아니라 간단한 선택 방식입니다. 방향 분석용 원본은 서버에 따로 요청해 받습니다.')
codebox(['{','  "t": 1795342662.0,','  "w": 640, "h": 480,','  "dets": [[204, 198, 380, 379,','            0.94, "ball"]]','}','','d = read_dets(after=t)'],title='공유 데이터 형식 + 실제 호출 · 시각·점수는 설명 예시',focus=[4,5,8])
side('이 데이터가 의미하는 것','상자: 화면의 물체 영역\n이름: ball 또는 defective 등\n신뢰도: 검출의 확신 정도\n\nt: 결과 생성 시각\n팔이 멈춘 뒤의 결과만 사용')

# 07: dimensions are drawn with the same scale in X and Y.
new('06 / 실제 보정 배치','베이스 회전축에서 시트 가까운 변까지 100mm','거리의 기준은 로봇 케이스나 카메라가 아니라 베이스 회전축입니다.',
    'main control_guide.md · 초기 현장 보정 메타데이터: sheet near edge 100mm, centered',
    '초기 보정 시트는 베이스 회전축에서 정면으로 100mm 떨어진 가까운 변을 기준으로 정면 중앙에 배치했습니다. 이것은 마커 중심까지의 거리가 아닙니다. 마커 1,2의 중심은 시트 안쪽의 x=283mm, y=±86.5mm에 있습니다. 가까운 변 기준과 마커 좌표를 혼동하면 작업대 좌표 전체가 밀립니다. 그림은 실제 시트 치수 비율을 반영한 위에서 본 배치입니다.')
panel(.72,2.17,5.35,4.12,'배치가 좌표의 기준이 된다','베이스: 원점 (0,0)\n로봇 정면: +x\n로봇 왼쪽: +y\n\n시트 가까운 변: x=100mm\n사용 마커 중심: x=283mm\ny=+86.5 / -86.5mm',size=18)
bx,by,sc=9.55,6.0,.012
rect(bx-148.5*sc,by-310*sc,297*sc,210*sc,'E1EAF1',LINE)
line(bx,by,bx,2.06,'96A9B9',1);label(bx+.1,2.02,1.4,'+x 정면',TEAL,12)
for yy,ident in [(86.5,1),(-86.5,2)]:
    xx=bx-yy*sc;ty=by-283*sc;rect(xx-.18,ty-.18,.36,.36,NAVY);label(xx-.37,ty+.27,.85,'ID '+str(ident),size=13)
line(7.35,by,7.35,by-100*sc,GOLD,2)
line(7.22,by,7.6,by,GOLD,1);line(7.22,by-100*sc,7.6,by-100*sc,GOLD,1)
text(6.4,5.20,.88,.74,'100\nmm',15,GOLD,True)
circle(bx,by,.12,NAVY,NAVY);label(bx+.23,5.83,2.3,'베이스 회전축',size=12)
text(8.05,4.39,3.35,.36,'시트 가까운 변: x=100mm',13,TEAL,True,align=PP_ALIGN.CENTER)
note('A4 가로: 좌우 297mm × 앞뒤 210mm / 마커 중심 좌표와 100mm 배치값은 다릅니다.',y=6.38)

# 08
new('07 / 마커 2개가 제공한 정보','두 중심점이 아니라 두 마커의 모서리 8점을 썼다','각 모서리마다 픽셀 좌표와 실제 mm 좌표를 같은 순서로 짝지었습니다.',
    '현장 이전 calib.json: aruco(PC) id1,id2 corners 8pts · 2026-11-21 17:20:30',
    '현장 이전 보정 파일을 직접 확인하면 ID1,ID2의 corners 8pts라고 기록되어 있습니다. 네모 마커 하나가 네 모서리를 제공하므로 두 개에서 여덟 대응점을 얻었습니다. 이 기록은 main의 네 마커 중심 기본 스크립트와 다른 실제 적용 방식입니다. 예를 들어 화면 48,348픽셀과 작업대 298,101.5mm는 같은 마커 모서리에 대한 대응 입력입니다. 이것을 새로 측정한 물체 좌표나 H를 통과한 정확한 결과라고 섞지 않습니다.')
for x,title in [(1.18,'ID 1'),(4.6,'ID 2')]:
    rect(x,2.7,2.1,1.8,NAVY,radius=True);text(x+.25,3.28,1.6,.55,title,25,WHITE,True,align=PP_ALIGN.CENTER)
    for k,(xx,yy) in enumerate([(x,2.7),(x+2.1,2.7),(x+2.1,4.5),(x,4.5)],1):circle(xx,yy,.07,GOLD,GOLD)
text(1.05,4.88,5.9,.65,'2개 × 모서리 4개 = 대응점 8개',23,TEAL,True,align=PP_ALIGN.CENTER)
panel(7.55,2.25,5.04,3.75,'실제 보정 입력 한 쌍','화면의 같은 모서리\n(48, 348) px\n\n작업대의 같은 모서리\n(298, 101.5) mm',size=20)
note('마커는 물체 이름을 찾는 표식이 아니라, 화면과 작업대 위치를 연결하는 기준입니다.')

# 09
new('08 / 보정값 생성과 사용','H를 만드는 단계와 사용하는 단계를 나눴다','보정할 때 기준점으로 만들고, 물체를 처리할 때 같은 변환을 적용합니다.',
    'main: calib_from_markers.py findHomography · detect_bridge.py pix2floor() · 실제 입력은 현장 8점',
    '첫 단계는 알고 있는 기준점으로 변환 H를 만드는 것입니다. 같은 순서의 픽셀 배열과 실제 좌표 배열을 findHomography에 넣어 H를 저장합니다. 둘째 단계는 저장된 H에 물체의 영상점을 넣는 것입니다. 동차 좌표의 마지막 성분으로 나누면 실제 x,y가 나옵니다. 네 마커 기본 스크립트를 실제 두 마커 실행 코드라고 소개하지 않고, 공통 계산 함수와 현장 입력 방식의 차이를 구분했습니다.')
panel(.72,2.18,5.7,1.23,'만들기 · 기준점 대응','알고 있는 8쌍의 픽셀 ↔ 실제 좌표',size=17)
panel(6.78,2.18,5.83,1.23,'사용하기 · 물체 위치','새로 검출한 물체의 픽셀 → 작업대 mm',size=17)
codebox(['H, _ = cv2.findHomography(px, wd)','np.save("H.npy", H)'],.73,3.72,5.7,1.65,'보정 계산의 핵심 · px/wd 입력은 실제 대응점',size=14.5)
codebox(['p = H.dot([u, v, 1.0])','x, y = p[0]/p[2], p[1]/p[2]'],6.8,3.72,5.8,1.65,'pix2floor()의 실제 계산',size=14.5)
note('입력·출력 단위: u,v는 픽셀 / x,y는 베이스 기준 mm')

# 10
new('09 / 이동 카메라와 보정 이력','카메라 자세가 바뀌면 H도 같은 조건으로 맞춰야 한다','초기 100mm 보정과 현재 main에 저장된 보정은 서로 다른 시점입니다.',
    '현장 이전 calib.json → main calib/calib.json · calib_by_cube.py · dofbot_arm.py LOOK',
    '카메라가 팔에 고정되어 있어 관절각을 바꾸면 작업대가 다르게 투영됩니다. 초기에는 100mm 시트와 두 마커로 보정했고 관측 자세는 86,140,0,1,90도였습니다. 이후 새 자세 86,126,0,1,90도에서 큐브를 일곱 목표 위치에 놓아 H를 갱신했습니다. 현재 메인 파일은 이 후속 값을 저장합니다. 팔이 명령받은 목표가 독립 실측 정답이라고 보장할 수 없으므로 맞춤 잔차만으로 실제 정확도를 단정하지 않습니다.')
items=[('17:20 · 초기','시트 100mm\n마커 2개 모서리 8점\nLOOK: [86,140,0,1,90]'),('18:37 · 갱신','큐브 7개 목표 위치\n새 관측 자세에서 대응\nLOOK: [86,126,0,1,90]'),('운용 원칙','calib.json에서 LOOK 읽기\n관측 자세 복귀 후 새 영상\nH와 자세를 한 쌍으로 관리')]
for i,(a,b) in enumerate(items):
    panel(.72+i*4.1,2.4,3.78,3.3,a,b,size=17)
    if i<2:arrow(4.57+i*4.1,3.8,.18,.25)
note('두 기록을 같은 자세에서 수행한 한 번의 보정처럼 합치지 않았습니다.')

# 11
new('10 / 높이로 생기는 위치 오차','상자 중심을 바닥 점으로 생각하면 더 먼 곳을 가리킨다','전체 높이는 영상점 보정에, 파지 높이는 집게 동작 목표에 사용합니다.',
    'main: detect_bridge.py HEIGHT/CAM/detect() · 저장된 공 예시의 오프라인 재계산',
    'H는 바닥에 맞춘 변환입니다. 공의 중심은 바닥보다 높기 때문에 같은 영상 광선을 바닥까지 연장하면 실제 중심보다 먼 위치를 가리킵니다. 코드에서는 상자 중심이 전체 높이의 절반이라고 근사하고 카메라 위치를 이용해 보정합니다. 저장된 예시에서 바닥 투영 x 약 219.5mm가 높이 보정 뒤 200.8mm가 됩니다. 이 절반 높이는 영상점의 근사이며 이미 지정한 파지 높이를 다시 반으로 나누는 과정이 아닙니다.')
panel(.72,2.16,5.4,4.12,'코드가 가정하는 것','탁구공 전체 높이: 40mm\n상자 중심의 높이 근사: 20mm\n카메라 높이 추정: 약 183.3mm\n\n바닥 투영: x≈219.5mm\n높이 보정: x≈200.8mm\n차이: 약 18.7mm',size=18)
line(6.7,5.66,12.4,5.66,MUTED,1.5)
cc=(7.25,2.37);pp=(10.33,5.66)
line(*cc,*pp,GOLD,2);line(7.25,2.37,7.25,5.66,LINE,1)
circle(10.0,5.30,.36,WHITE,TEAL);circle(*cc,.08,NAVY,NAVY)
line(*cc,*pp,GOLD,2);circle(10.0,5.3,.045,TEAL,TEAL)
line(10.0,5.3,10.0,5.66,TEAL,1.5);circle(10.33,5.66,.05,GOLD,GOLD)
label(6.93,2.02,1.5,'카메라 C',size=14)
text(10.9,2.16,1.5,.34,'설명용 도식',11,MUTED)
text(10.57,4.73,1.8,.9,'물체 중심은\n바닥 위에 있음',15,TEAL,True)
text(7.0,5.95,2.8,.45,'실제 중심 쪽으로 보정',13,TEAL,True)
text(10.01,5.95,2.5,.45,'광선을 바닥까지 연장',13,GOLD,True)
note('닮은삼각형으로 보정: C + (바닥투영 − C) × (카메라높이 − 영상점높이) / 카메라높이',y=6.38)

# 12
new('11 / 하나의 물체를 끝까지 추적','저장된 공 상자 하나가 어떤 목표로 바뀌는지 재계산했다','신규 실측·신규 로봇 동작이 아니라 main 수식과 저장 자료를 이용한 계산 재현입니다.',
    'recalculated_ball_example.json · main calib.json / detect_bridge.py / sort_l2.py / dofbot_arm.py',
    '저장된 박스 204,198,380,379의 중심은 292,288.5픽셀입니다. H만 적용하면 219.5,-2.1mm이고 높이 보정 후 200.8,-2.2mm입니다. 같은 상자의 폭은 약 42.7mm로 추정되고 둥근 물체 규칙은 그 절반인 21.4mm를 파지 높이로 선택합니다. 원형 물체 보정은 반경 방향으로 15mm 앞을 잡도록 더합니다. 마지막 CORR은 주행 목표를 IK에 넣기 전 더하는 별도 현장 잔여 오차 보정입니다. 두 +15mm는 이유가 다르며 독립 정확도가 재검증된 값은 아닙니다.')
rows=[['① 검출 상자 중심','(292.0, 288.5) px','영상 입력'],['② H 바닥 투영','(219.5, -2.1) mm','평면 좌표'],['③ 높이 보정','(200.8, -2.2) mm','공 중심 XY 추정'],['④ 폭 → 파지 높이','42.7mm → z=21.4mm','둥근 물체 규칙'],['⑤ 원형 전방 보정','(215.8, -2.4) mm','반경 방향 +15mm'],['⑥ CORR 후 IK 입력','(230.8, -2.4, 29.4) mm','별도 (15,0,8) 보정']]
table(['단계','계산값','의미'],rows,x=.74,y=2.18,w=11.86,h=3.95,widths=[3.0,4.35,4.51],size=16)
note('이 수치는 명령이 실제로 그 위치에 도달했다는 증거가 아닙니다. 계산 경로를 보여주는 예시입니다.',y=6.38,color=GOLD)

# 13
new('12 / 목표 위치를 관절각으로','IK는 손목 위치와 두 링크의 삼각형을 계산한다','입력은 (x,y,z,접근각), 출력은 가능한 관절각입니다.',
    'main: dofbot_kin.py ik() · dofbot_arm.py plan_xyz()',
    '우선 atan2로 베이스가 바라볼 방향을 구합니다. 접근각을 고르면 TCP에서 마지막 링크 길이만큼 되돌아 손목 위치를 알 수 있습니다. 이 손목 위치까지 어깨와 팔꿈치의 두 링크가 만드는 삼각형을 풀면 됩니다. 마지막 손목각은 원하는 접근각을 맞춥니다. 코사인 법칙의 D가 범위를 벗어나면 닿을 수 없는 목표입니다. 이 계산은 완전한 장애물 회피가 아니라 기구학적 도달 가능성을 확인하는 과정입니다.')
panel(.72,2.16,5.25,4.12,'계산 순서','① 목표 방향으로 베이스 회전\n② TCP에서 손목 위치로 되돌아감\n③ L2·L3의 삼각형 계산\n④ 손목으로 접근 기울기 맞춤\n⑤ 서보 범위 안의 해를 선택',size=19)
pts=[(6.8,5.58),(8.0,3.12),(9.78,3.76),(11.44,5.38)]
for a,b in zip(pts,pts[1:]):line(*a,*b,TEAL,7)
for x,y in pts:circle(x,y,.11,WHITE,NAVY)
for x,y,v in [(6.62,5.92,'어깨'),(7.65,2.64,'팔꿈치'),(9.37,3.2,'손목 W'),(10.97,5.8,'목표 TCP')]:label(x,y,1.6,v,size=14)
label(7.0,4.1,1,'L2',size=17);label(8.82,3.03,1,'L3',size=17);label(10.66,4.2,1,'L4',size=17)
text(6.7,6.25,5.8,.32,'설명용 링크 도식 · 실제 자세·실측 축척과 다름',10,MUTED)

# 14
new('13 / 가능한 자세만 선택','접근각을 탐색하고 관절 한계 안의 해를 사용한다','수직에 가까운 접근부터 기울여 가며 두 팔꿈치 해를 확인합니다.',
    'main: dofbot_arm.py plan_xyz() · dofbot_kin.py ik()/in_limits()',
    '목표가 작업 공간 안인지 확인한 뒤 CORR을 더합니다. 접근각을 지정하지 않으면 180도부터 90도까지 5도 간격으로 탐색합니다. 팔꿈치 두 방향을 시도하고 관절 여유 3도를 만족하는 첫 해를 서보 명령으로 바꿉니다. 어떤 해도 없으면 움직임을 거부합니다. 이 순서가 없으면 닿지 않는 목표나 기구 한계를 넘는 명령을 보낼 수 있습니다.')
codebox(['cx, cy, cz = x+CORR[0], y+CORR[1], z+CORR[2]', 'for p in range(180, 89, -5):', '    for elbow in (+1, -1):', '        cand = K.ik(cx, cy, cz, p, elbow)', '        if cand is not None and K.in_limits(cand, MARGIN):', '            return (K.q_to_servo(cand+[roll]), p), None', 'return None, "no IK solution"'],focus=[1,4,5],title='plan_xyz() 핵심 발췌 · 지정 pitch/범위 검사 분기 생략',size=14.5)
side('각 조건의 역할','CORR: 현장 잔여 오차 보정\np: 집게의 접근 기울기\nelbow: 팔꿈치 방향 두 해\nMARGIN: 관절 한계 여유\n\n해가 없으면 추가 명령을 거부')

# 15
new('14 / TCP와 파지 높이','좌표가 맞아도 집게 기준점이 다르면 빗나간다','손목 축·TCP·집게 접촉 위치를 같은 점으로 생각하면 안 됩니다.',
    'main: dofbot_kin.py L4=160 · dofbot_arm.py CORR=(15,0,8) · 이전 사용자 실측과 구분',
    '기구학은 손목 축에서 L4만큼 떨어진 TCP 위치를 계산합니다. main은 두 손가락 끝 가운데까지를 160mm로 설정합니다. 실제 물체를 무는 접촉점이 이 기준과 다르면 손끝은 목표에 갔어도 물체는 집게 사이에 들어오지 않을 수 있습니다. 이전 대화의 190mm 접촉 중심 길이와 128mm 어깨 높이는 main의 160mm와 107.5mm와 정의를 맞춰 재확인할 항목입니다. 이번 PPT를 만들면서 기구학 값을 임의 수정하지 않았습니다.')
panel(.72,2.16,4.65,4.12,'정의부터 일치시킬 값','손목 회전축 → TCP 길이\n집게가 실제 무는 접촉 위치\n작업대 → 어깨 축 높이\n\nmain 설정과 이전 실측을\n섞지 않고 같은 정의로 확인',size=18.5)
line(6.2,3.07,10.25,3.07,TEAL,7);circle(6.2,3.07,.12,WHITE,NAVY)
rect(10.1,2.6,.18,1.75,NAVY);rect(11.4,2.6,.18,1.75,NAVY)
circle(10.84,4.24,.08,GOLD,GOLD);label(6.0,2.5,2.0,'손목 축',size=15)
text(8.12,3.56,3.8,.55,'L4=160mm · main 정의',17,TEAL,True)
label(10.15,4.61,2.1,'TCP 기준점',GOLD,15)
text(6.2,5.48,5.8,.72,'집게 접촉 위치가 기준점과 같은지\n실제 물체로 확인해야 합니다.',18,TEXT)
note('직접 지정한 z_grasp는 이미 잡을 높이입니다. 전체 높이처럼 다시 절반으로 나누지 않습니다.',y=6.38)

# 16
new('15 / 물체별 접근 전략','길쭉한 물체·공·컵을 같은 방식으로 잡지 않았다','검출 상자와 원본 영상의 모양을 사용해 방향과 접근을 바꿉니다.',
    'main: object_axis()/roll_of() · is_round()/pick_side() · cup_geometry()/cup_grasp()',
    'AA와 지우개는 원본 영상에서 긴 방향을 추정해 손목을 돌리고 짧은 폭을 물도록 합니다. 공은 상자 비율과 실제 폭 추정을 보고 둥근 물체인지 판단하고, 누운 접근이 필요하면 옆에서 들어갑니다. 컵은 전체 몸통을 감싸기보다 가까운 테두리를 잡도록 계산합니다. 이는 코드에 구현된 전략이며 모든 품목에서 반복 성공을 확인했다는 뜻은 아닙니다.')
for i,(a,b) in enumerate([('길쭉한 물체','긴 방향 → 손목 회전\nAA·지우개\n원본 윤곽 / axis_deg'),('둥근 물체','중심 높이 / 필요 시 옆 접근\n탁구공·일부 불량품\n추정 폭 / box 비율'),('종이컵','로봇 쪽 가까운 테두리 파지\n벽 두께를 집게로 물림\n컵 높이·입구 위치 근사')]):
    x=.72+i*4.1;panel(x,2.2,3.78,3.87,a,b,size=17.5)
    if i==0:
        rect(x+1.13,5.22,1.4,.33,'B4C9D9',TEAL);line(x+.92,5.0,x+.92,5.85,TEAL,3);line(x+2.77,5.0,x+2.77,5.85,TEAL,3)
    elif i==1:
        circle(x+1.9,5.44,.31,WHITE,TEAL);line(x+1.2,5.14,x+1.2,5.8,TEAL,3);line(x+2.6,5.14,x+2.6,5.8,TEAL,3)
    else:
        circle(x+1.8,5.45,.39,WHITE,TEAL);line(x+1.35,5.23,x+1.35,5.78,GOLD,3);line(x+1.58,5.23,x+1.58,5.78,GOLD,3)

# 17
new('16 / 단계로 나눈 경로','접근점·파지점·운반점을 따로 만들었다','저장된 공 예시의 CORR 적용 전 목표 z(mm) · 실제 측정 궤적과 다릅니다.',
    'main: LIFT=65 · CARRY_Z=90 · DROP_ABOVE=5 · pick()/move_vertical()',
    '공 예시의 파지 높이 21.4mm에 상승값 65mm를 더하면 접근점은 약 86.4mm입니다. 집게를 열고 마지막 30mm 하강 구간을 나눠 내려간 뒤 닫고 다시 올립니다. 운반은 최소 90mm, 내려놓기는 잡은 높이보다 5mm 높은 목표를 씁니다. 관절을 한 번에 보간하면 손끝이 곡선으로 움직일 수 있어 접근·마지막 하강을 나눴습니다. 실제 위치 정확도와 충돌은 별도 확인이 필요합니다.')
vals=[86.4,21.4,86.4,90,26.4,90];names=['접근','하강','상승','운반','내려놓기','후퇴']
gx,gy,ww,hh=.99,5.68,11.05,3.03
line(gx,gy,gx+ww,gy,MUTED,1);line(gx,gy,gx,2.43,MUTED,1)
for z in [20,60,90]:
    yy=gy-z/100*hh;line(gx,yy,gx+ww,yy,LINE,.6);text(.37,yy-.15,.53,.33,str(z),10,MUTED)
pts=[]
for i,(z,name) in enumerate(zip(vals,names)):
    xx=gx+.6+i*1.94;yy=gy-z/100*hh;pts.append((xx,yy))
    if i:line(*pts[i-1],xx,yy,TEAL,3)
    circle(xx,yy,.065,TEAL,TEAL);text(xx-.55,yy-.47,1.1,.35,f'{z:.1f}',14,TEAL,True,align=PP_ALIGN.CENTER)
    text(xx-.65,5.92,1.3,.36,name,14,TEXT,True,align=PP_ALIGN.CENTER)
label(1.2,5.23,3.4,'열기 → 하강 → 닫기',GOLD,13);label(8.25,5.23,3.1,'내려놓은 뒤 열기',GOLD,13)
note('가능한 자세에서 마지막 하강을 나눠, 물체를 옆으로 미는 문제를 줄이도록 구성했습니다.',y=6.38)

# 18
new('17 / 파지 동작과 빈손 판정','닫았다는 사실과 실제로 잡혔다는 사실은 다르다','구동 순서와 그 뒤의 피드백 확인을 함께 구현했습니다.',
    'main: dofbot_arm.py pick() · sort_l2.py pick_and_place()/EMPTY_MARGIN',
    'pick은 접근, 열기, 하강, 닫기, 상승 순서를 실행합니다. 이후 sort_l2가 집게 각도를 읽습니다. 닫기 목표 170도 가까이까지 돌아가면 빈손으로 보고 집게를 엽니다. 실제 로그의 빈손은 169도였고 완료 기록의 118,124,122도와 달랐습니다. 그러나 각도만으로 운반 중 미끄러짐이나 최종 안착까지 보장할 수는 없습니다. 컵에는 별도 예외가 있고 None 읽기 처리도 보완할 부분입니다.')
codebox(['move_xyz(x, y, z_grasp + lift)','gripper(GRIP_OPEN)','# Descend with fixed pitch when possible','gripper(grip)','move_xyz(x, y, z_grasp + lift)','','g = arm.read_servos()[5]','if g is not None and g >= grip-margin:','    return False, "empty grasp"'],focus=[2,4,7,8],title='서로 다른 두 함수의 핵심 흐름 발췌 / 하강 분기·실패 시 열기 생략',size=15)
side('관측해야 하는 세 가지','① 물체가 손가락 사이에 있는가\n② 집게와 함께 실제로 들렸는가\n③ 운반 중 유지되고 안착했는가\n\n집게 각도는 ②·③을 완전히\n대신하는 센서가 아닙니다.')

# 19
new('18 / 분류 규칙과 실제 목적지','정상·불량 이름을 목적지 좌표로 연결했다','정상은 로봇 오른쪽(y<0), 불량은 로봇 왼쪽(y>0)입니다.',
    'main: sort_l2.py side_of()/DROP · 첫 슬롯 (45,∓215)',
    'side_of는 defective만 left로 보내고 나머지 정상 품목을 right로 보냅니다. 목적지에는 방향별 슬롯 여덟 개를 두고 성공할 때 다음 자리를 선택합니다. 첫 좌표는 정상 45,-215mm, 불량 45,215mm입니다. 이 좌우는 로봇 기준입니다. 프로그램을 재시작하면 카운터가 초기화되므로 기존 점유 위치를 별도로 확인해야 합니다.')
codebox(['def side_of(cls):','    return "left" if cls == "defective" else "right"','','dx, dy = DROP[side][slot % len(DROP[side])]'],.73,2.18,7.45,2.25,'main의 실제 분류 함수와 슬롯 선택 발췌',focus=[2,4],size=14.5)
panel(.73,4.7,7.45,1.5,'운용 시 확인','같은 위치에 쌓지 않도록 성공 후 다음 슬롯 사용 / 재시작 시 점유 상태 확인',size=16)
rect(8.53,2.18,4.1,4.05,WHITE,radius=True)
for yy,head in [(215,'불량 +y'),(-215,'정상 -y')]:
    xpos=10.58-yy/215*1.14;circle(xpos,3.25,.18,'FFF0DA' if yy>0 else 'DDEFEA',GOLD if yy>0 else TEAL)
    text(xpos-.65,3.78,1.3,.7,head,14,GOLD if yy>0 else TEAL,True,align=PP_ALIGN.CENTER)
circle(10.58,5.3,.12,NAVY,NAVY);line(10.58,5.3,10.58,2.65,LINE,1);label(9.7,5.7,2,'로봇 정면 기준',size=12)

# 20
new('19 / 반복 상태와 실패 분기','한 개 처리 후 다시 관측하고, 실패 이유를 남겼다','후보 선택·파지·놓기·복귀가 반복되며 오래된 화면을 재사용하지 않습니다.',
    'main: sort_l2.py main()/plan()/FAILED/log() · detect_bridge.py',
    '새 검출에서 가까운 x부터 후보를 고릅니다. 신뢰도, 거리, 잘림, 같은 위치의 누적 실패와 IK를 확인합니다. 파지와 놓기가 끝나면 관측 자세로 복귀하고 로그를 남깁니다. 완료일 때만 목적지 슬롯을 증가시키지만 실행 횟수 done은 실패에도 증가합니다. 따라서 --max 12는 자동으로 열두 물체를 성공 분류했다는 뜻이 아닙니다. 물체 추적 ID가 없으므로 움직인 물체의 재시도 판정에도 한계가 있습니다.')
flow([('관측·선택','새 JSON → 후보 검사\n점수·거리·IK 확인'),('파지·놓기','성공 / 빈손 / 이동 실패\n원인과 상태를 구분'),('복귀·기록','LOOK 복귀 → CSV 기록\n남은 물체를 다시 찾음')])
rect(.74,5.3,11.87,.8,WHITE,radius=True)
text(.94,5.46,11.45,.44,'제외 조건: 신뢰도 <0.5 / x>290mm / 잘림 / 같은 품목·가까운 위치의 반복 실패 등',14)

# 21
new('20 / 현장 실행 결과','완료 기록 3건과 실패·미처리를 함께 남겼다','이 슬라이드는 main 구현과 구분한 현장 실행 기록입니다.',
    'Hyeseong: v3-live-sort-20261122.json · 2026-11-22 19:17–19:19 현장 실행',
    '현장 자동 분류는 탁구공과 지우개를 오른쪽, 불량 한 개를 왼쪽으로 옮겼다는 완료 기록을 남겼습니다. 불량에 대한 시도 두 번은 빈손이었고 AA는 약 295mm라 거리 제한을 넘어 제외되었습니다. 마지막 불량 물체는 빈손 판정 뒤 시야에서 사라져 물리 위치가 확인되지 않았습니다. 완료는 제어 로그와 집게 피드백 기준입니다. 이를 전체 품목 반복 성공률이나 최종 안착 확인으로 확대하지 않습니다.')
table(['시도 시작','대상','결과 / 집게각'],[['19:17:42','ball','오른쪽 완료 기록 / 118°'],['19:17:58','eraser','오른쪽 완료 기록 / 124°'],['19:18:14','defective','빈손 / 169°'],['19:18:25','defective','왼쪽 완료 기록 / 122°'],['19:18:44','defective','빈손 / 169°']],x=.74,y=2.18,w=7.4,h=3.8,widths=[1.6,1.8,4.0],size=15.5)
photo(Path('artifacts/v3-sort-final-20261122.jpg'),8.46,2.18,4.16,3.12)
text(8.55,5.45,3.98,.7,'종료 화면: AA만 검출\n사라진 불량품의 위치는 미확인',15,GOLD,True)
note('시도 5회와 물체 5개의 성공 여부는 다릅니다. 검출·파지·운반·안착을 각각 확인해야 합니다.',y=6.38,color=GOLD)

# 22
new('21 / 실제 동작 영상','여기에 실제 인식·파지·분류 데모 영상 삽입','이 페이지에는 영상이 들어가야 합니다. 현재 동영상은 포함되어 있지 않습니다.',
    '권장 영상: 검출 화면 + 실제 집게와 팔 + 양쪽 내려놓을 공간',
    '이 영상은 앞서 설명한 모듈들이 실제로 연결되는 모습을 보여주는 자리입니다. 카메라 화면뿐 아니라 물체가 실제로 들리고 목적지에 놓이는 장면을 보여주어야 합니다. 현재 파일에는 동영상이 포함되어 있지 않으므로 삽입 메뉴의 비디오, 이 디바이스에서 실제 MP4를 추가합니다. 실패가 있다면 검출, 접근, 파지, 운반, 안착 중 어디에서 발생했는지도 설명합니다.',dark=True)
rect(1.14,2.22,11.05,3.65,'223E55',radius=True)
text(1.55,2.97,10.2,.7,'[실제 데모 영상 삽입 필요]',30,'83DAD5',True,align=PP_ALIGN.CENTER)
text(1.55,4.14,10.2,.9,'인식 → 접근 → 실제 들림 → 운반 → 목적지 안착',22,WHITE,True,align=PP_ALIGN.CENTER)
text(1.05,6.18,11.2,.4,'삽입 → 비디오 → 이 디바이스 → 준비한 MP4 선택',16,'C6D9E5',True,align=PP_ALIGN.CENTER)

# 23 appendix: a settings comparison, not a grading table.
new('부록 A / 설정을 읽는 방법','main 기본값과 이전 실측·요청값을 구분한다','다른 측정 기준과 물체 자세의 값을 임의로 섞지 않습니다.',
    'main GRASP/HEIGHT/dofbot_kin.py · 이전 사용자 지정 파지 높이 · grasp_integration 기록',
    '이 표는 최신 main이 사용하는 기본 파지 높이와 사용자가 이전에 세운 상태로 지정한 값을 비교합니다. 둥근 물체와 컵은 기본값을 그대로 쓰지 않고 별도 계산할 수 있습니다. 특히 AA의 전체 높이 14mm는 누운 배치를 가정하므로 세운 물체의 높이와 섞으면 안 됩니다. 기구학에서도 main의 H107.5,L4160과 과거 보고128,190은 TCP 정의와 측정 기준부터 다시 맞춰야 합니다. 이 발표를 만들며 설정이나 실제 로봇을 바꾸지는 않았습니다.')
table(['물체','main 기본 z','이전 지정 z'],[['비타500','45mm','65mm'],['종이컵','25mm / 전용 계산','35mm'],['AA','8mm','25mm'],['탁구공','18mm / 폭으로 계산','20mm'],['지우개','12mm','20mm'],['큐브','15mm','25mm (후속 지정)']],x=.74,y=2.18,w=7.45,h=3.95,widths=[1.7,3.0,2.75],size=15.5)
side('기구학·측정 기준','main: H=107.5 / L4=160mm\n이전 실측 보고: 128 / 190mm\n\n같은 축과 TCP를 잰 값인지\n정의를 맞춘 뒤 검증\n\n실제 파지 높이는 다시 1/2로\n나누지 않습니다.')

# 24 appendix
new('부록 B / 위치와 높이 수식','H와 높이 보정은 서로 다른 계산이다','바닥 투영을 먼저 구하고, 영상점의 높이를 반영해 중심 위치를 추정합니다.',
    'main: detect_bridge.py pix2floor()/detect() · 현재 상자 중심 분기',
    '현재 구현은 상자 중심을 사용합니다. H로 바닥에 투영한 좌표에 카메라 중심과 높이 계수를 적용합니다. hh는 물체가 놓인 상태의 전체 높이이며 상자 중심은 hh/2 높이에 있다고 근사합니다. 아래쪽이 잘린 물체는 별도 분기로 윗면과 전체 높이를 사용합니다. 모듈 상단의 예전 바닥 접점 설명보다 실제 detect 함수의 현재 분기를 기준으로 설명했습니다.')
codebox(['u = (x1+x2) / 2.0','v = (y1+y2) / 2.0','px, py = pix2floor(H, u, v)','hh = HEIGHT.get(name, 40)','k = (CAM[2] - hh/2.0) / CAM[2]','cx = CAM[0] + (px-CAM[0]) * k','cy = CAM[1] + (py-CAM[1]) * k'],focus=[3,5,6,7],title='상자 중심 분기의 실제 핵심 계산')
side('변수와 한계','CAM: 관측 자세의 카메라 위치 근사\nhh: 놓인 물체 전체 높이\nk: 닮은삼각형의 비율\n\n상자 중심이 항상 물체 중심과\n같지는 않음\n장착 위치·높이 가정 검증 필요')

# 25 appendix
new('부록 C / 로그가 증명하는 범위','명령 목표·피드백·실제 물체 상태를 나눠 기록한다','기록이 있다면 실패 지점을 좁힐 수 있지만 센서가 보지 못한 결과까지 증명하지는 않습니다.',
    'main: sort_l2.py log()/main() · 현장 CSV / v3-live-sort-20261122.json',
    '로그의 x,y는 계획에 사용한 물체 위치이고 success는 코드가 반환한 결과입니다. 실제 물체의 도착 위치를 외부에서 측정한 값은 아닙니다. 집게각은 간접 접촉 지표이며 최종 안착은 영상 확인이 필요합니다. --max의 done은 실패에도 증가하고, 슬롯 카운터는 성공일 때만 증가합니다. CSV에 시료 ID와 영상 구간을 연결해 실제 들림과 목적지 안착을 함께 기록하는 것이 후속 검증에 도움이 됩니다.')
codebox(['ok, note = pick_and_place(o, count[side])','arm.move_pose(arm.LOOK)','log([t, cls, score, x, y, side, result, note])','if ok:','    count[side] += 1','else:','    FAILED.append((cls, x, y))','done += 1'],focus=[1,3,5,8],title='main()의 같은 흐름을 축약 · 변수 표현 단순화')
side('함께 남겨야 할 근거','계산값: 목표 x,y,z / 선택 자세\n피드백: 실제 관절·집게 읽기\n물체 상태: 들림·낙하·최종 위치\n\n같은 시료의 반복 여부를 기록\n실행 횟수와 성공 수를 구분')

# 26 appendix
new('부록 D / 출처와 다음 검증','구현의 근거를 남기고 실제 오차를 다시 측정한다','기준 main 881ec17 / 현장 초기 보정과 실행 기록은 보조 근거로 구분했습니다.',
    'main_100mm_source_manifest.json · calibration-history-verified-20261122.json · 현장 실행 JSON',
    '핵심 구현은 main의 코드와 최신 비전 보고서를 기준으로 합니다. 두 마커 초기 보정은 현장 이전 파일과 사용자 확인으로 검증했고, 메인에 있는 후속 큐브 보정과 구분했습니다. 숫자 예시는 저장된 영상 상자를 main의 수식으로 재계산한 것이며 새로운 실측이나 명령이 아닙니다. 다음 검증은 독립된 작업대 점에서 좌표 오차, 통일된 TCP의 링크 실측, 품목별 실제 파지와 최종 안착을 반복 확인하는 것입니다. 빈 결과표나 과제 배점은 본문에 넣지 않았습니다.')
table(['설명 근거','자료'],[['최신 비전·데이터','main docs/vision_2nd_model_validation.md / vision_3rd_model.md'],['배포·제어 코드','main APPLY_LATEST.md / jetson/ctrl/'],['100mm·마커 2개 초기 보정','현장 calib_prev_183733/calib.json 확인 기록'],['후속 보정과 계산 예시','main calib.json / recalculated_ball_example.json'],['현장 실행 결과','Hyeseong v3-live-sort-20261122.json']],x=.74,y=2.18,w=11.86,h=3.8,widths=[3.7,8.16],size=15.5)
note('다음 검증: 독립 점의 XY 오차 / 통일된 TCP 실측 / 품목별 실제 들림·운반·안착')

deck=OUT/'DOFBOT_process_story.pptx'
prs.core_properties.title='DOFBOT 상세 구현: 검출에서 좌표·파지·분류까지'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='22 main slides plus 4 technical appendices; verified main and on-site evidence'
prs.save(deck)
visible=[]
for s,p in zip(prs.slides,pages):
    p['visible_text']=[sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()];visible.extend(p['visible_text'])
    for sh in s.shapes:
        if sh.has_table:visible.extend(cell.text for row in sh.table.rows for cell in row.cells)
        assert sh.left>=-100 and sh.top>=-100
        assert sh.left+sh.width<=prs.slide_width+100 and sh.top+sh.height<=prs.slide_height+100,(p['slide'],sh.name)
    assert s.notes_slide.notes_text_frame.text.strip()
assert not re.search(r'(?:20|30|40|120)\s*점|배점표|채점표|미기록|시험표', '\n'.join(visible))
assert len(prs.slides)==26
with zipfile.ZipFile(deck) as z:assert z.testzip() is None
Presentation(deck)
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n\n{p["notes"]}\n\n근거: {p["source"]}' for p in pages),encoding='utf-8')
(OUT/'slide_content_process.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'validation_process.json').write_text(json.dumps({'slides':26,'main_slides':22,'appendices':4,'demo_placeholder_slide':22,'source_main':manifest['source_commit'],'initial_sheet_near_edge_mm':100,'initial_marker_ids':[1,2],'initial_corner_count':8,'offline_ball_example':True,'new_robot_motion':False,'grading_content_visible':False,'blank_test_forms_embedded':False,'zip_integrity':'passed','reopen_with_python_pptx':'passed','all_notes_present':True,'outside_slide':False,'text_fit_adjustments':fits,'embedded_video':False,'sha256':hashlib.sha256(deck.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'pptx':str(deck),'slides':26,'demo_slide':22,'bytes':deck.stat().st_size,'auto_fit_count':len(fits)},ensure_ascii=False),flush=True)
