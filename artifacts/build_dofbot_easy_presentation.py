"""Build the replacement deck around verified repository/site work history.

Only layout helpers are reused from the earlier deck. No lecture slide content
is imported. This script does not connect to the robot or drive hardware.
"""
from pathlib import Path
_layout_source = Path(__file__).with_name('build_dofbot_presentation.py')
_layout_prefix = _layout_source.read_text(encoding='utf-8').split('# 01\n', 1)[0]
exec(compile(_layout_prefix, str(_layout_source), 'exec'), globals())
import shutil, hashlib

EVIDENCE=ROOT/'docs/deployments/calibration-history-verified-20261122.json'
history=json.loads(EVIDENCE.read_text(encoding='utf-8'))
run=json.loads((ROOT/'grasp_integration/pick_attempts/v3-live-sort-20261122.json').read_text(encoding='utf-8'))
assert history['previous_applied_calibration']['marker_ids']==[1,2]
assert history['calibration_used_by_latest_sort']['cube_target_count']==7
def explain(body):
    text(.75,2.15,11.75,3.8,body,23,TEXT)
def three(items):
    for i,(title,body) in enumerate(items):card(.7+i*4.1,2.18,3.8,3.63,title,body,body_size=20)
def flow(items,y=2.5):
    width=(12.0-.34*(len(items)-1))/len(items)
    for i,(title,body) in enumerate(items):
        x=.7+i*(width+.34);card(x,y,width,2.3,title,body,body_size=19)
        if i<len(items)-1:arrow(x+width+.06,y+.95,.22,.25)
def small_code(value,explanations,label):
    code(value,.7,2.16,6.25,3.82,18,label)
    card(7.28,2.16,5.3,3.82,'이 코드는 이렇게 읽으면 됩니다',explanations,body_size=20)

# 01
slide('우리 팀의 실제 프로젝트','카메라로 찾고, 로봇으로 잡아서 분류하기','GitHub 작업 기록으로 다시 정리한 DOFBOT 구현 과정',
 '근거: main 881ec17 · Hyeseong 작업 기록 · Jetson 보정 이력',
 '우리 프로젝트의 목표는 카메라가 물체를 찾으면 로봇이 그 위치로 가서 잡고, 정상과 불량으로 나누어 놓는 것입니다. 발표는 우리가 실제로 한 일의 순서로 설명합니다. 먼저 큐브를 직접 조정해 잡아보고, 화면과 로봇 위치를 맞춘 뒤, 최신 비전 모델과 제어 코드를 연결해 자동 분류를 실행했습니다. 강의 자료는 용어 확인에만 참고했으며, 강의의 예시 실험을 우리 성과로 넣지 않았습니다.')
text(.75,2.32,6.0,2.0,'물체를 찾는다\n→ 위치를 계산한다\n→ 잡아서 나누어 놓는다',28,NAVY,True)
text(.77,4.7,5.75,1.0,'실제 과정 · 짧은 코드 설명\n성공한 것과 아직 못한 것',21,MUTED)
text(.77,6.12,5.7,.34,'팀명 / 발표자: __________________',15,MUTED)
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),7.0,2.12,5.5,4.12)

# 02
slide('목표','정상은 로봇 오른쪽, 불량은 왼쪽에 놓는다','여기서 왼쪽·오른쪽은 로봇이 정면을 바라보는 기준입니다.',
 'main: docs/control_guide.md §3 · sort_l2.py side_of()',
 '정상 물체는 AA 건전지, 탁구공, 비타500, 종이컵, 지우개, 큐브블럭 여섯 종류입니다. 모델은 불량을 defective라는 이름으로 따로 검출합니다. 우리 코드의 분류 규칙은 defective면 왼쪽, 그 외 정상 품목이면 오른쪽입니다. 불량 안에서 컵인지 공인지까지 별도 레이블로 세분화한 구조는 아닙니다. 카메라 화면에서 보이는 좌우와 실제 로봇의 좌우는 다를 수 있어 로봇 기준을 사용합니다.')
card(.7,2.16,5.75,3.62,'정상품 → 오른쪽','비타500 · 종이컵 · AA 건전지\n탁구공 · 지우개 · 큐브블럭\n\n모델이 품목 이름을 출력하면\n정상품 목적지로 이동',body_size=21)
card(6.8,2.16,5.8,3.62,'불량품 → 왼쪽','모델이 defective라고 출력\n\n찌그러짐·손상 등으로 학습된\n불량 레이블을 한쪽에 모음',accent=GOLD,body_size=21)
callout('품목 이름과 불량 여부는 모델이 판정하고, 어느 쪽에 놓을지는 제어 코드가 정합니다.')

