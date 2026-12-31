"""매일 새벽 스윙(3~10거래일) 보조지표 조합 연구.

대상: stock/swing_watchlist.yaml 의 관찰 종목 10개 (watch + extra)
  (2026-12-18~12-25는 테슬라·스페이스X·팔란티어·엔비디아 4종목 기준이었다)
목표: "매수 후 10거래일 안에 +10% 이상" 이 나오는 매수 타점을, 승률 80% 이상으로 찾는 지표 조합.

방법 (매일 밤 조합을 바꿔 가며 조금씩 연구하고, 결과를 누적한다)
1. 기존 보조지표 12개를 계산하고, 종목별로 최근 1년(252일) 안에서의 위치(0~1 백분위)로 바꾼다.
   - 같은 지표라도 "낮을 때 산다(역추세)"와 "높을 때 산다(추세)" 두 방향이 있다.
2. 그날 날짜로 정해지는 난수로 2~3개 지표, 방향, 비중(5% 단위)을 뽑아 합성 점수를 만든다.
   점수가 기준선(0.80/0.85/0.90/0.95)을 아래에서 위로 넘는 날을 매수 신호로 본다.
3. 신호 다음 날 시가에 사서, 그날부터 10거래일 안에 고가가 +10%에 닿으면 성공(지정가 익절 가정).
   같은 기간 동안 최대 하락폭도 함께 기록한다.
4. 나스닥 종합지수가 50일선 위이고 50일선이 오르는 중이면 '상승장', 아니면 '하락장'으로 나눠 따로 집계한다.
5. 과최적화를 막으려고 2024-07-01 이전(학습)과 이후(검증)를 나눠, 두 구간 모두에서 승률을 본다.
   검증 구간 승률 80% 이상 + 신호 수가 충분한 조합만 '통과'로 친다.

결과: REPORT_DIR(기본 swing-research/)에
  latest.md, reports/YYYY-MM-DD.md, results.csv(신호가 충분했던 조합 중 성적 상위 5000개), tested.txt(중복 방지)

※ 과거 데이터로 찾은 규칙은 앞으로도 맞는다는 보장이 없다. 투자 권유가 아니다.
"""

from __future__ import annotations

import csv
import hashlib
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

KST = timezone(timedelta(hours=9))
OLD_TICKERS = {"TSLA": "테슬라", "SPCX": "스페이스X", "PLTR": "팔란티어", "NVDA": "엔비디아"}  # 2026-12-25까지


def _load_watchlist() -> dict[str, str]:
    """2026-12-26 사장님 지시: 연구 대상을 관찰 종목 10개(swing_watchlist.yaml)로 맞춘다."""
    try:
        import yaml
        cfg = yaml.safe_load((Path(__file__).resolve().parent / "swing_watchlist.yaml").read_text(encoding="utf-8"))
        items = (cfg.get("watch") or []) + (cfg.get("extra") or [])
        got = {w["ticker"]: w.get("name", w["ticker"]) for w in items}
        if got:
            return got
    except Exception as e:  # noqa: BLE001
        print(f"관찰 종목 파일 읽기 실패, 예전 4종목으로 진행: {e}", file=sys.stderr)
    return dict(OLD_TICKERS)


TICKERS = _load_watchlist()
UNIVERSE = " ".join(sorted(TICKERS))          # results.csv 의 universe 열 (어느 종목 묶음 기준 성적인지)
OLD_UNIVERSE = " ".join(sorted(OLD_TICKERS))
NASDAQ = "^IXIC"
TARGET = 0.10          # +10% (기본 목표)
TARGETS = (0.05, 0.07, 0.10)  # 2026-12-20부터 +5%·+7%도 함께 집계
HOLD = 10              # 최대 10거래일
MIN_HOLD_NOTE = 3      # 스윙 최소 보유 3일 (성공 시점 분포 참고용)
THRESHOLDS = (0.80, 0.85, 0.90, 0.95)
SPLIT = pd.Timestamp("2024-07-01")
COMBOS_PER_NIGHT = int(os.getenv("COMBOS_PER_NIGHT", "2000"))
WIN_GOAL = 0.80
MIN_TRAIN_N = 15
MIN_TEST_N = 8

