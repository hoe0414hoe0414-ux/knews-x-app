"""관찰 종목 10개 매일 새벽 작업 (2026-12-25 사장님 지시 4가지). watch_scoreboard.py 가 불러 쓴다.

1. 1번 지표의 실전 신호를 매일 기록하고, 결과(성공/실패)를 채워 누적 승률을 낸다 → watch/signals_log.csv
2. 1번의 요소(지표·비중·기준선)를 바꾼 변형을 매일 수백 개 시험 → watch/variants.csv (누적, 중복 없음)
3. 나스닥 상승장·하락장별로 가장 믿을 만한 지표를 골라 추천 기준을 정한다
4. 적극 추천 종목 2개의 분석가 의견 변화를 감시한다 → watch/analyst_base.json (선정 당시 기준값)
5. 상승장 a (옛 이름 보조지표 2번, 나스닥 상승장용, 하락장 지표와 별개로 새로 조합) 연구 → watch/indicator2.csv (2026-12-25 추가)

과거 데이터 결과이며 투자 권유가 아니다.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

import swing_research as S

BASE_LEGS = (("ATRP14", "trd", 0.30), ("DIDIFF", "rev", 0.55), ("MFI14", "trd", 0.15))
BASE_TH = 0.85
BASE_KEY = "ATRP14:trd:30+DIDIFF:rev:55+MFI14:trd:15@0.85|down|5"
# 하락장 2번 (옛 이름 3번, 2026-12-30 위젯에 추가. 12-31 사장님: 하락장은 1·2·3, 상승장은 a·b·c): 새벽 연구 +5% 1위, 관찰 종목 검증 90%. 다른 대형주에선 단독 61~67%.
KEY3 = "MA20DEV:rev:35+MACDH:trd:10+OBV20:rev:55@0.90|down|5"
# 2027-01-01 새벽 집중 연구로 확정 (규칙형, 새 종목 20개로도 검증). 결과9_새벽집중연구.md
KEY_UP_A = "RULE:DD20<=-0.10,RET20>=0.13,RET5<=-0.04@0|up|5"
KEY_DOWN3 = "RULE:MA200D<=-0.25,RET10<=-0.08,ADX14>=0.60@0|down|5"
# 상승장 b 후보 (2027-01-01 새벽 2회차): 조건은 통과했지만 기준값을 흔들면 64~71%로 떨어지는 칸이 있어 위젯에는 안 넣고 성적표로만 지켜본다.
KEY_UP_B_CAND = "RULE:DD20<=-0.08,RET20>=0.25@0|up|5"
# 하락장 후보 (2027-01-01 새벽 조합 연구 새 통과, 사장님: 새로 발견한 지표는 추적 관찰만). 위젯 미반영.
KEY_DOWN_CAND = "ATRP14:trd:75+BBPB20:trd:10+STOCH14:rev:15@0.90|down|5"
# 추적 관찰 후보 목록 (사장님 2027-01-01: 새로 발견한 지표는 위젯에 넣지 말고 추적 관찰만, 신뢰가 생기면 등록 추천).
# 새 후보는 여기에 (이름, key, 실전 기록 파일, 추적 시작일) 한 줄만 더하면 성적표 표·종목별 승률·실전 기록에 나온다.
CANDIDATES = [
    ("상승장 b 후보", KEY_UP_B_CAND, "signals_log_bcand.csv", "2027-01-02"),
    ("하락장 후보 1", KEY_DOWN_CAND, "signals_log_dcand.csv", "2027-01-02"),
    ("하락장 후보 2", "ATRP14:trd:50+BBPB20:trd:15+RSI14:rev:35@0.85|down|5", "signals_log_dcand2.csv", "2027-01-02"),
]
# 업그레이드 연구 그룹 (사장님 2027-01-02): 탈락한 조합(등록 뒤 3개월 60% 이하, 후보 실전 10번 80% 미만)을 넣으면
# 같은 재료로 수치(비중·기준선 / 규칙 기준값)만 바꿔 80% 이상을 찾는다. 찾은 것은 위젯이 아니라 CANDIDATES 후보로.
# (이름, 원래 key, 탈락일)
UPGRADE = []
BOTH_DAYS = 3  # 하락장 1번·2번이 이 거래일 안에 함께 나면 '겹침' (과거 겹침: 관찰 11/11, 다른 대형주 9/11)
VARIANTS_PER_NIGHT = 400
MIN_N = 20          # 변형 채택에 필요한 최소 독립 신호 (관찰 종목 합계)
GAP = 10


def wilson_low(w: int, n: int, z: float = 1.64) -> float:
    if n == 0:
        return 0.0
    p = w / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


# ---------------------------------------------------------------- 공통: 신호·결과

RAW = {"DD20": "20일 고점 대비", "RET5": "5일 수익률", "RET10": "10일 수익률", "RET20": "20일 수익률",
       "MA200D": "200일선 대비"}


def _rule_mask(f: pd.DataFrame, conds) -> pd.Series:
    m = pd.Series(True, index=f.index)
    for c, op, v in conds:
        m &= (f[c] <= v) if op == "<=" else (f[c] >= v)
    return m.fillna(False)


def score(f: pd.DataFrame, legs) -> pd.Series:
    return sum(w * (f[n] if m == "trd" else 1 - f[n]) for n, m, w in legs)


def signal(f: pd.DataFrame, legs, th: float, regime: str) -> pd.Series:
    if legs and legs[0][0] == "RULE":  # 규칙형: 조건이 모두 맞기 시작한 날
        m = _rule_mask(f, legs[0][1])
        sig = m & ~m.shift(fill_value=False)
    else:
        s = score(f, legs)
        sig = (s >= th) & (s.shift() < th)
    if regime in ("up", "down"):
        sig &= f["regime"] == regime
    return sig.fillna(False)


def outcomes(df: pd.DataFrame, sig: pd.Series, target: float, hold: int = 10):
    """독립 신호 결과 목록: (신호일, 승 1/0 또는 None=진행 중)"""
    o, h = df["Open"].to_numpy(), df["High"].to_numpy()
    out, last = [], -99
    for p in df.index.get_indexer(sig.index[sig.to_numpy()]):
        if p - last <= GAP:
            last = p
            continue
        last = p
        if p + 1 + hold > len(df):
            out.append((df.index[p], None))
        else:
            e = o[p + 1]
            out.append((df.index[p], int((h[p + 1:p + 1 + hold] >= e * (1 + target)).any())))
    return out


def key_of(legs, th, regime, target) -> str:
    return "+".join(f"{n}:{m}:{int(round(w * 100))}" for n, m, w in legs) + f"@{th:.2f}|{regime}|{int(target * 100)}"


def parse_key(key: str):
    body, regime, target = key.split("|")
    legs_txt, th = body.split("@")
    if legs_txt.startswith("RULE:"):
        # 규칙형 key: RULE:DD20<=-0.10,RET20>=0.13,ADX14>=0.60@0|up|5 (백분위 지표는 0~1, 원래 값 지표는 비율)
        conds = []
        for c in legs_txt[5:].split(","):
            op = "<=" if "<=" in c else ">="
            n, v = c.split(op)
            conds.append((n, op, float(v)))
        return (("RULE", tuple(conds)),), float(th), regime, int(target) / 100
    legs = tuple((n, m, int(w) / 100) for n, m, w in (x.split(":") for x in legs_txt.split("+")))
    return legs, float(th), regime, int(target) / 100


def describe(key: str) -> str:
    legs, th, regime, target = parse_key(key)
    reg = {"up": "상승장", "down": "하락장", "any": "국면 무관"}[regime]
    if legs and legs[0][0] == "RULE":
        txt = []
        for c, op, v in legs[0][1]:
            if c in RAW:
                txt.append(f"{RAW[c]} {v * 100:+.0f}% {'이하' if op == '<=' else '이상'}")
            else:
                txt.append(f"{S.INDICATORS[c]} {'하위' if op == '<=' else '상위'} {(v if op == '<=' else 1 - v) * 100:.0f}%")
        return f"[{reg} · +{int(target * 100)}%] " + " + ".join(txt) + " (모두 맞기 시작한 날)"
    parts = " + ".join(f"{S.INDICATORS[n]} {S.MODES[m]} {int(round(w * 100))}%" for n, m, w in legs)
    return f"[{reg} · +{int(target * 100)}%] {parts} → 점수 {th:.2f} 돌파"


# ---------------------------------------------------------------- 1. 실전 신호 누적 기록

def update_log(out_dir: Path, frames: dict, names: dict, today: str,
               key: str = BASE_KEY, label: str = "하락장 1번", fname: str = "signals_log.csv",
               since: str = "2026-12-25", other_key: str | None = None) -> list[str]:
    path = out_dir / fname
    cols = ["signal_date", "ticker", "name", "entry_date", "entry_price", "target_price", "deadline", "status", "result_date"]
    log = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else pd.DataFrame(columns=cols)
    new = []
    legs, th, regime, target = parse_key(key)
    for t, (df, f) in frames.items():
        sig = signal(f, legs, th, regime)
        # 최근 15거래일 안의 신호만 새로 기록한다 (처음 켤 때도 과거 전체가 아니라 실전 기록만 쌓이게)
        recent = sig[sig].index[sig[sig].index >= df.index[max(len(df) - 15, 0)]]
        for d in recent:
            ds = f"{d:%Y-%m-%d}"
            if ((log["ticker"] == t) & (log["signal_date"] == ds)).any():
                continue
            prev = [r[0] for r in new if r[1] == t] + list(log.loc[log["ticker"] == t, "signal_date"])
            if prev and (d - pd.Timestamp(max(prev))).days <= 14:
                continue  # 직전 신호와 10거래일 안이면 같은 신호로 본다
            new.append([ds, t, names[t], "", "", "", "", "매수 대기", ""])
    # 문자열 전용 열은 pandas 버전에 따라 칸 수정이 막혀서 일반(object) 열로 새로 만든다
    log = pd.DataFrame(np.array(log.values.tolist() + new, dtype=object).reshape(-1, len(cols)), columns=cols)
    # 결과 채우기
    for i, r in log.iterrows():
        if r["status"] in ("성공", "실패") or r["ticker"] not in frames:
            continue
        df = frames[r["ticker"]][0]
        p = df.index.searchsorted(pd.Timestamp(r["signal_date"]))
        if p + 1 >= len(df):
            continue
        e = float(df["Open"].iloc[p + 1])
        log.at[i, "entry_date"] = f"{df.index[p + 1]:%Y-%m-%d}"
        log.at[i, "entry_price"] = f"{e:.2f}"
        log.at[i, "target_price"] = f"{e * (1 + target):.2f}"
        end = min(p + 1 + 10, len(df))
        log.at[i, "deadline"] = f"{df.index[p + 10]:%Y-%m-%d}" if p + 10 < len(df) else "10거래일 뒤"
        hit = np.nonzero(df["High"].to_numpy()[p + 1:end] >= e * (1 + target))[0]
        if len(hit):
            log.at[i, "status"], log.at[i, "result_date"] = "성공", f"{df.index[p + 1 + hit[0]]:%Y-%m-%d}"
        elif end - (p + 1) >= 10:
            log.at[i, "status"], log.at[i, "result_date"] = "실패", f"{df.index[end - 1]:%Y-%m-%d}"
        else:
            log.at[i, "status"] = "진행 중"
    log = log.sort_values("signal_date")
    log.to_csv(path, index=False)

    done = log[log["status"].isin(["성공", "실패"])]
    wins = int((done["status"] == "성공").sum())
    both = set()
    if other_key:  # 다른 지표 신호가 BOTH_DAYS 거래일 안에 함께 났는지 (그날 알 수 있는 방식: 그날 포함 앞뒤)
        ol, ot, orr, _ = parse_key(other_key)
        for t, (df, f) in frames.items():
            os_ = signal(f, ol, ot, orr)
            near = os_.astype(int).rolling(2 * BOTH_DAYS + 1, center=True, min_periods=1).max().astype(bool)
            for d in near[near].index:
                both.add((t, f"{d:%Y-%m-%d}"))
    L = [f"## { {'하락장 1번': '1', '하락장 2번': '1-2', '하락장 3번': '1-3', '상승장 a': '1-4', '상승장 b 후보': '1-5', '하락장 후보': '1-6'}.get(label, '1-5') }. {label} 지표 실전 누적 기록 ({since}부터, 다음 날 시가 매수 · +5% 익절 · 10거래일)", "",
         f"누적 실전 승률: **{wins / len(done) * 100:.0f}% ({wins}/{len(done)})**" if len(done)
         else "누적 실전 승률: 아직 결과가 난 신호 없음", ""]
    # 사장님 2027-01-02: 등록된 지표도 최근 3개월 실전 승률이 60% 이하면 신호 수와 상관없이 바로 탈락
    rec = done[pd.to_datetime(done["signal_date"]) >= pd.Timestamp(today) - pd.Timedelta(days=91)]
    if len(rec):
        rw = int((rec["status"] == "성공").sum())
        flag = " ⚠️ 60% 이하 → 탈락 기준" if rw / len(rec) <= 0.6 else ""
        L.insert(-1, f"최근 3개월 실전 승률: {rw / len(rec) * 100:.0f}% ({rw}/{len(rec)}){flag}")
    if len(log):
        L += ["| 신호일 | 종목 | 매수일 | 매수가 | 목표가 | 기한 | 상태 |", "|---|---|---|---|---|---|---|"]
        for _, r in log.tail(15).iloc[::-1].iterrows():
            st = r["status"] + (f" ({r['result_date']})" if isinstance(r["result_date"], str) and r["result_date"] else "")
            mark = " ⭐하락장 1·2번 겹침" if (r["ticker"], r["signal_date"]) in both else ""
            L.append(f"| {r['signal_date']} | {r['name']}{mark} | {r['entry_date'] or '-'} | {r['entry_price'] or '-'} | "
                     f"{r['target_price'] or '-'} | {r['deadline'] or '-'} | {st} |")
    return L


# ---------------------------------------------------------------- 2·3. 1번 변형 연구 + 국면별 추천

def mutate(rng, legs, th, regime):
    legs = [list(x) for x in legs]
    names = list(S.INDICATORS)
    op = rng.integers(0, 5)
    if op == 0:  # 비중 이동
        i, j = rng.choice(len(legs), 2, replace=False)
        d = rng.choice([0.05, 0.10, 0.15])
        if legs[i][2] - d >= 0.05:
            legs[i][2] -= d
            legs[j][2] += d
    elif op == 1:  # 기준선
        th = float(rng.choice([0.75, 0.80, 0.85, 0.90, 0.95]))
    elif op == 2:  # 지표 하나 바꾸기
        i = rng.integers(len(legs))
        used = {x[0] for x in legs}
        cand = [n for n in names if n not in used]
        legs[i][0] = str(rng.choice(cand))
        legs[i][1] = str(rng.choice(["trd", "rev"]))
    elif op == 3:  # 방향 뒤집기
        i = rng.integers(len(legs))
        legs[i][1] = "rev" if legs[i][1] == "trd" else "trd"
    else:  # 국면
        regime = str(rng.choice(["up", "down", "any"]))
    if rng.random() < 0.3 and len(legs) == 3:  # 가끔 지표 하나 빼기
        k = rng.integers(3)
        w = legs.pop(k)[2]
        legs[0][2] += w
    tot = sum(x[2] for x in legs)
    legs = tuple(sorted((n, m, round(w / tot * 20) / 20) for n, m, w in legs))
    if abs(sum(w for _, _, w in legs) - 1) > 1e-6 or any(w <= 0 for _, _, w in legs):
        return None
    return legs, th, regime


def tweak(rng, legs, th, regime):
    """같은 재료·같은 국면에서 수치만 바꾼다 (업그레이드 연구용)."""
    if legs and legs[0][0] == "RULE":
        conds = [list(c) for c in legs[0][1]]
        for c in conds:
            if rng.random() < 0.6:
                c[2] = round(c[2] * (1 + rng.uniform(-0.35, 0.35)), 3) if c[0] in RAW else \
                    round(min(max(c[2] + rng.uniform(-0.15, 0.15), 0.02), 0.98), 2)
        return (("RULE", tuple(tuple(c) for c in conds)),), th, regime
    legs = [list(x) for x in legs]
    if len(legs) > 1 and rng.random() < 0.6:
        i, j = rng.choice(len(legs), 2, replace=False)
        d = float(rng.choice([0.05, 0.10, 0.15]))
        if legs[i][2] - d >= 0.05:
            legs[i][2] -= d
            legs[j][2] += d
    if rng.random() < 0.6:
        th = float(rng.choice([0.75, 0.80, 0.85, 0.90, 0.95]))
    return tuple(sorted((n, m, round(w, 2)) for n, m, w in legs)), th, regime


def rule_key(legs, th, regime, target) -> str:
    if legs and legs[0][0] == "RULE":
        return "RULE:" + ",".join(f"{c}{o}{v:g}" for c, o, v in legs[0][1]) + f"@0|{regime}|{int(round(target * 100))}"
    return key_of(legs, th, regime, target)


def research_upgrade(out_dir: Path, frames: dict, hold_frames: dict, today: str, per: int = 300) -> list[str]:
    if not UPGRADE:
        return ["", "## 6. 탈락 조합 업그레이드 연구", "", "- 탈락한 조합 없음"]
    if not hold_frames:
        return ["", "⚠️ 다른 대형주 시세를 못 받아 오늘 업그레이드 연구는 건너뜀"]
    path = out_dir / "upgrade.csv"
    cols = ["date", "from", "key", "w", "n", "test_w", "test_n", "hold_p", "hold_n", "score"]
    V = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=cols)
    seen = set(V["key"])
    rng = np.random.default_rng(int(hashlib.sha256(("u" + today).encode()).hexdigest()[:8], 16))
    rows = []
    for name, key, _ in UPGRADE:
        legs, th, regime, target = parse_key(key)
        tops = [parse_key(k)[:3] for k in V[V["from"] == name].sort_values("score", ascending=False)["key"].head(10)]
        for _ in range(per):
            base = tops[rng.integers(len(tops))] if tops and rng.random() < 0.5 else (legs, th, regime)
            m = tweak(rng, *base)
            k = rule_key(*m, target)
            if k in seen:
                continue
            seen.add(k)
            w, n, wt, nt = eval_pool(frames, *m, target)
            if n < MIN_N:
                continue
            hp, hn, _hb = eval_hold(hold_frames, *m, target)
            rows.append([today, name, k, w, n, wt, nt, round(hp, 4), hn, round(hold_score(w, n, hp, hn), 4)])
    V = pd.concat([V, pd.DataFrame(rows, columns=cols)], ignore_index=True)
    V = V.sort_values("score", ascending=False).drop_duplicates("key").head(3000)
    V.to_csv(path, index=False)
    L = ["", f"## 6. 탈락 조합 업그레이드 연구 (같은 재료로 수치만 바꿈 · 오늘 {len(rows)}개)", "",
         "통과 기준: 관찰 종목 80% 이상 + 검증 구간(2024-07~) 75% 이상 + 다른 대형주 75% 이상, 각 20신호 이상. "
         "통과하면 위젯이 아니라 후보로 실전 추적.", ""]
    for name, key, gone in UPGRADE:
        sub = V[V["from"] == name]
        ok = sub[(sub.w / sub.n.clip(lower=1) >= 0.80) & (sub.test_n >= 5) & (sub.test_w / sub.test_n.clip(lower=1) >= 0.75)
                 & (sub.hold_n >= MIN_N) & (sub.hold_p >= 0.75)]
        L.append(f"- **{name}** (탈락 {gone}, 원래 {describe(key)})")
        if len(ok):
            r = ok.iloc[0]
            L.append(f"  - 🏅 업그레이드 후보: `{r['key']}` — 관찰 {_pct(r.w, r.n)}, 검증 구간 {_pct(r.test_w, r.test_n)}, 다른 대형주 {_hpct(r)}")
        elif len(sub):
            r = sub.iloc[0]
            L.append(f"  - 아직 없음. 최고: 관찰 {_pct(r.w, r.n)}, 다른 대형주 {_hpct(r)}")
        else:
            L.append("  - 아직 시험 결과 없음")
    return L


def eval_pool(frames: dict, legs, th, regime, target):
    w = n = wt = nt = 0
    for df, f in frames.values():
        for d, r in outcomes(df, signal(f, legs, th, regime), target):
            if r is None:
                continue
            w, n = w + r, n + 1
            if d >= S.SPLIT:
                wt, nt = wt + r, nt + 1
    return w, n, wt, nt


def eval_hold(frames: dict, legs, th, regime, target):
    """다른 대형주 승률 (2026-12-26 사장님 지시): 신호를 전부 합치지 않고 종목별 승률을 구한 뒤
    표본 수의 제곱근으로 가중 평균한다. 표본 많은 종목을 더 반영하되 한 종목이 결과를 좌우하지 않게 한다.
    돌려주는 값: (가중 승률, 전체 신호 수, 종목별 'TICK w/n;...')"""
    num = den = 0.0
    tot, parts = 0, []
    for t, (df, f) in frames.items():
        rs = [r for _, r in outcomes(df, signal(f, legs, th, regime), target) if r is not None]
        if not rs:
            continue
        wi, ni = sum(rs), len(rs)
        num += math.sqrt(ni) * wi / ni
        den += math.sqrt(ni)
        tot += ni
        parts.append(f"{t} {wi}/{ni}")
    return (num / den if den else 0.0), tot, ";".join(parts)


def hold_score(w, n, hp, hn):
    """순위 점수: 관찰 종목 하한과 다른 대형주(가중 승률) 하한 중 더 나쁜 쪽."""
    return min(wilson_low(w, n), wilson_low(hp * hn, hn) if hn >= MIN_N else 0.0)


COLS = ["date", "key", "w", "n", "test_w", "test_n", "hold_p", "hold_n", "hold_by", "score"]
REEVAL_OLD = 300  # 옛 합산 방식 행은 점수 상위 이만큼만 새 방식으로 다시 계산하고 나머지는 버린다


def _load_table(path: Path, hold_frames: dict) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=COLS)
    V = pd.read_csv(path)
    if "hold_p" in V.columns and not V["hold_p"].isna().any():
        return V[COLS]
    if "hold_p" not in V.columns:
        V["hold_p"], V["hold_by"] = np.nan, ""
    oldall = V[V["hold_p"].isna()].sort_values("score", ascending=False)
    old = pd.concat([oldall.head(REEVAL_OLD), oldall[oldall["key"] == BASE_KEY]]).drop_duplicates("key")
    new = V[V["hold_p"].notna()]
    rows = []
    for _, r in old.iterrows():
        legs, th, regime, _t = parse_key(r["key"])
        hp, hn, hb = eval_hold(hold_frames, legs, th, regime, 0.05) if hold_frames else (0.0, 0, "")
        rows.append([r["date"], r["key"], r["w"], r["n"], r["test_w"], r["test_n"], round(hp, 4), hn, hb,
                     round(hold_score(r["w"], r["n"], hp, hn), 4)])
    return pd.concat([new[COLS], pd.DataFrame(rows, columns=COLS)], ignore_index=True)


def _pct(a, b):
    return f"{a / b * 100:.0f}% ({int(a)}/{int(b)})" if b else "-"


def _hpct(r):
    return f"{r.hold_p * 100:.0f}% (종목 가중, 신호 {int(r.hold_n)})" if r.hold_n else "-"


def _by(r):
    hb = "" if pd.isna(r.hold_by) else str(r.hold_by)
    return " · ".join(p for p in hb.split(";") if p) or "-"


def research_variants(out_dir: Path, frames: dict, hold_frames: dict, today: str) -> list[str]:
    path = out_dir / "variants.csv"
    if not hold_frames:  # 다른 대형주 시세가 없으면 점수를 매길 수 없으니 표를 건드리지 않는다
        return ["", "⚠️ 다른 대형주 시세를 못 받아 오늘 하락장 1번 변형 연구는 건너뜀"]
    V = _load_table(path, hold_frames)
    seen = set(V["key"])
    rng = np.random.default_rng(int(hashlib.sha256(("v" + today).encode()).hexdigest()[:8], 16))
    # 출발점: 1번 + 지금까지 상위 변형들 (좋은 쪽으로 조금씩 옮겨 가는 탐색)
    seeds = [parse_key(BASE_KEY)[:3]]
    if len(V):
        for k in V.sort_values("score", ascending=False)["key"].head(20):
            seeds.append(parse_key(k)[:3])
    rows = []
    base_l, base_t, base_r, _ = parse_key(BASE_KEY)
    todo = [(base_l, base_t, base_r)] if BASE_KEY not in seen else []
    tries = 0
    while len(todo) < VARIANTS_PER_NIGHT and tries < VARIANTS_PER_NIGHT * 20:
        tries += 1
        sd = seeds[rng.integers(len(seeds))]
        m = mutate(rng, *sd)
        if m is None:
            continue
        if rng.random() < 0.3:  # 두 번 바꾸기
            m = mutate(rng, *m) or m
        k = key_of(*m, 0.05)
        if k in seen:
            continue
        seen.add(k)
        todo.append(m)
    for legs, th, regime in todo:
        w, n, wt, nt = eval_pool(frames, legs, th, regime, 0.05)
        if n < MIN_N:
            continue
        hp, hn, hb = eval_hold(hold_frames, legs, th, regime, 0.05) if hold_frames else (0.0, 0, "")
        # 점수: 관찰 종목과 다른 대형주 중 더 나쁜 쪽의 보수적 하한 (한쪽에서만 좋은 우연을 거른다)
        sc = hold_score(w, n, hp, hn)
        rows.append([today, key_of(legs, th, regime, 0.05), w, n, wt, nt, round(hp, 4), hn, hb, round(sc, 4)])
    V = pd.concat([V, pd.DataFrame(rows, columns=COLS)], ignore_index=True)
    V = V.sort_values("score", ascending=False).drop_duplicates("key").head(3000)
    V.to_csv(path, index=False)

    pct = _pct
    nh = len(hold_frames)

    base = V[V["key"] == BASE_KEY]
    L = ["", f"## 2. 하락장 1번 변형 연구 (오늘 {len(rows)}개 시험 · 누적 {len(V)}개 · +5% 목표, 10거래일)", "",
         f"점수 = 관찰 종목과 다른 대형주 {nh}개 중 더 나쁜 쪽의 보수적 승률 하한. 두 곳 모두에서 좋아야 위로 올라온다. "
         "다른 대형주 승률은 신호를 합치지 않고 종목별 승률을 표본 수의 제곱근으로 가중 평균한 값.", ""]
    if len(base):
        b = base.iloc[0]
        L.append(f"- 기준(하락장 1번): 관찰 종목 {pct(b.w, b.n)} · 검증 구간 {pct(b.test_w, b.test_n)} · 다른 대형주 {_hpct(b)}")
        L.append(f"  - 종목별: {_by(b)}")
    L += ["", "| 순위 | 변형 | 관찰 종목 | 검증 구간(2024-07~) | 다른 대형주 |", "|---|---|---|---|---|"]
    for i, (_, r) in enumerate(V.head(8).iterrows(), 1):
        L.append(f"| {i} | {'⭐ ' if r['key'] == BASE_KEY else ''}{describe(r['key'])} | {pct(r.w, r.n)} | "
                 f"{pct(r.test_w, r.test_n)} | {_hpct(r)} |")

    # 3. 국면별 추천
    L += ["", "## 3. 나스닥 국면별 추천 지표 (변형 연구 누적 결과에서 자동 선정)", "",
          "기준: 관찰 종목 승률 75% 이상 + 다른 대형주에서도 70% 이상 + 각각 독립 신호 20번 이상, 그중 점수 1위", ""]
    for reg, label in (("up", "상승장"), ("down", "하락장")):
        # 국면 무관(any) 조합은 신호가 대부분 하락장에서 나와 상승장 추천으로 쓰면 오해를 부른다 (12-28 확인:
        # 상승장 추천이던 any 조합의 신호 33개 중 상승장 신호는 3개). 그래서 그 국면 전용 조합만 고른다.
        cand = V[V["key"].str.contains(f"\\|{reg}\\|")].copy()
        cand = cand[(cand.w / cand.n >= 0.75) & (cand.hold_n >= MIN_N) & (cand.hold_p >= 0.70)]
        if cand.empty:
            L.append(f"- **나스닥 {label}**: 기준을 넘는 지표 아직 없음" + (" → 하락장 1·2·3번 사용" if reg == "down" else " → 상승장 a 사용"))
        else:
            r = cand.iloc[0]
            L.append(f"- **나스닥 {label}**: {describe(r['key'])} — 관찰 종목 {pct(r.w, r.n)}, 다른 대형주 {_hpct(r)}")
            L.append(f"  - 종목별: {_by(r)}")
    return L


# ---------------------------------------------------------------- 4. 적극 추천 종목 의견 감시

def watch_analysts(out_dir: Path, extra: list, analyst_fn, today: str) -> list[str]:
    """선정 당시 Yahoo 분포를 기준값으로 저장하고, 같은 Yahoo 자료끼리 비교한다 (출처가 달라 생기는 차이를 막기 위해)."""
    path = out_dir / "analyst_base.json"
    base = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    L = ["", "## 4. 적극 추천 종목 의견 감시 (Yahoo Finance 분포, 선정 당시와 같은 출처끼리 비교)", "",
         "선정 기준(적극 추천 절반 이상)은 S&P Global 자료였지만 매일 받을 수 없어, Yahoo 자료의 **변화**로 감시한다. "
         "적극 추천 비율이 선정 때보다 10%p 넘게 떨어지거나, 매도 의견이 생기거나, 전체 중 매수 계열(적극+매수) 비율이 70% 아래면 ⚠️.", "",
         "| 종목 | 선정 당시 (Yahoo) | 오늘 | 판정 |", "|---|---|---|---|"]
    alerts = []
    for w in extra:
        t, name = w["ticker"], w.get("name", w["ticker"])
        a = analyst_fn(t, full=True)
        if a is None:
            L.append(f"| {name} | {base.get(t, {}).get('text', '-')} | 자료 없음 | 확인 불가 |")
            continue
        sb, b, hd, sl, tot = a
        cur = {"date": today, "sb": sb, "b": b, "hold": hd, "sell": sl, "total": tot,
               "text": f"적극 {sb}/{tot} ({sb / tot * 100:.0f}%) · 매수 {b} · 보유 {hd} · 매도 {sl}"}
        if t not in base:
            base[t] = cur
        b0 = base[t]
        reasons = []
        if sb / tot < b0["sb"] / b0["total"] - 0.10:
            reasons.append("적극 추천 비율 하락")
        if sl > b0["sell"]:
            reasons.append("매도 의견 증가")
        if (sb + b) / tot < 0.70:
            reasons.append("매수 계열 70% 미만")
        if reasons:
            alerts.append(f"{name}({t})")
        L.append(f"| {name} | {b0['text']} ({b0['date']}) | {cur['text']} | {'⚠️ ' + ', '.join(reasons) if reasons else '유지'} |")
    path.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
    L.append("")
    L.append(f"**교체 필요: {', '.join(alerts)}** → Claude가 오늘 오전 새 후보를 찾아 보고" if alerts else "교체 필요 없음")
    return L


# ---------------------------------------------------------------- 5. 보조지표 2번 연구 (2026-12-25 사장님 지시)
# 1번은 나스닥 하락장 전용이라 상승장에는 쓸 지표가 없다. 2번은 1번을 고친 것이 아니라
# 처음부터 새로 조합해서 '나스닥 상승장'에서 승률 80%를 노리는 별도 지표다 (사장님: "1번이 하락장에 강하다면 상승장에 강한 지표").

def _random_combo(rng):
    names = list(S.INDICATORS)
    k = int(rng.choice([2, 3]))
    pick = rng.choice(names, size=k, replace=False)
    modes = rng.choice(["trd", "rev"], size=k)
    cuts = np.sort(rng.choice(np.arange(1, 20), size=k - 1, replace=False))
    parts = np.diff(np.concatenate([[0], cuts, [20]])) / 20
    legs = tuple(sorted((str(n), str(m), round(float(w), 2)) for n, m, w in zip(pick, modes, parts)))
    th = float(rng.choice([0.75, 0.80, 0.85, 0.90, 0.95]))
    return legs, th, "up"


def research_second(out_dir: Path, frames: dict, hold_frames: dict, today: str) -> list[str]:
    path = out_dir / "indicator2.csv"
    if not hold_frames:  # 다른 대형주 시세가 없으면 점수를 매길 수 없으니 표를 건드리지 않는다
        return ["", "⚠️ 다른 대형주 시세를 못 받아 오늘 상승장 b 연구는 건너뜀"]
    V = _load_table(path, hold_frames)
    seen = set(V["key"])
    rng = np.random.default_rng(int(hashlib.sha256(("i2" + today).encode()).hexdigest()[:8], 16))
    tops = [parse_key(k)[:3] for k in V.sort_values("score", ascending=False)["key"].head(20)] if len(V) else []
    todo, tries = [], 0
    while len(todo) < VARIANTS_PER_NIGHT and tries < VARIANTS_PER_NIGHT * 20:
        tries += 1
        if tops and rng.random() < 0.5:  # 절반은 지금까지 좋은 2번 후보를 조금 바꿔 본다
            m = mutate(rng, *tops[rng.integers(len(tops))])
            if m is None or m[2] != "up":
                continue
        else:
            m = _random_combo(rng)
        k = key_of(*m, 0.05)
        if k in seen:
            continue
        seen.add(k)
        todo.append(m)
    rows = []
    for legs, th, regime in todo:
        w, n, wt, nt = eval_pool(frames, legs, th, regime, 0.05)
        if n < MIN_N:
            continue
        hp, hn, hb = eval_hold(hold_frames, legs, th, regime, 0.05) if hold_frames else (0.0, 0, "")
        # 점수: 관찰 종목과 다른 대형주 중 더 나쁜 쪽의 보수적 하한 (한쪽에서만 좋은 우연을 거른다)
        sc = hold_score(w, n, hp, hn)
        rows.append([today, key_of(legs, th, regime, 0.05), w, n, wt, nt, round(hp, 4), hn, hb, round(sc, 4)])
    V = pd.concat([V, pd.DataFrame(rows, columns=COLS)], ignore_index=True)
    V = V.sort_values("score", ascending=False).drop_duplicates("key").head(3000)
    V.to_csv(path, index=False)

    pct = _pct
    nh = len(hold_frames)

    ok = V[(V.w / V.n.clip(lower=1) >= 0.80) & (V.hold_n >= MIN_N) & (V.hold_p >= 0.75)]
    L = ["", f"## 5. 상승장 b 연구 — 나스닥 상승장용 새 지표 (오늘 {len(rows)}개 · 누적 {len(V)}개 · +5%, 10거래일)", "",
         "상승장 a(2027-01-01 확정, 급등 뒤 눌림목)와 다른 조합을 찾는다. 상승장 b 확정 기준: 관찰 종목 80% 이상 + 다른 대형주 75% 이상 + 각각 독립 신호 20번 이상.", ""]
    if ok.empty:
        L.append("**상승장 b 확정: 아직 없음** (아래는 후보)")
    else:
        r = ok.iloc[0]
        L.append(f"**🏅 상승장 b 확정 후보: {describe(r['key'])}** — 관찰 종목 {pct(r.w, r.n)}, 다른 대형주 {_hpct(r)}")
        L.append(f"  - 종목별: {_by(r)}")
    L += ["", "| 순위 | 조합 | 관찰 종목 | 검증 구간(2024-07~) | 다른 대형주 |", "|---|---|---|---|---|"]
    for i, (_, r) in enumerate(V.head(8).iterrows(), 1):
        L.append(f"| {i} | {describe(r['key'])} | {pct(r.w, r.n)} | {pct(r.test_w, r.test_n)} | {_hpct(r)} |")
    return L