# 03
slide('실제로 진행한 일','작업은 네 부분으로 이어졌다','수동 파지 확인 → 위치 보정 → 비전·제어 배포 → 자동 분류 시험',
 'Hyeseong: pick_attempts/ · main: ctrl/calib/calib.json · 배포·실행 보고서',
 '초기에는 큐브 하나를 대상으로 집게 위치와 닫는 정도를 조정했습니다. 이후 마커 두 개로 초기 위치 보정을 했고, 이 보정은 큐브를 일곱 위치에 놓아 만든 값으로 갱신되었습니다. 11월22일에는 최신 main의 코드와 기존 v3 모델을 Jetson에 반영했습니다. 마지막으로 저장된 관측 자세에 맞추고 실제 자동 분류를 실행했습니다. 준비용 코드나 계획만 계산한 기록과 실제 모터를 구동한 기록을 구분해서 읽었습니다.')
flow([('1 직접 잡기','큐브 한 개로\n집게 동작 확인'),('2 위치 맞추기','마커 2개 →\n큐브 7개 위치'),('3 코드 연결','main 제어 +\nv3 모델 배포'),('4 자동 시험','화면 검출 →\n파지·분류 실행')])
callout('준비만 한 기능이 아니라, 실행 기록이 있는 단계와 실제 결과를 중심으로 설명합니다.')

# 04
slide('1. 직접 잡기','먼저 큐브 하나를 잡을 수 있는지 확인했다','카메라 연동 전에, 집게 위치와 닫는 정도를 실제 물체로 확인했습니다.',
 'Hyeseong: cube-forward-*-alignment*.json · cube-gripper-close-*.json · cube-confirmed-grasp-lift-20261121.json',
 '큐브의 전체 높이와 폭은 약 30mm였고, 잡을 높이는 작업대에서 25mm로 지정했습니다. 집게가 바로 위에 있어도 앞뒤 위치가 어긋나면 잡을 수 없어 사용자의 관찰에 따라 조금씩 조정했습니다. 두 손가락 사이에 큐브가 들어온 뒤에도 충분히 닫혀야 실제로 잡혔습니다. 마지막에는 집게와 함께 큐브가 들렸다고 사용자가 확인했습니다. 이것은 수동 조정 실험의 성공이며, 자동 검출 좌표가 정확했다고 증명하는 실험은 아닙니다.')
three([('위치를 맞춤','앞뒤·높이를\n조금씩 조정\n\n큐브를 두 손가락\n사이에 넣음'),('집게를 닫음','여러 단계로\n닫는 정도 조정\n\n큐브가 실제로\n물리는지 확인'),('들어 올림','큐브가 집게와\n함께 들린 것을\n사용자가 확인')])
callout('이 단계에서 확인한 것: 집게로 큐브를 잡고 들어 올리는 동작 자체는 가능했습니다.')

# 05
slide('2. 위치 맞추기','카메라의 화면 위치를 로봇의 이동 거리로 바꿔야 했다','검출 상자가 보이는 것만으로는 팔이 어디로 가야 할지 알 수 없습니다.',
 'main: detect_bridge.py · dofbot_kin.py · dofbot_arm.py',
 '카메라는 화면에서 몇 번째 가로·세로 픽셀에 물체가 있는지 알려줍니다. 반면 로봇은 몸통에서 앞으로 몇 mm, 옆으로 몇 mm, 위로 몇 mm인지를 알아야 움직일 수 있습니다. 따라서 둘 사이의 위치 변환이 필요합니다. 우리는 작업대에 놓인 기준점의 화면 위치와 실제 위치를 연결해 이 변환을 만들었습니다. 이 변환을 저장한 파일이 H.npy입니다. 여기서는 H를 화면 위치를 작업대 위치로 바꾸는 변환표라고 이해하면 됩니다.')
flow([('카메라가 아는 값','화면에서 물체가\n보이는 위치\n단위: 픽셀'),('위치 변환표 H','화면의 점과\n실제 작업대의 점을\n미리 짝지음'),('로봇이 필요한 값','앞으로 몇 mm?\n옆으로 몇 mm?\n위로 몇 mm?')])
callout('핵심: 화면에 있는 점을 실제 작업대의 위치로 번역합니다.')

# 06
slide('마커 확인 결과','실제로 마커 2개를 사용한 기록이 있다','마커 ID 1, 2의 모서리를 각각 4개씩 사용했습니다.',
 'Jetson: ctrl/calib_prev_183733/calib.json · 2026-11-21 17:20:30 · 확인 기록: calibration-history-verified-20261122.json',
 '사용자 말씀대로 실제 보정 이력에는 마커 두 개를 사용한 기록이 있습니다. Jetson의 이전 calib.json에는 aruco(PC) id1,id2 corners 8pts라고 적혀 있고, 화면 좌표 여덟 개와 실제 좌표 여덟 개가 들어 있습니다. 즉 마커 중심 두 점만 사용한 것이 아니라 각 마커의 네 모서리를 사용했습니다. 이전 PPT에서 네 마커 예제 코드가 크게 강조되어 실제 작업과 혼동되게 한 부분을 이 기록에 따라 바로잡았습니다.')
