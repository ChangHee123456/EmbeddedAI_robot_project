"""Generate an editable Korean presentation from local source and experiment records.
No connection to the robot; no camera server or motor commands are executed.
"""
import sys, pathlib, json, math, re, zipfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'artifacts/ppt_tools'))
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from PIL import Image, ImageDraw, ImageFont

OUT = ROOT / 'presentations/dofbot_vision_sorting'
OUT.mkdir(parents=True, exist_ok=True)
prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
BG='F4F6F9'; NAVY='12243A'; TEAL='007F85'; GOLD='D5962B'; TEXT='23354A'; MUTED='586B7D'; WHITE='FFFFFF'; RED='B84848'; LINE='D8E1E9'; CODE='172B43'
FONT='맑은 고딕'
pages=[]; current=None
def rgb(h): return RGBColor.from_string(h)
def rect(x,y,w,h,fill=WHITE,line=None,radius=False):
    s=current.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, Inches(x),Inches(y),Inches(w),Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb=rgb(fill)
    if line: s.line.color.rgb=rgb(line)
    else: s.line.fill.background()
    if radius:
        try:s.adjustments[0]=0.08
        except Exception:pass
    return s
def text(x,y,w,h,value,size=18,color=TEXT,bold=False,font=FONT,align=None):
    s=current.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
    tf=s.text_frame; tf.clear(); tf.word_wrap=True
    tf.margin_left=tf.margin_right=Inches(.02); tf.margin_top=tf.margin_bottom=Inches(.02)
    for i,line in enumerate(str(value).replace('−','-').split('\n')):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        p.text=line; p.font.name=font; p.font.size=Pt(size); p.font.bold=bold; p.font.color.rgb=rgb(color)
        p.space_after=Pt(6); p.line_spacing=1.12
        if align is not None:p.alignment=align
        # Explicit East Asian font to keep Korean consistent on Windows.
        for run in p.runs:
            from pptx.oxml.xmlchemy import OxmlElement
            ea=OxmlElement('a:ea'); ea.set('typeface',FONT); run._r.get_or_add_rPr().append(ea)
    return s
def line(x1,y1,x2,y2,color=TEAL,width=2):
    s=current.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x1),Inches(y1),Inches(x2),Inches(y2));s.line.color.rgb=rgb(color);s.line.width=Pt(width);return s
def arrow(x,y,w=.35,h=.25,color=TEAL):return rect(x,y,w,h,color) if w<.08 else _arrow(x,y,w,h,color)
def _arrow(x,y,w,h,color):
    s=current.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,Inches(x),Inches(y),Inches(w),Inches(h));s.fill.solid();s.fill.fore_color.rgb=rgb(color);s.line.fill.background();return s
def slide(section,title,subtitle='',source='',notes=''):
    global current
    current=prs.slides.add_slide(prs.slide_layouts[6]);current.background.fill.solid();current.background.fill.fore_color.rgb=rgb(BG)
    rect(0,0,.16,7.5,TEAL);text(.55,.28,12,.3,section.upper(),11,TEAL,True)
    text(.55,.83,12.25,.66,title,29,NAVY,True)
    if subtitle:text(.58,1.53,12.1,.48,subtitle,14,MUTED)
    line(.58,6.92,12.75,6.92,LINE,.7)
    text(.58,7.02,11.6,.24,source or 'DOFBOT · 비전–로봇 통합 | 2026.11.22 실험 기준',9,MUTED)
    text(12.1,7.0,.6,.28,f'{len(prs.slides):02}',11,TEAL,True,align=PP_ALIGN.RIGHT)
    pages.append({'slide':len(prs.slides),'section':section,'title':title,'subtitle':subtitle,'source':source,'notes':notes})
    current.notes_slide.notes_text_frame.text=notes+'\n\n[근거] '+source
    return current
def card(x,y,w,h,title,body,accent=TEAL,body_size=17):
    rect(x,y,w,h,WHITE,radius=True);rect(x,y,.055,h,accent)
    text(x+.2,y+.17,w-.4,.46,title,20,accent,True)
    text(x+.2,y+.83,w-.4,h-.96,body,body_size)
def callout(value,y=6.17,color=TEAL):
    rect(.58,y,12.16,.5,'E2F0EF' if color==TEAL else 'FFF0DA',radius=True);text(.77,y+.07,11.8,.37,value,14,color,True)
def code(value,x=.65,y=2.08,w=7.5,h=4.08,size=16,label='핵심 코드 · 원본에서 발췌 / … 생략'):
    rect(x,y,w,h,CODE,radius=True);text(x+.2,y+.12,w-.4,.3,label,10,'80C6C9',True)
    text(x+.22,y+.56,w-.44,h-.64,value,size,'EEF5FB',font='Consolas')
def table(headers,rows,x=.65,y=2.12,w=12.0,h=3.8,widths=None,size=16):
    ts=current.shapes.add_table(len(rows)+1,len(headers),Inches(x),Inches(y),Inches(w),Inches(h));t=ts.table
    if widths:
        for c,ww in zip(t.columns,widths):c.width=Inches(ww)
    for i,row in enumerate([headers]+rows):
        for j,v in enumerate(row):
            c=t.cell(i,j);c.text=str(v).replace('−','-');c.margin_left=Inches(.13);c.margin_right=Inches(.1);c.margin_top=Inches(.1);c.margin_bottom=Inches(.06)
            c.fill.solid();c.fill.fore_color.rgb=rgb(NAVY if i==0 else (WHITE if i%2 else 'EAF0F5'));c.vertical_anchor=MSO_ANCHOR.MIDDLE
            for p in c.text_frame.paragraphs:p.font.name=FONT;p.font.size=Pt(size);p.font.color.rgb=rgb(WHITE if i==0 else TEXT);p.font.bold=(i==0);p.line_spacing=1.1
    return ts
def photo(path,x,y,w,h):
    path=ROOT/path
    if not path.exists():
        rect(x,y,w,h,'E5EBF1',radius=True)
        text(x+.2,y+h/2-.3,w-.4,.65,'[해당 실험 사진 삽입]',20,MUTED,True,align=PP_ALIGN.CENTER)
        return None
    im=Image.open(path);iw,ih=im.size;scale=min(w/iw,h/ih);dw,dh=iw*scale,ih*scale
    return current.shapes.add_picture(str(path),Inches(x+(w-dw)/2),Inches(y+(h-dh)/2),width=Inches(dw),height=Inches(dh))

# 01
slide('PROJECT REPORT','카메라가 본 물체를 로봇이 분류하기까지','DOFBOT · USB 카메라 · Jetson Nano · 정상 / 불량 분류',
      '실제 구현: main 881ec17 | 실제 실행 기록: v3-live-sort-20261122.json',
      '발표는 물체 검출을 로봇의 파지 행동으로 연결한 과정을 설명합니다. 카메라가 팔과 함께 움직이므로, 고정 관측 자세에서 촬영하고 픽셀을 작업대 좌표로 변환해야 합니다. 이 자료는 강의 이론과 배포된 실제 코드를 구분하며, 실험에서 확인되지 않은 정확도나 전체 성공률은 제시하지 않습니다. 발표자와 팀명은 아래 편집 칸에 입력하면 됩니다.')
text(.7,2.28,6.1,1.52,'물체 검출 → 좌표 변환\n→ 파지 → 정상·불량 분류',27,NAVY,True)
text(.72,4.08,5.7,1.05,'강의의 FK·IK·평면 보정을\n실제 검출·제어 파이프라인에 연결',20,MUTED)
text(.72,5.65,5.7,.4,'발표자 / 팀명: ____________________',15,MUTED)
photo(pathlib.Path('artifacts/v3-sort-preflight-20261122.jpg'),7.0,2.08,5.45,4.09)
text(7.02,6.25,5.5,.3,'실제 분류 직전의 카메라 화면 · 640 × 480',11,MUTED)

# 02
slide('01 목표와 범위','무엇을 분류하고, 어디까지 구현했는가','비전의 품목 판정과 분류 목적지를 분리해 설명합니다.',
      'sort_l2.py: side_of() | 강의 p.55, 58의 품목별 분류 예시와 규칙이 다름',
      '모델의 레이블은 AA, ball, bita500, cup, eraser, square, defective입니다. 정상 품목 여섯 종류와 통합 불량 레이블 한 종류를 사용합니다. 불량의 세부 품목까지 동시에 알려주는 구조라고 해석하면 안 됩니다. 강의 예시는 비타500·종이컵을 오른쪽에, 나머지 품목을 왼쪽에 놓지만, 우리 프로젝트의 실제 main 제어 규칙은 defective만 왼쪽으로 보내고 나머지는 모두 오른쪽으로 보냅니다. 사용자 목표인 정상·불량 분류를 기준으로 실제 동작을 설명합니다.')
