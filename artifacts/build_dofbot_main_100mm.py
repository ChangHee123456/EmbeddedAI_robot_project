"""Main-branch implementation story, with verified 100mm/two-marker setup.
Reuses only drawing helpers; never connects to camera/SSH/robot hardware.
"""
from pathlib import Path
layout=Path(__file__).with_name('build_dofbot_presentation.py')
exec(compile(layout.read_text(encoding='utf-8').split('# 01\n',1)[0],str(layout),'exec'),globals())
import hashlib
manifest=json.loads((OUT/'main_100mm_source_manifest.json').read_text(encoding='utf-8'))
assert manifest['source_branch']=='main'
assert manifest['physical_setup']['near_sheet_edge_from_base_rotation_axis_mm']==100
assert manifest['physical_setup']['initial_marker_ids']==[1,2]

def three(items):
    for i,(a,b) in enumerate(items):card(.7+4.1*i,2.18,3.8,3.7,a,b,body_size=19)
def flow(items):
    w=(12-.34*(len(items)-1))/len(items)
    for i,(a,b) in enumerate(items):
        x=.7+i*(w+.34);card(x,2.48,w,2.45,a,b,body_size=19)
        if i<len(items)-1:arrow(x+w+.06,3.48,.22,.25)
def paircode(value,body,label):
    code(value,.7,2.16,6.4,3.95,17,label)
    card(7.43,2.16,5.15,3.95,'쉽게 읽으면',body,body_size=20)

# 01
slide('MAIN 기준 프로젝트 발표','DOFBOT: 물체 인식에서 정상·불량 분류까지','메인 브랜치의 실제 구현 흐름 · 시트 100mm · 마커 2개 사용',
 '기준: main 881ec17 · docs/vision_3rd_model.md · jetson/ctrl/ · 100mm 현장 보정 확인',
 '이번 발표는 메인 브랜치의 구현과 최신 모델 보고서를 기준으로 만들었습니다. 실제 로봇 카메라 사진을 모아 모델을 개선하고, Jetson에 배포한 뒤, 작업대 위치를 보정해 팔의 파지와 분류로 연결한 흐름입니다. 초기 위치 보정의 실제 배치는 베이스 회전축에서 시트의 가까운 변까지 100mm이며 마커 ID 1과 2의 모서리 여덟 점을 사용했습니다. 강의 내용을 순서대로 설명하거나 250mm 시험 초안을 실제 최종 배치처럼 넣지 않았습니다.')
text(.75,2.35,6.0,2.05,'사진 수집·학습\n→ 100mm 배치에서 위치 보정\n→ 로봇 파지·분류 연결',26,NAVY,True)
text(.77,4.77,5.8,1.0,'어떤 문제를 만났고\n어떤 코드로 연결했는가',21,MUTED)
text(.77,6.15,5.8,.35,'팀명 / 발표자: __________________',15,MUTED)
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),7.05,2.17,5.45,4.1)

# 02
slide('프로젝트 목표','정상 6종은 오른쪽, 불량은 왼쪽에 놓는다','목적지 방향은 로봇이 정면을 바라보는 기준입니다.',
 'main: docs/control_guide.md §3 · docs/vision_2nd_model_val과를 쓰는 파일\n\n팔이 멈춘 뒤의 새 결과를 읽음\n\n필요한 값: 물체 이름·점수\n그리고 화면의 상자 위치',
 'detect_bridge.py의 상수·호출 발췌 / 순회 코드 생략')

# 11
slide('실제 보정 배치 · 중요','시트의 가까운 변을 베이스축에서 100mm에 놓았다','100mm는 카메라와 종이 사이 거리나 마커 중심까지의 거리가 아닙니다.',
 'main: control_guide.md §2.5 / §4.3 · calib_from_markers.py WORLD · 현장 두 마커 보정 기록',
 '실제 초기 보정은 시트의 로봇 쪽 가까운 변이 베이스 회전축에서 정면으로 100mm 떨어지고 좌우 중앙이 맞는 배치를 기준으로 했습니다. 거리를 로봇 몸체의 바깥 케이스에서 재거나 카메라에서 잰 값으로 설명하지 않습니다. 마커 중심은 시트 안쪽에 있으므로 ID1과 ID2의 중심 x는 각각 283mm이며 100mm와 다른 값입니다. 이 페이지는 100mm의 기준이 무엇인지 명확히 보여주기 위한 설명용 평면도입니다.')