text(.9,2.18,11.7,.7,'마커 2개 × 모서리 4개 = 기준점 8개',30,TEAL,True,align=PP_ALIGN.CENTER)
for cx,label in [(2.05,'ID 1'),(8.15,'ID 2')]:
    rect(cx,3.25,2.8,1.9,NAVY,radius=True);text(cx+.4,3.82,2,.55,label,27,WHITE,True,align=PP_ALIGN.CENTER)
    for xx,yy in [(cx,3.25),(cx+2.8,3.25),(cx+2.8,5.15),(cx,5.15)]:
        dot=rect(xx-.07,yy-.07,.14,.14,GOLD,radius=True)
text(.95,5.58,11.5,.45,'노란 점 8개를 화면 좌표와 실제 좌표로 짝지음 · 설명용 그림',18,MUTED,align=PP_ALIGN.CENTER)
callout('초기 적용 보정은 “마커 2개의 모서리 8점”입니다. 마커 4개 사용으로 설명하지 않습니다.')

# 07
slide('두 마커로 가능한 이유','필요한 것은 마커 개수보다 “서로 짝지은 점”이다','두 마커의 모서리까지 알면, 사용할 수 있는 점이 8개가 됩니다.',
 'Jetson 이전 보정: world_mm 8개 / pixel 8개 · 일반적인 평면 변환 원리 설명',
 '화면의 점과 실제 작업대의 점을 충분히 짝지으면 위치 변환을 계산할 수 있습니다. 마커 두 개의 중심만 쓰면 점이 두 개뿐이지만, 모서리 네 개씩을 쓰면 여덟 점이 됩니다. 실제 기록이 후자입니다. 다만 마커가 잘려 모서리나 ID가 제대로 잡히지 않으면 같은 방법으로 사용하기 어렵습니다. 현재 기록만으로는 마커가 불완전하게 보여도 보정이 됐다고 말할 수 없습니다.')
card(.7,2.18,5.75,3.62,'중심만 보면','마커 2개 → 중심점 2개\n\n일반적인 평면 위치 변환을\n결정하기에 부족',accent=GOLD,body_size=22)
card(6.8,2.18,5.8,3.62,'우리가 실제로 한 방법','마커 2개 → 모서리 8개\n\n각 모서리의 실제 위치를 알고\n화면의 같은 모서리와 짝지음',body_size=22)
callout('“두 개만 보이면 된다”는 것은 이번 기록에서 두 마커의 완전한 모서리를 사용했다는 뜻입니다.')

# 08
slide('그다음 보정 갱신','최종 보정은 큐브를 7곳에 놓아서 다시 만들었다','최근 자동 분류는 두 마커 보정 이후에 저장된 이 값을 사용했습니다.',
 'main: calib_by_cube.py · ctrl/calib/calib.json (2026-11-21 18:37:33) · prev_backup 연결 확인',
 '두 마커로 만든 초기 보정은 이전 백업 파일로 남아 있습니다. 현재 calib.json은 calib_by_cube 방식이며 시간은 같은 날 18시37분33초입니다. 큐브를 일곱 목표 위치에 놓고 새 관측 자세에서 화면의 바닥 접점을 찾은 다음 변환표를 다시 만들었습니다. 따라서 전체 이력은 두 마커로 초기 보정한 뒤 큐브 일곱 위치로 갱신한 것입니다. 팔에 명령한 위치가 실측 정답과 완전히 같다고 보장할 수 없으므로, 보정 계산 잔차를 실제 로봇 정확도라고 제시하지 않습니다.')
card(.7,2.16,5.45,3.84,'기록에 남은 작업','① 큐브를 여러 목표 위치에 놓음\n② 같은 자세에서 카메라로 확인\n③ 화면 위치와 목표 위치를 짝지음\n④ 새 위치 변환표를 저장',body_size=20)
rect(6.48,2.16,6.1,3.84,WHITE,radius=True)
targets=history['calibration_used_by_latest_sort']['targets_mm']
for i,(xx,yy) in enumerate(targets,1):
    px=9.55-yy/60*2.0;py=5.4-(xx-200)/70*2.45
    rect(px-.12,py-.12,.24,.24,TEAL,radius=True);text(px+.13,py-.13,.65,.4,str(i),17,NAVY,True)
text(6.9,5.74,5.3,.3,'실제 목표 7개를 표시한 평면도 · mm 기준',11,MUTED,align=PP_ALIGN.CENTER)
callout('흐름: 마커 2개로 초기 보정 → 큐브 7개 위치로 갱신 → 최근 자동 분류에 사용')

# 09
slide('촬영 자세','팔을 움직인 뒤에는 같은 관측 자세로 돌아왔다','카메라가 팔에 달려 있어서, 팔이 움직이면 화면도 함께 바뀝니다.',
 'main: dofbot_arm.py LOOK · detect_bridge.py detect() · Hyeseong: v3-observation-first-sort-plan-20261122.json',
 '변환표는 특정 카메라 자세에서 만든 값입니다. 팔이 다른 자세가 되면 화면과 작업대의 대응도 달라지므로, 다음 물체를 찾기 전에 같은 관측 자세로 돌아옵니다. 이번 실행 전에 실제 관절각을 반복해서 읽고 저장된 관측 자세와 일치하는지 확인했습니다. 현재 보정의 1~5번 관절은 86,126,0,1,90도이며 그리퍼 개폐각은 별도로 봅니다. 코드에는 촬영 전 흔들림을 줄이기 위한 0.5초 대기도 있습니다.')
