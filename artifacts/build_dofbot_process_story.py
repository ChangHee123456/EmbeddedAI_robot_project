"""Audience presentation plus a separate step-by-step study guide.
No grading tables or blank test forms are embedded in this deck.
"""
from pathlib import Path
main_source=Path(__file__).with_name('build_dofbot_main_100mm.py')
exec(compile(main_source.read_text(encoding='utf-8').split('# 01\n',1)[0],str(main_source),'exec'),globals())

def concept_code(value,body,label):
    code(value,.7,2.16,6.4,3.95,18,label)
    card(7.43,2.16,5.15,3.95,'코드와 실제 동작 연결',body,body_size=20)
def ball(x,y,r=.38,color='FFFFFF'):
    s=current.shapes.add_shape(MSO_SHAPE.OVAL,Inches(x-r),Inches(y-r),Inches(2*r),Inches(2*r))
    s.fill.solid();s.fill.fore_color.rgb=rgb(color);s.line.color.rgb=rgb(TEAL);s.line.width=Pt(2)
    return s

# 01
slide('DOFBOT 구현 과정','카메라가 찾은 물체를 로봇은 어떻게 잡을까?','탁구공 하나를 예로 따라가는 인식 → 이동 → 파지 → 분류',
 'main 881ec17 · 실제 구현 코드와 현장 100mm·두 마커 보정 확인',
 '저희는 카메라가 물체를 찾으면 로봇이 그 위치로 이동해 잡고, 정상과 불량을 나누어 놓는 시스템을 구현했습니다. 이 발표에서는 탁구공 하나가 화면에 보인 뒤 오른쪽 위치에 놓이기까지를 따라가겠습니다. 중간에 화면 위치를 실제 위치로 바꾸는 이유와, 그 위치를 팔의 각도로 바꾸는 과정이 핵심입니다.')
text(.75,2.35,6.0,1.95,'무엇인가?\n어디에 있는가?\n어떻게 잡고 어디에 놓을까?',27,NAVY,True)
text(.77,4.85,5.8,1.0,'이 세 질문을 코드로 연결한 과정',21,TEAL,True)
text(.77,6.15,5.8,.35,'팀명 / 발표자: __________________',15,MUTED)
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),7.05,2.17,5.45,4.1)

# 02
slide('만들고 싶었던 동작','정상 물체는 오른쪽, 불량 물체는 왼쪽에 놓는다','왼쪽·오른쪽은 로봇이 정면을 바라보는 기준입니다.',
 'main: docs/control_guide.md §3 · sort_l2.py side_of()',
 '목표 동작부터 보겠습니다. 정상 탁구공이나 지우개 같은 정상 품목은 오른쪽으로 옮깁니다. 모델이 불량을 뜻하는 defective라고 인식한 물체는 왼쪽으로 옮깁니다. 모델은 무엇인지를 알려주고, 어느 쪽에 놓을지는 제어 코드가 정합니다. 모든 동작을 한 번에 학습한 시스템이 아니라 각 역할을 나눠 연결한 구조입니다.')
card(.7,2.18,5.75,3.7,'정상 → 로봇 오른쪽','AA 건전지 · 탁구공 · 비타500\n종이컵 · 지우개 · 노랑 큐브\n\n이름이 정상 품목으로 나오면\n오른쪽 위치를 선택',body_size=21)
card(6.8,2.18,5.8,3.7,'불량 → 로봇 왼쪽','모델 이름: defective\n\n찌그러짐·손상 등으로\n불량으로 학습된 물체는\n왼쪽 위치를 선택',accent=GOLD,body_size=21)

# 03
slide('기술 블록도','카메라·위치 계산·팔 동작을 나누어 연결했다','한 단계의 출력이 다음 단계의 입력이 됩니다.',
 'main: 현장 서버 연동 설명 · detect_bridge.py · dofbot_kin.py · dofbot_arm.py · sort_l2.py',
 '전체 구조입니다. 첫째 카메라와 비전 모델이 이름과 화면 위치를 찾습니다. 둘째 위치 변환 코드가 화면 위치를 실제 작업대 위치로 바꿉니다. 셋째 팔 코드가 목표 위치로 가는 관절각을 계산하고 집게를 움직입니다. 넷째 분류 코드가 정상인지 불량인지에 따라 목적지를 선택합니다. 처리가 끝나면 카메라가 다시 같은 관측 자세에서 다음 물체를 찾습니다.')