card(.7,2.16,5.65,3.9,'우리가 맞춘 조건','기준: 베이스 회전축\n시트의 가까운 변까지: 100mm\n시트는 정면 중앙에 배치\n\n사용 마커: ID 1, ID 2\n각 마커의 모서리 4개 사용',body_size=20)
rect(6.75,2.16,5.85,3.9,WHITE,radius=True)
rect(7.5,2.48,4.35,2.45,'E8EFF4',LINE)
for x,label in [(8.15,'ID 1'),(10.6,'ID 2')]:
    rect(x,2.76,.63,.63,NAVY);text(x-.08,3.49,.95,.35,label,14,NAVY,True,align=PP_ALIGN.CENTER)
rect(9.38,5.51,.55,.3,NAVY,radius=True)
line(9.66,4.93,9.66,5.51,GOLD,2)
text(10.03,5.05,1.4,.38,'100mm',18,GOLD,True)
text(7.76,4.43,3.9,.4,'시트의 가까운 변',14,TEAL,True,align=PP_ALIGN.CENTER)
text(8.75,5.86,2.1,.3,'베이스 회전축',12,MUTED,align=PP_ALIGN.CENTER)
callout('100mm의 기준: 베이스 회전축 → 시트의 가까운 변. 마커 중심까지의 거리는 별도입니다.')

# 12
slide('실제 사용한 마커','마커 2개의 모서리 8점으로 초기 보정했다','ID 1·2 각각의 모서리 4개를 화면 위치와 실제 위치로 짝지었습니다.',
 '현장 calib_prev_183733/calib.json: aruco(PC) id1,id2 corners 8pts; sheet near edge 100mm…',
 '현장에서 확인한 이전 보정 파일에는 ID1,ID2 corners 8pts와 시트 가까운 변 100mm가 함께 적혀 있습니다. 마커 두 개의 중심만 사용한 것이 아니라 전체 모서리를 사용했으므로 대응점은 여덟 개입니다. 두 마커의 검은 부분 한 변은 30mm이고, 중심은 x=283mm, y=±86.5mm인 배치입니다. 예를 들어 ID1 모서리의 x는 268 또는 298mm가 됩니다. main의 calib_from_markers.py 자체는 네 중심을 쓰는 기본 스크립트이므로, 그 스크립트와 실제 적용한 두 모서리 방식은 출처를 구분합니다.')
text(.8,2.2,11.8,.65,'마커 2개 × 모서리 4개 = 대응점 8개',29,TEAL,True,align=PP_ALIGN.CENTER)
for x,label in [(2.05,'ID 1'),(8.15,'ID 2')]:
    rect(x,3.35,2.8,1.72,NAVY,radius=True);text(x+.3,3.88,2.2,.6,label,29,WHITE,True,align=PP_ALIGN.CENTER)
    for xx,yy in [(x,3.35),(x+2.8,3.35),(x+2.8,5.07),(x,5.07)]:rect(xx-.07,yy-.07,.14,.14,GOLD,radius=True)
text(.9,5.52,11.5,.45,'각 노란 점마다 “화면의 위치 ↔ 실제 작업대 위치”를 연결 · 설명용 그림',18,MUTED,align=PP_ALIGN.CENTER)
callout('마커 2개 중심의 두 점이 아니라, 완전한 두 마커에서 얻은 여덟 모서리를 사용했습니다.')