flow([('관측','정해진 자세에서\n물체를 찾음'),('파지·이동','팔이 움직이며\n카메라 화면도 변함'),('다시 관측','원래 자세로 복귀\n새 영상으로 다음 물체 탐색')])
callout('파지 중에 바뀐 화면에 이전 위치 변환표를 그대로 적용하지 않도록, 관측 자세를 반복합니다.')

# 10
slide('3. 비전·제어 연결','학습은 노트북에서, 실행은 Jetson에서 했다','저장소의 기존 3차 모델을 사용했고, 이번 제어 작업에서 새로 학습하지는 않았습니다.',
 'main: docs/vision_3rd_model.md · docs/deployments/main-881ec17-20261122.json',
 '저장소 기록의 기존 비전 모델은 YOLO11n 기반 3차 모델입니다. 기존 v2c 가중치에서 50 epoch 이어 학습했고, 학습 566장·검증 71장·평가 54장을 사용했다고 보고되어 있습니다. 학습 결과를 ONNX로 내보낸 뒤 Jetson에서 TensorRT 엔진으로 변환했습니다. 11월22일에는 이 기존 모델과 최신 main 제어 코드를 실제 Jetson에 반영했습니다. 별도로 준비한 추가 비타500 데이터는 아직 재학습하지 않았습니다. 학습 보고서의 검출 점수와 실제 파지 성공은 서로 다른 평가입니다.')
flow([('노트북','사진·정답 상자로\n물체 인식 모델 학습'),('모델 전달','학습 결과를\nONNX 파일로 내보냄'),('Jetson','TensorRT 엔진으로 변환\nUSB 카메라 영상에 실행')])
callout('YOLO11n = 모델 종류 / v3 = 우리 저장소의 3차 학습 버전입니다.')

# 11
slide('코드의 역할','우리는 코드를 네 역할로 나누어 연결했다','파일 이름을 외우기보다, 어느 단계가 무슨 일을 하는지 보면 됩니다.',
 'main 881ec17: jetson/ctrl/ · 현장 yolo_cam_web.py',
 '카메라 서버는 영상과 검출을 담당합니다. detect_bridge는 서버가 기록한 결과를 읽어 로봇 좌표로 바꿉니다. dofbot_kin과 dofbot_arm은 목표 좌표에서 각도를 계산하고 서보 명령을 보냅니다. sort_l2는 그 기능들을 순서대로 호출해 물체를 고르고 정상·불량 목적지에 놓습니다. 즉 서버가 보기를 담당하고, 브리지가 위치를 번역하고, 팔 코드가 움직이며, 분류 코드가 전체 순서를 관리합니다.')
table(['역할','파일','하는 일'],[
('눈','yolo_cam_web.py','카메라 영상에서 품목·불량 검출'),
('위치 번역','detect_bridge.py','화면 위치 → 로봇 작업대 위치'),
('팔 움직임','dofbot_kin.py / dofbot_arm.py','목표 위치 → 관절각 → 모터 명령'),
('전체 순서','sort_l2.py','물체 선택 → 잡기 → 분류 → 재관측')],h=3.78,widths=[1.8,4.5,5.7],size=19)

# 12
slide('코드 1 · 검출 결과 전달','카메라 서버의 결과를 제어 코드가 읽는다','같은 카메라와 모델을 두 번 실행하지 않도록 결과 파일을 공유했습니다.',
 '현장 서버: /dev/shm/yolo_dets.json · main detect_bridge.py read_dets()',
 '기존 서버가 카메라를 읽고 모델을 실행한 다음 공유 JSON 파일에 결과를 씁니다. 제어 쪽은 그 파일을 읽습니다. dets 배열에는 상자 좌표 네 개, 신뢰도, 클래스 이름이 들어 있습니다. t는 기록 시각으로, 제어기는 팔이 멈춘 뒤에 생성된 새 결과를 기다립니다. 이 때문에 모델을 제어기에서 한 번 더 올릴 필요가 없습니다. 화면 속 결과를 사람이 일일이 코드에 입력하는 구조도 아닙니다.')
small_code('d = read_dets(after=t)\n\n# Each detection:\nx1, y1, x2, y2, score, name = det',
 '첫 줄: 새 검출 결과를 기다림\n\nx1~y2: 물체 상자의 위치\nscore: 모델의 검출 점수\nname: 물체 이름 또는 defective',
 '핵심 흐름을 설명한 축약 코드 · dets를 순회하는 부분 생략')