items=[('① 물체 찾기','입력: 카메라 영상\n출력: 이름 + 화면 위치'),('② 실제 위치 계산','입력: 화면 위치\n출력: 앞·옆·위 거리'),('③ 이동하고 잡기','입력: 목표 위치\n출력: 관절각과 집게 동작'),('④ 목적지에 놓기','입력: 물체 이름\n출력: 오른쪽 또는 왼쪽')]
for i,(a,b) in enumerate(items):
    x=.75+(i%2)*6.15;y=2.15+(i//2)*2.0
    card(x,y,5.75,1.82,a,b,body_size=17.5)
    if i%2==0:arrow(x+5.83,y+.69,.2,.25)
line(9.78,3.97,9.78,4.06,TEAL,1.5);line(9.78,4.06,3.63,4.06,TEAL,1.5);line(3.63,4.06,3.63,4.15,TEAL,1.5)
callout('반복 구조: 찾기 → 위치 계산 → 잡고 옮기기 → 같은 자세에서 다시 찾기',y=6.35)

# 04
slide('첫째 · 카메라가 물체를 찾는다','카메라는 탁구공의 이름과 화면 위치를 알려준다','여기서 얻는 위치는 실제 mm 거리가 아니라 영상의 픽셀 위치입니다.',
 'main: YOLO11n v3 · detect_bridge.py read_dets() · /dev/shm/yolo_dets.json',
 '화면의 네모 상자는 모델이 물체를 찾은 영역입니다. 모델은 ball이라는 이름과 상자 위치를 출력합니다. 이 위치는 영상의 가로·세로 픽셀 값입니다. 카메라 서버가 결과를 파일에 쓰면 제어 코드가 읽습니다. 아직 이 단계에서는 로봇이 앞으로 몇 mm 움직여야 하는지는 모릅니다. 그것을 계산하는 과정이 뒤에 필요합니다.')
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),.75,2.18,6.0,4.0)
card(7.1,2.18,5.48,4.0,'카메라가 알려주는 것','이름: ball → 탁구공\n화면 위치: 물체 상자의 좌표\n신뢰도: 모델 판단의 정도\n\n아직 모르는 것:\n로봇이 실제로 갈 거리(mm)',body_size=20)

# 05
slide('실제 위치가 필요한 이유','“화면 가운데”와 “로봇 앞 200mm”는 다른 정보다','아래 숫자는 차이를 설명하기 위한 예시이며 새로 측정한 값은 아닙니다.',
 'main: detect_bridge.py pix2floor() · dofbot_arm.py move_xyz()',
 '예를 들어 사람은 화면을 보고 공이 가운데 있네라고 말할 수 있습니다. 하지만 로봇 모터는 화면 가운데라는 말을 이해하지 못합니다. 로봇은 몸통 기준으로 앞으로 얼마, 옆으로 얼마, 높이는 얼마인지를 알아야 합니다. 그래서 픽셀 위치를 작업대의 mm 위치로 번역해야 합니다. 이 구분이 이해되면 마커와 보정이 왜 필요한지 자연스럽게 연결됩니다.')
flow([('카메라의 정보','영상 안의 가로·세로 위치\n예: 화면 가운데 부근\n단위: 픽셀'),('위치 변환','화면의 한 점이\n실제 어디인지 연결\n우리가 보정한 부분'),('로봇이 쓸 정보','예: 앞으로 200mm\n옆으로 20mm, 높이 20mm\n단위: mm')])
callout('카메라는 화면의 위치를 알려주고, 로봇은 실제 거리가 필요합니다.')

