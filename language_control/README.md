# 자연어 명령 연결: 먼저 계획을 확인하기

이 폴더는 13주차 강의 39~49, 66쪽의 첫 연결을 준비한 코드입니다.
현재 단계는 **문장 → JSON 계획 → 검증 → 화면 출력**입니다.
실제 언어 모델 연결, 카메라 실시간 장면 연결, 로봇 실행은 각각 별도 확인이 필요합니다.
팔을 움직이는 실행기는 이 폴더에 없습니다. H 보정이 아직 끝나지 않은 상태에서도 개발할 수 있습니다.

## LLM과 VLM

- LLM: 문장과 검출 목록을 읽고 어느 물체를 어디로 옮길지 고릅니다.
- VLM: 사진도 함께 읽습니다. 이후 불량 검사와 파지 확인에 사용할 수 있습니다.
- YOLO: 기존 Jetson에서 물체 종류와 픽셀 상자를 검출합니다.
- H와 제어 코드: 나중에 실제 XY 계산, 높이 보정, IK, 파지·배치를 담당합니다.

예를 들어 검출 목록에서 `id=1, name=ball`이면 `공을 오른쪽에`라는 명령을 다음 계획으로 바꿉니다.

```json
{"status":"ok","steps":[{"object_id":1,"box":"right"}],"message":"탁구공을 로봇 오른쪽으로 옮기는 계획입니다."}
```

여기서 ID 1은 예시 장면의 번호입니다. 클래스 번호가 아니고, 다른 프레임에서도 같은 물체라는 뜻도 아닙니다.
모델은 좌표나 관절각을 만들지 않습니다. 왼쪽·오른쪽은 로봇이 보는 방향 기준입니다.

## 지금 설치 없이 확인할 수 있는 것

작업 폴더 `C:\Users\SAMSUNG\OneDrive\Desktop\codex`에서 실행합니다.
아래는 사람이 미리 적은 응답을 재생하는 **프로그램 배선 확인**입니다. AI가 해석한 결과가 아닙니다.

```powershell
.\.pdf-tools\python311\python.exe language_control\run_command.py --command "공을 오른쪽에" --response-file language_control\examples\ball_right_fixture.json
```

출력의 `backend`는 `fixture_not_model`, `hardware_execution`은 `false`여야 합니다.
여기에 다른 명령을 넣어도 응답 파일은 자동으로 바뀌지 않습니다. 자연어 이해 시험은 실제 모델을 연결한 뒤 합니다.

## 실제 모델을 연결할 때

강의 예시는 노트북에서 Ollama와 `gemma3:4b`를 실행하고, Jetson은 검출·제어를 담당하는 구성입니다.
현재 확인한 노트북 메모리는 약 8GB, 여유 메모리는 약 1.4GB이고, Ollama 실행 파일과 서버는 확인되지 않았습니다.
따라서 이 작업에서 Ollama나 수 GB의 모델을 자동 설치하지 않았습니다.
사용할 PC/모델 또는 API 서비스를 정한 후 실제 응답과 지연을 측정해야 합니다.

Ollama와 모델이 준비된 경우 다음을 실행합니다. 다른 PC에서 돌리면 `--url http://그PC주소:11434`로 바꿉니다.

```powershell
.\.pdf-tools\python311\python.exe language_control\run_command.py --command "공을 오른쪽에" --model gemma3:4b
```

이미지를 읽는 모델이면 `--image 같은장면.jpg`를 추가할 수 있습니다. 검출 JSON과 사진은 같은 촬영 프레임이어야 합니다.
현재 예시 장면과 임의의 사진을 섞어 실제 장면 검사 결과처럼 사용하면 안 됩니다.
모델 다운로드나 API 과금은 이 명령이 대신 수행하지 않습니다. API 키는 코드/저장소에 넣지 않습니다.

## 파일별 역할

| 파일 | 역할 |
|---|---|
| `scene.py` | 현재 main의 YOLO 검출 JSON 또는 예시 장면을 읽고 이번 장면 전용 ID를 붙임 |
| `system_prompt.txt` | 한국어 품목 이름, 가능한 작업, 되묻기·거부 기준 |
| `plan_schema.json` | 모델의 JSON 출력 형식 |
| `planner.py` | Ollama HTTP 호출, JSON 해석, 오류 시 한 번만 수정 요청 |
| `validator.py` | 없는 ID, 중복 선택, 미설정 목적지, 좌표·코드 출력 등을 거부 |
| `run_command.py` | 결과와 지연·오류를 출력하고 `logs/calls.jsonl`에 기록 |
| `examples/l3_commands.json` | 실제 모델 연결 후 시험할 명령 10개와 사람이 적은 정답 |

Ollama REST의 `format`에 JSON schema를 전달하고, 이미지가 있을 때 `images`에 base64로 넣습니다.
구현 근거는 [공식 Chat API](https://docs.ollama.com/api/chat),
[구조화 출력](https://docs.ollama.com/capabilities/structured-outputs),
[Vision API](https://docs.ollama.com/capabilities/vision)입니다.

## 기존 비전·제어와 연결하는 순서

1. 실제 모델로 명령 10개를 실행합니다. 정답과 비교하고 지연·실패 사례를 기록합니다.
2. Jetson의 `/dev/shm/yolo_dets.json`을 **그대로 복사한 스냅샷 파일**을 `--scene`에 넣어 검출 ID 선택을 확인합니다.
   현재 형식은 `{"t":...,"w":640,"h":480,"dets":[[x1,y1,x2,y2,score,"ball"],...]}`입니다.
   `scene.py`는 H를 읽거나 픽셀을 로봇 XY로 바꾸지 않습니다.
3. 새 시트에서 H를 계산·검증하고 최종 관측 자세를 고정합니다.
4. 매 단계 재관측·동일 물체 재연결·IK·서보·속도 검사 후 기존 `sort_l2.py`의 동작에 연결합니다.
   기존 `sort_l2.py`는 목적지를 클래스에서 고르므로, 언어 계획의 목적지를 받도록 별도 수정·검증해야 합니다.
   현재 폴더는 이 실행 연결을 아직 구현하지 않았습니다.
5. 이후 L4 개수·순서 조건, L5 사진 기반 파지/불량 확인과 제한된 재시도를 추가합니다.

main 기준은 `881ec1725b4f5d4f53b45669864c79cbea9ce9f1`입니다.
main에 실제 설정된 배치 영역은 `left`와 `right`입니다. `center`는 스키마 이름만 있고 기본 장면에서는 비활성입니다.
가운데 좌표를 임의로 만들지 않습니다. 기존 GRASP 값은 이미 잡을 높이이므로 다시 절반으로 나누지 않습니다.
새 모듈은 Hyeseong의 준비 작업이며, 완료된 main 실험으로 발표에 넣을 근거가 아닙니다.

## 검증의 범위

검증 통과는 형식과 장면 참조가 맞다는 뜻입니다. 명령 뜻을 정확히 이해했는지, 실제 잡을 수 있는지까지 증명하지 않습니다.
없는 ID·중복·불법 필드는 프로그램이 막고, 명령 의미는 시험 명령의 정답과 비교하며, 물리 동작은 별도로 확인합니다.

```powershell
.\.pdf-tools\python311\python.exe -m unittest discover -s language_control -p "test_*.py" -v
```

이 테스트는 모의 HTTP 응답과 예시 장면을 사용합니다. 실제 모델 성능 측정값은 아닙니다.