# 13
slide('위치 변환 코드','보정한 H로 화면 위치를 작업대 mm로 바꾼다','H는 화면과 실제 작업대 사이의 위치 변환표라고 이해하면 됩니다.',
 'main: detect_bridge.py pix2floor() · calib/H.npy',
 '초기 보정에서는 알고 있는 기준점들로 화면과 작업대 사이의 변환 H를 만들고 저장합니다. 이후 물체를 찾을 때마다 그 H에 화면 위치 u,v를 넣어 로봇 좌표 x,y를 얻습니다. 이 함수는 main에 있는 실제 코드입니다. 첫 계산은 변환표를 적용하는 것이고 마지막 나눗셈은 이 좌표 표현에 필요한 단계입니다. 수식을 외우는 것보다 보정 때 만든 값이 실제 물체 위치 계산에 쓰인다는 연결을 이해하면 됩니다.')
paircode('def pix2floor(H, u, v):\n    p = H.dot([u, v, 1.0])\n    return p[0]/p[2], p[1]/p[2]',
 '입력: 화면 위치 (u, v)\n\n미리 보정한 H를 적용\n\n출력: 로봇 기준 (x, y)\n단위: mm',
 'detect_bridge.py 실제 함수 본문')

# 14
slide('관측 자세와 보정 파일','초기 100mm 보정과 메인의 현재 보정값을 구분한다','카메라가 팔과 함께 움직이므로, 관측 자세와 H를 한 쌍으로 관리합니다.',
 'main: jetson/ctrl/calib/calib.json · calib_by_cube.py · dofbot_arm.py LOOK',
 '100mm 배치에서 두 마커로 만든 초기 보정은 이전 파일에 남아 있습니다. 메인의 현재 calib.json은 그 뒤 큐브를 일곱 위치에 놓아 새 관측 자세에 맞춘 보정으로 갱신되어 있습니다. prev_backup이 두 마커 초기 파일이 있는 calib_prev_183733을 가리키는 것도 확인했습니다. 현재 메인 look_pose의 앞 다섯 관절은 86,126,0,1,90도입니다. 두 보정을 한 번에 같은 자세에서 한 작업이라고 섞지 않고, 초기 기준과 후속 갱신으로 나누어 설명합니다.')
flow([('초기 위치 기준','시트 가까운 변 100mm\n마커 2개·8점 보정'),('후속 갱신','새 관측 자세에서\n큐브 7개 위치로 다시 맞춤'),('현재 main','H.npy + calib.json\n촬영 자세를 함께 저장')])
callout('다른 자세에서 만든 H를 새 화면에 그대로 쓰지 않고, 저장된 관측 자세로 돌아와 검출합니다.')

# 15
slide('물체 높이 보정','키가 있는 물체는 바닥 좌표만으로 잡기 어렵다','화면 위치 보정에 쓰는 전체 높이와 집게가 잡을 높이를 구분합니다.',
 'main: detect_bridge.py HEIGHT / detect() · sort_l2.py GRASP / grasp_of()',
 '보정한 H는 작업대 바닥의 점에 맞습니다. 카메라가 비스듬히 보기 때문에 높은 물체의 화면 중심을 그대로 바닥 위치로 바꾸면 실제 중심과 어긋납니다. main은 물체 전체 높이와 카메라 위치 추정을 이용해 이 오차를 줄입니다. 한편 집게가 잡을 높이는 별도의 z_grasp 설정입니다. 전체 높이의 절반을 영상점 높이로 근사하는 것과, 직접 지정한 파지 높이를 다시 절반으로 나누는 것은 다른 일입니다. 이미 정한 파지 높이는 그대로 목표로 사용해야 합니다.')
card(.7,2.18,5.75,3.7,'화면 위치 보정용 높이','물체 전체 높이\n\n높은 물체가 실제보다\n멀리 보이는 오차를 줄임\n물체를 눕히면 값도 달라짐',body_size=21)
card(6.8,2.18,5.8,3.7,'집게가 잡을 높이','z_grasp\n\n작업대에서 어느 높이를\n잡을지 정한 목표값\n지정값을 다시 절반으로 나누지 않음',accent=GOLD,body_size=21)