INDICATORS = {
    "RSI14": "RSI(14)",
    "STOCH14": "스토캐스틱 %K(14)",
    "CCI20": "CCI(20)",
    "MFI14": "MFI(14)",
    "BBPB20": "볼린저 %B(20,2)",
    "MACDH": "MACD 히스토그램(÷ATR)",
    "MA20DEV": "20일선 이격도(÷ATR)",
    "DIDIFF": "DMI(+DI − −DI)",
    "ADX14": "ADX(14)",
    "OBV20": "OBV 20일 기울기",
    "VOLR20": "거래량 / 20일 평균",
    "ROC10": "ROC(10)",
    "ATRP14": "변동성 ATR(14)/종가",  # 2026-12-20 추가: +10% 도달에 가장 큰 영향
}
MODES = {"rev": "낮을 때", "trd": "높을 때"}
# 2026-12-21 추가: 4종목에서 80%가 나온 조합이 다른 대형주에서도 통하는지 보는 3단계 검증용.
# (12-21 확인: 4종목 +5% 통과 조합 4개가 이 종목들에서는 기준선 이하 → 과최적화 걸러내기 필요)
# 2026-12-26: AVGO가 관찰 종목이 되어 ORCL로 바꿈. 관찰 종목과 겹치는 종목은 자동으로 뺀다.
HOLDOUT = [t for t in ["AMD", "META", "AMZN", "ORCL", "NFLX", "MU", "GOOGL", "AAPL", "MSFT", "SMCI"] if t not in TICKERS]
HOLDOUT_MIN_N = 30
HOLDOUT_EDGE = 0.10   # 다른 대형주에서 기준선보다 10%p 이상 높아야 최종 통과


# ---------------------------------------------------------------- 데이터

def fetch(tickers=None) -> tuple[dict[str, pd.DataFrame], pd.Series]:
    import yfinance as yf

    data = {}
    for t in (tickers or TICKERS):
        try:
            df = yf.Ticker(t).history(period="10y", auto_adjust=True)
        except Exception as e:  # noqa: BLE001
            print(f"{t} 시세 실패: {e}", file=sys.stderr)
            continue
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
        if len(df) < 60:
            print(f"{t}: 데이터 {len(df)}일 - 너무 짧아 제외", file=sys.stderr)
            continue
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        data[t] = df
    nq = yf.Ticker(NASDAQ).history(period="11y", auto_adjust=True)["Close"].dropna()
    nq.index = pd.to_datetime(nq.index).tz_localize(None).normalize()
    return data, nq


# ---------------------------------------------------------------- 지표