# 06
slide('둘째 · 기준을 만들었다','시트 가까운 변을 베이스축에서 100mm에 놓았다','100mm는 카메라와 종이 사이 거리가 아니라 바닥 위 배치 기준입니다.',
 'main control_guide.md의 배치 기준 + 사용자 확인 + 현장 초기 calib.json',
 '화면과 실제 작업대를 연결하려면 실제 위치를 알고 있는 기준이 필요합니다. 그래서 시트를 로봇 정면 중앙에 놓고 가까운 변까지의 거리를 베이스 회전축에서 100mm로 맞췄습니다. 이 배치를 알아야 시트 안의 마커 모서리가 로봇 기준 어느 좌표인지 알 수 있습니다. 마커 중심까지의 거리나 카메라에서 잰 거리를 100mm로 부르는 것이 아닙니다.')
card(.7,2.16,5.65,3.9,'실제 배치 조건','기준점: 로봇 베이스 회전축\n시트 가까운 변까지: 100mm\n시트는 정면 중앙에 고정\n\n초기 보정에 사용한 마커:\nID 1과 ID 2',body_size=20)
rect(6.75,2.16,5.85,3.9,WHITE,radius=True);rect(7.5,2.48,4.35,2.45,'E8EFF4',LINE)
for x,label in [(8.15,'ID 1'),(10.6,'ID 2')]:
    rect(x,2.76,.63,.63,NAVY);text(x-.08,3.49,.95,.35,label,14,NAVY,True,align=PP_ALIGN.CENTER)
rect(9.38,5.51,.55,.3,NAVY,radius=True);line(9.66,4.93,9.66,5.51,GOLD,2)
text(10.03,5.05,1.4,.38,'100mm',18,GOLD,True)
text(7.76,4.43,3.9,.4,'시트의 가까운 변',14,TEAL,True,align=PP_ALIGN.CENTER)
text(8.75,5.86,2.1,.3,'베이스 회전축',12,MUTED,align=PP_ALIGN.CENTER)
callout('설명용 배치도 · 같은 기준을 만들기 위해 시트 위치를 고정했습니다.')

# 07
slide('마커가 하는 일','마커 2개의 모서리가 화면과 작업대를 연결했다','각 마커의 모서리 4개씩, 총 8개 점의 실제 위치를 알고 사용했습니다.',
 '현장 초기 calib.json: id1,id2 corners 8pts · sheet near edge 100mm',
 '마커는 물체 이름을 찾는 용도가 아닙니다. 화면의 어느 점이 실제 작업대 어디인지 알려주는 기준입니다. 우리는 두 마커의 중심 두 점만 쓴 것이 아니라 각각의 모서리 네 개씩을 사용했습니다. 따라서 화면 좌표와 실제 좌표를 여덟 쌍 만들 수 있습니다. 초기 파일의 실제 대응점 한 예는 화면 48,348 픽셀이 작업대 298,101.5mm에 해당한다는 것입니다. 이는 탁구공 위치가 아니라 기준 마커의 모서리 위치입니다.')
text(.85,2.18,11.7,.7,'마커 2개 × 모서리 4개 = 기준점 8개',29,TEAL,True,align=PP_ALIGN.CENTER)
card(.7,3.15,5.75,2.6,'같은 모서리의 화면 위치','예: (48, 348) 픽셀\n카메라 영상에서 보이는 점',body_size=22)
card(6.8,3.15,5.8,2.6,'같은 모서리의 실제 위치','예: (298, 101.5) mm\n로봇 기준 작업대 위의 점',body_size=22)
callout('이렇게 짝지은 기준점들로 화면 → 작업대 위치 변환 H를 만듭니다.')

# 08
slide('위치 변환 코드','보정한 H에 화면 위치를 넣으면 실제 위치가 나온다','H는 두 위치 사이를 이어주는 변환표라고 생각하면 됩니다.',
 'main: detect_bridge.py pix2floor() · calib/H.npy',
 '보정은 기준점으로 변환표 H를 만드는 과정입니다. 실제 물체를 처리할 때는 저장한 H를 불러와 카메라가 찾은 위치 u,v를 넣습니다. 이 함수는 main의 실제 코드이며 반환값이 로봇 기준 x,y입니다. 마지막 나눗셈은 변환 계산에 필요한 정리 단계입니다. 지금은 행렬 공식을 외우기보다 입력은 픽셀이고 출력은 mm라는 역할을 먼저 이해하면 됩니다.')