callout('제어가 기다리는 입력은 “물체 이름 + 화면 위치 + 점수”입니다.')

# 13
slide('코드 2 · 위치 변환','화면의 한 점을 로봇이 쓸 위치로 바꾼다','미리 만든 H는 화면과 작업대 사이의 위치 변환표입니다.',
 'main: detect_bridge.py pix2floor() · calib_by_cube.py에서 H 저장',
 '이 함수의 입력은 물체가 보이는 화면 위치 u,v입니다. 첫 번째 계산은 보정 때 만든 H를 이용해 작업대 위치를 구하는 과정이고, 마지막 나눗셈은 이 변환 방식에 필요한 정리 단계입니다. 반환되는 두 값이 로봇 기준의 x,y이며 단위는 mm입니다. 손으로 행렬을 계산할 필요는 없고, 보정 결과를 이 함수에서 사용한다는 연결을 이해하면 됩니다. 사용 중인 H는 앞서 설명한 큐브 일곱 위치 갱신 결과입니다.')
small_code('def pix2floor(H, u, v):\n    p = H.dot([u, v, 1.0])\n    return p[0]/p[2], p[1]/p[2]',
 '입력: 화면 위치 (u, v)\n\nH로 위치를 변환함\n\n출력: 로봇 기준 (x, y), 단위 mm',
 'detect_bridge.py · 실제 함수 본문')
callout('H를 새로 만드는 단계와, 저장한 H로 물체 위치를 계산하는 단계는 구분됩니다.')

# 14
slide('높이 설정','물체의 전체 높이와 잡을 높이는 다르다','화면 위치를 고치는 데 쓰는 값과, 집게를 내릴 목표 높이를 구분합니다.',
 'main: detect_bridge.py HEIGHT · sort_l2.py GRASP / grasp_of() · Hyeseong 사용자 지정 높이 기록',
 '전체 높이는 카메라가 비스듬히 보기 때문에 생기는 화면 위치 오차를 줄이는 데 사용됩니다. 잡을 높이는 집게가 실제로 물체를 물리는 위치입니다. 예를 들어 작업대에서 25mm 높이를 잡기로 했다면 목표는 25mm 그대로이며 다시 절반으로 나누지 않습니다. 최근 main에는 물체별 기본 파지 높이가 따로 있으며 이전 사용자 요청값과 차이가 있습니다. 이번 실행은 main 기본 설정으로 했으므로 요청값이 모두 반영되었다고 말하지 않습니다. 정확한 차이는 부록 표에 표시했습니다.')
card(.7,2.18,5.75,3.62,'전체 높이','물체가 바닥에서 꼭대기까지\n얼마나 높은가?\n\n카메라 화면의 위치를\n보정할 때 사용',body_size=22)
card(6.8,2.18,5.8,3.62,'잡을 높이','집게가 바닥에서\n몇 mm 지점을 물 것인가?\n\n직접 지정한 높이는\n다시 절반으로 나누지 않음',accent=GOLD,body_size=22)
callout('세운 물체와 누운 물체는 전체 높이와 잡는 방식이 달라, 같은 설정을 그대로 쓰면 안 됩니다.')

# 15
slide('코드 3 · 팔 움직임','목표 위치로 갈 수 있는 각도를 계산해 보낸다','이 “위치 → 각도” 계산을 역기구학, IK라고 부릅니다.',
 'main: dofbot_arm.py plan_xyz(), move_xyz() · dofbot_kin.py ik()',
 '제어 코드가 원하는 것은 손끝을 어느 위치로 보내는 것입니다. 하지만 모터는 각도 명령을 받으므로, 중간에 가능한 관절각을 계산해야 합니다. plan_xyz가 이 계산과 작업 범위·관절 한계 검사를 합니다. 답을 찾지 못하면 실패로 반환하고, 가능한 답이 있을 때만 서보 명령을 보냅니다. 이 코드는 운동학적 도달 가능성을 확인하는 기능이며, 모든 주변 장애물과의 충돌을 자동으로 피하는 시스템은 아닙니다.')
small_code('plan, why = plan_xyz(x, y, z, roll)\nif plan is None:\n    return False\n_send(plan[0] + [_last[5]])',
 '① 목표까지 갈 수 있는 각도 계산\n② 갈 수 없으면 동작하지 않음\n③ 가능하면 계산한 각도를 보냄\n④ 마지막 값은 집게 상태를 유지',
 'dofbot_arm.py · move_xyz 핵심 발췌 / 오류 출력 생략')
callout('수식을 직접 외우기보다, “좌표를 각도로 바꾸고 가능한지 검사한다”는 역할을 보면 됩니다.')