# 16
slide('좌표에서 모터 각도로','갈 수 있는 관절각을 계산한 뒤 팔을 움직인다','“손끝 위치 → 관절각” 계산을 역기구학, IK라고 부릅니다.',
 'main: dofbot_arm.py plan_xyz()/move_xyz() · dofbot_kin.py ik()',
 '로봇 코드에 목표 x,y,z를 주면 plan_xyz가 가능한 관절각을 찾습니다. 작업 공간과 관절 범위를 확인하고, 접근 기울기를 바꾸며 해를 찾습니다. 가능한 해가 없으면 실패를 반환해 동작을 거부합니다. 해가 있으면 구동 함수가 각도를 보내고 이동 시간을 기다립니다. 이는 운동학적 도달 가능성 검사이며 모든 주변 물체와의 충돌을 자동으로 피하는 기능과는 구분합니다.')
paircode('plan, why = plan_xyz(x, y, z, roll)\nif plan is None:\n    return False\n_send(plan[0] + [_last[5]])',
 '① 목표 위치까지 갈 각도 계산\n② 갈 수 없으면 동작 거부\n③ 가능하면 모터에 명령\n④ 집게 개폐 상태는 유지',
 'move_xyz() 핵심 발췌 · 오류 출력 생략')

# 17
slide('품목별 파지 설정','잡을 높이와 닫는 정도를 품목별로 지정했다','메인의 기본 설정입니다. 모든 품목에서 반복 성공을 검증한 수치는 아닙니다.',
 'main: sort_l2.py GRASP · grasp_of() · cup_grasp()',
 'sort_l2는 품목 이름마다 파지 높이와 집게 닫기각을 저장합니다. 기본값은 AA 8mm, 지우개 12mm, 큐브 15mm 등이며 둥근 물체는 폭을 보고 높이를 다시 계산할 수 있습니다. 컵은 가까운 테두리를 잡는 전용 계산이 가능합니다. 이것은 main의 현재 설정을 설명하는 표이며 이전에 사용자가 세운 물체 기준으로 지정한 값과 같다고 가정하지 않습니다. 실제 놓인 상태를 확인하고 품목별 실험으로 맞추어야 합니다.')
table(['품목','기본 파지 높이','집게 닫기각 / 예외'],[
('AA','8mm','170°'),('지우개','12mm','170°'),('큐브','15mm','170°'),
('탁구공','18mm','170° / 둥근 물체 높이 별도 계산'),('비타500','45mm','170°'),('종이컵','25mm','120° / 테두리 파지는 전용 계산')],h=3.95,widths=[2.5,3.0,6.5],size=18)
callout('세운 상태·누운 상태를 구분해 실제 높이와 잡는 폭을 재야 합니다.',y=6.35,color=GOLD)

# 18
slide('모양에 따른 파지','긴 물체·둥근 물체·종이컵의 접근 방법을 나눴다','하나의 집게 자세를 모든 물체에 그대로 적용하지 않습니다.',
 'main: detect_bridge.py object_axis()/cup_geometry() · sort_l2.py roll_of()/is_round()/cup_grasp()',
 '지우개나 건전지는 원본 영상에서 긴 방향을 추정하고 손목을 돌려 짧은 폭을 물도록 합니다. 둥근 물체는 상자 모양과 추정 폭을 보고 중심 높이를 잡으며, 멀리 있으면 옆으로 접근하는 경로도 시도합니다. 컵은 몸통 전체를 감싸는 대신 로봇 쪽 가까운 테두리를 잡는 계산을 별도로 사용합니다. 코드에 이런 분기가 구현되어 있다는 것과 실제 여섯 품목이 모두 성공했다는 것은 구분해야 합니다.')
