"""Ten-slide presentation of the main detection-to-sorting implementation."""
from pathlib import Path
helper = Path(__file__).with_name('dofbot_slide_helpers.py')
exec(compile(helper.read_text(encoding='utf-8'), str(helper), 'exec'), globals())

# 01
new('DOFBOT / PROJECT', '카메라로 찾고, 로봇팔로 집어 분류하기',
    '정상 6종과 불량품을 인식 → 이동 → 파지 → 정상·불량 위치에 분류',
    'main 881ec17 · detect_bridge.py / sort_l2.py / dofbot_arm.py / dofbot_kin.py',
    '발표는 인식 결과를 로봇 동작으로 연결한 핵심 과정만 설명합니다. 대상은 AA 건전지, 탁구공, 비타500, 종이컵, 지우개, 큐브의 정상 여섯 종류와 통합 불량 defective입니다. 카메라는 로봇팔에 달려 함께 움직입니다. 정상은 로봇 오른쪽, 불량은 왼쪽으로 보냅니다. 학습 세부 지표, 배포 명령, 실험 브랜치의 수동 파지와 성공 횟수는 발표본에 넣지 않습니다.',
    '프로젝트 목표는?', '카메라 검출 결과를 실제 위치와 로봇 동작으로 연결하여 정상·불량을 분류하는 것입니다.', dark=True)
text(.82, 2.6, 5.6, 1.8, '사진 속 물체를\n실제 작업대에서 옮기기', 31, WHITE, True)
text(.85, 4.9, 5.4, .9, '정상 → 로봇 오른쪽\n불량 → 로봇 왼쪽', 22, 'C7D9E4')
text(.85, 6.13, 5.6, .35, '팀명 / 발표자: __________________', 15, 'C7D9E4')
placeholder('P01', '로봇팔·카메라·작업대가\n함께 보이는 전체 사진', 6.95, 2.35, 5.6, 4.15, '필수', '카메라가 팔에 달려 있는 위치와 작업 영역이 함께 보이도록 촬영.')

# 02
new('01 / 전체 흐름', '사진의 검출 결과를 실제 파지·분류 동작으로 연결한다',
    '각 단계가 다음 단계에 넘기는 값을 따라갑니다.',
    'main: detect_bridge.py → sort_l2.py → dofbot_arm.py / dofbot_kin.py',
    '기존 카메라 서버가 물체를 검출해 이름, 신뢰도, 상자 좌표를 JSON으로 내보냅니다. detect_bridge가 픽셀 좌표를 H로 바꾸고 높이를 보정합니다. sort_l2가 잡을 높이 Z와 목적지를 고르고, dofbot_arm과 dofbot_kin이 XYZ를 관절각으로 바꿉니다. 집게로 잡고 들어 올려 목적지에 내려놓으면 한 물체의 처리가 끝납니다. 이후 보정 때와 같은 관측 자세로 돌아와 새 검출을 읽습니다.',
    '카메라 검출 뒤 바로 모터를 움직이나?', '아니요. 실제 위치와 파지 목표를 만든 뒤 관절각으로 바꿉니다.')
flow([('1 검출', '이름·신뢰도\n사진 속 상자'), ('2 좌표', 'H 변환\n높이 보정'), ('3 계획', '목표 XYZ\n관절각 IK'), ('4 파지', '접근·하강\n닫기·상승'), ('5 분류', '정상 오른쪽\n불량 왼쪽')], y=2.65, h=2.8)
banner('카메라는 팔과 함께 이동 · 한 개 처리 후 관측 자세로 돌아와 새 영상 사용')

# 03
new('02 / 검출과 픽셀 좌표', '픽셀 좌표는 사진 속 점의 주소다',
    '사진 왼쪽 위가 (0,0), 오른쪽으로 u, 아래쪽으로 v가 증가합니다.',
    'main: detect_bridge.py detect():87–114 · 일반 검출은 상자 중심을 선택',
    '모델은 물체를 둘러싼 네모 상자를 줍니다. x1,y1은 왼쪽 위, x2,y2는 오른쪽 아래이며, main의 일반 처리에서는 상자의 중심을 선택합니다. 픽셀 좌표 320,240은 사진에서 가로 320번째, 세로 240번째 위치라는 뜻이고 mm가 아닙니다. 사진의 주소를 실제 작업대 위치로 변환하는 값이 H입니다. 상자 중심을 실물의 정확한 중심으로 검출했다고 단정하지 않고, 물체 중간 높이로 가정하여 다음 단계에서 보정합니다.',
    '사진의 (320,240)은 실제 320mm,240mm인가?', '아니요. 사진에서 몇 번째 픽셀인지 나타내는 주소입니다.')