# 16
slide('실제 잡는 순서','물체 위로 가서 내려가고, 잡은 뒤 들어 올렸다','한 번에 손끝을 움직이면 물체를 밀 수 있어 접근 구간을 나누었습니다.',
 'main: dofbot_arm.py pick(), move_vertical() · sort_l2.py pick_and_place()',
 '먼저 물체 위쪽으로 접근하고 집게를 엽니다. 마지막 하강 구간은 손목 기울기를 유지하면서 여러 단계로 나눕니다. 그 뒤 집게를 닫고 들어 올립니다. 잡았다고 판단하면 분류 위치로 옮겨 내려놓고 집게를 엽니다. 실제 main에는 둥근 물체의 옆 접근이나 길쭉한 물체의 집게 회전도 있지만, 모든 품목에서 성공 검증을 마친 기능이라고 주장하지는 않습니다.')
items=[('1 접근','물체 위로 이동'),('2 하강','집게를 열고 내려감'),('3 파지','집게를 닫음'),('4 상승','물체를 들어 올림'),('5 운반','분류 위치로 이동'),('6 놓기','내려놓고 집게를 엶')]
for i,(a,b) in enumerate(items):
    x=.7+(i%3)*4.1;y=2.18+(i//3)*1.8;card(x,y,3.8,1.45,a,b,body_size=19)
callout('물체 한 개를 처리한 뒤에는 관측 자세로 돌아가 다시 검출합니다.')

# 17
slide('코드 4 · 정상 / 불량 분류','목적지를 고르는 규칙은 짧은 함수로 구현했다','검출 이름이 defective이면 왼쪽, 그렇지 않으면 오른쪽입니다.',
 'main: sort_l2.py side_of(), DROP, count',
 '이 함수가 우리 분류 규칙입니다. 모델이 불량을 뜻하는 defective를 출력하면 left를 반환하고, 다른 정상 품목 이름이면 right를 반환합니다. 실제 목적지 좌표는 DROP에 따로 저장합니다. 같은 자리에 계속 쌓지 않도록 방향별로 다음 슬롯을 고르며, 이동 성공 기록이 있을 때 카운터를 증가시킵니다. 프로그램을 다시 시작하면 이 카운터가 초기화되므로 이미 놓인 물체가 있는지 확인해야 합니다.')
small_code('def side_of(cls):\n    if cls == "defective":\n        return "left"\n    return "right"',
 'cls: 모델이 알려준 물체 이름\n\n불량이면 → 왼쪽\n정상 품목이면 → 오른쪽\n\n실제 이동 좌표는 별도 표에 저장',
 'sort_l2.py의 같은 규칙을 if문으로 풀어 쓴 코드')
callout('비전은 무엇인지 판단하고, 분류 코드는 어디에 놓을지 결정합니다.')

# 18
slide('잡혔는지 확인','집게가 끝까지 닫히면 “빈손”으로 판단했다','현재는 집게의 각도를 읽는 간접 확인 방식입니다.',
 'main: sort_l2.py EMPTY_MARGIN / pick_and_place() · 실제 실행 로그',
 '물체가 집게 사이에 있으면 보통 집게가 완전히 닫히기 전에 멈춥니다. 반대로 빈손이면 닫기 명령각 근처까지 움직입니다. 이번에는 닫기 명령 170도에 읽은 값이 169도인 두 시도를 빈손으로 기록했습니다. 이동 완료가 기록된 시도의 각도는 118,124,122도였습니다. 이 차이는 집게 사이에 물체가 있었을 가능성을 알려주지만, 들고 가는 중 떨어졌는지나 최종 위치에 잘 놓였는지까지 보장하지는 않습니다.')
card(.7,2.18,5.75,3.62,'물체가 걸린 것으로 본 경우','닫기 명령: 170°\n읽은 값: 118° / 124° / 122°\n\n완전히 닫히기 전에 멈춤\n→ 잡힌 것으로 보고 운반 진행',body_size=21)
card(6.8,2.18,5.8,3.62,'빈손으로 본 경우','닫기 명령: 170°\n읽은 값: 169°\n\n끝까지 거의 닫힘\n→ 빈손으로 기록',accent=GOLD,body_size=21)
callout('추가로 필요한 확인: 실제로 들렸는가, 운반 중 떨어지지 않았는가, 목적지에 놓였는가.')

# 19
slide('4. 자동 분류 시험 결과','정상 2개와 불량 1개의 이동 완료가 기록됐다','실행 기록 기준입니다. 모든 물체를 성공적으로 분류했다고 표현하지 않습니다.',
 'Hyeseong: grasp_integration/pick_attempts/v3-live-sort-20261122.json',
 '이번 자동 분류에서는 처음에 다섯 물체가 검출되었습니다. 정상 탁구공과 지우개는 오른쪽으로, 불량 한 개는 왼쪽으로 이동 완료를 기록했습니다. 불량을 잡으려는 시도 두 번은 빈손으로 끝났습니다. AA 건전지는 약 295mm 위치라 설정 제한 290mm를 넘어 시도하지 않았습니다. 다섯 번의 시도 중 완료 세 번이라는 기록을 곧바로 전체 성공률로 쓰면 안 됩니다. 반복 실험이 아니고, 검출 위치가 바뀐 동일 물체가 다시 시도되었을 수 있기 때문입니다.')
table(['물체','프로그램에 남은 결과','목적지'],[
('정상 탁구공','이동 완료 기록','로봇 오른쪽'),
('지우개','이동 완료 기록','로봇 오른쪽'),
('불량품 1개','이동 완료 기록','로봇 왼쪽')],h=2.55,widths=[3.0,5.5,3.5],size=21)
text(.9,5.05,11.6,.9,'별도 기록: 빈손 2회 / AA는 거리 제한으로 미시도\n불량 1개는 마지막 화면에서 사라져 위치 확인 필요',20,GOLD,True)
callout('“완료”는 코드 로그와 집게 각도 기준이며, 최종 안착은 별도의 영상 확인이 필요합니다.',y=6.35,color=GOLD)

# 20
slide('실험 전후 화면','화면에서 없어졌다고 모두 분류된 것은 아니다','분류 전에는 5개가 보였고, 종료 화면에는 AA만 검출되었습니다.',
 '로컬 실험 사진: v3-sort-preflight-20261122.jpg / v3-sort-final-20261122.jpg',
 '왼쪽은 분류 전, 오른쪽은 종료 후 카메라 화면입니다. 카메라가 보는 작업 영역에서 몇 개가 사라졌다는 사실은 확인되지만, 사진만으로 모든 물체의 최종 위치를 알 수는 없습니다. 마지막 불량품은 빈손 판정 뒤 화면에서 사라졌으므로 어디로 갔는지 현장에서 확인해야 합니다. 따라서 결과는 앞 슬라이드의 완료 기록과 미처리·실패 기록을 함께 설명합니다. 외부 촬영으로 팔과 분류 공간까지 보여주면 이 부분을 더 확실히 검증할 수 있습니다.')
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),.72,2.18,5.8,3.6)
photo(Path('artifacts/v3-sort-final-20261122.jpg'),6.8,2.18,5.8,3.6)
text(.9,5.82,5.5,.5,'분류 전: 다섯 물체 검출',20,NAVY,True)
text(6.98,5.82,5.5,.5,'종료 후: AA만 검출',20,NAVY,True)
callout('불량 한 개는 위치 미확인 / AA는 도달 거리 제한으로 남음',y=6.35,color=GOLD)

