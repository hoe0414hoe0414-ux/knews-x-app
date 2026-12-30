"""차트로 정하는 손절가 (2026-12-30 사장님 지시: 이동평균선·매물대 등으로 판단).

신호가 난 날까지의 일봉에서 매수가 아래 지지선을 찾아, 그 조금 아래를 손절가로 잡는다.
  이동평균선: 20·60·120·200일선
  매물대: 최근 2년 거래량을 그날 고가~저가에 고르게 나눠 쌓았을 때 두껍게 몰린 가격대의 아래쪽 (일봉이라 근사치)
  이전 저점: 최근 2년에서 앞뒤 5일보다 낮았던 저가
매수가에 너무 붙은 지지선은 하루 흔들림에도 닿으므로 MIN_ATR 만큼은 떨어진 것 중 가장 가까운 것을 쓴다.

과거 신호 250번(1번·3번, 관찰 종목+다른 대형주, +5%/10거래일) 비교 (2026-12-30):
  손절 없음 승률 75% 평균 +2.15% / 이 방식 72% +1.75% (손절까지 평균 16%) / 고정 15% 약 70% +1.3% / 고정 10% 약 65% +0.6%
  → 어떤 손절도 평균 수익을 높이지는 못했고, 그중 차트 방식이 비슷한 폭의 고정 비율보다 나았다.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import swing_research as S

LOOKBACK = 500       # 약 2년
BINS = 60
MA_DAYS = (20, 60, 120, 200)
PIVOT = 5
BUFFER_ATR = 0.5     # 지지선 아래 여유 (하루 평균 변동폭의 배수)
MIN_ATR = 2.5        # 손절가는 매수가에서 최소 이만큼 아래
MAX_ATR = 5.0        # 이보다 먼 지지선은 쓰지 않음 → 변동폭 기준으로 대신


def supports(df: pd.DataFrame, p: int) -> list[tuple[float, str]]:
    """p일 종가까지만 보고 찾은 지지선 (가격, 이름)."""
    c = df["Close"].to_numpy()[:p + 1]
    w = df.iloc[max(0, p + 1 - LOOKBACK):p + 1]
    lo, hi, vol = (w[k].to_numpy() for k in ("Low", "High", "Volume"))
    out = [(float(c[-n:].mean()), f"{n}일선") for n in MA_DAYS if len(c) >= n]
    for i in range(PIVOT, len(lo) - PIVOT):
        if lo[i] == lo[i - PIVOT:i + PIVOT + 1].min():
            out.append((float(lo[i]), "이전 저점"))
    edges = np.linspace(lo.min(), hi.max(), BINS + 1)
    share = np.clip(np.minimum(hi[:, None], edges[1:]) - np.maximum(lo[:, None], edges[:-1]), 0, None)
    share /= np.maximum(share.sum(axis=1, keepdims=True), 1e-12)
    prof = (share * vol[:, None]).sum(axis=0)
    thick = prof >= prof.mean() * 1.3
    for i in range(BINS):
        if thick[i] and (i == 0 or not thick[i - 1]):
            out.append((float(edges[i]), "매물대"))
    return out


def stop_price(df: pd.DataFrame, p: int, entry: float, min_atr: float = MIN_ATR, max_atr: float = MAX_ATR):
    """(손절가, 근거). p = 신호가 난 날의 위치, entry = 매수가."""
    atr = float(S._atr(df.iloc[:p + 1]).iloc[-1])
    best = None
    for price, why in supports(df, p):
        stop = price - BUFFER_ATR * atr
        if min_atr * atr <= entry - stop <= max_atr * atr and stop > 0 and (best is None or stop > best[0]):
            best = (stop, f"{why} 아래")
    return best or (max(entry - min_atr * atr, 0.01), "지지선 없음, 변동폭 기준")