card(.65,2.12,3.8,3.67,'대상 물체','비타500 · 종이컵\n탁구공 · 지우개\n큐브블럭 · AA 건전지\n+ 통합 불량 레이블',body_size=18)
card(4.76,2.12,3.8,3.67,'분류 규칙','정상 품목 → 로봇 오른쪽\n불량 defective → 왼쪽\n\n기준: 로봇이 바라보는 방향',body_size=18)
card(8.87,2.12,3.8,3.67,'현재 검증 범위','v3 검출 및 제어 연동 완료\n실제 분류 동작 실행\n전체 품목의 반복 성공률과\n정밀 오차 검증은 미완료',accent=GOLD,body_size=17)
callout('강의의 예시 규칙과 구분: 이 발표는 실제 main 코드의 정상 / 불량 규칙을 설명합니다.')

# 03
slide('02 시스템 구성','영상에서 모터까지, 여섯 모듈을 연결한다','추론 서버는 한 번만 실행하고, 제어기는 검출 결과를 전달받습니다.',
      'yolo_cam_web.py(현장 버전) · detect_bridge.py · dofbot_kin.py · dofbot_arm.py · sort_l2.py',
      'USB 카메라 영상은 Jetson의 기존 웹 서버가 읽습니다. 서버가 TensorRT 엔진을 실행하고 같은 프레임의 검출 결과를 공유 메모리에 기록합니다. 제어 프로그램은 카메라를 다시 열거나 모델을 또 올리지 않고 JSON을 읽습니다. detect_bridge가 픽셀 좌표를 mm 좌표로 바꾸고, sort_l2가 물체와 목적지를 선택하며, dofbot_arm과 dofbot_kin이 관절 명령으로 변환합니다. 서버와 제어기의 역할을 나누어 GPU 메모리 중복 사용과 카메라 점유 문제를 줄였습니다.')
nodes=[('01 USB 카메라','640 × 480 영상'),('02 비전 서버','YOLO11n · 3차 모델'),('03 검출 공유','/dev/shm JSON'),('04 좌표 변환','H + 높이 보정'),('05 파지 계획','IK + 분류 규칙'),('06 모터 구동','Arm_Lib → 서보')]
for i,(a,b) in enumerate(nodes):
    col=i%3;row=i//3;x=.7+col*4.13;y=2.2+row*1.85
    card(x,y,3.6,1.5,a,b,body_size=16)
    if col<2:arrow(x+3.7,y+.58,.3,.25)
text(.85,6.04,11.8,.6,'물체 한 개 처리 → 관측 자세로 복귀 → 새 영상으로 다시 판단',20,TEAL,True,align=PP_ALIGN.CENTER)

# 04
slide('03 개발 과정','수동 파지 실험에서 자동 분류로 확장했다','각 단계의 확인 결과를 다음 단계의 근거로 사용했습니다.',
      '대화 중 실측·수동 파지 기록 | docs/deployments/main-881ec17-20261122.json | pick_attempts/',
      '처음에는 집게 중심과 파지 높이를 확인하면서 큐브를 수동으로 잡고 들어 올렸습니다. 이후 마커가 보이는 관측 자세와 시트 위치를 조정하고, 픽셀과 로봇 좌표를 대응시키는 코드를 연결했습니다. 최신 main의 비전과 제어 코드를 Jetson에 반영하고, v3 ONNX를 현장 장치에서 TensorRT 엔진으로 변환했습니다. 마지막으로 관측 자세를 저장된 보정 자세에 맞춘 뒤 실제 분류를 실행했습니다. 이전 수동 큐브 성공과 이번 자동 분류 결과는 별개 실험입니다.')
table(['단계','실제로 한 작업','확인 / 남은 과제'],[
('1. 실측·수동 파지','큐브 높이·폭·집게 길이 확인, 위치를 단계적으로 조정','큐브 파지 및 들어 올림을 사용자 확인'),
('2. 보정·관측','마커 시트 배치, 시야 확보, 관측 자세 조정','이동 카메라에서는 촬영 자세 재현이 필수'),
('3. main·v3 배포','제어 코드 10개 반영, ONNX → FP16 엔진','서버·보정 파일을 보존하며 배포 확인'),
('4. 실제 분류','5개 물체 검출 후 도달 가능한 후보 실행','완료 기록 3건 / 빈손 2회 / AA 거리 제한')],h=3.77,widths=[1.6,5.15,5.25],size=16)
callout('초기 테스트 통과와 실제 로봇의 반복 파지 성공은 서로 다른 검증 항목입니다.',color=GOLD)

# 05
slide('04 좌표계','앞·왼쪽·위 방향을 먼저 고정한다','로봇 기준: x = 정면, y = 왼쪽, z = 위쪽 · 단위 mm',
      'dofbot_kin.py 모듈 설명 | 강의 p.6, 9–10',
      '베이스 회전축과 작업대 면이 만나는 지점을 원점으로 둡니다. 로봇 정면이 x 양의 방향, 로봇 왼쪽이 y 양의 방향, 위쪽이 z 양의 방향입니다. 로봇을 마주 보는 사람의 왼쪽과 로봇의 왼쪽은 반대이므로 반드시 기준을 명시해야 합니다. 그림은 위에서 본 배치도이고 실제 물체 위치를 실측한 지도는 아닙니다. 영상의 가로·세로 축과 로봇 x·y축은 다르므로 화면 오른쪽에 있다고 로봇 오른쪽이라고 단정할 수 없습니다.')
rect(.7,2.1,6.1,3.9,WHITE,radius=True)
line(3.75,5.4,3.75,2.55,TEAL,3);text(3.9,2.48,2.2,.4,'+x 정면',18,TEAL,True)
line(3.75,5.4,1.2,5.4,GOLD,3);text(1.1,4.85,2.2,.4,'+y 로봇 왼쪽',16,GOLD,True)
rect(3.45,5.15,.6,.5,NAVY,radius=True);text(3.1,5.77,2,.3,'로봇 베이스',12,MUTED)
rect(1.12,2.9,1.75,.85,'F8E8E6',radius=True);text(1.2,3.1,1.6,.45,'불량 / +y',17,RED,True)
rect(4.58,2.9,1.75,.85,'DCEFEA',radius=True);text(4.68,3.1,1.6,.45,'정상 / −y',17,TEAL,True)
card(7.18,2.1,5.4,3.9,'좌표계가 다른 세 가지 값','검출: (u, v) → 픽셀 px\n파지 목표: (x, y, z) → mm\n관절 / 서보: q, s → deg\n\n계산 내부의 삼각함수는 rad 사용',body_size=18)
callout('화면 픽셀의 이동 방향을 로봇 이동 방향으로 그대로 사용하지 않습니다.')

# 06
slide('05 이동 카메라','같은 H를 쓰려면, 같은 자세에서 관측한다','Eye-in-hand 카메라: 팔이 움직이면 카메라의 위치와 방향도 바뀝니다.',
      'calib.json look_pose · dofbot_arm.py LOOK | 강의 p.32–35, 53',
      '카메라가 로봇팔에 장착되어 있으므로 팔이 움직일 때마다 작업대의 투영이 달라집니다. 일반적인 다중 자세 hand-eye 변환을 추정한 것이 아니라 고정 관측 자세의 평면 호모그래피를 사용합니다. 현재 현장 보정에 기록된 관측 자세의 1~5번 축은 86, 126, 0, 1, 90도입니다. 6번은 그리퍼이며 카메라 자세를 정하는 다섯 축과 구분합니다. 이번 실행 전 반복 읽기로 실제 관절 상태가 이 자세와 맞는지 확인했습니다. 보정 파일을 저장소 기본 파일로 덮어쓰지 않았습니다.')
