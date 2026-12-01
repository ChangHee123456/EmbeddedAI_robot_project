"""L2 rubric-focused deck, reusing verified main source slides and layout only."""
from pathlib import Path
import re
main_script=Path(__file__).with_name('build_dofbot_main_100mm.py')
source=main_script.read_text(encoding='utf-8')
prefix=source.split('# 01\n',1)[0]
exec(compile(prefix,str(main_script),'exec'),globals())
import csv
rubric=json.loads((OUT/'L2_rubric_reference.json').read_text(encoding='utf-8'))
assert sum(stage['points'] for stage in rubric['stages'])==120
body=source.split('\ndeck=OUT/',1)[0]
parts=re.split(r'(?m)^# (\d{2})\n',body)
blocks={int(parts[i]):parts[i+1] for i in range(1,len(parts),2)}
def reuse(number):exec(compile(blocks[number],str(main_script)+':slide'+str(number),'exec'),globals())
def code_explanation(value,explanations,label):
    code(value,.7,2.16,6.4,3.95,17,label)
    card(7.43,2.16,5.15,3.95,'이 코드가 하는 일',explanations,body_size=20)

# 01
slide('L2 고정규칙 분류 기술 발표','DOFBOT: 인식 → 이동 → 파지 → 분류','메인 구현 기준 · 시트 가까운 변 100mm · 마커 2개 모서리 8점',
 'main 881ec17 · 사용자 제공 L2 과제 채점 기준 · 총 120점',
 '이번 발표는 제공한 L2 과제 기준에 맞춰 인식, 로봇팔 이동, 파지, 분류의 네 단계를 보여줍니다. 인식 학습의 긴 배경보다 실제로 어떤 입력을 받아 어떤 계산을 하고 어떻게 잡아 분류하는지에 비중을 두었습니다. 코드와 최신 모델 수치는 main을 기준으로 했고, 시트는 베이스 회전축에서 가까운 변까지 100mm, 초기 보정은 마커 두 개 모서리 여덟 점이라는 실제 조건을 유지했습니다. 마지막에는 열두 개 시험 결과를 기록할 양식과 라이브 데모 영상 자리가 있습니다.')
text(.75,2.35,6.0,2.4,'인식 20점 · 이동 30점\n파지 40점 · 분류 30점\n\n12개 시험으로 단계별 결과 확인',25,NAVY,True)
text(.77,5.17,5.8,.72,'기술 블록도 + 핵심 코드 + 실제 데모',20,TEAL,True)
text(.77,6.15,5.8,.35,'팀명 / 발표자: __________________',15,MUTED)
photo(Path('artifacts/v3-sort-preflight-20261122.jpg'),7.05,2.17,5.45,4.1)

# 02
slide('과제와 채점 기준','네 단계의 성공과 총 12개 분류 결과를 보여준다','정상 제품은 로봇 오른쪽, 결함 제품은 로봇 왼쪽으로 이동합니다.',
 '사용자 제공 과제 화면: 인식 20 · 이동 30 · 파지 40 · 분류 30 = 120점',
 '공식 배점은 인식 20점, 로봇팔 이동 30점, 파지 40점, 분류 30점입니다. 과제는 정상 여섯 종류와 결함을 포함해 총 열두 개를 시험하고 단계별 성공 여부와 최종 분류 성공 개수를 제시하도록 되어 있습니다. 기술 블록도와 핵심 코드 설명도 요구됩니다. 화면에는 세부 점수 환산식까지 제시되어 있지 않으므로 임의 계산 점수를 넣지 않았습니다. 뒤의 시험표는 결과를 정직하게 기록할 양식이며 아직 시험하지 않은 것은 미기록으로 남깁니다.')
table(['단계','배점','발표에서 보여줄 증거'],[
('인식','20점','품목·불량 레이블과 상자 검출'),
('로봇팔 이동','30점','좌표 보정 → IK → 목표 접근'),
('파지','40점','물체를 실제로 잡고 들어 올리는 장면'),
('분류','30점','정상 우측 / 결함 좌측에 놓은 결과')],h=3.6,widths=[2.4,1.5,8.1],size=20)
callout('필수 발표 항목: 기술 블록도 · 핵심 코드 설명 · 12개 시험의 단계별 결과')

