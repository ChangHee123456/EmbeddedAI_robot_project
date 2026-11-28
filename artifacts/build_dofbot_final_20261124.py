"""Build a concise main-only DOFBOT presentation, notes and evidence manifest."""
from pathlib import Path
import hashlib, json, shutil, sys, zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'artifacts/ppt_tools'))
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

OUT = ROOT / 'presentations/dofbot_vision_sorting'
OUT.mkdir(exist_ok=True)
NAME = 'DOFBOT_main_final_20261124'
manifest = json.loads((OUT / 'source_manifest_10slides.json').read_text(encoding='utf-8'))
for entry in manifest['files']:
    raw = (ROOT / 'main-latest' / entry['path']).read_bytes()
    sha = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    assert sha == entry['git_blob_sha'], entry['path']
history = json.loads((ROOT / 'docs/deployments/calibration-history-verified-20261122.json').read_text(encoding='utf-8'))
assert history['previous_applied_calibration']['marker_ids'] == [1, 2]
assert history['calibration_used_by_latest_sort']['cube_target_count'] == 7

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
BG, NAVY, INK, MUTED = 'F5F7FA', '152C46', '23384D', '607186'
TEAL, GOLD, RED, WHITE = '007F86', 'D49A26', 'C34E4E', 'FFFFFF'
FONT = '맑은 고딕'
pages, shots = [], []

def rgb(c): return RGBColor.from_string(c)

def box(x, y, w, h, fill=WHITE, edge=None, rounded=True):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
                              Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb = rgb(fill)
    if edge: s.line.color.rgb = rgb(edge)
    else: s.line.fill.background()
    if rounded: s.adjustments[0] = .10
    return s

def txt(x, y, w, h, value, size=20, color=INK, bold=False, font=FONT, center=False):
    s = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = s.text_frame; tf.clear(); tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(.02)
    tf.margin_top = tf.margin_bottom = Inches(.015)
    for i, line in enumerate(value.split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line; p.font.name = font; p.font.size = Pt(size)
        p.font.color.rgb = rgb(color); p.font.bold = bold
        p.space_after = Pt(7); p.line_spacing = 1.12
        if center: p.alignment = PP_ALIGN.CENTER
    return s

def line(x1, y1, x2, y2, color=TEAL, width=2):
    s = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    s.line.color.rgb = rgb(color); s.line.width = Pt(width)
    return s

def dot(x, y, color=GOLD, r=.055):
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x-r), Inches(y-r), Inches(2*r), Inches(2*r))
    s.fill.solid(); s.fill.fore_color.rgb = rgb(color); s.line.fill.background()

def arrow(x, y, w=.32, h=.26, color=TEAL):
    s = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb = rgb(color); s.line.fill.background()

def new(kicker, title, sub, notes, source, question, answer):
    global slide
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid(); slide.background.fill.fore_color.rgb = rgb(BG)
    box(0, 0, .16, 7.5, TEAL, rounded=False)
    txt(.6, .35, 11.7, .3, kicker, 11, TEAL, True)
    txt(.6, .92, 12.1, .65, title, 28, NAVY, True)
    txt(.62, 1.64, 12, .55, sub, 15, MUTED)
    line(.62, 6.98, 12.7, 6.98, 'D5DFE9', .8)
    txt(.64, 7.11, 11.5, .22, 'DOFBOT  /  main 881ec17  /  인식 → 좌표 변환 → 파지 → 분류', 8.5, MUTED)
    txt(12.1, 7.07, .55, .3, '%02d' % len(prs.slides), 12, TEAL, True, center=True)
    slide.notes_slide.notes_text_frame.text = notes + '\n\n근거: ' + source + '\n\n확인 질문: ' + question + '\n답: ' + answer
    pages.append(dict(slide=len(prs.slides), title=title, notes=notes, source=source, question=question, answer=answer))

def card(x, y, w, h, title, body, accent=TEAL, size=18):
    box(x, y, w, h)
    box(x, y, .055, h, accent, rounded=False)
    txt(x+.23, y+.2, w-.45, .5, title, 20, accent, True)
    txt(x+.23, y+.91, w-.45, h-1.04, body, size)