placeholder('P04', '이름·신뢰도·검출 상자가 보이는\n실제 카메라 화면', .72, 2.3, 6.9, 3.95, '필수', '단순한 큐브 하나를 두고 카메라 웹 화면의 검출 상자가 보이도록 캡처.')
panel(8.0, 2.3, 4.55, 3.95, '선택하는 점', '검출 상자의 중심\nu = (x1 + x2) / 2\nv = (y1 + y2) / 2\n\n픽셀 = 사진 속 위치\nmm = 실제 작업대 거리', size=19)

# 04
new('03 / 칼리브레이션과 H', '사진의 기준점과 알고 있는 실제 위치를 짝짓는다',
    'H는 사진의 픽셀 좌표를 작업대 평면의 XY 좌표(mm)로 바꾸는 변환값입니다.',
    'main: calib_homography.py:42,72–78 · 초기 두 마커 사용은 사용자 현장 설명',
    '칼리브레이션은 사진의 위치와 실제 위치를 대응시켜 변환을 구하는 보정 작업입니다. ID는 마커 이름이며 실제 mm 좌표 자체가 아닙니다. 실습 원본과 main의 기본 예제는 마커 네 개의 중심을 쓰고 네 개 미만이면 종료합니다. 사용자가 설명한 초기 현장은 ID1,ID2 두 마커입니다. 두 마커의 네 모서리씩을 이용하면 여덟 대응점으로 H를 구성할 수 있습니다. 당시 두 마커 PC 실행 원본은 아직 확보하지 못했으므로 화면의 main 기본 파일이 그대로 그 실행 원본이라고 말하지 않습니다. main의 현재 저장 H는 이후 큐브 일곱 위치 보정 결과입니다. 다른 브랜치의 실제 수치 자료나 재현 코드는 사용하지 않습니다. 시트 가까운 변 100mm는 main의 기본 배치 설정이고 카메라와 종이 사이 거리가 아닙니다.',
    '원본 네 마커와 두 마커 방식의 차이는?', '중심을 하나씩 쓰는 4대응점과, 두 마커의 모서리를 쓰는 8대응점이라는 입력점 구성 차이입니다.')
panel(.72, 2.3, 5.8, 2.65, 'H를 만드는 대응점', '원본 예제: 마커 4개의 중심 4점\n두 마커 구성: ID1·ID2의 모서리 8점\n\n각 점의 픽셀 위치 ↔ 실제 mm 위치', size=19)
codebox(['H, _ = cv2.findHomography(px, wd)'], .74, 5.15, 5.76, 1.22, 'main에서 H를 계산하는 공통 함수', size=15)
placeholder('P05', 'ID1·ID2가 보이는\n마커 보정 화면 또는 배치 사진', 6.9, 2.3, 5.65, 4.07, '필수', '두 마커가 보이는 원본 카메라 화면. 가능하면 베이스축에서 시트 가까운 변까지 자로 표시한 배치 사진도 준비. 재촬영이면 설명용 재현으로 표시.')

# 05
new('04 / H 적용과 높이 보정', '바닥에 있다고 계산한 위치를 물체 자리로 보정한다',
    '검출 상자 중심은 바닥보다 위에 있으므로, 점의 높이를 반영해 XY를 수정합니다.',
    'main: detect_bridge.py pix2floor():54–56 / detect():107–114 · 설명용 옆모습',
    'H는 작업대 평면의 변환입니다. 큐브 중간점 P를 넣으면 그 점을 바닥점으로 가정한 B가 계산됩니다. 실제 큐브 자리 A는 P의 바로 아래에 있으므로 두 위치가 다릅니다. main은 물체 전체 높이 hh의 절반을 선택점 높이로 가정하고, 카메라 높이 CAM[2]를 이용해 B를 A쪽으로 보정합니다. 결과 cx,cy는 물체가 놓인 위치의 추정값입니다. 카메라 높이는 관측 자세와 팔 링크, 장착 위치 가정으로 추정합니다. 높이 보정의 hh/2는 집게 파지 높이를 정하는 값이 아닙니다. 실제 바닥 접점을 정확히 찾는 방식도 가능하지만 검출 네모의 아래 중앙이 실제 접점과 항상 같지 않아 일반 처리에서는 상자 중심을 씁니다.',
    '왜 H 다음에 높이 보정을 하나?', '선택한 영상점은 바닥 위에 있지만 H는 바닥점으로 변환하므로 그 차이를 줄이기 위해서입니다.')
