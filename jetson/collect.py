#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
2차 학습 데이터 수집 (Jetson, stream_cap.py 서버가 떠 있어야 함)
사용: python3 collect.py single | extra | multi | desk | test   [--start N]
- 폰 화면 안내 문구에 "무엇을 놓을지"가 나오고, [촬영 시작]을 누르면 팔이 9자세를 순회
- single/multi/desk: 순회하는 동안 연속 저장(stream_cap /rec), 끝나면 저장 멈춤 -> 그 사이에 물건 교체
- test: 매트 시험지. 연속 저장 대신 9자세에서 1장씩(/snap, ~/work/vla/testset/mat). 학습에 쓰지 않음
- [건너뛰기] 이번 단계 건너뜀, [끝내기] 배치 종료
- 팔 이동은 pose_explore.go() (10도씩, 걸림 감지, 회전 단독, MAX_S2) 그대로 사용
"""
import argparse
import random
import json
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

os.environ.setdefault("MAX_S2", "140")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_explore as pe  # noqa: E402
from sweep import POSES, ROUTE  # noqa: E402

# (코드, 화면 이름) - 코드 -> 7클래스 변환은 노트북 tools/v2_common.py
OBJECTS = [  # 텀프로젝트 목록 물건만 (캡슐류 제외). 빨강 큐브 = 얼룩 큐브 대용(불량), 노랑 큐브 = 원목 큐브(정상)
    ("battery", "AA 건전지"), ("pingpong", "탁구공"),
    ("vita_a", "비타500 병A (뚜껑 닫기)"), ("vita_b", "비타500 병B (뚜껑 닫기)"), ("cup", "미니 종이컵"),
    ("eraser_sleeve", "지우개(파란 슬리브)"), ("eraser_bare", "지우개(슬리브 벗김)"), ("cube_yellow", "노랑 큐브(원목 큐브)"),
    ("vita_a_nocap", "비타500 병A (뚜껑 열기, 세우거나 눕히기)"), ("vita_b_nocap", "비타500 병B (뚜껑 열기)"),
    ("vita_label", "라벨 손상 비타500 (뚜껑 닫기)"), ("pingpong_dented", "찌그러진 탁구공"),
    ("cube_red", "빨강 큐브(얼룩 큐브 대용)"), ("cup_crushed", "찌그러진 종이컵"),
]
# 시험지2 장면표: 물체는 화면(흰 칸 주변) 안에 온전히, 병은 눕혀서 뚜껑 보이게
TEST2 = [
    "병A 뚜껑 닫음 + 병B 뚜껑 열음 + 건전지",
    "흰 종이컵 + 찌그러진 컵 + 탁구공",
    "탁구공 + 찌그러진 탁구공 + 노랑 큐브 + 지우개",
    "노랑 큐브 + 빨강 큐브 + 건전지",
    "라벨 손상 병 + 지우개 + 흰 종이컵",
    "병B 뚜껑 닫음 + 찌그러진 탁구공 + 건전지 + 노랑 큐브",
    "병A 뚜껑 열음 + 흰 종이컵 + 지우개",
    "찌그러진 컵 + 빨강 큐브 + 탁구공",
    "병A 뚜껑 닫음 + 라벨 손상 병 + 노랑 큐브",
    "지우개 + 건전지 + 탁구공 + 빨강 큐브",
    "매트 위 물건 모두 치우기 (빈 매트)",
]
ROUTE_T2 = [("P0", 1), ("P1", 1), ("P0", 0), ("P2", 1), ("P0", 0), ("P3", 1), ("P0", 0)]  # P4(먼 시점) 제외 - 사용자 11/16 밤 (t10·t11은 P4 포함)
ROUTE_NOFAR = [r for r in ROUTE if r[0] != "PF"]  # 가장 먼 시점 PF 제외
# 고정 촬영(11/16 밤 사용자 결정): 로봇은 P0 고정, 사람이 물건 배치·자세만 바꾸며 버튼 1번에 1장
FIXED = [  # (코드, 장수, 안내)  - 11/16 밤 재시작: 병A 열림 10장은 이미 찍음(000~010)
    ("vita_a", 12, "비타500 병A **뚜껑 닫고** 1개만 - 눕혀서 뚜껑이 화면 안에 (방향·위치 매번 바꾸기)"),
    ("vita_b", 12, "비타500 병B(ZERO) **뚜껑 닫고** 1개만 - 눕혀서 뚜껑이 화면 안에"),
    ("vita_b_nocap", 9, "비타500 병B(ZERO) **뚜껑 열고** 1개만 - 열린 병목이 화면 안에"),
    ("pingpong_dented", 15, "찌그러진 탁구공 1개만 - 찌그러진 면이 보이게 (위·옆·비스듬히, 위치 바꾸기)"),
    ("pingpong", 10, "정상 탁구공 1개만 - 로고 보이게/안 보이게 섞어서"),
    ("pair_ball", 12, "정상 탁구공 + 찌그러진 탁구공 같이 - 찌그러진 면 보이게, 붙이거나 떨어뜨리기"),
    ("eraser_sleeve", 12, "지우개 1개만 - 눕히기/세우기/흰 지우개 끝이 보이게 등 자세 바꾸기"),
]
LAMP = "조명 바꾸기: 스탠드/손전등 켜거나 방 불 일부 끄기"
MULTI = "매트 위에 물건 4~6개 무작위 (불량 1~2개 포함, 붙여 놓아도 됨)"


def plan(batch):
    steps = []  # (tag, items, bg, light, 안내문)
    if batch == "single":  # 물체마다 1번, 8번째(인덱스 7)부터 조명 변경
        for i, (code, name) in enumerate(OBJECTS):
            light = "room" if i < 7 else "lamp"
            pre = (LAMP + " / ") if i == 7 else ""
            steps.append(("s1%02d_%s" % (i, code), code, "mat", light,
                          "%s매트 위에 [%s] 1개만 (위치·방향 자유)" % (pre, name)))
    elif batch == "extra":  # 단일 객체 클래스당 50장 채우기 (11/16 사용자 요청)
        names = dict(OBJECTS)
        plan_x = [("pingpong", 3), ("cube_yellow", 2), ("battery", 2), ("cup", 1), ("vita_a", 1), ("eraser_sleeve", 1)]
        k = 0
        for code, n in plan_x:
            for j in range(n):
                light = "room" if k < 5 else "lamp"
                pre = (LAMP + " / ") if k == 5 else ""
                steps.append(("x%02d_%s" % (k, code), code, "mat", light,
                              pre + "[추가] 매트 위에 [%s] 1개만 (%d/%d, 이전과 다른 위치·방향, 흰 칸 근처)" % (names[code], j + 1, n)))
                k += 1
    elif batch == "extra2":  # 빠듯한 cup·square 보충 (무작위 자세와 함께 사용)
        names = dict(OBJECTS)
        for k, code in enumerate(["cup", "cube_yellow"]):
            steps.append(("y%02d_%s" % (k, code), code, "mat", "room",
                          "[추가2] 매트 위에 [%s] 1개만 (이전과 다른 위치·방향)" % names[code]))
    elif batch == "multi":
        for i in range(12):
            light = "room" if i < 6 else "lamp"
            pre = (LAMP + " / ") if i == 6 else ""
            steps.append(("m%02d" % i, "multi", "mat", light, pre + MULTI))
        steps.append(("e00", "", "mat", "lamp", "매트 위 물건 모두 치우기 (빈 배경)"))
    elif batch == "desk":
        for i in range(3):  # d02 는 시험(test)용
            steps.append(("d%02d" % i, "multi", "desk", "room", "매트 치우고 책상 면에 물건 4~6개 무작위"))
        steps.append(("d99", "", "desk", "room", "책상 위 물건 모두 치우기 (빈 배경)"))
    elif batch == "test2":  # 매트 시험지 2차 (11/16 밤): P0 근처 5자세, 장면당 물체 3~4개 모두 화면 안, 병은 눕혀 뚜껑 보이게
        for i, txt in enumerate(TEST2):
            steps.append(("t%02d" % (10 + i), "multi" if i < len(TEST2) - 1 else "", "mat", "room", "[시험지2] " + txt))
    elif batch == "bottle":  # 병 재촬영: 눕혀서 뚜껑(또는 열린 병목)이 보이게
        names = dict(OBJECTS)
        seq = ["vita_a", "vita_b", "vita_a_nocap", "vita_b_nocap", "vita_a", "vita_b_nocap", "vita_b",
               "eraser_sleeve", "eraser_sleeve", "battery"]  # 뒤 3개: 약한 클래스(지우개·건전지) 보충
        for k, code in enumerate(seq):
            how = "눕혀서, 뚜껑/병목이 화면 안에" if code.startswith("vita") else "이전과 다른 위치·방향"
            steps.append(("b%02d_%s" % (k, code), code, "mat", "room",
                          "[추가3] 매트 위에 [%s] 1개만 %s (%d/%d)" % (names[code], how, k + 1, len(seq))))
    elif batch == "fixed":
        for i, (code, n, txt) in enumerate(FIXED):
            for j in range(n):
                steps.append(("g%02d_%s" % (i, code), code, "mat", "room", "[고정 %d/%d] %s" % (j + 1, n, txt)))
    elif batch == "test":
        for i in range(5):
            steps.append(("t%02d" % i, "multi", "mat", "room",
                          "[시험지] 매트 위에 물건 4~6개 무작위 (학습 때와 다른 배치)"))
    return steps


def http(path, **q):
    with urlopen("http://localhost:5000%s?%s" % (path, urlencode(q)), timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_button():
    http("/btn_poll")  # 이전에 눌린 것 비우기
    while True:
        b = http("/btn_poll")["b"]
        if b:
            return b
        time.sleep(0.3)


def jittered(name, wp, jitter):
    """촬영 자세에 작은 무작위 변화 (이미 안전하게 움직여 본 범위 안에서만).
    회전 자세(P1/PL/P2/PR)는 회전각만, 나머지(P3/P4/PF/PN)는 2·3·4번만 바꿈 -> '회전은 단독' 규칙 유지"""
    s1, s2, s3, s4 = wp
    if not jitter or name == "P0":
        return {1: s1, 2: s2, 3: s3, 4: s4}
    r = lambda v, lo, hi: max(lo, min(hi, v + random.randint(-jitter, jitter)))
    if name in ("P1", "PL", "P2", "PR"):
        return {1: r(s1, 63, 115), 2: s2, 3: s3, 4: s4}
    return {1: s1, 2: r(s2, 115, 135), 3: r(s3, 0, 25), 4: r(s4, 0, 8)}


def sweep_once(cur, on_arrive, jitter=0, route=ROUTE):
    prev = dict(cur)
    for name, shoot in route:
        pose = jittered(name, POSES[name], jitter if shoot else 0)
        got, bad = pe.go(pose, cur)
        if bad:
            print("%s 이상 %s -> 이전 자세 복귀 후 중단" % (name, bad))
            if got is not None:
                pe.go(dict(prev), cur)
            return False
        prev = dict(pose)
        on_arrive(name, shoot)
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("batch", choices=["single", "extra", "extra2", "multi", "desk", "test", "test2", "bottle", "fixed"])
    p.add_argument("--start", type=int, default=0, help="중간부터 다시 시작할 단계 번호")
    p.add_argument("--set", default="train2")
    p.add_argument("--jitter", type=int, default=0, help="촬영 자세 무작위 변화 폭(도), 예: 5")
    a = p.parse_args()

    start = [pe.read(i) for i in range(1, 5)]
    if None in start:
        print("각도 읽기 실패", start)
        sys.exit(1)
    cur = {j: start[j - 1] for j in (1, 2, 3, 4)}
    if a.batch == "fixed" and any(abs(cur[j] - POSES["P0"][j - 1]) > 3 for j in (1, 2, 3, 4)):
        print("P0 자세가 아님 - 고정 촬영은 로봇을 움직이지 않으므로 중단", cur)
        sys.exit(1)
    steps = plan(a.batch)
    total = 0
    for k in range(a.start, len(steps)):
        tag, items, bg, light, msg = steps[k]
        http("/say", text="[%d/%d] %s -> 놓고 [촬영 시작]" % (k + 1, len(steps), msg))
        b = wait_button()
        if b == "stop":
            break
        if b == "skip":
            print(k, tag, "건너뜀")
            continue
        if a.batch == "fixed":  # 로봇 안 움직임: 손 뺀 뒤 1장
            r = http("/snap", set="train3", kind="obj", note="tag=%s;code=%s" % (tag, items))
            total += 1
            print(k, tag, r.get("file"))
            sys.stdout.flush()
            continue
        http("/say", text="[%d/%d] 로봇 촬영 중 - 손 넣지 마세요" % (k + 1, len(steps)))
        time.sleep(1.0)
        if a.batch in ("test", "test2"):
            tset = "mat" if a.batch == "test" else "mat2"

            def arrive(name, shoot):
                http("/pose", p=name)
                if shoot:
                    time.sleep(0.6)
                    http("/snap", set=tset, kind="obj" if items else "bg",
                         note="pose=%s;scene=%s;light=%s" % (name, tag, light))
        else:
            http("/rec", on=1, set=a.set, tag=tag, items=items, bg=bg, light=light, note="")

            def arrive(name, shoot):
                http("/pose", p=name)
        ok = sweep_once(cur, arrive, a.jitter, ROUTE_T2 if a.batch == "test2" else (ROUTE_NOFAR if a.batch == "bottle" else ROUTE))
        n = http("/rec", on=0).get("saved", 0) if a.batch not in ("test", "test2") else sum(s for _, s in (ROUTE_T2 if a.batch == "test2" else (ROUTE_NOFAR if a.batch == "bottle" else ROUTE)))
        total += n
        print(k, tag, "저장", n, "누적", total)
        sys.stdout.flush()
        if not ok:
            http("/say", text="중단됨: 로봇 걸림 감지 (단계 %d). Claude에게 알려 주세요" % k)
            sys.exit(2)
    http("/say", text="배치 끝 (%s) - 다음 안내를 기다리세요" % a.batch)
    print("끝. 총", total)


if __name__ == "__main__":
    main()