three([('길쭉한 물체','AA·지우개\n\n물체가 누운 긴 방향을 찾고\n손목을 돌려\n짧은 폭을 잡음'),('둥근 물체','탁구공 등\n\n중심 높이를 추정\n필요하면 옆에서 접근\n밀려나지 않도록 경로 분리'),('종이컵','컵의 입구 테두리\n\n몸통 대신 가까운 벽을 잡음\n높이와 집게각을\n전용 계산으로 정함')])

# 19
slide('실제 파지·운반 순서','접근·하강·닫기·상승을 나누어 실행한다','물체 한 개를 처리한 뒤 관측 자세로 돌아가 다시 찾습니다.',
 'main: dofbot_arm.py pick()/move_vertical() · sort_l2.py pick_and_place()/main()',
 '먼저 물체 위로 접근하고 집게를 연 다음, 마지막 구간의 손목 기울기를 고정하며 나눠 내려갑니다. 집게를 닫고 들어 올린 뒤 피드백을 확인합니다. 물체가 잡힌 것으로 판단하면 분류 목적지 위로 운반하고 내려놓은 다음 집게를 엽니다. 마지막에 관측 자세로 돌아와 새 화면을 읽습니다. main의 기본 상승은 파지 높이에서 65mm이며 운반 높이는 최소 90mm를 사용하지만 이 값들을 실측 정확도로 해석하지 않습니다.')