ground=5.55
camera=(1.12,2.8)
point=(4.1,4.55)
bx=camera[0]+(point[0]-camera[0])*(ground-camera[1])/(point[1]-camera[1])
line(.92,ground,7.35,ground,MUTED,1.5)
rect(3.72,3.55,.76,2.0,'E3EBF2',NAVY)
line(*camera,*point,TEAL,2.3)
dashed(*point,bx,ground,TEAL,2)
dashed(point[0],point[1],point[0],ground,GOLD)
dot(*camera,.09,NAVY);dot(*point,.09,TEAL);dot(point[0],ground,.09,GOLD);dot(bx,ground,.09,TEAL)
text(.94,2.35,1.6,.4,'카메라',18,NAVY,True)
text(4.3,4.02,2.9,.5,'P 선택한 중간점',16,TEAL,True)
text(3.25,5.75,1.9,.5,'A 실제 자리',17,GOLD,True)
text(bx-.2,5.75,1.8,.5,'B H 결과',17,TEAL,True)
codebox(['# H: selected pixel -> floor', 'px, py = pix2floor(H, u, v)', '', '# Height correction: B -> A', 'k = (CAM[2]-hh/2) / CAM[2]', 'cx = CAM[0]+(px-CAM[0])*k', 'cy = CAM[1]+(py-CAM[1])*k'], x=7.65,y=2.32,w=4.9,h=3.92,size=13.5,title='main 일반 처리와 같은 계산식')
banner('H + 높이 보정 → 물체의 XY 위치 추정 · 집게의 파지 높이 Z는 별도')

# 06
new('05 / 파지 목표 XYZ', '찾아낸 XY에 집게가 잡을 높이 Z를 정한다',
    '로봇 기준: 앞 +X, 왼쪽 +Y, 위 +Z · 베이스 회전축이 XY 원점',
    'main: sort_l2.py GRASP/grasp_of() · dofbot_kin.py 좌표계 설명',
    'XY는 물체가 작업대 어디에 놓였는지를 나타냅니다. Z는 집게 끝을 어느 높이로 내려 잡을지 정하는 별도 값입니다. main의 square 기본 파지 높이는 15mm이므로 물체 위치가 X,Y이면 목표는 X,Y,15가 됩니다. 코드의 물체 전체 높이 HEIGHT와 파지 높이 GRASP는 역할이 다릅니다. 파지 높이를 다시 절반으로 나누지 않습니다. 둥근 물체나 컵에는 별도 분기가 있으나 발표에서는 대표적인 기본 흐름을 설명합니다.',
    '높이 보정에서의 물체 높이와 파지 높이 Z는 같은 설정인가?', '아니요. 전자는 영상 위치 보정, 후자는 집게 끝이 도달할 목표 높이입니다.')
panel(.72,2.4,5.65,3.75,'XY: 물체가 놓인 자리','detect_bridge의 위치 계산\n\n앞뒤 거리 X\n좌우 거리 Y\n\nH 변환 + 높이 보정',size=20)
panel(6.78,2.4,5.77,3.75,'Z: 집게가 잡을 높이','sort_l2의 파지 설정\n\n큐브 기본 Z = 15mm\n\n최종 목표: (X, Y, 15)\n물체와 상태에 따라 설정',size=20)

# 07
new('06 / 관절각 계산', '목표 XYZ를 로봇의 모터 각도로 바꾼다',
    '역기구학 IK: 집게 끝이 목표에 도달하도록 각 관절의 회전각을 구합니다.',
    'main: dofbot_arm.py plan_xyz() · dofbot_kin.py ik()/q_to_servo()',
    '로봇 모터가 받는 명령은 좌표가 아니라 회전 각도입니다. IK는 X,Y,Z와 집게 기울기를 받아 베이스, 어깨, 팔꿈치, 손목의 각도를 계산합니다. 이를 서보 명령 숫자로 바꾸어 Arm_Lib에 보냅니다. main은 작업영역과 관절 한계를 확인하고, 가능한 IK 해가 있을 때 이동 계획을 반환합니다. 도달할 수 없는 좌표나 낮은 신뢰도 후보는 실행 대상에서 제외합니다. 영상 높이 보정과 별도로 로봇 목표 보정 CORR을 적용하는 것도 plan_xyz 안에 구현되어 있습니다.',
    'H와 IK의 차이는?', 'H는 픽셀에서 실제 위치로, IK는 목표 XYZ에서 모터 각도로 바꿉니다.')