concept_code('def pix2floor(H, u, v):\n    p = H.dot([u, v, 1.0])\n    return p[0]/p[2], p[1]/p[2]',
 'u, v: 카메라의 화면 위치\nH: 미리 만든 변환표\n\n함수를 통과한 결과:\n로봇 기준 x, y (mm)',
 'detect_bridge.py 실제 함수 본문')

# 09
slide('카메라가 움직이는 문제','같은 변환표를 쓰려면 같은 자세에서 봐야 한다','우리 카메라는 로봇팔에 달려 있어 팔이 움직이면 영상도 바뀝니다.',
 'main: dofbot_arm.py LOOK · calib/calib.json · detect_bridge.py detect()',
 'H는 카메라가 특정 자세에 있을 때 만든 변환입니다. 팔이 움직이면 같은 물체도 화면에서 다른 곳으로 보이므로 이전 H를 아무 자세에나 쓰면 맞지 않습니다. 그래서 물체를 찾을 때는 같은 관측 자세로 돌아갑니다. 초기 두 마커 보정 이후 새 자세에 맞춰 큐브 일곱 위치로 보정값을 갱신한 것이 메인에 저장되어 있습니다. 중요한 것은 관측 자세와 H를 한 쌍으로 사용한다는 점입니다.')
flow([('관측 자세','보정할 때와 같은 자세\n물체 위치를 계산'),('잡고 이동','팔과 카메라가 움직임\n화면의 보이는 위치도 변함'),('다시 관측','정해진 자세로 복귀\n새 영상으로 다음 물체 탐색')])
callout('초기 두 마커 보정과 이후 큐브 7개 위치 갱신은 서로 다른 시점의 기록입니다.')

# 10
slide('높이를 구분해야 한다','물체가 높은 것과 집게를 어디에 물릴지는 다르다','같은 물체에도 “전체 높이”와 “잡을 높이” 두 정보가 필요합니다.',
 'main: detect_bridge.py HEIGHT / detect() · sort_l2.py GRASP / grasp_of()',
 '카메라는 비스듬히 보고 있기 때문에 높은 물체의 화면 중심을 바닥 점으로 생각하면 위치가 어긋납니다. 전체 높이는 이 위치 오차를 줄일 때 사용합니다. 반면 잡을 높이는 집게가 실제로 물체 옆면을 물리는 높이입니다. 예를 들어 작업대에서 25mm를 잡기로 했다면 그 값은 그대로 목표 높이입니다. 이미 정한 파지 높이를 다시 반으로 나누지 않습니다. 물체를 세우거나 눕히면 전체 높이와 잡는 방식도 달라집니다.')
card(.7,2.18,5.75,3.7,'전체 높이','바닥에서 꼭대기까지의 높이\n\n높은 물체의 화면 위치가\n잘못 계산되는 것을 줄일 때 사용',body_size=22)
card(6.8,2.18,5.8,3.7,'잡을 높이','집게가 물체를 물릴 높이\n\n팔이 내려갈 목표 z 값\n지정한 높이를 다시 절반으로\n나누지 않음',accent=GOLD,body_size=22)

# 11
slide('셋째 · 로봇이 갈 자세를 계산한다','목표 위치를 팔의 관절각으로 바꾼다','이 계산을 역기구학, IK라고 부릅니다.',
 'main: dofbot_arm.py plan_xyz()/move_xyz() · dofbot_kin.py ik()',
 '이제 앞·옆·위의 목표 위치를 얻었습니다. 하지만 모터는 mm가 아니라 각도 명령을 받습니다. 그래서 그 위치에 손끝이 가려면 어깨, 팔꿈치, 손목을 몇 도로 움직일지 계산해야 합니다. plan_xyz가 가능한 각도를 찾고 범위를 검사합니다. 갈 수 없는 위치면 명령을 거부합니다. IK는 어려운 공식을 외우는 대상보다 위치를 모터가 이해하는 각도로 번역하는 역할로 이해하면 됩니다.')
concept_code('plan, why = plan_xyz(x, y, z, roll)\nif plan is None:\n    return False\n_send(plan[0] + [_last[5]])',
 'x, y, z: 손끝의 목표 위치\n\n가능한 관절각을 찾음\n없으면 움직이지 않음\n있으면 계산한 각도를 보냄',
 'main move_xyz() 핵심 발췌 · 오류 출력 생략')