card(.7,2.1,5.65,3.78,'관측 → 파지 → 재관측','① 보정된 LOOK으로 이동\n② 흔들림이 줄어든 새 프레임 확보\n③ 좌표 계산 후 물체 한 개 처리\n④ LOOK 복귀 후 다음 물체 탐색',body_size=19)
card(6.68,2.1,5.95,3.78,'실제 관측 설정','1~5번 축: [86, 126, 0, 1, 90]°\n6번 축: 그리퍼 개폐각\n\n자세 또는 작업대 기준이 달라지면\n기존 H의 유효성을 다시 확인',accent=GOLD,body_size=19)
callout('지금 구현한 방식: 고정 관측 자세 + 평면 보정. 자유 자세의 3D hand-eye 보정은 미구현.')

# 07
slide('06 마커의 역할','마커는 픽셀과 실제 mm를 연결하는 기준점이다','물체를 인식하기 위한 표식이 아니라, 작업대 좌표를 알려주는 표식입니다.',
      'calib_from_markers.py: found / WORLD / findHomography | 강의 p.35–36, 53–54',
      '호모그래피는 스케일을 제외하면 미지수 여덟 개이며 대응점 한 쌍에서 식 두 개가 나옵니다. 따라서 네 점 이상의 대응이 필요하며 모든 점이 한 직선 위에 있으면 안 됩니다. 두 마커도 각각의 네 모서리를 모두 검출하고 그 모서리의 실제 배치 좌표를 알고 있으면 여러 대응점을 제공할 수 있습니다. 반면 마커 중심 두 점만으로는 일반적인 호모그래피를 결정할 수 없습니다. 현재 calib_from_markers는 네 마커의 중심을 사용하고 네 개가 모두 보이지 않으면 중단합니다. 교수님의 두 마커 설명은 대응점을 어떻게 사용하는지에 따라 이해해야 합니다.')
table(['보이는 정보','사용 가능한 대응점','이번 코드에서의 의미'],[
('마커 4개 중심','4쌍, 평면에 넓게 분포','현재 마커 보정 코드의 입력'),
('완전한 마커 2개 + 실측된 모서리 배치','최대 8쌍, 기하 배치와 검출 상태 중요','다른 구현은 가능 / 현재 중심 기반 코드 아님'),
('마커 중심 2개만','2쌍','일반 호모그래피 결정에 부족'),
('잘린 마커의 모서리 일부','검출 ID·모서리 순서 보장 어려움','임의 모서리만 보여도 된다는 의미 아님')],h=3.65,widths=[3.3,3.8,4.9],size=16)
callout('보이는 마커 개수보다 중요한 것은: 서로 대응하는 픽셀 좌표와 실제 좌표를 정확히 아는가입니다.')

# 08
slide('07 시트 배치와 측정','A4 시트 위치가 바뀌면 WORLD 좌표도 바뀐다','강의의 100mm 배치값은 예시 기준입니다. 현장 위치에 그대로 쓰면 오차가 생깁니다.',
      'calib_from_markers.py: WORLD, --world | 강의 p.53–54',
      '강의 시트는 로봇 쪽 변이 베이스 축에서 정면으로 100mm 떨어지고 좌우 중앙이 맞는 조건입니다. 같은 방향을 유지한 채 시트를 정면으로 250mm 위치에 놓았다면, 동일 기준으로 잰 경우 모든 마커의 x좌표에 150mm를 더해야 합니다. 이 차이를 무조건 y축에 더하는 것은 좌표 정의상 맞지 않습니다. 회전이나 좌우 이동까지 생기면 각 마커를 다시 실측하거나 강체 배치를 반영해야 합니다. 이 계산은 설명용 예시이며 현재 현장 시트를 실제로 250mm에 고정했다는 검증값으로 제시하지 않습니다.')
card(.7,2.1,5.75,3.88,'권장 측정 순서','① 100% 배율 인쇄, 평평하게 고정\n② 베이스 회전축을 기준으로 거리 측정\n③ 각 마커 중심의 (x, y) 기록\n④ 실제 WORLD로 H 계산\n⑤ 독립된 점에서 좌표 오차 확인',body_size=18)
card(6.78,2.1,5.8,3.88,'위치 변경 예시 · 설명용','정면 거리 100 → 250mm\n같은 방향·중앙 정렬이면\nΔx = +150mm, Δy = 0mm\n\n회전·좌우 이동 시 이 식만 사용 불가',accent=GOLD,body_size=18)
callout('단순 오프셋으로 맞추기 전에: 같은 기준축으로 거리를 쟀는지, 시트가 회전했는지 확인합니다.')

# 09
slide('08 호모그래피 구현','기울어진 화면의 점을 작업대 좌표로 편다','H는 픽셀 좌표 (u, v)를 로봇 베이스 기준의 평면 좌표로 변환합니다.',
      'calib_from_markers.py: cv2.findHomography | detect_bridge.py: pix2floor() | 강의 p.35–36',
      '마커 중심의 픽셀 배열과 실제 mm 배열을 같은 ID 순서로 정렬한 다음 findHomography로 H를 구합니다. 임의 픽셀에 H를 곱하면 동차 좌표 세 개가 나오므로 마지막 성분으로 나누어 실제 x, y를 얻습니다. H.npy는 이 3×3 행렬을 저장하고 calib.json은 관측 자세와 기준점 등의 근거를 저장합니다. 같은 파일명이라는 이유로 다른 환경의 H를 사용하면 안 됩니다. 네 기준점에서 잘 맞는 것만으로 전체 영역의 실측 정확도가 입증되는 것은 아니므로 별도 점 검증이 필요합니다.')
code('px = np.float32(pixel_points)\nwd = np.float32(world_points_mm)\nH, _ = cv2.findHomography(px, wd)\nnp.save("H.npy", H)\n\ndef pix2floor(H, u, v):\n    p = H.dot([u, v, 1.0])\n    return p[0]/p[2], p[1]/p[2]',w=7.55,h=4.1,size=16)
card(8.5,2.1,4.05,3.95,'구현에서 지킬 점','ID 순서를 일치시키기\nmm와 px 단위 구분\n마커를 넓게 분포시키기\n\nH.npy + 촬영 자세를\n함께 보관하기',body_size=18)

# 10
slide('09 현장 보정의 확장','마커가 다 안 보이면, 큐브 위치로 대응점을 만든다','현재 현장 보정 메타데이터는 calib_by_cube 방식의 7개 배치를 기록합니다.',
      'calib_by_cube.py: TARGETS, foot, findHomography | 현장 calib.json 확인 기록',
      '배포 과정에서 확인한 현장 calib.json은 큐브를 일곱 목표점에 놓고 새 관측 자세에서 촬영한 방식입니다. 검출된 큐브 상자의 바닥 접점과 팔이 명령받은 목표점을 연결하되 큐브 반지름을 고려합니다. 새 대응점들로 H를 맞추고 기존 보정 폴더는 백업합니다. 다만 팔이 놓으라고 명령한 위치가 실제 정답 위치와 같다고 보장할 수는 없습니다. 팔의 위치 오차가 보정 행렬에 함께 흡수될 수 있으므로, 피팅 잔차와 독립적인 실측 오차를 구분해야 합니다. 발표용 자료를 만들면서 보정을 다시 실행하지 않았습니다.')
card(.7,2.1,3.8,3.8,'대응점 수집','기존 보정으로 큐브 파지\n여러 목표점에 순서대로 배치\n새 LOOK에서 큐브 검출\n바닥 접점 픽셀 기록',body_size=17)
card(4.8,2.1,3.8,3.8,'H 다시 계산','목표점과 접점 픽셀 짝짓기\n큐브 반지름 보정\nfindHomography로 적합\n기존 보정은 백업',body_size=17)
card(8.9,2.1,3.7,3.8,'검증의 한계','명령한 위치 ≠ 실측 정답\n팔 오차가 H에 섞일 수 있음\n\n별도의 실측 기준점으로\n최종 좌표 오차를 측정해야 함',accent=GOLD,body_size=17)
callout('마커 보정은 원리와 대안으로 설명하고, 현재 사용 중인 보정 방식은 별도로 명시했습니다.')