flow([('집게 목표','(X, Y, Z)\n실제 작업대 위치'),('역기구학 IK','베이스·어깨\n팔꿈치·손목 각도'),('서보 구동','범위·도달 여부 확인\nArm_Lib으로 명령')],y=2.45,h=2.55)
codebox(['cand = K.ik(cx, cy, cz, pitch, elbow)', 'servo = K.q_to_servo(cand + [roll])'],.74,5.25,11.85,1.45,'main의 핵심 관절각 계산 발췌',size=16)

# 08
new('07 / 파지 동작', '물체 위에서 접근하고, 내려가 잡은 뒤 들어 올린다',
    '집게를 닫았는지와 함께 물체가 실제로 들렸는지 확인합니다.',
    'main: dofbot_arm.py pick():171–199 · sort_l2.py pick_and_place()',
    'pick은 목표 위로 접근하고 집게를 연 뒤 파지 높이까지 내려갑니다. 가능한 기울기를 찾으면 마지막 하강 구간을 나누어 이동합니다. 물체를 잡고 다시 들어 올립니다. main에는 집게 각도를 읽어 빈손 가능성을 검사하는 로직도 있지만, 사진과 영상에서는 물체가 손가락 사이에 들어갔고 작업대에서 함께 들렸다는 사실이 보이는 것이 중요합니다. 실제 파지 성공 횟수나 전체 성공률은 확인 자료 없이 적지 않습니다.',
    '집게 닫기 명령만으로 파지 성공을 알 수 있나?', '물체가 실제로 물려 작업대에서 들렸는지 확인해야 합니다.')
text(.92,2.3,11.5,.6,'접근  →  집게 열기  →  하강  →  집게 닫기  →  상승',23,TEAL,True,align=PP_ALIGN.CENTER)
placeholder('P07','손가락 사이에 물체가\n정렬된 장면',.74,3.18,5.68,3.05,'필수','파지 직전 또는 접촉 직후, 집게와 물체 높이가 보이게 옆에서 촬영.')
placeholder('P08','물체가 집게에 물려\n작업대에서 들린 장면',6.83,3.18,5.7,3.05,'필수','물체 밑면과 작업대 사이 간격이 보이게 촬영.')

# 09
new('08 / 정상·불량 분류', '정상은 오른쪽, 불량은 왼쪽 목적지에 내려놓는다',
    '물체 하나를 옮긴 뒤 관측 자세로 돌아와 다음 물체를 다시 인식합니다.',
    'main: sort_l2.py side_of()/DROP/pick_and_place()/main()',
    '모델이 defective라고 판정한 물체만 left로 보내고 나머지 정상 품목은 right로 보냅니다. 방향은 로봇 기준입니다. main은 목적지 슬롯을 골라 운반 높이로 이동한 다음 내려놓기 높이로 내려가 집게를 엽니다. 이후 관측 자세로 복귀하고 결과를 기록하며 다음 새 검출로 반복합니다. 영상에서 물체가 실제 목적지에 안착했는지까지 보여주면 한 사이클이 설명됩니다.',
    '한 물체 처리의 마지막 단계는?', '정상·불량 목적지에 내려놓고 관측 자세로 복귀하는 것입니다.')
codebox(['def side_of(cls):', '    return ("left" if cls == "defective"', '            else "right")', '', '# Select destination, move, then release', 'arm.gripper(arm.GRIP_OPEN)'],x=.72,y=2.3,w=6.1,h=3.95,size=14.5,title='main 분류 규칙 · 중간 운반 이동 생략')
placeholder('P09','로봇 기준 왼쪽·오른쪽\n분류 위치가 보이는 사진',7.2,2.3,5.35,3.95,'필수','로봇과 목적지를 함께 촬영. 왼쪽 불량, 오른쪽 정상 표지를 함께 표시.')

# 10
new('09 / 실제 데모', '영상 삽입 필요: 인식 → 파지 → 정상·불량 분류',
    '실제 로봇 동작과 카메라 검출 결과를 함께 보여줍니다.',
    '실제 데모 영상 삽입 예정 · 현재는 영상이 들어갈 자리입니다.',
    '이 장에는 실제 촬영한 영상이 들어가야 합니다. 정상 한 개와 불량 한 개에 대해 검출, 접근, 파지, 들림, 올바른 목적지 안착이 보이면 좋습니다. 카메라 웹 화면과 로봇 전체 장면을 나란히 보여주거나 화면 속 화면으로 편집할 수 있습니다. 짧은 발표용 편집본과 함께 원본 연속 영상도 보관합니다. 이 발표 자료에는 아직 실제 영상이 삽입되어 있지 않습니다.',
    '영상에서 반드시 보여줄 핵심 장면은?', '무엇을 인식했는지, 물체가 실제로 들렸는지, 맞는 목적지에 내려놓았는지입니다.')
