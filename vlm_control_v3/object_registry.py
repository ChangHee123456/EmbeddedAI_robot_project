#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""물체 번호 현황 목록 (2026-12-04, 비전). 설계: docs/object_id_plan.md 0절.

아직 제어(jetson_agent)에 연결하지 않은 독립 모듈이다. Python 3.6 호환, 표준 라이브러리만 사용.

원칙
- 움직이는 물체 추적기(ByteTrack 등)가 아니라, 멈춰 있는 물체에 **바닥 좌표(mm)로 고정 번호**를 붙인다.
- 번호는 클래스와 무관하다. 처음 본 물체에 다음 빈 번호를 주고, 초기화 전까지 다시 쓰지 않는다.
- 관측 자세·옆 시선 등 바닥 좌표를 아는 화면은 update() 로 넣는다. 같은 바닥 좌표면 어느 자세든 같은 번호.
- 손목 올림처럼 바닥 좌표가 맞지 않는 화면의 판정은 add_judgement(번호, ...) 로 그 번호에 붙인다.
- 안 보여도 지우지 않는다. 시야 밖이면 그대로, 시야 안인데 여러 번 안 보이면 status="check"(확인 필요).
- 지우는 때: mark_moved()(집어서 옮김), reset()(사용자 초기화), 그리고 잡음 정리(아래).
- 오검출 거르기 (12/5): 관측 한 번의 여러 프레임을 update_frames() 로 넣으면, 처음 보는 물체는
  2프레임 이상에서 보여야 번호를 받는다. 관측 한 번에만 보였다가 다음 관측에서 시야 안인데 안 보이면 잡음으로 삭제.
- 판정: 번호마다 '출처'(look, side_L, high 등)별로 최근 N개를 쌓는다.
  병(비타500)만 출처끼리 OR (어느 출처든 defective 이면 defective) — 지금 제어(TOP_COMBINE="or")와 같은 범위.
  병이 아닌 물체는 모든 출처 표를 합친 다수결.

사용 예 (제어에 넣는다면, 팔이 관측 자세에 있을 때만 호출)
    reg = ObjectRegistry()
    seen = reg.update_frames([f1, f2, f3], source="look", in_view=look_view)  # 프레임별 [{cls, score, x, y, box, ...}]
    # seen = 이번 관측에서 보인 물체만 [{id, det, frames}] -> 계획기에는 이것만 넘김
    reg.add_judgement(oid, "high", "defective", 0.94)            # 손목 올림 화면에서 짝지은 병
    reg.mark_moved(oid)                                          # 집기 성공
    reg.snapshot()                                               # 현황 목록 (id 고정)