# 11
slide('10 높이 보정','바닥보다 높은 점은 H만 적용하면 위치가 어긋난다','상자 중심의 추정 높이를 이용해 카메라 쪽으로 좌표를 보정합니다.',
      'detect_bridge.py: detect(), HEIGHT, CAM | 강의 p.38–39',
      '호모그래피는 작업대 평면에 대해 구한 값입니다. 비스듬히 바라보는 카메라에서는 물체 중간 높이의 픽셀에 바닥용 H를 적용하면 더 먼 바닥 점으로 투영됩니다. 구현은 우선 상자 중심을 사용하고, 그 점이 물체 전체 높이의 절반에 있다고 가정해 닮은삼각형 비율 k로 보정합니다. CAM 위치는 로봇 기구학과 장착 위치 50mm 가정으로 추정하므로 정밀 보정값은 아닙니다. 여기서 전체 높이를 2로 나누는 것과, 사용자가 직접 지정한 파지 높이를 다시 나누는 것은 다른 문제입니다. 파지 높이 자체에는 절반을 다시 적용하지 않습니다.')
code('u = (x1 + x2) / 2.0\nv = (y1 + y2) / 2.0\npx, py = pix2floor(H, u, v)\nhh = HEIGHT.get(name, 40)\nk = (CAM[2] - hh/2.0) / CAM[2]\ncx = CAM[0] + (px-CAM[0]) * k\ncy = CAM[1] + (py-CAM[1]) * k',w=7.6,h=3.75,size=17)
card(8.55,2.1,4.0,3.75,'두 높이를 구분','hh: 놓인 물체의 전체 높이\nhh/2: 관측점 높이의 근사\n\nz_grasp: 집게가 잡을 높이\n→ 지정값을 다시 반으로\n    나누지 않음',accent=GOLD,body_size=17)
callout('누운 건전지와 세운 건전지는 전체 높이가 다르므로 HEIGHT 설정을 동일하게 쓰면 안 됩니다.',color=GOLD)

# 12
slide('11 기구학 모델','링크 길이는 계산 결과를 바꾸는 핵심 설정이다','강의 기준값, 최신 main 설정, 이전 실측 보고를 구분합니다.',
      'dofbot_kin.py 상수 | 강의 p.14, 51 | 이전 사용자 실측: 어깨 높이 128mm, 손목–파지점 190mm',
      '강의 기준의 어깨 높이는 107.5mm, 위팔과 아래팔은 각각 82.85mm, 마지막 링크는 193.85mm입니다. 최신 main은 H를 107.5mm로 두고 L4를 160mm로 수정했습니다. 과거 대화에서는 작업대에서 2번 축까지 128mm, 4번 축 중심부터 집게 파지 중심까지 190mm라고 보고했습니다. 끝점의 정의와 측정 기준이 달랐을 수 있어 숫자를 임의로 섞으면 안 됩니다. 이번 실제 분류는 main 설정과 현장 보정 조합으로 실행한 결과이며, 과거 실측값을 새 코드에 모두 반영했다고 주장하지 않습니다. 통일된 TCP 정의로 다시 실측하는 것이 후속 과제입니다.')
table(['기호 / 구간','강의 기준 (mm)','최신 main (mm)','이전 실측 보고'],[
('H / 작업대 → 어깨 축','107.5','107.5','128mm · 기준 재확인 필요'),
('L2 / 어깨 → 팔꿈치','82.85','82.85','별도 재측정 기록 없음'),
('L3 / 팔꿈치 → 손목','82.85','82.85','별도 재측정 기록 없음'),
('L4 / 손목 → TCP','193.85','160.0','190mm · 파지 중심 정의 확인')],h=3.65,widths=[3.6,2.2,2.2,4.0],size=17)
callout('TCP 기준·자로 잰 구간·코드의 링크 정의를 일치시킨 뒤, 여러 자세에서 오차를 검증해야 합니다.',color=GOLD)

# 13
slide('12 순기구학 FK','관절각을 알면 집게 끝의 위치를 계산할 수 있다','회전과 링크 이동의 연쇄 곱으로 베이스 → TCP 변환을 계산합니다.',
      'dofbot_kin.py: fk_matrix(), fk() | 강의 p.16, 18–19',
      'FK는 관절각에서 말단 위치를 구합니다. 베이스 회전 뒤 어깨 높이를 올리고, 어깨·팔꿈치·손목의 회전과 링크 이동을 차례로 곱합니다. 결과 행렬의 마지막 열에서 TCP 위치를 얻습니다. 실제 코드에는 같은 값을 계산하는 닫힌 식도 있습니다. 행렬 FK와 닫힌 식이 일치하면 구현 내부의 일관성을 확인할 수 있지만, 실물과의 일치까지 의미하지는 않습니다. 강의에 제시된 MuJoCo 수치나 오차를 우리 팀의 실험 결과로 사용하지 않았습니다.')
code('T = rot_z(q1) @ trans(0, 0, H)\nT = T @ rot_y(q2) @ trans(0, 0, L2)\nT = T @ rot_y(q3) @ trans(0, 0, L3)\nT = T @ rot_y(q4) @ trans(0, 0, L4)\nT = T @ rot_z(q5)\nx, y, z = T[:3, 3]',w=8.0,h=3.75,size=17,label='dofbot_kin.py · fk_matrix 본문 발췌 + 위치 추출')
card(8.98,2.1,3.6,3.75,'FK의 역할','현재 자세의 TCP 추정\n카메라 위치 근사\nIK 결과 왕복 검증\n\n실물 정확도는 별도 측정',body_size=17)
callout('코드끼리 계산이 맞는 것과 실제 집게가 목표에 닿는 것은 별도로 검증합니다.')

# 14
slide('13 역기구학 IK 원리','목표점에서 손목 위치를 구한 뒤, 삼각형을 푼다','3D 문제를 베이스 방향 + 수직 평면의 2링크 문제로 나눕니다.',
      'dofbot_kin.py: ik() | 강의 p.23–25',
      '먼저 atan2(y,x)로 베이스 방향 q1을 정하고 hypot으로 수평 거리 r을 구합니다. 접근 기울기 pitch를 고르면 목표 TCP에서 L4만큼 되돌아가 손목 위치 rw, zw를 계산할 수 있습니다. 그러면 L2와 L3로 이루어진 삼각형이 남으므로 코사인 법칙으로 팔꿈치 각을 구하고, 어깨와 손목 각을 차례로 계산합니다. acos 입력의 절댓값이 1보다 크면 닿을 수 없는 목표이므로 해가 없다고 처리합니다. pitch는 이 코드에서 수직 위가 0도, 수직 아래가 180도인 정의를 따릅니다.')
card(.7,2.1,5.65,3.95,'기하학적 계산 순서','① q1 = atan2(y, x)\n② r = hypot(x, y)\n③ TCP에서 L4만큼 되돌아 손목 계산\n④ 코사인 법칙으로 q3 계산\n⑤ q2 계산 후 q4 = pitch − q2 − q3',body_size=18)
rect(6.7,2.1,5.9,3.95,WHITE,radius=True)
pts=[(7.4,5.35),(8.55,3.15),(10.1,3.9),(11.5,5.2)]
for a,b in zip(pts,pts[1:]):line(*a,*b,TEAL,7)
for x,y in pts:rect(x-.07,y-.07,.14,.14,NAVY,radius=True)
text(7.05,5.6,1.8,.3,'어깨',14,MUTED);text(8.2,2.58,1.7,.32,'팔꿈치',14,MUTED);text(9.7,3.32,1.6,.3,'손목 W',14,MUTED);text(11.0,5.45,1.4,.3,'목표 TCP',14,MUTED)
text(7.5,4.08,.9,.35,'L2',17,NAVY,True);text(9.25,3.05,.9,.35,'L3',17,NAVY,True);text(10.8,4.12,.9,.35,'L4',17,NAVY,True)
text(7.1,5.92,5.1,.3,'설명용 도식 · 실측 비율이나 실제 자세와 다름',10,MUTED)

# 15
slide('14 역기구학 IK 코드','도달 불가능한 목표는 None으로 반환한다','접근각과 팔꿈치 방향을 탐색해 서보 한계 안의 해를 선택합니다.',
      'dofbot_kin.py: ik() | dofbot_arm.py: plan_xyz() | 강의 p.25, 27',
      '코드는 손목 위치를 구하고 D가 유효한지 확인한 뒤 삼각함수로 관절각을 계산합니다. q3의 양·음 두 해는 팔꿈치 방향에 해당합니다. plan_xyz는 수직 하강에 가까운 pitch부터 5도 간격으로 내려가며 가능한 해를 찾습니다. 이 과정은 운동학적 도달 가능성과 관절 범위를 확인하는 것이며 완전한 충돌 회피 경로 계획기는 아닙니다. 코드 예제는 핵심 계산 발췌이며 입력 단위 변환과 결과 반환 등의 나머지 본문은 원본 파일에서 확인할 수 있습니다.')