# 03
slide('기술 블록도','카메라 입력에서 분류 위치까지 코드로 연결했다','각 블록의 입력·출력을 나누어 실패가 생긴 단계를 찾을 수 있습니다.',
 'main: detect_bridge.py · dofbot_kin.py · dofbot_arm.py · sort_l2.py · APPLY_LATEST.md',
 '기술 블록도입니다. 카메라 서버는 TensorRT 엔진으로 물체 상자와 레이블을 검출해 공유 JSON에 씁니다. detect_bridge가 이를 읽어 H와 높이 보정으로 로봇 기준 x,y를 계산합니다. dofbot_kin과 dofbot_arm은 목표 x,y,z의 관절각과 움직임을 처리합니다. sort_l2는 물체별 파지, 빈손 판정, 목적지 선택과 기록을 관리합니다. 처리 후 관측 자세로 복귀하고 새 검출 결과를 읽는 반복 구조입니다. 현장 서버의 검출 내보내기 기능을 보존하는 것이 연결의 전제입니다.')
items=[('① 인식 · 20점','USB 카메라 → YOLO11n v3\n출력: 상자·점수·레이블'),('② 좌표·이동 · 30점','JSON → H·높이 보정 → IK\n출력: 목표 서보 각도'),('③ 파지 · 40점','접근 → 하강 → 닫기 → 상승\n출력: 파지 상태·실패 이유'),('④ 분류 · 30점','defective? → 좌 / 우 선택\n내려놓기 → 로그 → 재관측')]
for i,(a,b) in enumerate(items):
    x=.75+(i%2)*6.15;y=2.15+(i//2)*2.0
    card(x,y,5.75,1.82,a,b,body_size=17.5)
    if i%2==0:arrow(x+5.83,y+.69,.2,.25)
line(9.78,3.97,9.78,4.06,TEAL,1.5)
line(9.78,4.06,3.63,4.06,TEAL,1.5)
line(3.63,4.06,3.63,4.15,TEAL,1.5)
callout('실제 파일: 카메라 서버 → detect_bridge → dofbot_kin / dofbot_arm → sort_l2',y=6.35)

# 04: main's latest metrics; training history intentionally condensed.
reuse(8)

# 05
reuse(10)

# 06–11: movement and coordinates.
reuse(11)
reuse(12)
reuse(13)
reuse(14)
reuse(15)
reuse(16)

# 12
slide('이동 핵심 코드','목표 각도까지의 변화량으로 이동 시간을 정했다','기본 이동은 각도 차이가 클수록 더 긴 시간을 줍니다.',
 'main: dofbot_arm.py _send(), MAX_SPEED · Arm_Lib 호출',
 '좌표에서 관절각을 구한 뒤에는 그 각도로 어떻게 움직일지도 정해야 합니다. main의 기본 구동은 현재와 목표의 관절 차이 중 가장 큰 값을 보고 이동 시간을 정합니다. MAX_SPEED 기본값은 초당 30도이며 최소 시간은 500ms입니다. 계산한 각도 여섯 개와 시간을 Arm_Lib로 보냅니다. 다만 수직·수평 보간에서는 구간 시간을 직접 지정하는 경우가 있으므로 모든 경로에서 같은 속도 상한이 엄격하게 적용된다고 표현하지 않았습니다. 관절 범위 검사는 별도 단계로 적용됩니다.')
code_explanation('dmax = max(abs(a-b) for a, b\n           in zip(s6[:5], _last[:5]))\nt_ms = int(t_ms or max(\n    500, dmax / MAX_SPEED * 1000))\n\n# Send s6 and t_ms via Arm_Lib',
 '현재 각도와 목표 각도의 차이 계산\n가장 많이 움직일 축을 기준으로 함\n\n변화가 크면 시간을 늘림\n각도와 시간을 모터에 전달',
 '_send() 핵심 계산 발췌 · 마지막 주석은 SDK 전송 설명')

# 13–15: grasp settings, orientation and motion.
reuse(17)
reuse(18)
reuse(19)

# 16
slide('파지 핵심 코드 · 40점','집게 각도로 빈손을 확인하고 실제 들림을 검증한다','각도 판정과 실제로 물체가 들린 장면을 함께 보여줘야 합니다.',
 'main: sort_l2.py pick_and_place(), EMPTY_MARGIN · dofbot_arm.py read_servos()',
 '집게를 닫은 다음 현재 각도를 읽습니다. 물체가 없으면 닫기 목표 근처까지 돌아가기 때문에 빈손으로 판단하고 집게를 엽니다. 컵은 별도 예외가 있어 같은 기준으로 단순 판정하지 않습니다. 각도는 물체가 집게에 걸렸는지 간접적으로 보는 값일 뿐 실제로 물체가 들렸는지나 운반 중 떨어지지 않았는지는 보장하지 않습니다. 이번 채점용 시험에서는 실제 들림을 영상으로 확인하는 항목을 별도로 두었습니다. 그 확인 기준은 우리 팀의 기록 기준이며 교수님이 추가로 지정한 세부 규칙처럼 표현하지 않습니다.')
code_explanation('g = arm.read_servos()[5]\nmargin = EMPTY_MARGIN_CLS.get(\n    o["cls"], EMPTY_MARGIN)\nif g is not None and g >= grip-margin:\n    arm.gripper(arm.GRIP_OPEN)\n    return False, "empty grasp"',
 '집게의 실제 각도를 읽음\n거의 끝까지 닫혔으면 빈손 판정\n실패 시 집게를 열고 기록\n\n영상에서 물체가 실제로\n들리는지도 확인',
 'pick_and_place() 발췌 · 표시 문구만 영어로 옮김')

# 17
reuse(20)

# 18
slide('분류 핵심 코드 · 30점','목적지 좌표를 정하고 시도 결과를 로그에 남겼다','정상은 y가 음수인 오른쪽, 불량은 y가 양수인 왼쪽입니다.',
 'main: sort_l2.py DROP, pick_and_place(), log() · 로그 형식 time/cls/score/x/y/side/result/note',
 '분류 함수가 선택한 방향을 실제 좌표로 연결합니다. main의 첫 목적지는 오른쪽 45,-215mm, 왼쪽 45,215mm이고 방향별 여러 슬롯이 있습니다. 성공 기록이 있으면 다음 슬롯을 사용합니다. 실행 결과는 시간, 품목, 점수, 좌표, 목적지, 성공 여부, 메모를 CSV로 남깁니다. 이 실행 로그만으로 열두 개 시험의 실제 안착까지 모두 증명되는 것은 아니므로, 물체별 시험 ID와 영상 확인을 함께 기록하는 양식을 추가했습니다. 재시작 시 슬롯 카운터가 초기화되는 점도 확인이 필요합니다.')
code_explanation('side = side_of(o["cls"])\ndx, dy = DROP[side][slot]\n\n# Record class, target and outcome\nlog([t, cls, score, x, y,\n     side, result, note])',
 '레이블로 좌·우 목적지 선택\n목적지의 실제 좌표를 선택\n\n품목·위치·목적지·결과 기록\n실제 안착 여부는 영상으로 확인',
 '분류·로그 핵심을 읽기 쉽게 축약 / 원본은 슬롯 나머지 연산 사용')

# 19 / 20: explicit test sheets, not invented results.
normal=[('01','AA 건전지','AA'),('02','탁구공','ball'),('03','비타500','bita500'),('04','종이컵','cup'),('05','지우개','eraser'),('06','노랑 큐브','square')]
for defective in [False,True]:
    number='07–12' if defective else '01–06'
    title='12개 시험표 ② · 불량 시료 6개를 확정하고 기록한다' if defective else '12개 시험표 ① · 정상 6종을 한 개씩 확인한다'
    subtitle='불량 세부 구성은 미확정입니다. 아래는 시험 자리이며 실제 결과가 아닙니다.' if defective else '정상품 목적지는 로봇 오른쪽입니다. 실제 시험 후 단계별로 채웁니다.'
    slide('12개 시험 · '+number,title,subtitle,
      '사용자 과제 화면: 6종+결함 총 12개 시험 · main control_guide.md §3 · object_dimensions.md',
      ('총 열두 개 시험을 준비하기 위해 정상 여섯 품목과 불량 여섯 시료의 자리를 나눠 기록합니다. 화면에는 구체적인 불량 여섯 개 구성이 제시되어 있지 않고 메인의 시험 구성 표도 비어 있으므로, 불량 시료 이름은 임의로 정하지 않았습니다. 현장에서 시료 구성을 확정한 뒤 각 행의 이름과 정답을 적고 시험해야 합니다. 미기록은 실패가 아니라 아직 결과를 입력하지 않았다는 뜻입니다. 정상 여섯 개와 불량 여섯 개로 나눈 것은 준비 양식이며 확정된 시험 구성으로 주장하지 않습니다.' if defective else
       '정상 여섯 품목을 각각 한 행으로 준비했습니다. 인식은 올바른 품목 레이블인지, 이동은 목표에 접근했는지, 파지는 물체가 실제로 들렸는지, 분류는 오른쪽 목적지에 놓였는지를 확인해 기록합니다. 이는 팀의 결과 기록 항목이며 공식 세부 채점 환산식이 아닙니다. 아직 동일한 열두 시료를 대상으로 한 최종 결과가 없으므로 모든 행을 미기록으로 남겼습니다. 기존 단발 실행을 이 열두 개 시험에 억지로 대응시키지 않습니다.'))
    rows=[]
    if defective:
        for i in range(7,13):rows.append([f'{i:02}','불량 시료 '+str(i-6)+' · 미확정','왼쪽','미기록','미기록','미기록','미기록'])
    else:
        for ident,name,cls in normal:rows.append([ident,name,'오른쪽','미기록','미기록','미기록','미기록'])
    table(['ID','물체','목적지','인식','이동','파지','분류'],rows,h=3.9,widths=[.65,3.15,1.4,1.7,1.7,1.7,1.7],size=16)
    callout('미기록은 실패 0건이라는 뜻이 아닙니다. 시험 후 성공 / 실패 / 미시도와 이유를 입력합니다.',y=6.35,color=GOLD)

# 21
slide('12개 시험 결과 집계','단계별 성공 수와 최종 분류 성공 수를 따로 집계한다','결과는 실제로 같은 12개 시료를 시험한 뒤 채웁니다.',
 '사용자 과제 화면: 단계별 성공 유무, 12개 중 분류 성공 개수에 비례',
 '결과 집계에서는 인식, 이동, 파지, 분류 각각 열두 개 중 몇 개가 성공했는지를 적습니다. 파지는 집게 각도뿐 아니라 실제 들림, 분류는 정해진 쪽에 내려놓은 것을 영상으로 확인하는 팀의 기록 기준을 사용합니다. 현재 이 동일한 열두 시료에 대한 최종 시험 결과는 없으므로 빈칸으로 두었습니다. 이전의 다섯 번 시도와 세 번 완료 로그 등을 이 시험의 점수나 성공률로 전환하지 않았습니다. 공식 배점은 표시하되 세부 점수 환산식이 없으므로 예상 총점도 만들지 않았습니다.')
table(['단계','공식 배점','같은 12개에서 성공한 개수','확인 자료'],[
('인식','20점','____ / 12','레이블·검출 화면'),('이동','30점','____ / 12','목표 접근 영상·좌표 로그'),
('파지','40점','____ / 12','물체가 실제로 들린 영상'),('분류','30점','____ / 12','올바른 목적지에 놓인 영상')],h=3.5,widths=[1.6,1.6,4.3,4.5],size=19)
callout('최종 분류 성공: ____ / 12개 · 실패 이유와 미시도도 함께 보고합니다.',color=GOLD)

# 22
slide('실패 원인과 대응','어느 단계에서 실패했는지 나누어 기록한다','오검출·접근 오차·빈손·잘못된 목적지는 서로 다른 문제입니다.',
 'main: detect_bridge.py · dofbot_arm.py · sort_l2.py · vision_2nd_model_validation.md',
 '인식 단계에서는 잘린 병이나 실제와 다른 배경이 원인이 될 수 있습니다. 이동 단계에서는 관측 자세나 시트 배치가 보정 때와 다른지, 물체 높이가 맞는지 확인합니다. 파지 단계에서는 위치, 폭, 높이, 닫는 정도와 물체가 밀리는지를 봅니다. 분류 단계에서는 좌우 규칙, 목적지 좌표, 운반 중 낙하, 최종 안착을 확인합니다. 코드를 임의로 바꾸기보다 시험 ID와 실패 지점을 함께 남기면 다음 실험에서 무엇을 수정할지 분명해집니다.')
table(['단계','확인할 실패 모습','기록할 내용'],[
('인식','이름 오류·누락·잘림','정답 / 검출 레이블·화면'),('이동','옆으로 빗나감·IK 거부','관측 자세·목표 좌표·이유'),
('파지','빈손·밀림·들다가 놓침','집게각·물체 높이·들림 영상'),('분류','방향 오류·낙하·안착 실패','정답 목적지·실제 목적지')],h=3.7,widths=[1.4,4.7,5.9],size=19)

# 23: preserve demo page number from the previous main deck.
reuse(23)

# 24
slide('발표 전 확인','블록도·핵심 코드·12개 시험·영상을 준비한다','100mm 배치와 두 마커 조건을 실제 촬영 장면에서도 확인합니다.',
 '사용자 과제 채점 화면 · main 구현 · 팀 발표 준비 항목',
 '발표 전에는 기술 블록도와 각 핵심 코드가 네 채점 단계 중 어디에 해당하는지 설명할 수 있어야 합니다. 실제 시트의 가까운 변이 베이스 회전축에서 100mm인 것, 초기 두 마커의 모서리를 사용한 것과 후속 보정값의 출처도 구분합니다. 정상 여섯 종류와 불량 시료의 구성을 확정하고 동일한 열두 개를 시험해 결과를 입력합니다. 마지막으로 실제 영상을 삽입하고 발표용 PC에서 재생되는지 확인합니다. 과제 화면의 요구와 아직 미확인인 결과를 혼동하지 않습니다.')
three([('구현 설명','기술 블록도 3페이지\n인식·이동·파지·분류\n핵심 코드의 입력·출력 설명'),('실험 결과','12개 시료 구성을 확정\n19~20페이지 시험표 입력\n21페이지 성공 수 집계\n실패 이유도 함께 기록'),('데모 영상','23페이지 MP4 삽입\n검출·들림·안착이 보이게 촬영\n정상 우측 / 결함 좌측 확인\n발표 PC에서 재생 확인')])

# 25
reuse(25)

deck=OUT/'DOFBOT_L2_main_100mm_2markers.pptx'
prs.core_properties.title='L2 고정규칙 분류 기술 발표: 인식·이동·파지·분류'
prs.core_properties.author='EmbeddedAI_robot_project'
prs.core_properties.subject='L2 rubric 20/30/40/30; main 881ec17; 100mm; two markers'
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
(OUT/'slide_content_L2.json').write_text(json.dumps(pages,ensure_ascii=False,indent=2),encoding='utf-8')
columns=['ID','물체','정상_불량','정답_클래스','정답_목적지','인식','이동','파지_실제들림','분류_최종안착','실패이유','영상파일_구간']
with (OUT/'L2_12개_시험기록표.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f);writer.writerow(columns)
    for ident,name,cls in normal:writer.writerow([ident,name,'정상',cls,'오른쪽']+['미기록']*4+['',''])
    for i in range(7,13):writer.writerow([f'{i:02}',f'불량 시료 {i-6} · 미확정','불량','defective','왼쪽']+['미기록']*4+['',''])
(OUT/'validation_L2.json').write_text(json.dumps({'slides':25,'demo_placeholder_slide':23,'source_main':manifest['source_commit'],'rubric_points':[20,30,40,30],'total_points':120,'test_rows':12,'defective_specimens_finalized':False,'fabricated_results':False,'initial_sheet_near_edge_mm':100,'initial_marker_ids':[1,2],'initial_corner_count':8,'zip_integrity':'passed','reopen_with_python_pptx':'passed','notes_present':True,'outside_slide':False,'embedded_video':False,'sha256':hashlib.sha256(deck.read_bytes()).hexdigest()},ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'사용안내.txt').write_text('''최신 파일: DOFBOT_L2_main_100mm_2markers.pptx (25장)

사용자 제공 L2 채점 화면을 반영한 발표 자료입니다.
- 인식 20점 / 로봇팔 이동 30점 / 파지 40점 / 분류 30점, 합계 120점.
- 3페이지: 요구된 기술 블록도.
- 인식·이동·파지·분류 핵심 코드를 실제 main 기반으로 설명.
- 베이스 회전축에서 시트 가까운 변까지 100mm, 초기 마커 ID 1·2의 모서리 8점.
- 초기 100mm 보정과 main에 저장된 후속 큐브 7개 위치 보정은 구분.
- 강의 순서나 학습 과정 전체를 반복하는 대신 L2 실제 구현 중심으로 조정.

12개 시험
- 19페이지: 정상 6종 시험표.
- 20페이지: 불량 6개 자리. 실제 불량 시료의 세부 구성은 팀 확정이 필요합니다.
- 정상6+불량6은 준비 양식이며 확정된 실제 시험 구성으로 주장하지 않습니다.
- 21페이지: 인식·이동·파지·분류 성공 수와 최종 분류 성공 수를 입력.
- L2_12개_시험기록표.csv: Excel에서 입력할 수 있는 12행 기록 양식.
- 미기록은 실패나 0개 성공이라는 뜻이 아닙니다. 실제 시험 전에는 비워 두세요.
- 기존 단발 실행을 동일한 12개 시험의 결과로 바꾸거나 점수·성공률을 지어내지 않았습니다.
- 공식 배점만 표시하고 제시되지 않은 세부 환산식은 만들지 않았습니다.

데모 영상
- 23페이지에 실제 MP4를 삽입해야 합니다. 현재 영상은 없습니다.
- 검출 화면뿐 아니라 실제 접근·들림·운반·최종 안착을 볼 수 있는 영상 권장.

보조 파일과 검수
- 발표자_설명.txt: 새 발표 흐름과 페이지 번호에 맞춘 상세 설명.
- DOFBOT_L2_main_100mm_2markers_preview.pdf: 글꼴 기반 PNG를 묶은 근사 PDF 미리보기.
- 전체_슬라이드_미리보기_L2.jpg: 전체 배치 확인용.
- PDF와 PNG는 실제 Office 렌더링이 아닙니다. 발표 PC에서 최종 글꼴·영상 재생 확인 필요.
- PPTX 재열기·ZIP·슬라이드 수·메모·도형 경계를 검사합니다.
- 소스·텍스트·빈 시험표는 Hyeseong에 커밋하고 사진을 포함한 PPT/PDF는 로컬에 저장합니다.

재생성
python artifacts/build_dofbot_l2_rubric.py
python artifacts/preview_dofbot_presentation.py DOFBOT_L2_main_100mm_2markers.pptx
python artifacts/export_dofbot_easy_preview_pdf.py L2
''',encoding='utf-8')
print(json.dumps({'pptx':str(deck),'slides':25,'rubric':[20,30,40,30],'demo_slide':23,'test_rows':12,'bytes':deck.stat().st_size},ensure_ascii=False),flush=True)