def code(x, y, w, h, value, label, size=16):
    box(x, y, w, h, NAVY)
    txt(x+.2, y+.15, w-.4, .32, label, 10, '8DD7D5', True)
    txt(x+.22, y+.65, w-.44, h-.78, value, size, 'F2F6FC', font='Consolas')

def takeaway(value):
    box(.65, 6.3, 12.0, .47, 'DDEEEF')
    txt(.85, 6.38, 11.6, .3, value, 15, TEAL, True, center=True)

def placeholder(x, y, w, h, ident, title, detail, video=False):
    box(x, y, w, h, NAVY if video else 'E7EDF4', TEAL)
    txt(x+.25, y+.25, w-.5, .4, ('영상 삽입 필요' if video else '사진 필요')+' · '+ident, 17, '8DD7D5' if video else TEAL, True)
    txt(x+.35, y+.95, w-.7, h-1.55, title, 25 if video else 20, WHITE if video else NAVY, True, center=True)
    txt(x+.25, y+h-.55, w-.5, .38, detail, 12, 'B7C9DB' if video else MUTED, center=True)
    shots.append(dict(slide=len(prs.slides), id=ident, type='video' if video else 'photo', subject=title, instruction=detail))

new('PROJECT / DOFBOT', '카메라로 찾고, 로봇팔로 잡아서 분류하기',
    'USB 카메라 · Jetson Nano · DOFBOT  |  정상 제품은 오른쪽, 불량 제품은 왼쪽',
    '이 프로젝트는 물체를 화면에서 찾는 것에 그치지 않고, 로봇이 실제 위치로 이동해 잡은 뒤 정상과 불량 목적지로 옮기는 시스템입니다. 발표는 실제 main 코드의 처리 순서를 따라갑니다. 카메라는 로봇팔에 달려 함께 움직이므로 매번 정해진 관측 자세에서 위치를 계산합니다. 이 자료에는 Hyeseong 브랜치의 실험용 30mm 오프셋이나 집게 조정값을 넣지 않았습니다.',
    'main docs/control_guide.md; jetson/ctrl/sort_l2.py', '프로젝트가 연결한 두 영역은?', '카메라의 물체 인식과 로봇팔의 실제 파지·분류입니다.')
txt(.8, 2.5, 5.7, 2.25, '무엇인지 알아내고\n어디에 있는지 계산한 뒤\n잡아서 목적지에 놓는다', 30, NAVY, True)
txt(.82, 5.48, 5.4, .55, '팀명 / 발표자: __________________', 16, MUTED)
placeholder(7.0, 2.35, 5.5, 3.7, 'P01', '로봇팔·카메라·작업대 전체 사진', 'USB 카메라 장착 위치와 좌우 분류 공간까지 촬영')

new('01 / 시스템 흐름', '영상의 위치를 로봇의 동작으로 연결한다',
    '카메라와 추론 서버는 한 번만 실행하고, 제어 프로그램은 검출 결과를 전달받습니다.',
    'USB 카메라 영상은 Jetson의 추론 서버가 읽습니다. 서버는 v3 TensorRT 엔진을 실행해 클래스, 신뢰도, 바운딩 박스를 만들고 공유 JSON으로 전달합니다. detect_bridge는 이를 픽셀에서 mm로 바꾸고, sort_l2는 대상과 분류 목적지를 선택합니다. dofbot_arm과 dofbot_kin은 관절각을 계산해 Arm_Lib로 서보를 구동합니다. 물체 하나를 처리하면 LOOK으로 돌아와 새 프레임을 받습니다. H는 이 관측 자세에 맞춘 값이므로 움직이는 중의 영상을 그대로 사용하지 않습니다. main LOOK의 1~5번 축은 [86,126,0,1,90]도입니다.',
    'main detect_bridge.py detect/read_dets; dofbot_arm.py LOOK; sort_l2.py main', '왜 물체 하나를 처리한 뒤 관측 자세로 돌아오나?', '팔에 달린 카메라의 위치와 방향을 보정 때와 같게 만들기 위해서입니다.')