code('rw = r - L4 * math.sin(p)\nzw = z - H - L4 * math.cos(p)\nD = (rw*rw + zw*zw - L2*L2 - L3*L3) / (2*L2*L3)\nif abs(D) > 1.0:\n    return None\nq3 = elbow * math.acos(D)\nq2 = math.atan2(rw, zw) - math.atan2(\n    L3*math.sin(q3), L2 + L3*math.cos(q3))\nq4 = p - q2 - q3',w=8.55,h=4.15,size=15.5)
card(9.55,2.1,3.0,4.15,'해 선택 조건','pitch: 180 → 90°\n간격: 5°\nelbow: +1, −1\n관절 여유: 3°\n\n범위 안의 첫 해 선택',body_size=16)

# 16
slide('15 서보 변환과 구동','수학의 q를 모터 눈금 s로 바꾼 뒤 보낸다','90° 오프셋과 축 방향을 고려하지 않으면 팔이 반대로 움직일 수 있습니다.',
      'dofbot_kin.py: servo_to_q(), q_to_servo() | dofbot_arm.py: _send() | 강의 p.15, 27, 29',
      '서보 명령 s와 기구학 관절각 q는 같은 값이 아닙니다. 베이스와 손목 회전은 s에서 90도를 빼고, 어깨·팔꿈치·손목 굽힘은 90도에서 s를 빼서 q로 변환합니다. 구동 직전에는 이 식을 역으로 적용합니다. main은 가장 큰 관절 변화량과 30도/초 설정을 이용해 이동 시간을 계산하며 최소 500ms를 줍니다. 다만 일부 수직·수평 보간은 400ms를 명시하므로 모든 구간에서 30도/초가 엄격하게 보장된다고 말할 수는 없습니다. 관절 한계 검사는 있어도 충돌 모델 전체를 검사하는 것은 아닙니다.')
table(['축','관절각 변환','역할'],[('1','q1 = s1 − 90','베이스 방향'),('2 / 3 / 4','qi = 90 − si','어깨 / 팔꿈치 / 손목 굽힘'),('5','q5 = s5 − 90','집게 회전'),('6','기구학 q와 별도 개폐 명령','그리퍼 닫기·열기')],x=.7,y=2.1,w=6.15,h=3.7,widths=[1.4,2.7,2.05],size=16)
code('dmax = max(abs(a-b) for a,b\n           in zip(s6[:5], _last[:5]))\nt_ms = int(t_ms or max(\n    500, dmax/MAX_SPEED*1000))\narm.Arm_serial_servo_write6(\n    s1, s2, s3, s4, s5, s6, t_ms)',x=7.12,y=2.1,w=5.46,h=3.7,size=14.5,label='구동 핵심을 읽기 쉽게 축약한 코드')
callout('검사 범위: 작업 공간·관절 한계·명령 시간. 완전한 장애물 충돌 회피 기능은 미구현.',color=GOLD)

# 17
slide('16 비전–제어 인터페이스','같은 엔진을 또 띄우지 않고 JSON을 공유한다','검출 시간과 프레임 크기, 박스, 점수, 클래스 이름을 전달합니다.',
      '현장 yolo_cam_web.py → /dev/shm/yolo_dets.json | detect_bridge.py: read_dets(), detect(), enrich()',
      '실제 검출 공유 파일은 t, w, h, dets 필드를 갖습니다. 각 검출은 박스 네 좌표와 신뢰도, 클래스 이름 순서의 배열입니다. 모터가 움직인 동안의 오래된 결과를 사용하지 않도록 read_dets는 after 시각보다 새로운 데이터를 기다립니다. detect는 기본 0.5초 안정 대기 후 세 프레임 중 검출 개수가 가장 많은 프레임을 선택합니다. 이는 다중 프레임 추적이나 투표 알고리즘이 아니라 프레임 선택 휴리스틱입니다. 방향 추정은 서버에 별도의 원본 프레임을 요청하며 박스와 IoU로 연결합니다. 발표의 JSON 값은 스키마를 설명하는 예시입니다.')
code('{\n  "t": 1795342662.0,\n  "w": 640, "h": 480,\n  "dets": [\n    [204, 198, 380, 379, 0.94, "ball"]\n  ]\n}',w=7.3,h=3.8,size=18,label='공유 JSON 스키마 · 숫자는 설명용 예시')
card(8.35,2.1,4.2,3.8,'최신 결과만 사용','시각 t > after 확인\n0.5초 안정 대기\n3개 프레임 중 검출 수 최대\n기본 갱신 대기 제한 3초\n\n두 번째 모델 / 카메라 실행 불필요',body_size=17)
callout('현재는 물체 추적 ID가 없으므로, 재관측 전후에 같은 물체인지 완벽히 보장하지 못합니다.',color=GOLD)

# 18
slide('17 파지 높이 설정','전체 높이와 파지 높이는 서로 다른 설정이다','이번 실험은 최신 main의 기본값으로 실행했습니다. 이전 요청값 반영은 별도 과제입니다.',
      'sort_l2.py: GRASP, grasp_of() | 이전 사용자 요청: 모두 세운 기준, square는 후속 25mm',
      '사용자가 정한 파지 높이는 작업대 면에서 집게가 물체를 물리는 위치까지의 거리이므로 절반으로 나누면 안 됩니다. 이전 요청은 비타500 65, 종이컵 35, AA 25, 탁구공 20, 지우개 20mm였고, 큐브는 후속 실측에서 25mm를 지정했습니다. 하지만 최신 main의 기본 파지값은 표와 다릅니다. 이번 배포·분류에서는 main을 임의로 고치지 않고 그대로 실행했으므로 요청값이 모두 반영되었다고 쓰면 부정확합니다. 특히 AA의 전체 높이 14mm 설정은 누운 배치에 해당하는 가정이므로 세운 건전지에 그대로 적용할 수 없습니다. 둥근 물체는 추정 폭의 절반으로 별도 파지 높이를 구합니다.')
table(['물체','이전 지정 파지 높이 (mm)','main 기본 z_grasp (mm)','비고'],[
('비타500','65','45','품목별 실험 필요'),('종이컵','35','25','검출 시 테두리 전용 계산 가능'),('AA 건전지','25','8','세운 / 누운 배치 구분 필요'),('탁구공','20','18','둥근 물체는 추정 폭 / 2 사용'),('지우개','20','12','이번 실험 기본값 사용'),('큐브블럭','25 (후속 지정)','15','30mm 큐브 기준 기본값')],h=3.9,widths=[1.7,3.2,3.25,3.85],size=15)
callout('직접 지정한 파지 높이는 이미 z 목표입니다. 다시 2로 나누지 않습니다.',y=6.35,color=GOLD)

# 19
slide('18 물체별 접근 방법','모양에 따라 집게 방향과 접근 경로를 바꾼다','길쭉한 물체, 둥근 물체, 종이컵을 같은 방식으로 잡지 않습니다.',
      'detect_bridge.py: object_axis(), cup_geometry() | sort_l2.py: is_round(), roll_of(), cup_grasp()',
      '길쭉한 물체는 원본 이미지의 배경색 차이로 영역을 분리하고 최소면적 회전 사각형의 긴 방향을 구합니다. 이 방향을 로봇이 물체를 향하는 방향과 비교해 손목 회전각을 선택합니다. 둥근 물체는 상자 비율과 추정 폭 범위를 확인한 뒤 중심 높이를 사용하고, 목표를 반경 방향으로 15mm 앞에 보정합니다. 멀리 있어 위에서 접근하기 어려우면 옆 접근을 시도합니다. 컵은 rim 위치와 높이를 근사해 로봇 쪽 테두리를 잡도록 별도 처리합니다. 이 기능들이 코드에 있는 것과 모든 품목에서 성공 검증을 마쳤다는 것은 다릅니다.')