# 12
slide('집기 전에 정할 것','위치·잡을 높이·닫는 정도를 함께 정한다','물체 중심으로 갔다고 자동으로 잡히는 것은 아닙니다.',
 'main: sort_l2.py grasp_of()/roll_of() · dofbot_arm.py pick()',
 '잡기에는 물체 위치만 필요한 것이 아닙니다. 집게를 어느 높이까지 내릴지와 얼마나 닫을지도 정해야 합니다. 지우개처럼 길쭉한 물체는 방향에 맞춰 집게를 돌리고, 탁구공처럼 둥근 물체는 중심 높이나 옆 접근을 고려합니다. 종이컵은 테두리를 잡는 전용 계산이 있습니다. 이 설정들은 실제 품목과 놓인 상태에 맞춰 실험으로 확인해야 합니다.')
three([('어디를 잡을까?','계산한 물체의 x, y\n\n집게 두 손가락 사이에\n물체가 들어오도록 접근'),('얼마나 내려갈까?','파지 높이 z_grasp\n\n물체의 옆면을 잡는\n작업대 기준 목표 높이'),('어떻게 물릴까?','닫는 정도와 집게 방향\n\n물체 폭·모양에 맞춰\n각도와 접근 방법 선택')])

# 13
slide('실제 팔 동작','접근 → 하강 → 닫기 → 상승으로 나누었다','잡은 뒤에는 목적지로 옮기고 내려놓습니다.',
 'main: dofbot_arm.py pick()/move_vertical() · sort_l2.py pick_and_place()',
 '실제 동작은 여섯 부분입니다. 물체 위로 접근하고 집게를 연 뒤 내려갑니다. 내려갈 때 마지막 구간은 여러 단계로 나눠 물체를 옆으로 밀지 않도록 합니다. 집게를 닫은 뒤 들어 올리고, 잡힌 것으로 판단하면 목적지로 운반합니다. 마지막으로 내려놓고 집게를 엽니다. 중요한 것은 물체 위로 한 번에 바로 내려가는 것이 아니라 접근과 하강을 나누었다는 점입니다.')