# 21
slide('라이브 데모','여기에 라이브 데모 영상 삽입','이 페이지에는 실제 영상이 들어가야 합니다. 현재 동영상은 포함되어 있지 않습니다.',
 '삽입할 영상: 실제 로봇이 물체를 인식하고 잡아 정상·불량 위치에 내려놓는 장면',
 '이 페이지는 실제 라이브 데모 영상을 넣는 자리입니다. 지금 PPT에는 동영상이 없습니다. PowerPoint의 삽입, 비디오, 이 디바이스 메뉴에서 MP4를 넣으세요. 영상에서는 검출 화면뿐 아니라 실제 집게와 로봇팔, 왼쪽과 오른쪽 분류 공간이 함께 보여야 합니다. 인식, 접근, 파지, 들어 올림, 운반, 내려놓기까지 한 흐름으로 담는 것이 좋습니다. 촬영 분량은 30~60초 정도로 준비하면 설명하기 편합니다.')
rect(1.25,2.22,10.85,3.5,NAVY,radius=True)
text(1.7,2.85,9.95,.62,'[실제 데모 영상 삽입 필요]',30,'73D4D0',True,align=PP_ALIGN.CENTER)
text(1.7,3.85,9.95,.9,'인식 → 접근 → 파지 → 들어 올림 → 분류',24,WHITE,True,align=PP_ALIGN.CENTER)
text(.9,6.0,11.6,.55,'삽입 → 비디오 → 이 디바이스 → 실제 MP4 선택',20,TEAL,True,align=PP_ALIGN.CENTER)

# 22
slide('다음 실험','다음에는 남은 물체와 설정을 확인한다','새 기능을 늘리기 전에, 같은 동작이 반복해서 되는지 확인해야 합니다.',
 '실제 분류 기록의 남은 항목 · main 기본값과 사용자 지정값 비교',
 '우선 화면에서 사라진 불량품의 위치와 AA의 도달 가능한 배치를 확인해야 합니다. 다음으로 이전에 지정한 세운 물체의 파지 높이와 main 기본값이 다른 부분을 정리해야 합니다. 마지막으로 품목별 반복 횟수와 실제 들어 올림·최종 안착 여부를 외부 영상으로 기록해야 합니다. 이 세 가지가 채워져야 단순히 동작하는 것을 넘어 재현 가능한 정상·불량 분류 시스템으로 평가할 수 있습니다.')
three([('물체 위치 확인','사라진 불량품 확인\nAA는 작업 영역 중앙으로\n\n도달 제한을 풀어서\n억지로 실행하지 않음'),('설정 확인','물체가 세워져 있는가?\n잡을 높이는 맞는가?\n\n요청값과 main 기본값\n차이를 정리'),('반복 검증','품목별 여러 번 시험\n실제로 들렸는지 확인\n\n분류 위치에 놓인 것까지\n영상으로 기록')])