card(.7,2.1,3.8,3.9,'길쭉한 물체','지우개 · AA 등\n원본 이미지에서 윤곽 추정\n긴 방향 → axis_deg\n가로세로비 → elong\n짧은 방향을 물도록 손목 회전',body_size=17)
card(4.8,2.1,3.8,3.9,'둥근 물체','탁구공 · 일부 불량품\n상자 비율 + 실제 폭으로 판단\n중심 높이 추정\n앞쪽 15mm 보정\n필요하면 옆으로 접근',body_size=17)
card(8.9,2.1,3.7,3.9,'종이컵','컵 높이·입구 위치 근사\n몸통 대신 가까운 테두리 파지\n테두리 아래 15mm 목표\n컵 전용 집게각 사용\n성공 범위 추가 실험 필요',accent=GOLD,body_size=17)

# 20
slide('19 파지 동작 순서','접근·하강·닫기·상승을 단계로 나눈다','마지막 구간의 pitch를 고정해 집게가 물체를 옆으로 쓸지 않도록 합니다.',
      'dofbot_arm.py: pick(), move_vertical(), pick_side() | sort_l2.py: pick_and_place()',
      '일반 파지는 물체 위로 접근한 뒤 집게를 열고, 최종 30mm 구간을 같은 pitch로 나눠 내려갑니다. 집게를 닫은 다음 위로 들어 올리고 피드백을 확인합니다. sort_l2의 기본 lift는 파지 위치에서 65mm입니다. 운반 높이는 90mm와 파지 높이+45mm 중 큰 값이며, 목적지에서는 파지 높이+5mm로 내려가 놓습니다. 이 수치는 main 설정 설명이며 실제 집게가 모든 구간에서 정확히 그 높이에 있다는 실측 결과는 아닙니다. 픽셀 하나에서 최종 서보각으로 바로 뛰는 방식 대신 중간 접근점을 사용합니다.')
steps=[('1 관측','LOOK + 새 프레임'),('2 접근','파지점 위로 이동'),('3 하강','마지막 30mm 분할'),('4 파지','집게 닫기'),('5 상승','기본 +65mm'),('6 운반','높이 ≥90mm'),('7 놓기','목표 높이 +5mm'),('8 재관측','LOOK으로 복귀')]
for i,(a,b) in enumerate(steps):
    col=i%4;row=i//4;x=.7+col*3.12;y=2.16+row*1.75
    card(x,y,2.82,1.43,a,b,body_size=14)
    if col<3:arrow(x+2.87,y+.62,.2,.2)
callout('각 구간은 IK·범위 검사 후 구동합니다. 실제 충돌 및 파지 여부는 별도 검증이 필요합니다.')

# 21
slide('20 분류 규칙과 목적지','defective만 왼쪽, 정상 품목은 오른쪽으로 보낸다','목적지를 여러 슬롯으로 나눠 같은 위치에 겹쳐 놓는 것을 줄입니다.',
      'sort_l2.py: side_of(), DROP, MIN_SCORE, MAX_X, plan()',
      '분류 함수는 defective 문자열이면 left, 나머지는 right를 반환합니다. 오른쪽은 y 음수, 왼쪽은 y 양수입니다. 각 방향에 여덟 슬롯이 있고 성공할 때만 슬롯 수를 증가시킵니다. 이번 성공 목적지는 정상 탁구공 45,-215, 지우개 85,-200, 불량품 45,215mm였습니다. 루프는 신뢰도 0.5 미만과 x가 290mm를 넘는 물체 등을 제외합니다. 주의할 점은 슬롯 카운터가 실행할 때마다 0으로 초기화된다는 것입니다. 다음 실험에서 다시 시작하면 이미 물체가 있는 슬롯을 고려해야 합니다.')
code('def side_of(cls):\n    return "left" if cls == "defective" else "right"\nMIN_SCORE = 0.5\nMAX_X = 290.0\n# Advance slot only after success\nif ok:\n    count[side] += 1',w=8.15,h=4.1,size=16)
card(9.13,2.1,3.45,3.95,'이번 사용 슬롯','정상 1: (45, −215)\n정상 2: (85, −200)\n불량 1: (45, +215)\n\n재시작 시 점유 슬롯\n추적 기능 보완 필요',accent=GOLD,body_size=16)

# 22
slide('21 실패 처리','집게가 거의 끝까지 닫히면 빈손으로 판단한다','현재 피드백은 집게 각도 기반의 간접 판정입니다.',
      'sort_l2.py: EMPTY_MARGIN, pick_and_place(), FAILED | 실험 로그 그리퍼 118 / 124 / 122 / 169',
      '물체를 잡지 못하면 집게가 닫는 목표각 근처까지 돌아갑니다. 이번에는 170도 명령에 169도가 읽힌 두 시도를 빈손으로 기록했습니다. 성공 기록에서는 118, 124, 122도가 읽혔습니다. 이 차이는 물체가 집게를 막았다는 간접 증거이지 물체가 안전하게 목적지에 놓였다는 완전한 증거는 아닙니다. 컵은 테두리만 잡는 특성 때문에 별도의 판정 예외를 사용합니다. 같은 클래스의 가까운 위치에서 두 번 실패하면 제외하는 로직이 있지만 추적 ID가 없어 물체가 움직이면 같은 대상으로 인식하지 못할 수 있습니다. 읽기 결과 None이면 현재 빈손 검사가 생략되므로 후속 개선 항목입니다.')
code('g = arm.read_servos()[5]\nmargin = EMPTY_MARGIN_CLS.get(\n    o["cls"], EMPTY_MARGIN)\nif g is not None and g >= grip-margin:\n    arm.gripper(arm.GRIP_OPEN)\n    return False, "empty grasp"',w=7.6,h=3.7,size=17,label='sort_l2.py · 핵심 조건 발췌 / 표시 문구 축약·번역')
card(8.58,2.1,4.0,3.85,'실험과 해석','완료 기록: 118 / 124 / 122°\n빈손 기록: 169°\n명령 닫기각: 170°\n\n미끄러짐·상승·안착은\n영상 또는 센서로 추가 확인',body_size=16)
callout('후속 개선: 읽기 실패 시 중단, 파지 후 영상 확인, 물체 추적, 재시도 상한과 슬롯 상태 보존.',color=GOLD)

# 23
slide('22 Jetson 배포','정확한 v3 모델을 FP16 엔진으로 변환해 실행했다','최신 main 코드와 현장 서버·보정 파일을 구분해 반영했습니다.',
      'docs/APPLY_LATEST.md | docs/deployments/main-881ec17-20261122.json',
      '기준 main 커밋은 881ec17입니다. 모델은 vision_v3.onnx의 해시를 확인한 다음 Nano에서 trtexec로 FP16 엔진을 만들었습니다. 빌드는 성공했으며 약 12분43초가 걸렸습니다. 제어 파이썬 파일 열 개를 반영했고, 검출 공유 기능이 추가된 현장 웹 서버와 현장 H.npy, calib.json은 유지했습니다. 웹 서버가 실제 v3.engine을 사용하고 최신 JSON을 내보내는지 확인했습니다. 관측 화면의 약 11FPS와 TRT 81~84ms는 당시 표시값이며 정식 성능 벤치마크가 아닙니다. 추가 비타500 데이터의 재학습을 수행했다고 주장하지 않습니다.')
code('/usr/src/tensorrt/bin/trtexec \\\n  --onnx=vision_v3.onnx \\\n  --saveEngine=v3.engine --fp16\n\npython3 -u yolo_cam_web.py \\\n  --engine /home/nano/work/vla/v3/v3.engine \\\n  --port 5000',w=8.0,h=3.9,size=16,label='실제 배포 명령 · 로봇 구동 명령 아님')
card(8.98,2.1,3.6,3.9,'배포 확인','제어 코드 10개 일치\n모델·엔진 해시 기록\n현장 보정 파일 보존\n640 × 480 영상 확인\n표시 속도 약 11FPS\n추가 재학습은 미실행',body_size=17)

# 24
slide('23 실제 분류 결과','5회 시도에서 이동 완료 3건, 빈손 2회를 기록했다','초기 검출 물체 5개 중 AA는 거리 제한으로 시도하지 않았습니다.',
      'grasp_integration/pick_attempts/v3-live-sort-20261122.json | Jetson sort_20261122.csv',
      '표는 실제 자동 분류 로그 다섯 행입니다. 시간은 2026년 11월22일 현장 기록입니다. 탁구공과 지우개는 오른쪽, 불량품 한 개는 왼쪽으로 이동 완료를 기록했습니다. 불량에 대한 시도 중 두 번은 빈손으로 끝났습니다. 같은 클래스가 두 번 나오더라도 개별 물체 추적 ID가 없으므로 각 로그 행을 물체의 확정된 정체와 연결할 수는 없습니다. 따라서 세 건의 프로그램 완료 기록을 전체 물체 분류 성공이나 검증된 60% 성공률로 표현하지 않습니다. 완료는 제어 로그 및 집게 피드백 기준이며 사용자에 의한 최종 안착 확인은 별도입니다.')