"""
import math
import time
from collections import deque

MATCH_MM = 25.0        # 같은 물체로 보는 바닥 거리. 제어 옆 시선 합치기(SIDE_SAME_MM)와 같은 값. 공 지름 40mm 보다 작게
VOTE_N = 10            # 출처별로 쌓는 최근 판정 수
MISS_LIMIT = 3         # 시야 안인데 연속으로 안 보이면 'check' 로 바꾸는 횟수
MIN_NEW_FRAMES = 2     # 처음 보는 물체는 관측 한 번의 프레임 중 이만큼 이상에서 보여야 번호를 줌 (순간 오검출 거르기)
DEFECT_MIN_SCORE = 0.8  # OR 합치기에서 defective 로 인정할 최소 점수 (겹침 박스 0.67 같은 약한 판정 무시, 12/3 실측)
POS_ALPHA = 0.3        # 위치 갱신 비율 (새 관측 쪽 무게). 멈춘 물체라 천천히 따라감
# (12/5 저녁) 판정 방식. "hybrid" = 이번 관측 우선, 애매할 때만 기록 / "vote" = 예전 긴 기억 다수결 (docs/20261205_id_judge_review.md)
JUDGE_MODE = "hybrid"
CLIP_MATCH_MM = 60.0   # (12/7) 화면 끝에 잘린 상자(edge_clip)로만 보인 물체를 기존 번호와 짝짓는 거리 (잘리면 바닥 좌표가 밀림)
CLEAR_AGREE = 0.6      # hybrid: 이번 관측 프레임 중 이 비율 이상이 같은 클래스면 '분명' (3장 중 2장)
CLEAR_SCORE = 0.70     # hybrid: 그 클래스의 평균 점수가 이 이상이어야 '분명'
OBS_HIST_N = 5         # hybrid: 애매할 때 참고하는 최근 관측 수 (관측 한 번 = 1표, 점수 가중)
HIGH_MIN_SCORE = 0.80  # hybrid: 손목 올림(뚜껑) 결과로 인정할 최소 점수. 가장 최근 것만 씀


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class _Track(object):
    def __init__(self, oid, x, y, t):
        self.id = oid
        self.x, self.y = float(x), float(y)
        self.votes = {}            # source -> deque[(cls, score)]
        self.status = "seen"       # seen / out_of_view / check / moved
        self.miss = 0
        self.first_t = self.last_t = t
        self.extra = {}            # 마지막 검출의 나머지 정보 (box, real_cls, shape, reachable ...)
        self.obs_seen = 0          # 보인 관측 횟수. 1번만 보이고 시야 안에서 다시 안 보이면 잡음으로 삭제
        self.last_cls = None       # (12/5) 마지막 최종 판정. 병 아닌 물체 다수결이 동수면 이것을 유지 (한 번 튄 판정에 안 뒤집힘)
        self.cur = None            # (hybrid) 가장 최근 관측의 판정 {cls, score, agree, frames, source}
        self.obs_hist = deque(maxlen=OBS_HIST_N)   # (hybrid) 관측 단위 판정 [(cls, score)]
        self.high_last = None      # (hybrid) 가장 최근 손목 올림 판정 (cls, score)

    def vote(self, source, cls, score):
        q = self.votes.get(source)
        if q is None:
            q = self.votes[source] = deque(maxlen=VOTE_N)
        q.append((cls, float(score)))

    def source_cls(self, source):
        """출처 하나의 다수결 클래스와 그 클래스의 평균 점수. 동수면 점수 합이 큰 쪽."""
        q = self.votes.get(source)
        if not q:
            return None, 0.0
        tally = {}
        for c, s in q:
            n, tot = tally.get(c, (0, 0.0))
            tally[c] = (n + 1, tot + s)
        c = max(tally, key=lambda k: (tally[k][0], tally[k][1]))
        return c, tally[c][1] / tally[c][0]

    def observe(self, source, hits, n_frames):
        """(hybrid) 관측 한 번의 프레임별 검출 hits=[(cls, score)] -> 이 관측의 판정 1개 (점수 합이 가장 큰 클래스)."""
        tally = {}
        for c, sc in hits:
            n, tot = tally.get(c, (0, 0.0))
            tally[c] = (n + 1, tot + float(sc))
        c = max(tally, key=lambda k: (tally[k][1], tally[k][0]))
        n, tot = tally[c]
        self.cur = {"cls": c, "score": tot / n, "agree": n / float(max(1, n_frames)), "frames": n_frames, "source": source,
                    "hits": [[hc, round(float(hs), 3)] for hc, hs in hits]}
        self.obs_hist.append((c, tot / n))

    def hybrid_cls(self):
        """(hybrid) 이번 관측이 분명하면 그대로, 애매하면 최근 관측 기록(점수 가중, 동수면 이전 판정).
        병은 가장 최근 손목 올림 판정과 OR (예전 제어 TOP_COMBINE="or" 와 같은 뜻, 단 최신 1개만)."""
        cur = self.cur
        if cur is None:
            if self.high_last:
                return self.high_last[0], self.high_last[1], "high"
            return None, 0.0, None
        if cur["agree"] >= CLEAR_AGREE and cur["score"] >= CLEAR_SCORE:
            c, sc, how = cur["cls"], cur["score"], "now"
        else:
            tally = {}
            for hc, hs in self.obs_hist:
                tally[hc] = tally.get(hc, 0.0) + hs
            top = max(tally.values())
            tied = [k for k in tally if abs(tally[k] - top) < 1e-9]
            c = self.last_cls if self.last_cls in tied else max(tied, key=lambda k: tally[k])
            sc = max(hs for hc, hs in self.obs_hist if hc == c)
            how = "history"
        h = self.high_last
        if h and h[1] >= HIGH_MIN_SCORE and (c in ("bita500", "defective")) and self.is_bottle():
            if h[0] == "defective" and c != "defective":
                c, sc, how = "defective", h[1], "high"
        self.last_cls = c
        return c, sc, how

    def is_bottle(self):
        """비타500 병인지: 어느 출처든 그 출처의 다수결이 bita500, 손목 올림(high) 판정이 있음(제어가 병으로
        확인한 것만 기록), 또는 제어가 붙인 원래 물체가 bita500.
        (12/5 수정) 예전엔 bita500 표가 '한 번만' 있어도 병으로 봐서, 컵이 한 번 비타500으로 깜빡이면
        병용 불량 OR 규칙이 걸려 defective 한 번에 불량으로 뒤집혔다."""
        if "high" in self.votes or self.high_last:
            return True
        if any(self.source_cls(s)[0] == "bita500" for s in self.votes):
            return True
        return "bita500" in (self.extra.get("real_cls"), self.extra.get("shape"))

    def final_cls(self):
        if JUDGE_MODE == "hybrid":
            return self.hybrid_cls()
        return self.vote_cls()

    def vote_cls(self):
        """병: 출처끼리 OR (관측 자세=라벨, 손목 올림=뚜껑을 보므로). 어느 출처든 defective(점수
        DEFECT_MIN_SCORE 이상)면 defective, 아니면 defective 가 아닌 출처 중 표가 가장 많은 클래스.
        병이 아닌 물체: 지금 제어와 같게 OR 를 쓰지 않고, 모든 출처의 표를 합친 다수결.
        (OR 를 다른 물체로 넓히는 건 실물 검증 뒤 따로 건의 — docs/object_id_plan.md 0절)"""
        per = [(s,) + self.source_cls(s) for s in self.votes]
        per = [p for p in per if p[1] is not None]
        if not per:
            return None, 0.0, None
        if not self.is_bottle():
            # (12/5) 손목 올림(high)은 병 뚜껑용이라 병 아닌 물체 다수결에는 넣지 않는다
            tally = {}
            for src, q in self.votes.items():
                if src == "high" and len(self.votes) > 1:
                    continue
                for c, s in q:
                    n, tot = tally.get(c, (0, 0.0))
                    tally[c] = (n + 1, tot + s)
            top = max(v[0] for v in tally.values())
            tied = [k for k in tally if tally[k][0] == top]
            if self.last_cls in tied:      # 동수면 지금까지의 판정 유지 (cup 3표 뒤 defective 3표로 뒤집히지 않게)
                c = self.last_cls
            else:
                c = max(tied, key=lambda k: tally[k][1])
            self.last_cls = c
            return c, tally[c][1] / tally[c][0], "vote"
        bad = [p for p in per if p[1] == "defective" and p[2] >= DEFECT_MIN_SCORE]
        if bad:
            s, c, sc = max(bad, key=lambda p: p[2])
            self.last_cls = c
            return c, sc, s
        good = [p for p in per if p[1] != "defective"]
        pool = good or per
        s, c, sc = max(pool, key=lambda p: (len(self.votes[p[0]]), p[2]))
        self.last_cls = c
        return c, sc, s


class ObjectRegistry(object):
    def __init__(self, match_mm=MATCH_MM):
        self.match_mm = float(match_mm)
        self.reset()

    def reset(self):
        """사용자 초기화 (새 장면·새 명령). 번호도 0부터 다시."""
        self._tracks = {}
        self._next = 0
        self._gone = {}        # (12/7) 잡음으로 지운 번호를 잠시 보관 -> 집기 요청이 찾으면 이어받기(handover)로 되살림

    # ---- 갱신 ----
    def update(self, dets, source="look", in_view=None, now=None):
        """화면 한 장(프레임 1개)짜리 관측. update_frames([dets]) 와 같고, 반환은 dets 순서대로의 번호 목록
        (좌표 없는 검출·걸러진 검출은 None). 프레임이 1개뿐이면 '2프레임 확인'은 적용되지 않는다."""
        res = self.update_frames([dets], source=source, in_view=in_view, now=now)
        out = [None] * len(dets)
        for r in res:
            out[r["det_index"][0][1]] = r["id"]
        return out

    def update_frames(self, frames, source="look", in_view=None, now=None, min_frames=None):
        """관측 한 번(같은 자세에서 연달아 읽은 프레임 여러 장)을 넣는다.

        frames : [[{"cls", "score", "x", "y", ...}, ...], ...]  프레임별 검출. x, y = 바닥 좌표(mm), 없으면 무시
        source : 판정 출처 이름 (look, side_L, side_R ...). 출처별로 표를 따로 쌓음
        in_view: in_view(x, y) -> bool. 이 화면 시야 안의 바닥 점인지. None 이면 '안 보임' 처리를 하지 않음
                 (시야를 모르면 아무것도 지우거나 check 로 바꾸지 않는 쪽이 안전)
        min_frames: 처음 보는 물체가 번호를 받으려면 이 관측의 몇 프레임에서 보여야 하는지
                 (기본 MIN_NEW_FRAMES=2, 프레임 수보다 크면 프레임 수). 이미 번호가 있는 물체는 1프레임이면 충분

        반환: 이번 관측에서 보인 물체 목록 [{"id", "det", "frames", "det_index"}]
              det = 그 물체의 프레임별 검출 중 점수가 가장 높은 것, frames = 보인 프레임 수,
              det_index = [(프레임 번호, 그 프레임 안 검출 번호), ...]
              -> 계획기에는 이 목록만 넘긴다 (출석부에만 남은 옛 기록은 넘기지 않음 = 유령 물체 방지)
        """
        now = time.time() if now is None else now
        need = MIN_NEW_FRAMES if min_frames is None else int(min_frames)
        need = max(1, min(need, len(frames)))

        # 1) 프레임끼리 같은 자리 검출을 묶는다 (프레임마다 1:1, 거리순)
        clusters = []   # {"x", "y", "hits": [(fi, di, det)]}
        for fi, dets in enumerate(frames):
            pts = [(di, d) for di, d in enumerate(dets) if d.get("x") is not None and d.get("y") is not None]
            pairs = sorted((_dist((d["x"], d["y"]), (c["x"], c["y"])), di, ci)
                           for di, d in pts for ci, c in enumerate(clusters)
                           if _dist((d["x"], d["y"]), (c["x"], c["y"])) <= self.match_mm)
            got, used = {}, set()
            for dd, di, ci in pairs:
                if di in got or ci in used:
                    continue
                got[di] = ci
                used.add(ci)
            for di, d in pts:
                ci = got.get(di)
                if ci is None:
                    clusters.append({"x": d["x"], "y": d["y"], "hits": []})
                    ci = len(clusters) - 1
                c = clusters[ci]
                c["hits"].append((fi, di, d))
                n = len(c["hits"])
                c["x"] += (d["x"] - c["x"]) / n
                c["y"] += (d["y"] - c["y"]) / n

        # 2) 묶음을 출석부 번호와 짝짓는다 (1:1, 거리순)
        live = [t for t in self._tracks.values() if t.status != "moved"]

        def _lim(c):   # (12/7) 화면 끝에 잘린 상자로만 보인 묶음은 좌표가 밀리므로 더 넓게 짝짓는다
            return max(self.match_mm, CLIP_MATCH_MM) if all(h[2].get("edge_clip") for h in c["hits"]) else self.match_mm
        pairs = sorted((_dist((c["x"], c["y"]), (t.x, t.y)), ci, t.id)
                       for ci, c in enumerate(clusters) for t in live
                       if _dist((c["x"], c["y"]), (t.x, t.y)) <= _lim(c))
        c_to_id, used = {}, set()
        for dd, ci, tid in pairs:
            if ci in c_to_id or tid in used:
                continue
            c_to_id[ci] = tid
            used.add(tid)

        # 3) 반영. 처음 보는 물체는 need 프레임 이상 보여야 번호를 준다 (순간 오검출·지나가는 손 거르기)
        result = []
        for ci, c in enumerate(clusters):
            frames_seen = len(set(h[0] for h in c["hits"]))
            tid = c_to_id.get(ci)
            # (12/7) 화면 끝에 잘린 상자로만 보였으면(edge_clip) 좌표·종류가 틀리기 쉽다. 이미 온전히 본 판정이 있는
            # 물체는 번호·'보임'만 갱신하고 판정과 위치는 그대로 둔다 (잘린 정상품이 불량으로 뒤집히던 문제)
            clip_only = all(h[2].get("edge_clip") for h in c["hits"])
            keep_judge = (tid is not None and clip_only and self._tracks[tid].cur is not None
                          and not self._tracks[tid].cur.get("clip"))
            if tid is None:
                if frames_seen < need:
                    continue
                tid = self._next
                self._next += 1
                self._tracks[tid] = _Track(tid, c["x"], c["y"], now)
            elif not keep_judge:   # 이미 있던 물체: 위치를 천천히 따라감
                t = self._tracks[tid]
                t.x += POS_ALPHA * (c["x"] - t.x)
                t.y += POS_ALPHA * (c["y"] - t.y)
            t = self._tracks[tid]
            if not keep_judge:
                for fi, di, d in c["hits"]:          # 프레임마다 1표
                    t.vote(source, d.get("cls"), d.get("score", 0.0))
                t.observe(source, [(d.get("cls"), d.get("score", 0.0)) for fi, di, d in c["hits"]], len(frames))
                if clip_only:
                    t.cur["clip"] = True
            best = max(c["hits"], key=lambda h: h[2].get("score", 0.0))[2]
            t.status, t.miss, t.last_t = "seen", 0, now
            t.obs_seen += 1
            if not keep_judge:   # 잘린 상자의 모양 정보(real_cls·shape)로 온전히 본 정보를 덮지 않음
                t.extra = dict((k, v) for k, v in best.items() if k not in ("x", "y", "cls", "score"))
            result.append({"id": tid, "det": best, "frames": frames_seen,
                           "det_index": [(h[0], h[1]) for h in c["hits"]]})

        # 4) 이번에 안 보인 기존 물체
        seen = set(r["id"] for r in result)
        for t in live:
            if t.id in seen or in_view is None:
                continue
            if in_view(t.x, t.y):
                if t.obs_seen <= 1:
                    # 관측 한 번에만 보였다가 시야 안인데 다시 안 보임 -> 잡음(오검출)으로 보고 삭제
                    del self._tracks[t.id]
                    self._gone[t.id] = t
                    if len(self._gone) > 50:
                        self._gone.pop(min(self._gone))
                    continue
                t.miss += 1
                if t.miss >= MISS_LIMIT:
                    t.status = "check"
            elif t.status == "seen":
                t.status = "out_of_view"
        return result

    def add_judgement(self, oid, source, cls, score):
        """바닥 좌표가 맞지 않는 화면(예: 손목 올림)의 판정을 이미 있는 번호에 붙인다."""
        t = self._tracks.get(oid)
        if t is None or t.status == "moved":
            return False
        t.vote(source, cls, score)
        if source == "high":
            t.high_last = (cls, float(score))
        return True

    def handover(self, old_id, new_id):
        """(12/7) 옮겨진 물체 이어받기: 새로 생긴 번호(new_id)가 사실은 옛 번호(old_id) 물체를 누가 옮긴 것일 때,
        옛 번호가 새 위치·새 관측을 넘겨받고 새 번호는 지운다. 판정 기록·손목 올림 판정은 옛 번호 것을 유지한다.
        반환: 성공 여부."""
        o, n = self._tracks.get(old_id) or self._gone.get(old_id), self._tracks.get(new_id)
        if o is None or n is None or old_id == new_id or o.status == "moved":
            return False
        self._gone.pop(old_id, None)
        self._tracks[old_id] = o
        o.x, o.y = n.x, n.y
        for src, q in n.votes.items():
            for c, sc in q:
                o.vote(src, c, sc)
        o.obs_hist.extend(n.obs_hist)
        if n.cur is not None:
            o.cur = n.cur
        if n.high_last:
            o.high_last = n.high_last
        o.status, o.miss, o.last_t = "seen", 0, n.last_t
        o.obs_seen += n.obs_seen
        o.extra = n.extra
        del self._tracks[new_id]
        return True

    def mark_moved(self, oid):
        """집어서 옮기기 성공. 목록에서 빠진다(번호는 다시 쓰지 않음)."""
        t = self._tracks.get(oid)
        if t is None:
            return False
        t.status = "moved"
        return True

    # ---- 조회 ----
    def get_any(self, oid):
        """(12/7) 지금 목록 또는 잡음으로 잠시 보관한 번호 (옮긴 것 제외). 이어받기 판단용."""
        t = self._tracks.get(oid) or self._gone.get(oid)
        return None if t is None or t.status == "moved" else self._as_dict(t)

    def get(self, oid):
        t = self._tracks.get(oid)
        return None if t is None or t.status == "moved" else self._as_dict(t)

    def find_near(self, x, y, max_mm=None):
        """바닥 좌표에서 가장 가까운 (옮기지 않은) 번호. 없으면 None."""
        lim = self.match_mm if max_mm is None else max_mm
        best = None
        for t in self._tracks.values():
            if t.status == "moved":
                continue
            dd = _dist((x, y), (t.x, t.y))
            if dd <= lim and (best is None or dd < best[0]):
                best = (dd, t.id)
        return None if best is None else best[1]

    def snapshot(self):
        """현황 목록 (옮긴 것 제외), 번호 순."""
        return [self._as_dict(t) for _, t in sorted(self._tracks.items()) if t.status != "moved"]

    def _as_dict(self, t):
        c, sc, src = t.final_cls()
        o = dict(t.extra)
        o.update({
            "id": t.id, "cls": c, "score": round(sc, 3), "decided_by": src,
            "x": round(t.x, 1), "y": round(t.y, 1), "status": t.status,
            "first_t": t.first_t, "last_t": t.last_t,
            "sources": dict((s, self._src_summary(t, s)) for s in t.votes),
            "now": dict(t.cur) if t.cur else None,
            "hist": [list(h) for h in t.obs_hist],
        })
        return o

    @staticmethod
    def _src_summary(t, s):
        c, sc = t.source_cls(s)
        return {"cls": c, "score": round(sc, 3), "n": len(t.votes[s])}