# 23
slide('부록 · 높이 값 확인','이전 요청값과 main 기본값은 달랐다','최근 자동 분류는 main 기본값으로 실행했습니다. 지정값을 모두 적용한 결과가 아닙니다.',
 'Hyeseong grasp_integration/README.md · main sort_l2.py GRASP / grasp_of()',
 '이 표는 실제 작업을 혼동하지 않기 위해 남긴 설정 비교입니다. 사용자가 지정한 파지 높이는 세운 물체 기준이고 다시 절반으로 나누지 않습니다. 최근 main은 별도 기본값을 갖고 있으며 탁구공은 둥근 물체의 추정 폭을 이용해 높이가 달라질 수 있습니다. 이번 실행의 탁구공은 약 21mm 파지 높이를 선택했습니다. 이 값 차이를 정리하고 각 품목을 다시 실측해야 합니다.')
table(['물체','사용자가 정한 높이','main 기본 높이'],[
('비타500','65mm','45mm'),('종이컵','35mm','25mm / 컵 전용 계산 가능'),
('AA 건전지','25mm','8mm'),('탁구공','20mm','18mm / 둥근 물체 별도 계산'),
('지우개','20mm','12mm'),('큐브블럭','25mm (후속 지정)','15mm')],h=3.95,widths=[2.5,3.7,5.8],size=18)
callout('세운 / 누운 배치가 다른 설정을 섞지 않고, 실제 배치에 맞춰 후속 실험에서 조정해야 합니다.',y=6.35,color=GOLD)

# 24
slide('부록 · 근거와 기록','이 발표는 우리 저장소와 현장 기록을 기준으로 했다','강의의 예제·목표 수치를 우리 실험 성과로 사용하지 않았습니다.',
 'GitHub: ChangHee123456/EmbeddedAI_robot_project · main 881ec17 · Hyeseong',
 '실제 구현 설명은 main의 제어 코드와 기존 v3 모델 보고서를 확인했습니다. 수동 큐브 파지와 최근 자동 분류는 Hyeseong의 실행 JSON을 근거로 했습니다. 마커 두 개 사용 여부는 저장소의 네 마커 예제에서 추정하지 않고 Jetson의 이전 보정 파일을 직접 읽어 확인했습니다. 이 확인 내용을 calibration-history-verified-20261122.json에 새로 기록했습니다. 두 마커 초기 보정과 최종 큐브 보정은 다른 시점의 파일이며, 강의 자료는 용어를 보조 설명하는 용도로만 참고했습니다.')
table(['확인할 내용','근거 자료'],[
('비전 학습·배포','main docs/vision_3rd_model.md / 배포 보고서'),
('실제 제어 구현','main jetson/ctrl/의 검출·좌표·팔·분류 코드'),
('수동 큐브 파지·자동 분류 결과','Hyeseong grasp_integration/pick_attempts/'),
('마커 2개 사용 및 보정 갱신','Jetson 이전·현재 calib.json 직접 확인\n새 확인 기록: calibration-history-verified-20261122.json')],h=3.9,widths=[4.0,8.0],size=18)

deck=OUT/'DOFBOT_vision_sorting_easy.pptx'
prs.core_properties.title='DOFBOT 실제 작업 흐름: 쉽게 설명한 비전·파지·분류'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='GitHub 실제 작업 기반 · 마커 2개 이력 확인 · 실행 결과'
prs.save(deck)
data=[]
for i,(s,meta) in enumerate(zip(prs.slides,pages),1):
    meta['visible_text']=[sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()]
    data.append(meta)
    assert s.notes_slide.notes_text_frame.text.strip()
    for sh in s.shapes:
        assert sh.left>=-100 and sh.top>=-100
        assert sh.left+sh.width<=prs.slide_width+100 and sh.top+sh.height<=prs.slide_height+100,(i,sh.name)
assert len(prs.slides)==24
assert '영상' in prs.slides[20].shapes[3].text or any('영상 삽입' in sh.text for sh in prs.slides[20].shapes if sh.has_text_frame)
with zipfile.ZipFile(deck) as z:assert z.testzip() is None
Presentation(deck)
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n\n{p["notes"]}\n\n근거: {p["source"]}' for p in data),encoding='utf-8')
(OUT/'slide_content_easy.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'validation_easy.json').write_text(json.dumps({'slides':24,'demo_placeholder_slide':21,'embedded_video':False,'zip_integrity':'passed','reopen_with_python_pptx':'passed','all_notes_present':True,'outside_slide':False,'basis':'Verified GitHub implementation and experiment records, plus read-only Jetson calibration history','two_markers_confirmed':True,'final_calibration':'seven_cube_positions','sha256':hashlib.sha256(deck.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'pptx':str(deck),'slides':24,'demo_slide':21,'bytes':deck.stat().st_size},ensure_ascii=False),flush=True)