items=[('1 접근','물체 위로 이동'),('2 하강','집게를 열고 내려감'),('3 파지','집게를 닫음'),('4 상승','들어 올리고 상태 확인'),('5 운반','분류 목적지로 이동'),('6 놓기','내려놓고 집게를 엶')]
for i,(a,b) in enumerate(items):card(.7+(i%3)*4.1,2.18+(i//3)*1.8,3.8,1.45,a,b,body_size=19)
callout('관측 → 한 개 처리 → 관측 복귀 → 새 검출 결과 → 다음 물체')

# 20
slide('정상·불량 분류 코드','defective면 왼쪽, 그 외 정상 품목은 오른쪽이다','목적지 좌표는 DROP에 저장하고 성공할 때 다음 슬롯으로 넘어갑니다.',
 'main: sort_l2.py side_of()/DROP/count',
 '이 함수가 메인의 정상·불량 분류 규칙입니다. defective이면 left, 그 외 정상 품목 이름이면 right를 반환합니다. 실제 좌표는 방향별 DROP 슬롯 배열에 저장합니다. 같은 자리에 겹쳐 놓는 것을 줄이기 위해 이동 완료가 기록되면 카운터를 증가시킵니다. 프로그램을 다시 시작하면 카운터가 초기화되므로 이미 놓인 물체가 있는지도 확인해야 합니다.')
paircode('def side_of(cls):\n    return ("left" if cls == "defective"\n            else "right")',
 'cls: 모델이 알려준 이름\n\n불량이면 → 로봇 왼쪽\n정상 품목이면 → 로봇 오른쪽\n\n실제 목적지 좌표는 별도 저장',
 'sort_l2.py 실제 규칙 · 줄바꿈만 변경')

# 21
slide('실패와 제외 처리','빈손·낮은 점수·너무 먼 물체를 구분해 처리한다','판정 결과와 실패 이유를 로그에 남깁니다.',
 'main: sort_l2.py MIN_SCORE/MAX_X/EMPTY_MARGIN/FAILED/log()',
 '신뢰도 점수가 0.5보다 낮거나 x가 290mm를 넘는 후보는 제외합니다. 같은 클래스가 가까운 자리에서 두 번 실패하면 다시 시도하지 않도록 FAILED에 저장합니다. 집게를 닫은 뒤 실제 읽은 각도가 닫기 명령각에 너무 가까우면 빈손으로 판단합니다. 이 각도는 물체가 걸렸는지 간접적으로 보는 값이며 운반 중 낙하나 최종 안착까지 보장하지는 않습니다. 컵은 별도 예외가 있고 읽기값이 None일 때의 중단 처리도 후속 보완이 필요합니다.')
three([('후보 제외','점수 < 0.5\n로봇 x > 290mm\n\n닿을 수 없는 위치나\n불확실한 후보는 건너뜀'),('빈손 판정','집게가 닫기 목표에\n가깝게 끝까지 닫힘\n\n물체가 없다고 보고\n실패 이유를 기록'),('반복 실패','같은 품목·비슷한 자리\n두 번 실패하면 제외\n\n물체 추적과 최종 안착 확인은\n추가 보완 필요')])

# 22
slide('저장소에서 확인한 범위','검출 평가와 파지 구현·시험 결과를 구분한다','메인에 없는 전체 성공 수치를 만들어 넣지 않았습니다.',
 'main: vision_3rd_model.md · jetson/ctrl/ · object_dimensions.md 테스트 12개 표',
 '메인에는 v3의 별도 Test 검출 평가 결과와 ONNX 모델이 있습니다. 좌표 변환, 역기구학, 파지, 분류, 실패 로그 코드는 구현되어 있습니다. 그러나 정상·불량 열두 물체 전체의 검증된 반복 파지 결과표는 메인에 채워져 있지 않습니다. 따라서 검출 점수 0.964를 파지 성공률로 적거나 전체 열두 개를 분류 완료했다고 쓰지 않았습니다. 실제로 잡고 내려놓는 결과는 다음 페이지의 데모 영상과 후속 실험 기록으로 보여줘야 합니다.')
table(['항목','메인에서 확인되는 내용'],[
('비전 평가','v3 Test 54장: mAP50 = 0.964'),
('제어 구현','좌표 변환·IK·파지·분류·실패 로그 코드 존재'),
('초기 물리 배치','시트 100mm / 실제 적용은 마커 2개 모서리 8점'),
('전체 12개 시험','확정 구성·반복 성공 표는 아직 미완료')],h=3.7,widths=[3.1,8.9],size=20)
callout('구현된 코드, 측정된 검출 점수, 실제 로봇 성공 확인을 서로 다른 근거로 제시합니다.')

# 23
slide('라이브 데모 영상','여기에 실제 파지·분류 데모 영상 삽입','현재 영상은 포함되어 있지 않습니다. 발표 전에 실제 MP4를 넣어야 합니다.',
 '영상에 포함할 장면: 검출 화면 · 실제 집게·로봇팔 · 좌우 분류 목적지',
 '이 페이지는 실제 데모 영상을 넣는 자리입니다. PowerPoint에서 삽입, 비디오, 이 디바이스를 선택해 MP4를 넣습니다. 카메라 화면뿐 아니라 실제 로봇이 잡고 들어 올려 목적지에 놓는 장면이 보여야 합니다. 가능하면 검출, 접근, 파지, 운반, 놓기의 한 흐름을 30~60초로 보여줍니다. 영상에 없는 성공 장면이나 최종 안착을 자막으로 대신 주장하지 않습니다.')
rect(1.25,2.22,10.85,3.5,NAVY,radius=True)
text(1.7,2.88,9.95,.65,'[실제 데모 영상 삽입 필요]',30,'73D4D0',True,align=PP_ALIGN.CENTER)
text(1.7,3.91,9.95,.9,'인식 → 접근 → 파지 → 들어 올림 → 분류',24,WHITE,True,align=PP_ALIGN.CENTER)
text(.9,6.0,11.6,.55,'삽입 → 비디오 → 이 디바이스 → 실제 MP4 선택',20,TEAL,True,align=PP_ALIGN.CENTER)

# 24
slide('다음 검증','100mm 배치와 품목별 실제 동작을 반복 확인한다','메인의 제어 목표를 실험 결과표로 채우는 단계가 남아 있습니다.',
 'main: docs/control_guide.md §4 · object_dimensions.md · vision_3rd_model.md 한계',
 '다음 실험에서는 시트 가까운 변이 베이스축에서 100mm인지와 시트 고정을 확인합니다. 마커 기준점 외의 실제 점을 자로 재서 화면 좌표 변환의 오차를 측정해야 합니다. 또 물체를 놓은 상태 그대로 전체 높이와 파지할 폭을 재고 품목별로 반복 시도합니다. 최종적으로 정상·불량 열두 물체의 검출, 파지, 운반, 안착을 나눠 성공·실패 이유를 기록합니다. 비타500은 Test 표본이 작으므로 비전 데이터 평가도 별도로 보강할 여지가 있습니다.')
three([('위치 보정 검증','가까운 변까지 100mm\n시트·관측 자세 고정\n\n독립된 위치를 실측\n좌표 오차 표로 기록'),('품목별 파지 검증','세움·눕힘 상태 구분\n전체 높이·잡을 폭 실측\n\n파지 높이와 집게각을\n한 품목씩 확인'),('전체 분류 검증','정상·불량 12개 구성 확정\n들림·운반·안착 촬영\n\n반복 성공 수와\n실패 원인 정리')])

# 25
slide('발표 근거','메인 최신 코드·보고서와 100mm 실제 배치를 기준으로 했다','기준 커밋: 881ec1725b4f5d4f53b45669864c79cbea9ce9f1',
 'GitHub: ChangHee123456/EmbeddedAI_robot_project · source_manifest에 확인한 파일 해시 기록',
 '11월23일 확인한 메인 HEAD는 881ec17입니다. 데이터 수집과 개선 흐름은 2차 보고서, 최신 학습과 평가는 3차 보고서, 배포는 APPLY_LATEST, 제어는 실제 ctrl 코드를 기준으로 했습니다. main의 설명 문서와 calib_from_markers에는 네 마커 중심 기본 절차가 남아 있습니다. 실제 사용한 100mm·두 마커 모서리 방식은 사용자의 확인과 현장 이전 calib.json으로 별도 확인한 사실이며, 그 두 마커 초기 파일 자체가 메인에 저장되어 있다고 주장하지 않았습니다. 메인의 현재 calib.json은 후속 큐브 일곱 위치 갱신입니다. 강의 PDF와 250mm 초기 초안은 이 발표의 흐름 기준이 아닙니다.')
table(['내용','확인한 근거'],[
('데이터 수집·모델 개선','main docs/vision_2nd_model_validation.md'),
('최신 v3 학습·평가','main docs/vision_3rd_model.md'),
('배포와 제어 구현','main docs/APPLY_LATEST.md / jetson/ctrl/'),
('100mm·마커 2개 실제 적용','main의 100mm 배치 기준 + 사용자 확인\n현장 이전 calib.json: id1,id2 corners 8pts'),
('후속 보정 갱신','main jetson/ctrl/calib/calib.json / calib_by_cube.py')],h=4.3,widths=[3.8,8.2],size=16)

deck=OUT/'DOFBOT_main_100mm_2markers.pptx'
prs.core_properties.title='DOFBOT 메인 구현 흐름: 100mm 배치와 마커 2개 보정'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='Main 881ec17; data, YOLO11n v3, Jetson, calibration, grasp and sorting'
prs.save(deck)
for s,meta in zip(prs.slides,pages):
    meta['visible_text']=[sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()]
    assert s.notes_slide.notes_text_frame.text.strip()
    for sh in s.shapes:
        assert sh.left>=-100 and sh.top>=-100
        assert sh.left+sh.width<=prs.slide_width+100 and sh.top+sh.height<=prs.slide_height+100
assert len(prs.slides)==25
with zipfile.ZipFile(deck) as z:assert z.testzip() is None
Presentation(deck)
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n\n{p["notes"]}\n\n근거: {p["source"]}' for p in pages),encoding='utf-8')
(OUT/'slide_content_main_100mm.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'validation_main_100mm.json').write_text(json.dumps({'slides':25,'demo_placeholder_slide':23,'source_branch':'main','source_commit':manifest['source_commit'],'initial_sheet_near_edge_mm':100,'initial_marker_ids':[1,2],'initial_corner_count':8,'lecture_based_story':False,'zip_integrity':'passed','reopen_with_python_pptx':'passed','notes_present':True,'outside_slide':False,'embedded_video':False,'sha256':hashlib.sha256(deck.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'사용안내.txt').write_text('''최신 파일: DOFBOT_main_100mm_2markers.pptx (25장)

이번 자료의 기준
- 2026-11-23 확인한 main HEAD: 881ec1725b4f5d4f53b45669864c79cbea9ce9f1.
- 메인의 최신 비전 보고서와 실제 제어 코드를 기준으로 구성했습니다.
- 사진 수집·라벨링 → v3 학습·평가 → Jetson 배포 → 100mm 배치·마커 2개 보정 → 좌표·파지·분류.
- 250mm 초기 초안과 수동 조정 대화 흐름을 발표의 기준으로 사용하지 않았습니다.
- 강의 PDF는 용어 참고용이며, 강의 실험·목표 수치를 팀의 성과로 넣지 않았습니다.

100mm의 의미
- 로봇 베이스 회전축에서 시트의 가까운 변까지 정면 거리 100mm입니다.
- 카메라와 시트 사이 거리 또는 마커 중심까지의 거리가 아닙니다.
- 시트는 정면 중앙 배치이며 실제 초기 보정에는 ID 1, 2의 모서리 8점을 사용했습니다.
- main의 기본 마커 스크립트는 4개 중심 방식이어서 실제 두 마커 방식과 구분했습니다.
- 초기 두 마커 보정은 사용자 확인과 Jetson 이전 calib.json으로 확인한 사실입니다.
- main의 현재 calib.json은 그 뒤 큐브 7개 위치로 갱신한 보정입니다.

영상 넣을 페이지
- 23페이지 '여기에 실제 파지·분류 데모 영상 삽입'.
- 현재 동영상은 포함되어 있지 않습니다.
- PowerPoint > 삽입 > 비디오 > 이 디바이스에서 실제 MP4를 넣으세요.
- 실제 집게·로봇팔과 좌우 목적지가 함께 보이는 영상 권장.

같이 볼 파일
- 발표자_설명.txt: 새 25장에 맞춘 상세 설명. PPT 발표자 메모에도 포함.
- 전체_슬라이드_미리보기_main_100mm.jpg: 개략 이미지 미리보기.
- DOFBOT_main_100mm_2markers_preview.pdf: 미리보기 PNG를 묶은 PDF.
- main_100mm_source_manifest.json: main 커밋과 출처 파일 해시·현장 보정 출처 구분.

주의해서 읽을 결과
- 최신 v3 Test 검출 mAP50 = 0.964. 로봇 파지 성공률이 아닙니다.
- README의 초기 0.995는 후속 보고서에서 평가 문제를 설명한 예전 수치입니다.
- 본문 수치와 파지 설정은 main 코드·최신 보고서를 기준으로 했습니다.
- 전체 12개 반복 파지 성공을 완료했다고 주장하지 않습니다.

검수와 재생성
- ZIP 무결성·PPTX 재열기·슬라이드 수·메모·도형 경계를 검사합니다.
- PNG와 PDF는 로컬 글꼴 기반의 근사 미리보기이며 Office의 실제 렌더링은 아닙니다.
- 발표용 PC에서 최종 글꼴과 삽입한 영상 재생을 확인하세요.
- python artifacts/build_dofbot_main_100mm.py
- python artifacts/preview_dofbot_presentation.py DOFBOT_main_100mm_2markers.pptx
- python artifacts/export_dofbot_easy_preview_pdf.py main_100mm
- 생성 스크립트는 모터·카메라·SSH에 접속하지 않습니다.
- 소스·텍스트는 Hyeseong에 커밋하고 사진이 포함된 PPT·PDF는 로컬에 저장합니다.
''',encoding='utf-8')
print(json.dumps({'pptx':str(deck),'slides':25,'demo_slide':23,'bytes':deck.stat().st_size},ensure_ascii=False),flush=True)