table(['시작 시각','레이블','로봇 (x, y) mm','결과','집게 피드백'],[
('19:17:42','ball','(200.9, −2.3)','오른쪽 이동 완료 기록','118°'),
('19:17:58','eraser','(220.2, −58.9)','오른쪽 이동 완료 기록','124°'),
('19:18:14','defective','(193.8, +47.6)','빈손 → 실패','169°'),
('19:18:25','defective','(248.3, +35.6)','왼쪽 이동 완료 기록','122°'),
('19:18:44','defective','(278.2, −78.2)','빈손 → 실패','169°')],h=3.83,widths=[1.5,1.65,3.1,3.8,1.95],size=15.5)
callout('완료 = 프로그램 기록과 각도 피드백 기준. 전체 품목의 반복 성공률과 최종 안착 검증은 미완료.',color=GOLD)

# 25
slide('24 실험 화면과 남은 물체','분류 전후 화면으로 확인한 사실만 기록한다','종료 시 AA만 검출되었습니다. 사라진 불량 물체의 목적지는 확인되지 않았습니다.',
      'artifacts/v3-sort-preflight-20261122.jpg · v3-sort-final-20261122.jpg | 이번 실행 기록',
      '왼쪽은 분류 직전 화면이며 정상 탁구공, 지우개, 불량 두 개, AA가 검출됩니다. 오른쪽 종료 화면에는 AA 하나만 검출되었습니다. 물체가 화면에서 없어졌다는 사실만으로 정상 분류가 끝났다고 볼 수 없습니다. 마지막 불량품은 빈손 판정 이후 시야에서 사라졌고 작업대 어디에 있는지 확인되지 않았습니다. AA는 로봇 x좌표 약 295mm로 제한 290mm를 넘었습니다. 팔은 관측 자세로 돌아왔으며 실제 최종 읽기는 85,126,0,2,90,30도였습니다. 슬라이드에 사진을 넣는 작업을 위해 로봇을 추가로 움직이지 않았습니다.')
photo(pathlib.Path('artifacts/v3-sort-preflight-20261122.jpg'),.75,2.12,5.75,3.6)
photo(pathlib.Path('artifacts/v3-sort-final-20261122.jpg'),6.82,2.12,5.75,3.6)
text(.85,5.8,5.55,.35,'시작: 정상 2개 + 불량 2개 + AA',17,NAVY,True)
text(6.92,5.8,5.55,.35,'종료: AA 검출 / 불량 1개 위치 미확인',17,NAVY,True)
callout('미처리 물체 재배치와 물리적 위치 확인 후 후속 실험이 필요합니다.',y=6.35,color=GOLD)

# 26
slide('25 LIVE DEMO','여기에 라이브 데모 영상 삽입','현재 슬라이드는 영상 삽입 위치를 표시한 자리이며, 실제 동영상은 포함되어 있지 않습니다.',
      '촬영 권장 장면: 검출 화면 + 실제 로봇팔 + 좌우 분류 공간이 함께 보이는 영상',
      '이 슬라이드에는 반드시 실제 데모 영상을 삽입해야 합니다. 현재 파일에는 영상이 들어 있지 않습니다. PowerPoint의 삽입 메뉴에서 비디오, 이 디바이스를 선택하고 MP4를 넣습니다. 영상은 관측, 검출, 접근, 파지, 들어 올림, 분류 위치에 놓기까지 이어져야 합니다. 카메라 화면만으로는 파지와 안착을 확인하기 어려우므로 외부에서 로봇팔과 분류 위치도 같이 촬영하는 것이 좋습니다. 성공 장면만 짧게 편집할 경우 전체 실험 로그와 실패 사례를 앞 슬라이드에서 별도로 설명합니다. 실패 장면을 성공으로 해석하는 자막을 넣지 않습니다.')
rect(1.65,2.18,10.02,3.55,NAVY,radius=True)
text(2.02,2.7,9.25,.65,'[영상 삽입 필요]',31,'73D4D0',True,align=PP_ALIGN.CENTER)
text(2.02,3.55,9.25,.65,'인식 → 접근 → 파지 → 상승 → 정상·불량 분류',22,WHITE,True,align=PP_ALIGN.CENTER)
text(2.02,4.57,9.25,.55,'권장: 실제 로봇과 분류 위치가 함께 보이는 MP4 · 30~60초',15,'C6D3E0',align=PP_ALIGN.CENTER)
text(.85,6.04,11.8,.65,'PowerPoint: 삽입 → 비디오 → 이 디바이스 → 준비한 데모 영상 선택',17,TEAL,True,align=PP_ALIGN.CENTER)

# 27
slide('26 문제 해결 기록','문제마다 원인과 확인 결과를 나눠 남겼다','확인되지 않은 원인은 추정이라고 표시하고, 설정을 임의로 바꾸지 않습니다.',
      '배포 보고서 · 관측 자세 정렬 기록 · 실제 분류 기록 | 강의 p.57',
      '모델 링크의 404는 비공개 저장소 접근 경로 문제로 사용자 로그인 다운로드 후 해시를 확인해 해결했습니다. 마커가 잘리는 문제는 관측 자세와 시트 배치, 필요한 기준점의 수를 구분해 접근했습니다. 보정 자세와 현재 자세의 차이는 저장된 LOOK에 맞추는 것으로 해결했습니다. AA가 멀리 있는 것은 도달 제한으로 분류하지 않은 상태이며 제한을 풀어 해결하지 않았습니다. 빈손 실패의 세부 원인은 검증되지 않았습니다. 위치 오차나 물체 밀림 등이 가능하지만 확정 원인으로 쓰지 않았습니다.')
table(['문제','확인한 원인 / 조건','처리와 남은 검증'],[
('ONNX 다운로드 404','인증된 비공개 저장소 접근 필요','로그인 다운로드 후 정확한 해시 확인'),
('마커 일부가 잘림','화각·자세·시트 위치 영향','시야 확보 / 보정 방식에 필요한 대응점 확인'),
('영상과 목표 위치가 어긋남','현재 자세가 저장된 LOOK과 다름','관측 자세 정렬 후 새 프레임 사용'),
('AA 미처리','x 약 295mm > 제한 290mm','중앙으로 재배치 필요 / 제한 유지'),
('불량품 빈손 파지','169°까지 닫힘 / 세부 원인 미확정','위치·높이·물체 밀림을 영상으로 재검증')],h=3.95,widths=[2.7,4.15,5.15],size=15)

# 28
slide('27 정량 검증 계획','실측 오차와 품목별 반복 성공률을 다음 실험에서 잰다','아래 표는 향후 측정 양식입니다. 아직 채우지 않은 값을 성과로 제시하지 않습니다.',
      '강의 p.50–52, 54, 58 | 현재 기록에는 독립된 5점 실측 오차 표가 없음',
      '강의의 FK 검증과 터치 테스트 목표를 참고해 후속 측정 계획을 구성했습니다. 다섯 관절 자세에서 예측 TCP와 실제 위치의 오차를 비교하고, 작업 영역 가운데와 가까운 좌우·먼 좌우의 다섯 점에서 목표와 실제 터치 위치를 기록합니다. 강의의 ±5mm 기준은 목표이지 현재 달성한 수치가 아닙니다. 전체 여섯 품목을 세운 배치와 누운 배치로 구분해 반복 시도하고 검출 누락, IK 거부, 빈손, 운반 중 낙하, 최종 안착을 나눠 기록해야 합니다. MuJoCo와의 비교 및 다중 자세 hand-eye는 앞으로 선택 가능한 확장 과제입니다.')