items=[('USB 카메라', '작업대 영상'), ('비전 서버', 'YOLO11n v3 → 검출 JSON'), ('좌표 계산', '픽셀 → 작업대 mm'), ('동작 제어', '목표 XYZ → 관절각')]
for i,(a,b) in enumerate(items):
    x=.7+i*3.12; card(x, 2.55, 2.88, 2.05, a, b, size=17)
    if i<3: arrow(x+2.91, 3.37, .18)
box(.8, 5.05, 11.7, .88, NAVY)
txt(1, 5.28, 11.3, .4, '관측 → 대상 선택 → 파지·운반 → 놓기 → 관측 자세 복귀 → 반복', 20, WHITE, True, center=True)
takeaway('카메라가 움직여도, 좌표 계산은 같은 관측 자세에서 수행합니다.')

new('02 / 물체 인식', '정상 6개 품목과 통합 불량 라벨을 검출한다',
    'v3 모델의 출력은 7클래스입니다. 시험 물품의 개수와 모델 클래스 수는 다릅니다.',
    'main의 클래스 순서는 AA, ball, bita500, cup, defective, eraser, square입니다. 정상 품목 여섯 종류와 불량을 통합한 defective 하나로 총 일곱 클래스입니다. 불량의 세부 원인까지 별도 클래스 번호로 나누지는 않았습니다. 문서에는 뚜껑 열린 병, 라벨 손상 병, 찌그러진 공, 찌그러진 컵, 얼룩 큐브 대용 빨강 큐브가 나옵니다. 시험 목표는 12개지만 정확한 여섯 번째 결함 유형은 main 문서만으로 확정할 수 없어 12종 이름을 만들어 넣지 않았습니다. v3는 YOLO11n의 v2c 가중치에서 50 epoch 추가 학습했고, train 566장·val 71장·test 54장을 사용했습니다. ONNX로 내보낸 후 Jetson에서 TensorRT FP16 엔진으로 실행합니다. 이 수치는 문서에 보고된 학습 조건이며 로봇 분류 성공률을 뜻하지 않습니다.',
    'main docs/vision_3rd_model.md; docs/vision_2nd_model_validation.md; docs/control_guide.md', '12개 시험이라는 말이 12클래스라는 뜻인가?', '아닙니다. 실제 v3 모델 출력은 정상 품목 6개와 통합 불량 1개, 총 7클래스입니다.')
card(.7, 2.35, 6.15, 2.4, '정상 품목 6개', 'AA 건전지 · 탁구공 · 비타500\n미니 종이컵 · 지우개 · 원목 큐브', size=20)
card(7.1, 2.35, 5.5, 2.4, '불량품 → defective', '뚜껑·라벨·형상·표면의 결함을\n하나의 불량 라벨로 통합', accent=RED, size=20)
code(.75, 5.0, 11.8, 1.2, 'AA  ball  bita500  cup  defective  eraser  square', 'v3 클래스 이름 · 순서 고정', 17)
takeaway('학습: YOLO11n v3  →  ONNX 내보내기  →  Jetson TensorRT 엔진으로 추론')