placeholder('V01','여기에 라이브 데모 영상 삽입\n인식 → 이동 → 파지 → 정상·불량 분류',.85,2.3,11.65,3.95,'필수','가로 16:9, 정상·불량 각각 한 사이클이 보이는 45~90초 편집본 권장. 원본 연속 영상도 보관.')

assert len(prs.slides)==10
deck=OUT/'DOFBOT_presentation_10slides.pptx'
prs.core_properties.title='DOFBOT 핵심 발표: 인식부터 정상·불량 분류까지'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='10-slide main implementation presentation'
prs.save(deck)
visible=[]
for s,p in zip(prs.slides,pages):
    p['visible_text']=[sh.text for sh in s.shapes if sh.has_text_frame]
    visible.extend(p['visible_text'])
    for sh in s.shapes:
        assert sh.left>=-100 and sh.top>=-100
        assert sh.left+sh.width<=prs.slide_width+100 and sh.top+sh.height<=prs.slide_height+100
    assert s.notes_slide.notes_text_frame.text.strip()
for bad in ['Hyeseong','grasp_integration','v3-live-sort','1.18mm','채점표','배점표']:
    assert bad not in '\n'.join(visible)
with zipfile.ZipFile(deck) as archive:
    assert archive.testzip() is None
    assert not any(p.startswith('ppt/media/') for p in archive.namelist())
Presentation(deck)
shutil.copy2(deck,ROOT/deck.name)
grouped={}
for item in media:
    grouped.setdefault(item['id'],{'id':item['id'],'slides':[],'description':item['description'],'details':item['details']})['slides'].append(item['slide'])
media_list=list(grouped.values())
request_lines=['10장 발표본의 촬영 목록','P번호를 PPT의 빈 사진 영역과 맞춰 넣으세요. 사진 6종과 영상 1종입니다.','']
for item in media_list:
    request_lines += [f"{item['id']} / 슬라이드 {', '.join(map(str,item['slides']))}",item['description'],item['details'],'']
(OUT/'사진_영상_촬영목록.txt').write_text('\n'.join(request_lines),encoding='utf-8')
(OUT/'사진_영상_촬영목록.json').write_text(json.dumps(media_list,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'발표자_설명.txt').write_text('\n\n'.join(f"{p['slide']:02}. {p['title']}\n\n{p['notes']}\n\n근거: {p['source']}" for p in pages),encoding='utf-8')
(OUT/'공부노트_단계별.txt').write_text('10장 발표본 공부노트\n\n'+'\n\n'.join(f"{p['slide']:02}. {p['title']}\n\n{p['notes']}\n\n질문: {p['question']}\n답: {p['answer']}\n\n코드: {p['source']}" for p in pages),encoding='utf-8')
(OUT/'사용안내.txt').write_text('최신 발표 파일: DOFBOT_presentation_10slides.pptx\n총 10장입니다. 부록은 없습니다.\n같은 이름의 PDF는 실제 PowerPoint에서 내보낸 미리보기입니다.\n사진_영상_촬영목록.txt에 맞춰 사진 6종과 영상 1종을 준비하세요.\n10장은 실제 데모 영상이 들어갈 자리입니다.\n발표자_설명.txt와 공부노트_단계별.txt도 이 10장과 순서가 같습니다.\nmain 881ec17 구현을 기준으로 하며 초기 두 마커 사용은 사용자 설명으로 출처를 구분합니다.\n다른 이름의 PPT들은 이전 버전입니다.\n',encoding='utf-8')
(OUT/'slide_content_10slides.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
manifest={'source_branch':'main','source_commit':COMMIT,'files':[{'path':p,'git_blob_sha':h} for p,h in EXPECTED.items()],
          'scope':{'non_main_experimental_data_used':False,'user_account':'Initial ID1/ID2 use; original PC script not recovered','current_main_H':'seven cube target/foot pairs','replay_code_presented_as_original':False}}
(OUT/'source_manifest_10slides.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
validation={'slides':10,'appendices':0,'main_commit':COMMIT,'source_hashes_verified':12,'zip_integrity':'passed','python_pptx_reopen':'passed','notes_present':True,
            'demo_placeholder_slide':10,'photo_ids':[x for x in grouped if x.startswith('P')],'embedded_video':False,'embedded_photos':0,'text_fit_adjustments':fits,'powerpoint_render':'pending','sha256':hashlib.sha256(deck.read_bytes()).hexdigest()}
(OUT/'validation_10slides.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'deck':str(deck),'slides':10,'bytes':deck.stat().st_size,'media':list(grouped)},ensure_ascii=True),flush=True)