table(['측정 항목','측정 방식','현재 상태'],[
('FK 실물 오차','5개 자세: FK 예측 vs 자로 잰 TCP','수치 표 미확보'),
('평면 좌표 오차','가운데 / 가까운 좌우 / 먼 좌우 실측','독립 5점 실측 미완료'),
('품목별 파지 성공','품목·배치별 반복 횟수와 성공 건수 기록','일부 품목 1회성 실행 기록'),
('정상·불량 분류 정확도','정답 레이블 vs 검출 레이블 비교','혼동행렬·검증 데이터 미확보'),
('운반·안착 성공','물체를 들고 목적지에 놓았는지 영상 확인','추가 외부 촬영 필요')],h=3.95,widths=[2.8,5.6,3.6],size=16)

# 29
slide('28 후속 개선','다음 단계는 새로운 기능보다 설정과 실패 검증이다','자동 파이프라인을 품목별로 재현 가능한 동작으로 만드는 작업이 남아 있습니다.',
      '현재 main과 실제 분류 기록을 바탕으로 한 후속 제안 · 아직 적용하지 않은 항목',
      '우선 이전 사용자 파지 높이와 main의 기본값을 맞출지 결정하고, 각 품목의 세운 배치와 누운 배치를 구분해야 합니다. 두 번째로 TCP 정의를 통일해 H와 L4 실측값을 재확인하고 독립 기준점 오차를 측정해야 합니다. 세 번째로 읽기 실패에서 안전하게 중단하고, 물체 추적과 낙하 확인을 추가하는 것이 필요합니다. 네 번째로 프로그램 재시작 후에도 분류 슬롯 점유 상태가 남도록 바꾸면 반복 실험의 중복 배치를 줄일 수 있습니다. 비타500 추가 데이터 재학습은 준비 단계이며 이번 자료에서 학습·배포 완료로 표현하지 않았습니다.')
card(.7,2.1,5.72,1.72,'우선 1 · 설정 일치','TCP·링크 길이 재실측 / 세운·누운 물체 구분\n요청 파지 높이와 main 기본값 차이 해결',body_size=16)
card(6.78,2.1,5.82,1.72,'우선 2 · 검증','독립 5점 좌표 오차 / 품목별 반복 파지\n정상·불량 정답 데이터와 분류 정확도',body_size=16)
card(.7,4.12,5.72,1.72,'우선 3 · 실패 처리','피드백 None이면 중단 / 파지 후 영상 확인\n물체 추적·재시도 상한·놓친 물체 위치 확인',body_size=16)
card(6.78,4.12,5.82,1.72,'우선 4 · 반복 운용','점유 슬롯 저장 / 재시작 시 중복 배치 방지\n비타500 추가 학습은 별도 검증 후 진행',accent=GOLD,body_size=16)

# 30
slide('29 참고 자료와 재현','설명은 강의, 실제 main 코드, 현장 기록을 근거로 했다','본문의 코드 조각은 핵심 발췌 또는 명시한 축약본입니다.',
      '저장소: github.com/ChangHee123456/EmbeddedAI_robot_project | 기준 코드 main 881ec17',
      '강의 PDF는 Week12_Manipulator Geometry (2).pdf이며 김성호 교수의 임베디드멀티모달인공지능 12주차 자료입니다. 좌표계, 기구학, 평면 보정, 높이 보정 및 실습 절차의 원리를 참고했습니다. 강의의 시뮬레이션 수치나 요구 기준은 우리 팀이 측정한 성과로 전용하지 않았습니다. 실제 구현은 지정한 main 커밋의 제어 코드와 배포 시 보존한 현장 웹 서버에 근거합니다. 분류 결과는 Hyeseong의 JSON 기록 및 Jetson CSV 로그를 근거로 합니다. 강의 PDF 자체는 저장소에 다시 업로드하지 않습니다. 인터넷 주소는 실험일의 내부망 주소로 이후 변경될 수 있습니다.')
table(['자료','확인할 내용'],[
('강의 PDF / Week12 Manipulator Geometry','p.6–18 좌표·FK / p.23–30 IK·동작\np.32–39 카메라·H·높이 / p.50–58 실습·검증'),
('main 881ec17 / jetson/ctrl/','detect_bridge.py · dofbot_kin.py · dofbot_arm.py\nsort_l2.py · calib_from_markers.py · calib_by_cube.py'),
('현장 배포·실험 기록','docs/deployments/main-881ec17-20261122.json\ngrasp_integration/pick_attempts/v3-live-sort-20261122.json'),
('카메라 웹 / 실험 당시 주소','Jetson Ubuntu: http://localhost:5000/\n같은 네트워크 PC: http://192.168.45.192:5000/')],h=3.95,widths=[4.3,7.7],size=15)

# 31: supplementary detail preserves slide 26 as the explicit demo placeholder.
slide('부록 · 비전 학습 근거','YOLO11n의 3차 학습 모델을 사용했다','저장소에 기록된 기존 학습 결과입니다. 이번 제어 실험에서 재학습한 결과는 아닙니다.',
      'docs/vision_3rd_model.md | runs_v2/v3/args.yaml, results.csv | 기준 main 881ec17',
      '저장소 보고서에 따르면 모델 구조는 YOLO11n이며 v3는 세 번째 학습 버전을 뜻합니다. v2c best.pt에서 50 epoch를 추가 학습했고 batch는 8, 입력 크기는 640입니다. 기존 v2 데이터에 신규 원본 사진을 합치고 중복·판독 불가 사진을 정리했으며, train 566장, validation 71장, test 54장으로 나눴다고 기록되어 있습니다. test는 v2c와 같은 54장이므로 보고서 내 비교가 가능합니다. 보고된 test mAP50은 0.964, mAP50-95는 0.896, 비타500 AP50은 0.858입니다. 비타500의 test 표본이 5개뿐이므로 일반화에는 주의해야 합니다. 이 수치들은 새로 재평가한 결과나 실제 파지 성공률이 아니며, 이번에 준비한 추가 비타500 데이터의 학습·배포는 별도로 아직 수행하지 않았습니다.')
code('\n'.join(['python tools/v2_train.py '+chr(92), '  --name v3 '+chr(92), '  --model runs_v2/v2c/weights/best.pt '+chr(92), '  --data data/v3/data.yaml '+chr(92), '  --epochs 50 --batch 8', '', '# Weights -> ONNX -> TensorRT', '# Controller reads detections']),w=7.65,h=4.05,size=16,label='저장소의 학습 재현 명령 / 이번 작업에서 실행하지 않음')
card(8.63,2.1,3.95,4.05,'저장소 보고 수치','Train / Val / Test\n566 / 71 / 54장\n\nTest mAP50: 0.964\nmAP50–95: 0.896\n비타500 AP50: 0.858',body_size=17)
callout('비전 검출 평가 ≠ 로봇 파지 성공률. 비타500 Test 표본은 5개로 작습니다.',y=6.35,color=GOLD)

# Save editable deck and standalone speaker notes.
deck=OUT/'DOFBOT_vision_sorting_detailed.pptx'
prs.core_properties.title='DOFBOT 비전–로봇 연동: 검출부터 정상·불량 분류까지'
prs.core_properties.subject='강의 기반 구현 과정, 핵심 코드, 실제 분류 결과와 미완료 검증'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.keywords='DOFBOT, Jetson, YOLO, FK, IK, Homography, 정상 불량 분류'
prs.save(deck)
(OUT/'slide_content.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n{p["subtitle"]}\n\n{p["notes"]}\n근거: {p["source"]}' for p in pages),encoding='utf-8')

# Structural/layout audit; no robot or network calls.
problems=[]; audit=[]
for i,s in enumerate(prs.slides,1):
    for sh in s.shapes:
        if min(sh.left,sh.top)<-100 or sh.left+sh.width>prs.slide_width+100 or sh.top+sh.height>prs.slide_height+100:
            problems.append({'slide':i,'type':'outside_slide','name':sh.name})
    audit.append({'slide':i,'shapes':len(s.shapes),'notes_present':bool(s.notes_slide.notes_text_frame.text.strip())})
check=Presentation(deck)
assert len(check.slides)==31
assert '영상 삽입' in '\n'.join(sh.text for sh in check.slides[25].shapes if sh.has_text_frame)
assert not problems, problems
(OUT/'validation.json').write_text(json.dumps({'slides':len(check.slides),'all_notes_present':all(x['notes_present'] for x in audit),'outside_slide':problems,'embedded_video':False,'demo_placeholder_slide':26,'audit':audit},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'pptx':str(deck),'bytes':deck.stat().st_size,'slides':len(check.slides)},ensure_ascii=False),flush=True)