new('03 / 좌표 보정의 출발점', '마커는 물체 인식이 아니라, 위치의 기준을 만든다',
    '초기 ID1·ID2 보정: 베이스 축에서 시트 가까운 변까지 100mm · 좌우 중앙 정렬',
    '12주차 원본 calib_homography.py는 마커 네 개의 중심을 각각 하나의 기준점으로 사용합니다. 우리 초기 보정 기록은 ID1과 ID2 마커의 네 모서리를 각각 사용한 여덟 대응점입니다. 카메라는 ID와 픽셀상의 모서리를 검출하지만 실제 mm 좌표를 스스로 아는 것은 아닙니다. 실제 좌표는 시트 배치와 크기를 아는 사람이 코드나 보정 입력으로 제공합니다. 초기 기록에는 로봇 베이스 축에서 시트 가까운 변까지 100mm, 중앙 정렬이라고 적혀 있습니다. 100mm는 카메라 높이나 두 마커 사이 거리가 아닙니다. 초기 마커 한 변은 기록된 모서리 좌표 차이로 30mm임을 확인할 수 있습니다. 당시 PC 원본 스크립트는 확보되지 않았으므로 main의 4중심점 코드를 실제 2마커 원본으로 제시하지 않습니다. 이후 main에 저장된 현재 H는 큐브를 일곱 위치에 놓아 다시 계산한 값입니다. 두 마커를 썼다는 사실과 현재 저장된 H의 생성 이력을 구분해서 설명합니다.',
    '초기 적용 보정 metadata: docs/deployments/calibration-history-verified-20261122.json; main calib/calib.json, calib_by_cube.py', '마커 2개로 어떻게 기준점 8개를 얻었나?', 'ID1의 모서리 4개와 ID2의 모서리 4개를 각각 대응점으로 사용했습니다.')
card(.7, 2.35, 5.65, 2.7, '실습 원본: 4개 중심점', '마커 4개 × 중심 1개 = 기준점 4개\n각 중심의 픽셀 ↔ 실제 mm', size=19)
card(6.65, 2.35, 5.95, 2.7, '우리 초기 보정: 2개 마커', 'ID1·ID2 × 모서리 4개 = 기준점 8개\n각 모서리의 픽셀 ↔ 실제 mm', size=19)
for i,cx in enumerate([7.3,9.95]):
    box(cx, 4.25, 1.75, .48, NAVY)
    txt(cx+.15, 4.31, 1.45, .26, 'ID '+str(i+1), 13, WHITE, True, center=True)
    for xx,yy in [(cx,4.25),(cx+1.75,4.25),(cx,4.73),(cx+1.75,4.73)]: dot(xx,yy)
txt(.85, 5.4, 11.6, .57, '보정 이력: ID1·ID2 모서리 8점으로 초기 보정 → 큐브 7개 위치로 H 재계산', 18, NAVY, True, center=True)
takeaway('현재 main의 저장 H는 큐브 7점 방식입니다. 초기 2마커 방식과 구분해 설명합니다.')

new('04 / 호모그래피 H', 'H는 화면 좌표를 작업대의 XY로 바꾸는 변환표다',
    '화면의 (u, v)는 픽셀, 로봇이 필요한 (X, Y)는 베이스 기준 mm입니다.',
    'H를 쉽게 말하면 기울어진 사진 속 위치를 실제 작업대 위 위치로 바꾸는 3×3 변환표입니다. 보정할 때는 위치를 아는 기준점의 픽셀 좌표와 실제 mm 좌표를 여러 쌍 모아 H를 구하고 H.npy로 저장합니다. 현재 main의 계산 코드는 calib_by_cube.py에서 px와 wd를 만들어 cv2.findHomography(px, wd)를 호출하는 부분입니다. 원본 두 마커 스크립트가 확보된 것처럼 꾸미지 않고, 실제 main의 H 계산 함수를 보여줍니다. 실행 때는 detect_bridge의 pix2floor가 검출한 픽셀에 H를 곱하고 마지막 값으로 나눠 XY를 얻습니다. 보정과 실행은 다른 단계이며, 물체마다 H 자체를 새로 학습하는 것이 아닙니다. 이 변환은 보정한 작업대 평면과 같은 관측 자세에 대한 관계입니다.',
    'main calib_by_cube.py findHomography; detect_bridge.py pix2floor; calib/H.npy', 'H를 왜 계산하나?', '카메라가 알려준 픽셀 위치를 로봇이 사용할 작업대 XY(mm)로 바꾸기 위해서입니다.')
card(.7, 2.35, 5.25, 1.58, '① 보정할 때', '기준점의 픽셀 ↔ 실제 mm → H 저장', size=18)
card(.7, 4.2, 5.25, 1.58, '② 물체를 잡을 때', '검출 픽셀 → 저장된 H → 작업대 XY', size=18)
code(6.25, 2.35, 6.35, 3.55, 'H, _ = cv2.findHomography(px, wd)\nnp.save("H.npy", H)\n\ndef pix2floor(H, u, v):\n    p = H.dot([u, v, 1.0])\n    return p[0]/p[2], p[1]/p[2]', 'main 코드 발췌 · px: 픽셀 / wd: 실제 mm', 16)
takeaway('H는 물체 종류나 파지 높이를 정하지 않습니다. 화면과 작업대 위치를 연결합니다.')