def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    out = pd.DataFrame(index=df.index)
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    out["RSI14"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    ll, hh = l.rolling(14).min(), h.rolling(14).max()
    out["STOCH14"] = (c - ll) / (hh - ll).replace(0, np.nan)
    tp = (h + l + c) / 3
    md = tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    out["CCI20"] = (tp - tp.rolling(20).mean()) / (0.015 * md.replace(0, np.nan))
    mf = tp * v
    pos = mf.where(tp > tp.shift(), 0).rolling(14).sum()
    neg = mf.where(tp < tp.shift(), 0).rolling(14).sum()
    out["MFI14"] = 100 - 100 / (1 + pos / neg.replace(0, np.nan))
    ma20, sd20 = c.rolling(20).mean(), c.rolling(20).std()
    out["BBPB20"] = (c - (ma20 - 2 * sd20)) / (4 * sd20).replace(0, np.nan)
    atr = _atr(df)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    out["MACDH"] = (macd - macd.ewm(span=9, adjust=False).mean()) / atr
    out["MA20DEV"] = (c - ma20) / atr
    upm, dnm = h.diff(), -l.diff()
    pdm = upm.where((upm > dnm) & (upm > 0), 0.0)
    ndm = dnm.where((dnm > upm) & (dnm > 0), 0.0)
    pdi = 100 * pdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    ndi = 100 * ndm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    out["DIDIFF"] = pdi - ndi
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    out["ADX14"] = dx.ewm(alpha=1 / 14, adjust=False).mean()
    obv = (np.sign(d).fillna(0) * v).cumsum()
    out["OBV20"] = (obv - obv.shift(20)) / v.rolling(20).mean().replace(0, np.nan)
    out["VOLR20"] = v / v.rolling(20).mean().replace(0, np.nan)
    out["ROC10"] = c.pct_change(10)
    out["ATRP14"] = atr / c
    # 종목·시기마다 값의 크기가 달라서, 최근 252일 안에서의 백분위(0~1)로 통일한다 (상장 초기는 최소 60일)
    pr = out.rolling(252, min_periods=60).rank(pct=True)
    # 원래 값 그대로 쓰는 규칙형 지표용 (2027-01-01 상승장 a·하락장 3번). 백분위로 바꾸지 않고, INDICATORS 에도 넣지 않는다.
    pr["DD20"] = c / h.rolling(20).max() - 1          # 20일 고점 대비 하락폭
    pr["RET5"] = c.pct_change(5)
    pr["RET10"] = c.pct_change(10)
    pr["RET20"] = c.pct_change(20)
    pr["MA200D"] = c / c.rolling(200).mean() - 1      # 200일선 대비 이격
    return pr


def outcomes(df: pd.DataFrame, target: float = TARGET) -> pd.DataFrame:
    """i일 신호 → i+1일 시가 매수. i+1 ~ i+HOLD일 중 고가가 +target에 닿으면 성공."""
    o, h, l = df["Open"].to_numpy(), df["High"].to_numpy(), df["Low"].to_numpy()
    n = len(df)
    win = np.full(n, np.nan)
    days = np.full(n, np.nan)
    mdd = np.full(n, np.nan)
    for i in range(n - HOLD - 1):
        e = o[i + 1]
        hi = h[i + 1:i + 1 + HOLD]
        lo = l[i + 1:i + 1 + HOLD]
        hit = np.nonzero(hi >= e * (1 + target))[0]
        if len(hit):
            k = hit[0]
            win[i], days[i] = 1, k + 1
            mdd[i] = lo[:k + 1].min() / e - 1
        else:
            win[i] = 0
            mdd[i] = lo.min() / e - 1
    return pd.DataFrame({"win": win, "days": days, "mdd": mdd}, index=df.index)


def regime(nq: pd.Series) -> pd.Series:
    ma50 = nq.rolling(50).mean()
    return ((nq > ma50) & (ma50 > ma50.shift(10))).map({True: "up", False: "down"})


# ---------------------------------------------------------------- 조합

def parse_key(key: str):
    legs, th = key.split("@")
    out = []
    for leg in legs.split("+"):
        n, m, w = leg.split(":")
        out.append((n, m, int(w) / 100))
    return tuple(sorted(out)), float(th)


def combo_key(c) -> str:
    return "+".join(f"{n}:{m}:{int(round(w * 100))}" for n, m, w in c[0]) + f"@{c[1]:.2f}"


def sample_combos(seed: int, tested: set[str], count: int):
    rng = np.random.default_rng(seed)
    names = list(INDICATORS)
    combos, tries = [], 0
    while len(combos) < count and tries < count * 50:
        tries += 1
        k = int(rng.choice([2, 3]))
        pick = rng.choice(names, size=k, replace=False)
        modes = rng.choice(list(MODES), size=k)
        steps = 20  # 5% 단위
        cuts = np.sort(rng.choice(np.arange(1, steps), size=k - 1, replace=False))
        parts = np.diff(np.concatenate([[0], cuts, [steps]])) / steps
        legs = tuple(sorted(zip(pick.tolist(), modes.tolist(), parts.round(2).tolist())))
        for th in THRESHOLDS:
            c = (legs, th)
            key = combo_key(c)
            if key not in tested:
                tested.add(key)
                combos.append(c)
    return combos


def wilson_low(w: int, n: int, z: float = 1.64) -> float:
    if n == 0:
        return 0.0
    p = w / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def evaluate(combos, panel: pd.DataFrame):
    """panel: 전 종목을 이어 붙인 표 (지표 백분위, 결과, 국면, 학습/검증 구분)."""
    rows = []
    tick = panel["ticker"].to_numpy()
    same_prev = np.r_[False, tick[1:] == tick[:-1]]
    for legs, th in combos:
        s = np.zeros(len(panel))
        for name, mode, w in legs:
            x = panel[name].to_numpy()
            s = s + w * (x if mode == "trd" else 1 - x)
        prev = np.r_[np.nan, s[:-1]]
        sig = (s >= th) & (prev < th) & same_prev & ~np.isnan(panel["win"].to_numpy())
        if not sig.any():
            continue
        for tg in TARGETS:
            sub = panel[sig].copy()
            sfx = f"_{int(tg * 100)}"
            sub["win"], sub["days"], sub["mdd"] = sub["win" + sfx], sub["days" + sfx], sub["mdd" + sfx]
            for reg in ("up", "down"):
                r = sub[sub["regime"] == reg]
                tr, te = r[~r["test"]], r[r["test"]]
                if len(tr) < MIN_TRAIN_N or len(te) < MIN_TEST_N:  # 신호가 너무 적으면 판단 불가 → 저장 안 함
                    continue
                rows.append({
                    "combo": combo_key((legs, th)), "regime": reg, "target": int(tg * 100),
                    "train_n": len(tr), "train_win": int(tr["win"].sum()),
                    "test_n": len(te), "test_win": int(te["win"].sum()),
                    "avg_days": round(float(r.loc[r["win"] == 1, "days"].mean()), 1) if (r["win"] == 1).any() else "",
                    "avg_mdd": round(float(r["mdd"].mean()) * 100, 1) if len(r) else "",
                    "tickers": " ".join(f"{t}{int(g['win'].sum())}/{len(g)}" for t, g in r.groupby("ticker")),
                })
    return rows


def describe(key: str) -> str:
    legs, th = key.split("@")
    parts = []
    for leg in legs.split("+"):
        n, m, w = leg.split(":")
        parts.append(f"{INDICATORS[n]} {MODES[m]} {w}%")
    return " + ".join(parts) + f" → 점수 {th} 돌파"


def pct(w, n) -> str:
    return f"{w / n * 100:.0f}% ({w}/{n})" if n else "-"


# ---------------------------------------------------------------- 오늘 신호 (2026-12-20 연구에서 찾은 반등 규칙)

def _today_signals(panel: pd.DataFrame) -> list[str]:
    """규칙: 20일선 이격도 하위 20% + DMI 하위 10% + 변동성(ATR/종가) 상위 20%.
    2026-12-20 별도 연구: TSLA·PLTR·NVDA에서 10일 내 +5% 학습 79%/검증 85%, +10%는 55%/70%.
    다른 대형주 10개에서는 +5% 57%(기준 46%)라 종목 변동성이 클수록 잘 맞는다."""
    L = ["", "## 오늘의 반등 규칙 신호 (20일선 크게 이탈 + DMI 하락세 강함 + 변동성 상위 20%)", ""]
    for t, g in panel.groupby("ticker"):
        last = g.iloc[-1]
        ok = last["MA20DEV"] <= 0.2 and last["DIDIFF"] <= 0.1 and last["ATRP14"] >= 0.8
        L.append(f"- {TICKERS.get(t, t)} ({g.index[-1]:%m-%d} 종가 기준): "
                 + ("🔔 **신호 있음**" if ok else "신호 없음")
                 + f" · 이격도 {last['MA20DEV']:.2f}, DMI {last['DIDIFF']:.2f}, 변동성 {last['ATRP14']:.2f} (최근 1년 백분위)")
    # 2026-12-22 사장님 지시로 보관한 65% 규칙 (13개 대형주·학습/검증 모두 65% 이상, +10% 익절·최대 15일 보유)
    # 상세: Claude 프로젝트 파일 kept-indicators/65퍼센트_보조지표_보관.md
    kept = {
        "K1 돌파형": lambda x: x["MACDH"] >= 0.8 and x["ADX14"] >= 0.9 and x["ROC10"] >= 0.8,
        "K2 급락반등형": lambda x: x["MA20DEV"] <= 0.2 and x["ADX14"] >= 0.8 and x["ROC10"] <= 0.1,
        "K3 과매도형": lambda x: x["RSI14"] <= 0.2 and x["STOCH14"] <= 0.2 and x["ADX14"] >= 0.9,
    }
    L += ["", "## 보관 규칙(65%) 오늘 신호 — 변동성 ATR/종가 4% 이상일 때만, 다음 날 시가 매수·+10% 익절·최대 15일", ""]
    for t, g in panel.groupby("ticker"):
        last = g.iloc[-1]
        hits = [k for k, f in kept.items() if last["ATR_ABS"] >= 0.04 and f(last)]
        L.append(f"- {TICKERS.get(t, t)}: " + ("🔔 **" + ", ".join(hits) + "**" if hits else "신호 없음")
                 + f" (변동성 {last['ATR_ABS'] * 100:.1f}%)")
    # 2026-12-23 연구: K2가 시장 공포 구간(VIX≥25 또는 나스닥100이 60일 고점 대비 −10% 이하)에서
    # 독립 신호 승률 59% → 69~70%로 오름. 오늘 시장이 그 구간인지 함께 표시한다.
    try:
        import yfinance as yf
        vix = float(yf.Ticker("^VIX").history(period="5d")["Close"].dropna().iloc[-1])
        q = yf.Ticker("QQQ").history(period="6mo")["Close"].dropna()
        qdd = float(q.iloc[-1] / q.iloc[-60:].max() - 1)
        fear = vix >= 25 or qdd <= -0.10
        L.append(f"- 시장 공포 구간: {'**예**' if fear else '아니오'} (VIX {vix:.1f}, 나스닥100 60일 고점 대비 {qdd * 100:+.1f}%)"
                 " — 공포 구간에서 K2 신호는 과거 승률 약 70%")
    except Exception as e:  # noqa: BLE001
        L.append(f"- 시장 공포 구간: 확인 실패 ({e.__class__.__name__})")
    return L


# ---------------------------------------------------------------- 다른 대형주 검증 (3단계)

def _holdout_panel(reg: pd.Series) -> pd.DataFrame | None:
    try:
        data, _ = fetch(HOLDOUT)
    except Exception as e:  # noqa: BLE001
        print(f"다른 대형주 시세 실패: {e}", file=sys.stderr)
        return None
    frames = []
    for t, df in data.items():
        f = indicators(df)
        for tg in TARGETS:
            f = f.join(outcomes(df, tg)[["win"]].rename(columns={"win": f"win_{int(tg * 100)}"}))
        f["regime"] = reg.reindex(f.index, method="ffill")
        f["ticker"] = t
        frames.append(f.dropna(subset=list(INDICATORS) + ["regime"]))
    return pd.concat(frames) if frames else None


def ticker_weighted_rate(stats) -> tuple[float, float]:
    """종목별 승률의 가중 평균 (2026-12-26 사장님 지시: 사례를 다 더하지 말고 종목별 승률을 평균,
    표본 수에 따라 반영 비율을 둔다). 가중치 = 신호 수의 제곱근
    (신호 수에 정비례로 가중하면 그냥 다 더한 승률과 같아지므로). 기준선도 같은 가중치로 평균한다.
    stats: [(승리 수, 신호 수, 그 종목 기준선 승률), ...] → (가중 승률, 가중 기준선). 신호 0인 종목은 뺀다."""
    rows = [(w / n, b, math.sqrt(n)) for w, n, b in stats if n > 0]
    if not rows:
        return 0.0, 0.0
    tot = sum(k for _, _, k in rows)
    return sum(p * k for p, _, k in rows) / tot, sum(b * k for _, b, k in rows) / tot


def _holdout_eval(hp, key: str, target: int, regime_name: str) -> tuple[int, int, float, float]:
    """→ (승리 합, 신호 합, 종목별 가중 승률, 같은 가중치의 기준선)"""
    if hp is None:
        return 0, 0, 0.0, 0.0
    legs_txt, th = key.split("@")
    s = np.zeros(len(hp))
    for leg in legs_txt.split("+"):
        n, m, w = leg.split(":")
        x = hp[n].to_numpy()
        s = s + int(w) / 100 * (x if m == "trd" else 1 - x)
    th = float(th)
    tick = hp["ticker"].to_numpy()
    prev = np.r_[np.nan, s[:-1]]
    winc = hp[f"win_{target}"].to_numpy()
    in_reg = (hp["regime"] == regime_name).to_numpy() & ~np.isnan(winc)
    sig = (s >= th) & (prev < th) & np.r_[False, tick[1:] == tick[:-1]] & in_reg
    stats = []
    for t in np.unique(tick):
        m = tick == t
        if (m & in_reg).any():
            stats.append((int(winc[sig & m].sum()), int((sig & m).sum()), float(winc[m & in_reg].mean())))
    rate, base = ticker_weighted_rate(stats)
    return int(winc[sig].sum()), int(sig.sum()), rate, base


# ---------------------------------------------------------------- 실행

def main():
    out = Path(os.getenv("REPORT_DIR", "swing-research"))
    (out / "reports").mkdir(parents=True, exist_ok=True)
    today = datetime.now(KST).strftime("%Y-%m-%d")

    data, nq = fetch()
    if not data:
        sys.exit("시세를 하나도 받지 못했습니다")
    reg = regime(nq)
    frames, base = [], {}
    for t, df in data.items():
        f = indicators(df).join(outcomes(df))
        for tg in TARGETS:
            f = f.join(outcomes(df, tg).add_suffix(f"_{int(tg * 100)}"))
        f["ATR_ABS"] = (_atr(df) / df["Close"]).reindex(f.index)
        f["regime"] = reg.reindex(f.index, method="ffill")
        f["ticker"] = t
        f["test"] = f.index >= SPLIT
        f = f.dropna(subset=list(INDICATORS) + ["regime"])
        frames.append(f)
        done = f.dropna(subset=["win"])
        base[t] = (int(done["win"].sum()), len(done), df.index[0].strftime("%Y-%m-%d"), df.index[-1].strftime("%Y-%m-%d"))
    panel = pd.concat(frames)
    nq_now = reg.iloc[-1]
    hold_panel = _holdout_panel(reg)

    tested_path = out / "tested.txt"
    uni_path = out / "universe.txt"
    res_path = out / "results.csv"
    old_uni = uni_path.read_text(encoding="utf-8").strip() if uni_path.exists() else OLD_UNIVERSE
    retest = []
    if old_uni != UNIVERSE:
        # 종목 묶음이 바뀐 첫날: 예전 시험 이력은 보관 파일로 옮기고, 예전에 성적이 남은 조합을 새 종목으로 모두 다시 시험한다.
        # 다시 시험한 결과는 같은 조합·국면·목표의 예전 줄을 덮어쓴다 (2026-12-26 사장님: 중복되면 최신으로).
        if tested_path.exists():
            tested_path.rename(out / f"tested_until_{today}.txt")
        if res_path.exists():
            retest = [parse_key(k) for k in pd.read_csv(res_path)["combo"].dropna().unique()]
        print(f"종목 묶음 변경: [{old_uni}] → [{UNIVERSE}], 예전 조합 {len(retest)}개 다시 시험")
    tested = set(tested_path.read_text().split()) if tested_path.exists() else set()
    tested |= {combo_key(c) for c in retest}
    seed = int(hashlib.sha256(today.encode()).hexdigest()[:8], 16)
    combos = retest + sample_combos(seed, tested, COMBOS_PER_NIGHT)
    n_retest = len(retest)
    rows = evaluate(combos, panel)
    for r in rows:
        r["date"] = today
        r["universe"] = UNIVERSE
    tested_path.write_text("\n".join(sorted(tested)))
    uni_path.write_text(UNIVERSE, encoding="utf-8")

    fields = ["date", "combo", "regime", "target", "train_n", "train_win", "test_n", "test_win", "avg_days", "avg_mdd",
              "tickers", "universe"]
    allres = pd.read_csv(res_path) if res_path.exists() else pd.DataFrame(columns=fields)
    if "target" not in allres.columns:  # 2026-12-20 이전 결과는 모두 +10% 목표
        allres["target"] = 10
    if "universe" not in allres.columns:  # 2026-12-25까지 결과는 예전 4종목 기준
        allres["universe"] = OLD_UNIVERSE
    allres = pd.concat([allres, pd.DataFrame(rows, columns=fields)], ignore_index=True)
    # 같은 조합·국면·목표가 겹치면 최신 결과만 남긴다
    allres = allres.drop_duplicates(["combo", "regime", "target"], keep="last")
    allres = allres[allres["regime"].isin(["up", "down"])].copy()
    allres["score"] = [wilson_low(a + b, c + d) for a, b, c, d in
                       zip(allres["train_win"], allres["test_win"], allres["train_n"], allres["test_n"])]
    allres["ok"] = ((allres["train_n"] >= MIN_TRAIN_N) & (allres["test_n"] >= MIN_TEST_N)
                    & (allres["train_win"] >= WIN_GOAL * allres["train_n"])
                    & (allres["test_win"] >= WIN_GOAL * allres["test_n"]))
    # 파일이 끝없이 커지지 않게 성적 좋은 5000줄만 남긴다 (시험 이력은 tested.txt에 따로 남아 중복 시험은 없음)
    allres = allres.sort_values("score", ascending=False).groupby("target", group_keys=False).head(5000)
    allres[fields].to_csv(res_path, index=False)
    allres_all = allres
    allres = allres[allres["universe"] == UNIVERSE]  # 보고서는 지금 종목 묶음 기준 성적만
    enough = allres[(allres["train_n"] >= MIN_TRAIN_N) & (allres["test_n"] >= MIN_TEST_N)]
    today_rows = enough[enough["date"] == today]

    L = [f"# 스윙 보조지표 연구 {today}", "",
         f"목표: 매수 다음 날 시가 기준 **10거래일 안에 +10%**, 승률 80% 이상 (+5%·+7% 목표도 함께 집계) / 대상: "
         + ", ".join(f"{TICKERS[t]}({t})" for t in data), "",
         f"오늘 나스닥 국면: **{'상승장' if nq_now == 'up' else '하락장'}** "
         "(종합지수가 50일선 위 + 50일선 상승이면 상승장)", "",
         f"오늘 시험한 조합: {len(combos)}개" + (f" (그중 {n_retest}개는 예전 4종목 기준 조합을 새 종목으로 다시 시험)" if n_retest else "")
         + f" (누적 {len(tested)}개, 지표 2~3개·비중 5% 단위·기준선 4가지)", "",
         "## 기준선: 아무 날이나 샀을 때 +10% 성공률", ""]
    for t, (bw, bn, s, e) in base.items():
        L.append(f"- {TICKERS[t]}: {pct(bw, bn)} · 데이터 {s} ~ {e}")
    L += _today_signals(panel)
    L += ["", f"## 목표 통과 조합 (학습·검증 모두 80% 이상, 신호 학습 {MIN_TRAIN_N}회·검증 {MIN_TEST_N}회 이상)", ""]
    ok = allres[allres["ok"]].sort_values("score", ascending=False).drop_duplicates(["combo", "target"])
    if ok.empty:
        L.append("아직 없음. (아래 후보는 목표에 못 미친 가장 좋은 조합)")
    else:
        L.append(f"관찰 종목 {len(TICKERS)}개 학습·검증을 통과한 조합을 다른 대형주 10개에도 적용해 본다. "
                 f"그곳에서도 기준선보다 {int(HOLDOUT_EDGE * 100)}%p 이상 높아야 🏆 최종 통과. "
                 "(다른 대형주 승률은 종목별 승률을 신호 수의 제곱근으로 가중 평균, 기준선도 같은 가중치)")
        L.append("")
    final = 0
    for _, r in ok.head(15).iterrows():
        hw, hn, hr, hb = _holdout_eval(hold_panel, r["combo"], int(r["target"]), r["regime"])
        good = hn >= HOLDOUT_MIN_N and hr >= hb + HOLDOUT_EDGE
        final += good
        htxt = (f"다른 대형주 종목별 평균 {hr * 100:.0f}% (신호 {hn}회, 기준 {hb * 100:.0f}%)" if hn
                else "다른 대형주 신호 없음")
        L.append(f"- {'🏆' if good else '✅'} [+{r['target']}% · {'상승장' if r['regime'] == 'up' else '하락장'}] "
                 f"{describe(r['combo'])}: 학습 {pct(r['train_win'], r['train_n'])}, "
                 f"검증 {pct(r['test_win'], r['test_n'])}, {htxt}")
    if not ok.empty:
        L.append("")
        L.append(f"최종 통과(🏆): {final}개" + ("" if final else f" — 관찰 종목 {len(TICKERS)}개에서만 맞는 과최적화 가능성이 큼"))
    for tg_pct, reg_name, label in [(t, g, l) for t in (10, 7, 5) for g, l in (("up", "상승장"), ("down", "하락장"))]:
        L += ["", f"## +{tg_pct}% 목표 · {label} 상위 조합 (누적, 통계적으로 보수적인 승률 하한 순)", "",
              "| 조합 | 학습 승률 | 검증 승률 | 평균 도달일 | 평균 최대하락 | 종목별 |", "|---|---|---|---|---|---|"]
        sel = enough[(enough["regime"] == reg_name) & (enough["target"] == tg_pct)]
        top = sel.sort_values("score", ascending=False).drop_duplicates("combo").head(3 if tg_pct != 10 else 5)
        for _, r in top.iterrows():
            L.append(f"| {'✅ ' if r['ok'] else ''}{describe(r['combo'])} | {pct(r['train_win'], r['train_n'])} | "
                     f"{pct(r['test_win'], r['test_n'])} | {r['avg_days']}일 | {r['avg_mdd']}% | {r['tickers']} |")
        if top.empty:
            L.append("| 신호가 충분한 조합 없음 | | | | | |")
    best_today = today_rows.sort_values("score", ascending=False).head(3)
    L += ["", "## 오늘 새로 찾은 조합 중 최고", ""]
    for _, r in best_today.iterrows():
        L.append(f"- [+{r['target']}% · {'상승장' if r['regime'] == 'up' else '하락장'}] {describe(r['combo'])}: "
                 f"학습 {pct(r['train_win'], r['train_n'])}, 검증 {pct(r['test_win'], r['test_n'])}")
    if best_today.empty:
        L.append("- 신호가 충분한 조합 없음")
    L += ["", "## 읽는 법·주의", "",
          f"- 학습 = {SPLIT:%Y-%m-%d} 이전, 검증 = 이후. 검증 승률이 학습만큼 나와야 우연이 아닐 가능성이 커진다.",
          "- 매일 수백 개를 시험하면 우연히 승률이 높게 나오는 조합이 반드시 생긴다(과최적화). "
          "신호 수가 적은 조합의 80%는 믿기 어렵다.",
          "- 스페이스X는 2026-06 상장이라 데이터가 짧아 검증 구간에만 일부 들어간다.",
          "- 성공 = 보유 기간 중 고가가 목표(+5/+7/+10%)에 닿음(지정가 익절). 수수료·슬리피지 미반영. 투자 권유 아님.",
          "- 2026-12-20부터 변동성 지표(ATR/종가)가 12개 지표에 추가돼 13개가 됐다."]
    md = "\n".join(L) + "\n"
    (out / "reports" / f"{today}.md").write_text(md, encoding="utf-8")
    (out / "latest.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