items=[('1 접근','물체 위로 이동'),('2 하강','집게를 열고 내려감'),('3 파지','집게를 닫음'),('4 상승','물체를 들어 올림'),('5 운반','분류 위치로 이동'),('6 놓기','내려놓고 집게를 엶')]
for i,(a,b) in enumerate(items):card(.7+(i%3)*4.1,2.18+(i//3)*1.8,3.8,1.45,a,b,body_size=19)
callout('둥근 물체가 밀리는 문제를 줄이기 위해 마지막 하강 구간을 나누어 움직입니다.')

# 14
slide('잡혔는지 확인','집게가 거의 끝까지 닫히면 빈손일 수 있다','집게 각도는 간접 확인이고, 실제 들림은 영상으로 확인해야 합니다.',
 'main: sort_l2.py pick_and_place()/EMPTY_MARGIN · dofbot_arm.py read_servos()',
 '빈손이면 집게가 닫기 목표각 근처까지 돌아갑니다. 물체가 사이에 있으면 그 전에 막힐 수 있습니다. main은 집게 각도를 읽어 거의 끝까지 닫히면 빈손으로 보고 실패를 기록합니다. 컵에는 별도 예외가 있습니다. 이 값만으로 실제로 들렸는지, 운반 중 떨어지지 않았는지까지 보장하지는 않습니다. 그래서 데모에서는 집게와 함께 물체가 올라오는 장면을 보여주는 것이 중요합니다.')
concept_code('g = arm.read_servos()[5]\nif g is not None and g >= grip-margin:\n    arm.gripper(arm.GRIP_OPEN)\n    return False, "empty grasp"',
 'g: 집게에서 읽은 실제 각도\ngrip: 닫으라고 보낸 목표각\n\n끝까지 거의 닫혔으면 빈손 판정\n물체가 실제로 들렸는지도 확인',
 '빈손 조건 발췌 · margin 계산과 컵 예외 생략 / 문구 번역')

# 15
slide('넷째 · 놓을 위치를 고른다','정상 탁구공이면 오른쪽을 선택한다','불량이라고 검출되면 같은 단계에서 왼쪽을 선택합니다.',
 'main: sort_l2.py side_of()/DROP',
 '이제 잡은 물체를 어디에 놓을지 선택합니다. 이름이 ball이면 정상 탁구공이므로 오른쪽을 선택합니다. 이름이 defective이면 왼쪽입니다. 비전이 이름을 알려주고 제어 함수가 그 이름을 목적지로 연결하는 것입니다. 실제 목적지 좌표는 DROP에 따로 저장되어 있습니다. 방향 기준은 로봇이 앞을 바라볼 때의 좌우입니다.')
concept_code('def side_of(cls):\n    return ("left" if cls == "defective"\n            else "right")',
 'ball → 정상 → 오른쪽\n\ndefective → 불량 → 왼쪽\n\n목적지의 실제 좌표는\n별도 목록에서 선택',
 'sort_l2.py 실제 규칙 · 줄바꿈만 변경')

# 16
slide('다음 물체를 처리한다','하나를 옮겼으면 같은 자세에서 다시 찾는다','물체가 옮겨지고 가려지는 동안 화면의 상태도 달라집니다.',
 'main: sort_l2.py main() · detect_bridge.py detect()',
 '첫 번째 물체를 옮기고 나면 처음 사진을 계속 사용하는 것이 아니라 다시 봅니다. 팔을 관측 자세로 돌리고 새 검출 결과를 읽어 다음 물체를 고릅니다. 이렇게 해야 사라진 물체나 위치가 바뀐 물체를 옛 좌표로 잡으려는 문제를 줄일 수 있습니다. 반복 과정의 결과와 실패 이유는 로그에 남깁니다.')
flow([('한 개 처리','탁구공을 잡아\n오른쪽 위치에 놓음'),('관측 복귀','카메라가 원래의\n관측 자세로 돌아옴'),('새로 찾기','남아 있는 물체를 검출\n다음 물체의 위치 계산')])
callout('처음 본 사진으로 모든 물체를 계속 잡는 것이 아니라, 한 개씩 처리하며 다시 봅니다.')

# 17
slide('실제 동작 영상','여기에 실제 인식·파지·분류 영상 삽입','현재 동영상은 포함되어 있지 않습니다. 발표 전에 실제 MP4를 넣어야 합니다.',
 '영상: 검출 화면 + 실제 집게·로봇팔 + 정상·불량 목적지',
 '이제 앞에서 설명한 과정이 실제로 이어지는 영상을 보여줄 자리입니다. 물체 상자만 보이는 화면보다 로봇이 접근하고 물체를 잡아 들어 올려 목적지에 놓는 장면이 함께 보여야 합니다. 현재 파일에는 영상이 들어 있지 않으므로 PowerPoint의 삽입, 비디오, 이 디바이스에서 실제 MP4를 넣어야 합니다.')
rect(1.25,2.22,10.85,3.5,NAVY,radius=True)
text(1.7,2.88,9.95,.65,'[실제 데모 영상 삽입 필요]',30,'73D4D0',True,align=PP_ALIGN.CENTER)
text(1.7,3.91,9.95,.9,'찾기 → 위치 계산 → 접근 → 파지 → 운반 → 놓기',22,WHITE,True,align=PP_ALIGN.CENTER)
text(.9,6.0,11.6,.55,'삽입 → 비디오 → 이 디바이스 → 실제 MP4 선택',20,TEAL,True,align=PP_ALIGN.CENTER)

# 18
slide('현재 구현과 다음 확인','코드 연결과 실제 반복 성공은 나누어 확인한다','검출·좌표·팔·분류가 연결되어도 물체별 반복 확인이 필요합니다.',
 'main: jetson/ctrl/ · vision_3rd_model.md · object_dimensions.md',
 '메인에는 검출 결과를 읽고, 위치를 바꾸고, 팔을 움직여 잡고 분류하는 코드가 연결되어 있습니다. 그러나 코드가 있다는 것만으로 모든 품목이 매번 성공한다고 말할 수는 없습니다. 다음에는 실제 배치에서 좌표가 얼마나 맞는지와 각 물체가 들리고 목적지에 놓이는지를 반복 확인해야 합니다. 빈손, 물체 밀림, 운반 중 낙하를 구분해 남기는 것이 개선의 출발점입니다.')
card(.7,2.18,5.75,3.7,'구현에서 연결한 것','카메라 검출 결과 읽기\n화면 → 작업대 위치 변환\n목표 위치 → 모터 각도 계산\n잡기·운반·정상·불량 목적지 선택',body_size=21)
card(6.8,2.18,5.8,3.7,'실물에서 계속 확인할 것','시트·관측 자세가 같은가?\n집게 중심이 물체와 맞는가?\n실제로 들고 이동했는가?\n정한 위치에 놓였는가?',accent=GOLD,body_size=21)

# 19
slide('실제 코드의 위치','각 단계는 이 파일에서 이어진다','입력과 출력이 무엇인지 알면 코드를 읽기 쉬워집니다.',
 'main 881ec17 · 현장 카메라 서버 연동은 APPLY_LATEST.md 참고',
 '앞에서 본 과정과 파일을 연결해 보겠습니다. 카메라 서버는 이름과 상자를 만들고 detect_bridge는 그 값을 실제 위치로 바꿉니다. dofbot_kin은 관절각을 계산하며 dofbot_arm은 그 각도로 팔을 움직입니다. sort_l2는 이 함수들을 순서대로 호출하고 목적지를 선택합니다. 공부할 때 모든 파일을 처음부터 읽기보다 이 입력과 출력 순서로 읽으면 됩니다.')
table(['역할','파일','입력 → 출력'],[
('물체 찾기','현장 yolo_cam_web.py','영상 → 이름·상자'),('위치 번역','detect_bridge.py','화면 위치 → 작업대 mm'),
('각도·구동','dofbot_kin.py / dofbot_arm.py','목표 위치 → 각도·팔 동작'),('순서·목적지','sort_l2.py','물체 정보 → 잡기·분류 반복')],h=3.8,widths=[2.1,4.5,5.4],size=18.5)

# 20
slide('근거와 구현 환경','메인 코드와 실제 현장 설정을 기준으로 설명했다','기준 main: 881ec1725b4f5d4f53b45669864c79cbea9ce9f1',
 '저장소: ChangHee123456/EmbeddedAI_robot_project · main_100mm_source_manifest.json',
 '이 자료는 main의 실제 제어 코드와 최신 비전 보고서를 기준으로 했습니다. 초기 100mm 배치와 두 마커 모서리 여덟 점은 사용자 확인 및 현장 이전 보정 파일로 확인했습니다. 메인에 저장된 현재 보정은 후속 큐브 일곱 위치 갱신이므로 두 시점을 구분했습니다. 메인의 네 마커 기본 스크립트가 실제 두 마커 보정 파일과 같다고 설명하지 않았습니다. 강의 PDF는 용어를 확인하는 참고 자료로 사용했습니다.')
table(['내용','확인 근거'],[
('비전 모델·Jetson 배포','main docs/vision_3rd_model.md / APPLY_LATEST.md'),
('좌표·IK·파지·분류','main jetson/ctrl/'),('100mm·초기 두 마커','사용자 확인 + 현장 이전 calib.json'),
('관측 자세·후속 보정','main jetson/ctrl/calib/calib.json / calib_by_cube.py')],h=3.8,widths=[3.6,8.4],size=18)

deck=OUT/'DOFBOT_process_story.pptx'
prs.core_properties.title='DOFBOT 구현 과정: 카메라가 찾은 물체를 로봇이 잡기까지'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='Audience process story, verified main code, 100mm two-marker setup'
prs.save(deck)
all_visible=[]
for s,meta in zip(prs.slides,pages):
    meta['visible_text']=[sh.text for sh in s.shapes if sh.has_text_frame and sh.text.strip()]
    all_visible.extend(meta['visible_text'])
    for sh in s.shapes:
        if sh.has_table:
            all_visible.extend(cell.text for row in sh.table.rows for cell in row.cells)
        assert sh.left>=-100 and sh.top>=-100
        assert sh.left+sh.width<=prs.slide_width+100 and sh.top+sh.height<=prs.slide_height+100
    assert s.notes_slide.notes_text_frame.text.strip()
import re
forbidden=re.compile(r'(?:20|30|40|120)\s*점|배점|채점|미기록|점수표|시험표|총점')
assert not forbidden.search('\n'.join(all_visible)),forbidden.search('\n'.join(all_visible))
assert len(prs.slides)==20
with zipfile.ZipFile(deck) as z:assert z.testzip() is None
Presentation(deck)
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f'{p["slide"]:02}. {p["title"]}\n\n{p["notes"]}\n\n근거: {p["source"]}' for p in pages),encoding='utf-8')
(OUT/'slide_content_process.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'validation_process.json').write_text(json.dumps({'slides':20,'demo_placeholder_slide':17,'source_main':manifest['source_commit'],'initial_sheet_near_edge_mm':100,'initial_marker_ids':[1,2],'initial_corner_count':8,'grading_content_visible':False,'blank_test_forms_embedded':False,'zip_integrity':'passed','reopen_with_python_pptx':'passed','notes_present':True,'outside_slide':False,'embedded_video':False,'sha256':hashlib.sha256(deck.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'사용안내.txt').write_text('''최신 발표용 파일: DOFBOT_process_story.pptx (20장)

발표에서는 점수·배점표·빈 시험 양식을 보여주지 않습니다.
채점 기준은 구성 준비에만 사용하고 발표 본문은 탁구공 하나를 처리하는 과정으로 설명합니다.
기술 블록도, 100mm 배치, 마커 2개 모서리 8점, 실제 main 핵심 코드는 유지했습니다.
현장 초기 보정과 main의 후속 큐브 7개 위치 보정은 출처와 시점을 구분합니다.

이번에 볼 파일
- DOFBOT_process_story.pptx: 청중에게 보여줄 발표 자료.
- DOFBOT_process_story_preview.pdf: PNG를 묶은 근사 PDF 미리보기.
- 발표자_설명.txt: 새 20장 순서에 맞춰 말로 풀어 쓴 설명. PPT 발표자 메모에도 포함.
- 공부노트_단계별.txt: 픽셀과 mm, 마커와 H, 관측 자세, 높이, IK, 파지, 분류를 한 단계씩 공부.
- 전체_슬라이드_미리보기_process.jpg: 전체 구성 확인용.

영상 넣을 곳
- 17페이지에 실제 MP4를 넣어야 합니다. 현재 영상은 포함되어 있지 않습니다.
- 검출뿐 아니라 실제 들림·운반·최종 안착이 보이는 영상으로 준비하세요.

별도 팀 준비 자료
- L2_rubric_reference.json: 배점과 과제 요구사항 정리. 발표 본문에는 표시하지 않습니다.
- L2_12개_시험기록표.csv: 실제 시험 결과 입력용. 빈 양식을 발표에 넣지 않았습니다.
- 실제 실험 결과를 얻으면 검증된 결과만 별도 결과 슬라이드로 추가할 수 있습니다.

검수
- ZIP 무결성·PPTX 재열기·슬라이드 수·발표자 메모·도형 경계 검사.
- 화면에 표시되는 텍스트·표에서 배점 및 빈 시험 양식 표현이 없는지 검사.
- 로컬 글꼴 기반 미리보기로 글자 배치를 점검합니다.
- PNG/PDF는 실제 Office 렌더링이 아니므로 발표 PC에서 최종 글꼴·영상 재생을 확인하세요.

재생성
python artifacts/build_dofbot_process_story.py
python artifacts/preview_dofbot_presentation.py DOFBOT_process_story.pptx
python artifacts/export_dofbot_easy_preview_pdf.py process
스크립트는 카메라·SSH에 연결하거나 로봇을 움직이지 않습니다.
소스와 텍스트는 Hyeseong에 커밋하고 사진을 포함한 PPT/PDF는 로컬에 저장합니다.
''',encoding='utf-8')
print(json.dumps({'pptx':str(deck),'slides':20,'demo_slide':17,'no_grading_tables':True,'bytes':deck.stat().st_size},ensure_ascii=False),flush=True)