new('05 / 높이 보정', '물체 중간의 픽셀을 바닥점처럼 취급하면 위치가 어긋난다',
    'main은 바운딩 박스 중심을 사용하고, 그 점이 전체 물체 높이의 절반에 있다고 근사합니다.',
    '옆에서 보는 그림입니다. 카메라에서 물체 중간으로 향하는 시선을 바닥까지 연장하면 B가 됩니다. 바닥용 H는 선택한 픽셀을 바로 이 B 위치로 바꿉니다. 물체가 실제로 서 있는 자리는 그 중간점 바로 아래의 A이므로 두 위치는 다릅니다. main은 카메라 위치 CAM과 물체 전체 높이 hh를 이용해 XY를 카메라 쪽으로 당겨 A를 추정합니다. 코드의 hh/2는 영상에서 선택한 중심점 높이를 근사하기 위한 것입니다. 집게가 잡을 높이 Z를 절반으로 나누는 것이 아닙니다. 계산은 카메라 위치와 물체 높이의 근사값에 의존하므로 실제 위치를 완벽하게 측정한다고 표현하면 안 됩니다. 박스 아래가 화면 밖에서 잘린 경우에는 윗면을 이용하는 별도 분기가 있습니다. 파일 상단 설명보다 실행되는 detect 함수의 일반 분기를 기준으로 설명했습니다.',
    'main detect_bridge.py detect 일반 분기: HEIGHT, CAM, pix2floor, k', '높이 보정과 파지 높이는 같은 계산인가?', '아닙니다. 높이 보정은 XY 위치 오차를 줄이고, 파지 높이 Z는 집게가 도달할 높이를 정합니다.')
box(.7, 2.4, 6.0, 3.6)
line(1.0, 5.55, 6.35, 5.55, MUTED, 2)
box(3.65, 4.2, .65, 1.35, 'B8DDE0', TEAL, False)
dot(1.35, 2.95, NAVY, .11); txt(1.05, 2.52, 2.0, .35, '카메라', 15, NAVY, True)
dot(3.97, 4.75, TEAL, .075)
line(1.35, 2.95, 5.13, 5.55, GOLD, 2.2)
line(3.97, 4.75, 3.97, 5.55, TEAL, 1.5)
dot(3.97, 5.55, TEAL); dot(5.13, 5.55, RED)
txt(3.3, 5.66, 1.2, .3, 'A 실제 자리', 12, TEAL, True)
txt(4.77, 5.66, 1.45, .3, 'B H의 결과', 12, RED, True)
txt(4.25, 4.2, 2.0, .45, '선택한 중심점', 13, TEAL)
txt(.95, 3.7, 2.05, .8, '시선을 바닥까지\n연장하면 B', 16, MUTED)
code(7.0, 2.4, 5.6, 3.6, 'px, py = pix2floor(H, u, v)\nk = (CAM[2]-hh/2) / CAM[2]\ncx = CAM[0]+(px-CAM[0])*k\ncy = CAM[1]+(py-CAM[1])*k', 'main 일반 분기 · 변수명만 간략히 표시', 15)
takeaway('H + 높이 보정 → 물체 XY 추정   /   집게가 잡을 높이 Z → 별도 설정')

new('06 / 관절각 계산', '찾아낸 XYZ를 서보 모터 각도로 바꾼다',
    '로봇 기준 +X는 앞, +Y는 왼쪽, +Z는 위입니다. XY 원점은 베이스 회전축입니다.',
    'XY는 물체가 작업대 어디에 있는지, Z는 집게를 어느 높이로 내릴지 나타냅니다. main의 GRASP가 품목별 기본 파지 높이와 닫는 값을 정합니다. 예를 들어 square 기본 파지 높이는 15mm이므로 목표는 X,Y,15가 됩니다. 이것은 main 기본값의 설명이며 오늘 Hyeseong에서 조정한 실험값을 넣은 것이 아닙니다. IK, 즉 역기구학은 목표 XYZ에 집게 끝이 도달하도록 관절각을 계산합니다. plan_xyz는 CORR 보정, 작업영역, 관절 범위, 도달 가능한 해를 확인하고 q_to_servo로 서보 명령값을 만듭니다. H와 IK를 혼동하지 않아야 합니다. H는 픽셀에서 작업대 위치로, IK는 XYZ에서 모터 각도로 바꿉니다. 팔이 닿지 않는 좌표는 실행하지 않습니다.',
    'main sort_l2.py GRASP; dofbot_arm.py plan_xyz; dofbot_kin.py ik, q_to_servo', 'H와 IK의 역할 차이는?', 'H는 픽셀→XY, IK는 목표 XYZ→관절각입니다.')
for i,(a,b) in enumerate([('목표 XYZ', 'XY: 물체 자리\nZ: 잡을 높이'), ('역기구학 IK', '베이스·어깨·팔꿈치\n손목의 각도 계산'), ('서보 구동', '한계·도달 여부 확인\nArm_Lib로 명령')]):
    x=.75+i*4.14; card(x, 2.45, 3.8, 2.25, a, b, size=19)
    if i<2: arrow(x+3.87, 3.35, .22)
code(.8, 5.0, 11.7, 1.2, 'cand = K.ik(cx, cy, cz, pitch, elbow); servo = K.q_to_servo(cand + [roll])', 'main plan_xyz 관절각 계산 발췌 · 두 문장을 한 줄로 배치', 14)
takeaway('영상의 전체 물체 높이 HEIGHT와, 집게가 잡을 높이 GRASP는 서로 다른 값입니다.')

new('07 / 파지', '위에서 접근해 내려가 잡고, 들어 올린다',
    '접근 → 집게 열기 → 파지 높이까지 하강 → 닫기 → 상승',
    'dofbot_arm.pick은 물체 위의 접근점으로 이동하고 집게를 연 다음 목표 파지 높이까지 내려갑니다. 물체를 닫아 잡고 LIFT만큼 들어 올립니다. main은 들어 올린 뒤 그리퍼 각도를 읽어 빈손일 가능성을 검사합니다. 170도 닫기 명령에 실제 값이 168도 이상이면 기본 규칙상 빈손으로 판단하는 예입니다. 실패하면 다시 관측하고, 같은 클래스·비슷한 자리에서 두 번 실패한 위치는 건너뜁니다. 이동 자체나 놓기 실패와 빈손 실패는 같은 원인이라고 볼 수 없습니다. 컵은 본체가 넓어 테두리 아래 벽을 집는 별도 경로가 있으며, main의 컵 빈손 판정은 꺼져 있습니다. 그러므로 특히 컵은 완료 로그만으로 실제 운반 성공을 단정하면 안 되고 외부 영상으로 확인해야 합니다. 이 페이지에는 손가락 사이 정렬과 물체가 들린 장면을 넣습니다.',
    'main dofbot_arm.py pick; sort_l2.py pick_and_place, EMPTY_MARGIN_CLS, FAILED', '집게를 닫았다는 것만으로 파지 성공을 알 수 있나?', '실제로 물체가 함께 들렸는지 확인해야 합니다. 서보 피드백은 보조 판정입니다.')
for i,word in enumerate(['접근','열기','하강','닫기','상승']):
    x=.85+i*2.48; box(x, 2.4, 2.12, .7, NAVY)
    txt(x+.1, 2.52, 1.92, .48, word, 20, WHITE, True, center=True)
    if i<4: arrow(x+2.18, 2.64, .22, .22)
placeholder(.85, 3.45, 5.6, 2.48, 'P02', '두 손가락 사이에 정렬된\n파지 직전 장면', '집게 중심과 물체의 잡을 부분이 보이게 촬영')
placeholder(6.8, 3.45, 5.6, 2.48, 'P03', '물체가 집게에 잡혀\n작업대에서 들린 장면', '작업대에서 떨어져 함께 들린 상태를 촬영')
takeaway('빈손이면 재관측·재시도합니다. 컵은 외부 영상으로 실제 들림을 확인합니다.')

new('08 / 정상·불량 분류', '검출 라벨로 목적지를 정하고, 놓은 뒤 복귀한다',
    '방향 기준은 로봇입니다. 로봇을 마주 보는 사람에게는 좌우가 반대로 보입니다.',
    'main의 분류 규칙은 단순합니다. defective이면 로봇 왼쪽, 나머지 정상 품목이면 오른쪽입니다. 모델이 라벨을 잘못 붙이면 제어도 잘못된 목적지를 선택할 수 있으므로 분류 정확도는 인식과 파지·운반을 함께 확인해야 합니다. 각 방향에는 여덟 개의 놓기 위치가 있고 성공한 횟수에 따라 다음 위치를 사용합니다. 운반 높이로 옮긴 다음 내려놓을 높이로 내려가 집게를 열고, 다시 관측 자세로 복귀합니다. 한 번 사용한 목적지를 임의로 비었다고 가정하면 안 됩니다. 이 자료에는 오늘 별도로 쓴 슬롯 리셋 래퍼나 30mm 실험 보정을 main 기능인 것처럼 넣지 않았습니다. 발표에서는 작업대 전체 사진이나 데모로 정상은 오른쪽, 불량은 왼쪽에 실제 안착하는 장면을 보여줍니다.',
    'main sort_l2.py side_of, DROP, pick_and_place, main', '한 사이클은 어디에서 끝나나?', '목적지에 놓고 관측 자세로 복귀한 뒤 다음 물체를 새로 검출할 때입니다.')
code(.75, 2.4, 6.05, 3.55, 'def side_of(cls):\n    return ("left" if cls == "defective"\n            else "right")\n\n# Move to destination, then release\narm.gripper(arm.GRIP_OPEN)', 'main 분류 규칙 · 중간 이동 코드는 생략', 16)
box(7.15, 2.4, 5.4, 3.55)
box(7.5, 2.9, 2.0, 1.15, 'F5E1E1'); txt(7.65, 3.08, 1.7, .95, '불량\n로봇 왼쪽', 19, RED, True, center=True)
box(10.0, 2.9, 2.0, 1.15, 'DDEEEF'); txt(10.15, 3.08, 1.7, .95, '정상\n로봇 오른쪽', 19, TEAL, True, center=True)
txt(7.45, 4.48, 4.75, .5, '↑ 로봇이 바라보는 앞 방향', 18, NAVY, True, center=True)
box(9.1, 5.18, 1.25, .42, NAVY); txt(9.2, 5.23, 1.05, .25, '베이스', 12, WHITE, True, center=True)
takeaway('라벨 판정 → 목적지 이동 → 내려놓기 → 관측 자세 복귀')

new('09 / 라이브 데모', '여기에 실제 분류 데모 영상이 들어가야 합니다',
    '정상 1개와 불량 1개: 검출부터 목적지 안착까지 한 흐름으로 보여주세요.',
    '이 페이지에는 실제 촬영한 데모 영상을 삽입해야 합니다. 현재는 영상 자리만 있으며 영상 파일이 포함되어 있지 않습니다. 화면 녹화로는 클래스·신뢰도·박스가 보이게 하고, 외부 카메라로는 로봇팔 전체, 물체가 실제로 들리는 순간, 정상과 불량 목적지에 내려놓는 장면을 함께 촬영합니다. 권장 길이는 30~60초이며 정상 한 개와 불량 한 개를 담습니다. PowerPoint에서 삽입→비디오→이 장치 메뉴로 MP4를 넣고 큰 안내 상자를 교체합니다. 발표용 편집본과 별도로 원본 연속 영상도 보관합니다. 증거 없이 전체 성공률이나 12개 완전 성공이라고 쓰지 않습니다. 이 발표의 핵심은 카메라의 픽셀을 실제 위치로 변환하고, 그 위치를 관절각과 파지·분류 동작으로 연결했다는 점입니다.',
    '사용자 촬영 영상 삽입 예정; 현재 실제 동영상 미포함', '데모에 반드시 보여야 하는 세 가지는?', '검출 라벨, 실제 들림, 올바른 목적지 안착입니다.')
placeholder(.9, 2.4, 11.5, 3.5, 'V01', '라이브 데모 영상 삽입 필요\n인식 → 이동 → 파지 → 정상·불량 분류', '30~60초 MP4 · 검출 화면 + 로봇 전체 동작', True)
takeaway('발표 전 준비: P01 전체 장비 사진 · P02 파지 정렬 · P03 들림 · V01 데모 영상')

prs.core_properties.title = 'DOFBOT 비전 기반 물체 파지 및 정상·불량 분류'
prs.core_properties.author = 'EmbeddedAI_robot_project'
prs.core_properties.subject = 'main 구현 기반 10장 발표 · 두 마커 초기 보정과 현재 큐브 보정 구분'
deck = OUT / (NAME+'.pptx'); prs.save(deck)
assert len(prs.slides) == 10
with zipfile.ZipFile(deck) as z: assert z.testzip() is None
Presentation(deck)
for s in prs.slides:
    for sh in s.shapes:
        assert sh.left >= 0 and sh.top >= 0
        assert sh.left+sh.width <= prs.slide_width+100 and sh.top+sh.height <= prs.slide_height+100
for p,s in zip(pages,prs.slides):
    p['visible_text'] = [sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()]
(OUT/'slide_content_final_20261124.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n\n{p["notes"]}\n\n근거: {p["source"]}' for p in pages),encoding='utf-8')
(OUT/'공부노트_단계별.txt').write_text('main 기반 10장 발표 공부노트\n\n'+'\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n질문: {p["question"]}\n답: {p["answer"]}\n\n{p["notes"]}' for p in pages),encoding='utf-8')
(OUT/'사진_영상_촬영목록.txt').write_text('\n\n'.join(f'{q["id"]} | {q["slide"]}페이지 | {q["subject"]}\n{q["instruction"]}' for q in shots),encoding='utf-8')
(OUT/'사진_영상_촬영목록.json').write_text(json.dumps(shots,ensure_ascii=False,indent=2),encoding='utf-8')
manifest.update(date='2026-11-24',presentation=NAME,slides=10,source_branch='main',non_main_control_experiments_used=False,
                calibration_history='Earlier applied ID1/ID2 eight-corner metadata, followed by current main seven-position cube calibration.',
                original_two_marker_PC_script_recovered=False,main_head_verified='881ec1725b4f5d4f53b45669864c79cbea9ce9f1')
(OUT/'source_manifest_final_20261124.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
audit=dict(slides=10,zip_integrity='passed',python_pptx_reopen='passed',all_notes_present=True,shape_bounds='passed',video_embedded=False,
           placeholders=shots,pptx_sha256=hashlib.sha256(deck.read_bytes()).hexdigest(),office_render='pending')
(OUT/'validation_final_20261124.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(deck,ROOT/(NAME+'.pptx'))
shutil.copy2(deck,ROOT/'DOFBOT_latest.pptx')
(OUT/'사용안내.txt').write_text('최신 발표: DOFBOT_main_final_20261124.pptx (10장)\n작업 폴더 최상단에도 같은 파일이 있습니다.\n링크가 반응하지 않으면 파일 탐색기에서 작업 폴더의 PPTX를 직접 여세요.\nP01·P02·P03 사진과 V01 데모 영상은 촬영 후 삽입해야 합니다.\n내용은 main 881ec17 구현 기준이며 Hyeseong 제어 실험값은 제외했습니다.\n발표자 설명과 공부노트도 최신 10장 순서로 갱신했습니다.\n',encoding='utf-8')
print(json.dumps(dict(pptx=str(deck),slides=10,bytes=deck.stat().st_size),ensure_ascii=True))
