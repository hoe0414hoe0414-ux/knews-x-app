"""관찰 종목별 보조지표 성적표 (매일 새벽, swing_research.py 다음에 실행).

stock/swing_watchlist.yaml 의 종목마다
  1) 우리가 만든 보조지표(하락장 1·2번, K1~K3, K2+공포, 반등B)의 과거 승률과 오늘 신호
  2) 새벽 연구에서 쌓인 상위 조합 중 그 종목에 가장 잘 맞는 조합
  3) 분석가 의견(적극 추천 비율)
을 정리해 REPORT_DIR/watch/latest.md, watch/YYYY-MM-DD.md 로 저장한다.

승률은 '독립 신호' 기준: 같은 종목에서 직전 신호 뒤 10거래일 안에 다시 뜬 신호는 한 번으로 묶는다.
과거 데이터 결과이며 투자 권유가 아니다.
"""

from __future__ import annotations

import math
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swing_research as S  # noqa: E402
import watch_daily as D  # noqa: E402

ROOT = Path(__file__).resolve().parent
GAP = 10
MIN_DAYS = 60  # 지표 백분위 계산에 필요한 최소 거래일


def wilson_low(w: int, n: int, z: float = 1.64) -> float:
    if n == 0:
        return 0.0
    p = w / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


# ---------------------------------------------------------------- 보조지표 정의

def _score(f, legs):
    return sum(w * (f[n] if m == "trd" else 1 - f[n]) for n, m, w in legs)


def _cross(s: pd.Series, th: float) -> pd.Series:
    return (s >= th) & (s.shift() < th)


LIBRARY = {
    # 이름: (설명, 신호 함수, 목표, 최대 보유일)
    "하락장 1번": ("나스닥 하락장 + 변동성30%·DMI낮음55%·MFI높음15% 점수 0.85 돌파 (12-24 첫 최종 통과)",
           lambda f: _cross(_score(f, [("ATRP14", "trd", .30), ("DIDIFF", "rev", .55), ("MFI14", "trd", .15)]), .85)
           & (f["regime"] == "down"), 0.05, 10),
    "하락장 2번": ("나스닥 하락장 + 20일선 아래35%·MACD높음10%·OBV약세55% 점수 0.90 돌파 (12-30 새벽 연구 검증 90%)",
           lambda f: _cross(_score(f, [("MA20DEV", "rev", .35), ("MACDH", "trd", .10), ("OBV20", "rev", .55)]), .90)
           & (f["regime"] == "down"), 0.05, 10),
    "하락장 3번": ("나스닥 하락장 + 200일선 −25% 아래·10일 −8% 급락·ADX 상위40% (2027-01-01 새벽 연구)",
               lambda f: D.signal(f, *D.parse_key(D.KEY_DOWN3)[:3]), 0.05, 10),
    "상승장 a": ("나스닥 상승장 + 20일 +13% 이상 오른 뒤 20일 고점 −10%·5일 −4% 눌림 (2027-01-01 새벽 연구)",
              lambda f: D.signal(f, *D.parse_key(D.KEY_UP_A)[:3]), 0.05, 10),
    "상승장 b 후보": ("나스닥 상승장 + 20일 +25% 이상 급등한 종목이 20일 고점 −8% 눌림 (2027-01-01 후보, 위젯 미반영)",
                 lambda f: D.signal(f, *D.parse_key(D.KEY_UP_B_CAND)[:3]), 0.05, 10),
    "하락장 후보": ("나스닥 하락장 + 변동성높음75%·볼린저높음10%·스토캐스틱낮음15% 점수 0.90 돌파 (2027-01-01 새벽 연구 새 통과, 위젯 미반영)",
               lambda f: D.signal(f, *D.parse_key(D.KEY_DOWN_CAND)[:3]), 0.05, 10),
    "K1 돌파형": ("MACD 상위20% + ADX 상위10% + ROC10 상위20%, 변동성 4%↑",
               lambda f: (f.MACDH >= .8) & (f.ADX14 >= .9) & (f.ROC10 >= .8) & (f.ATR_ABS >= .04), 0.10, 15),
    "K2 급락반등형": ("20일선 이격 하위20% + ADX 상위20% + ROC10 하위10%, 변동성 4%↑",
                 lambda f: (f.MA20DEV <= .2) & (f.ADX14 >= .8) & (f.ROC10 <= .1) & (f.ATR_ABS >= .04), 0.10, 15),
    "K3 과매도형": ("RSI·스토캐스틱 하위20% + ADX 상위10%, 변동성 4%↑",
                lambda f: (f.RSI14 <= .2) & (f.STOCH14 <= .2) & (f.ADX14 >= .9) & (f.ATR_ABS >= .04), 0.10, 15),
    "K2+공포": ("K2 + 시장 공포(VIX≥25 또는 나스닥100 60일 고점 대비 −10%)",
               lambda f: (f.MA20DEV <= .2) & (f.ADX14 >= .8) & (f.ROC10 <= .1) & (f.ATR_ABS >= .04) & f["fear"],
               0.10, 15),
    "반등B": ("20일선 이격 하위20% + DMI 하위10% + 변동성 상위20%",
             lambda f: (f.MA20DEV <= .2) & (f.DIDIFF <= .1) & (f.ATRP14 >= .8), 0.05, 10),
}


def evaluate(df: pd.DataFrame, sig: pd.Series, target: float, hold: int):
    """독립 신호별 결과. 반환: (승, 판정된 신호 수, 최근 3년 승, 최근 3년 수, 마지막 신호일, 진행 중 신호 수)"""
    o, h = df["Open"].to_numpy(), df["High"].to_numpy()
    pos = df.index.get_indexer(sig.index[sig.fillna(False).to_numpy()])
    w = n = w3 = n3 = live = 0
    last, last_day = -99, None
    cut3 = df.index[-1] - pd.Timedelta(days=365 * 3)
    for p in pos:
        if p - last <= GAP:
            last = p
            continue
        last, last_day = p, df.index[p]
        if p + 1 + hold > len(df):
            live += 1
            continue
        e = o[p + 1]
        win = int((h[p + 1:p + 1 + hold] >= e * (1 + target)).any())
        w, n = w + win, n + 1
        if df.index[p] >= cut3:
            w3, n3 = w3 + win, n3 + 1
    return w, n, w3, n3, last_day, live


def combo_signal(f: pd.DataFrame, key: str, regime_name: str) -> pd.Series:
    legs_txt, th = key.split("@")
    legs = []
    for leg in legs_txt.split("+"):
        n, m, w = leg.split(":")
        if n not in f.columns:
            return pd.Series(False, index=f.index)
        legs.append((n, m, int(w) / 100))
    return _cross(_score(f, legs), float(th)) & (f["regime"] == regime_name)


# ---------------------------------------------------------------- 분석가 의견

def analyst(ticker: str, full: bool = False):
    """Yahoo Finance 분석가 의견 분포(이번 달). 반환: (적극추천, 전체, 분포 문자열) 또는 None"""
    try:
        import yfinance as yf

        r = yf.Ticker(ticker).recommendations
        if r is None or r.empty:
            return None
        row = r[r["period"] == "0m"].iloc[0] if "period" in r.columns and (r["period"] == "0m").any() else r.iloc[0]
        cols = ["strongBuy", "buy", "hold", "sell", "strongSell"]
        vals = [int(row.get(c, 0) or 0) for c in cols]
        total = sum(vals)
        if total == 0:
            return None
        if full:
            return vals[0], vals[1], vals[2], vals[3] + vals[4], total
        return vals[0], total, f"적극매수 {vals[0]} · 매수 {vals[1]} · 보유 {vals[2]} · 매도 {vals[3] + vals[4]}"
    except Exception as e:  # noqa: BLE001
        print(f"{ticker} 분석가 의견 실패: {e}", file=sys.stderr)
        return None


# ---------------------------------------------------------------- 실행

_FEAR = {}


def fear_series(index: pd.DatetimeIndex) -> pd.Series:
    try:
        if "s" not in _FEAR:
            _FEAR["s"] = _load_fear()
        return _FEAR["s"].reindex(index).ffill().fillna(False).astype(bool)
    except Exception as e:  # noqa: BLE001
        print(f"공포 지표 실패: {e}", file=sys.stderr)
        return pd.Series(False, index=index)


def _load_fear() -> pd.Series:
    import yfinance as yf

    vix = yf.Ticker("^VIX").history(period="11y")["Close"].dropna()
    q = yf.Ticker("QQQ").history(period="11y")["Close"].dropna()
    for x in (vix, q):
        x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
    dd = q / q.rolling(60).max() - 1
    idx = vix.index.union(dd.index)
    return (vix.reindex(idx).ffill() >= 25) | (dd.reindex(idx).ffill() <= -0.10)


def main():
    out = Path(os.getenv("REPORT_DIR", "swing-research")) / "watch"
    out.mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((ROOT / "swing_watchlist.yaml").read_text(encoding="utf-8"))
    watch = cfg.get("watch", []) + (cfg.get("extra") or [])
    today = datetime.now(S.KST).strftime("%Y-%m-%d")

    data, nq = S.fetch([w["ticker"] for w in watch])
    reg = S.regime(nq)

    res_path = out.parent / "results.csv"
    combos = pd.DataFrame()
    if res_path.exists():
        r = pd.read_csv(res_path)
        if "target" not in r.columns:
            r["target"] = 10
        r = r[(r["train_n"] >= S.MIN_TRAIN_N) & (r["test_n"] >= S.MIN_TEST_N)].copy()
        r["score"] = [wilson_low(a + b, c + d) for a, b, c, d in
                      zip(r["train_win"], r["test_win"], r["train_n"], r["test_n"])]
        combos = r.sort_values("score", ascending=False).drop_duplicates(["combo", "regime", "target"]) \
                  .groupby("target", group_keys=False).head(150)

    L = [f"# 관찰 종목별 보조지표 성적표 {today}", "",
         f"오늘 나스닥 국면: **{'상승장' if reg.iloc[-1] == 'up' else '하락장'}** · "
         "승률 = 독립 신호(10거래일 안 연속 신호는 1번) 기준, 다음 날 시가 매수 · 목표가 지정가 익절", ""]
    # 지표 이름 체계 (2026-12-31 사장님): 하락장 지표는 1·2·3번, 상승장 지표는 a·b·c
    L += ["## 지표 체계 (하락장 1·2·3번 / 상승장 a·b·c, 모두 +5% 목표 · 최대 10거래일)", "",
          "| 국면 | 이름 | 조건 | 상태 |", "|---|---|---|---|",
          f"| 하락장 | 1번 | {D.describe(D.BASE_KEY)} | 사용 중 |",
          f"| 하락장 | 2번 | {D.describe(D.KEY3)} | 사용 중 (옛 이름 3번) |",
          f"| 하락장 | 3번 | {D.describe(D.KEY_DOWN3)} | 사용 중 (2027-01-01 확정) |",
          f"| 상승장 | a | {D.describe(D.KEY_UP_A)} | 사용 중 (2027-01-01 확정) |",
          f"| 상승장 | b 후보 | {D.describe(D.KEY_UP_B_CAND)} | 추적 관찰 (위젯 미반영) |",
          f"| 하락장 | 후보 | {D.describe(D.KEY_DOWN_CAND)} | 추적 관찰 (위젯 미반영) |", ""]
    lib_names = list(LIBRARY)
    L += ["## 한눈에 보기 (전체 기간 승률 · 신호 수, 🔔 = 오늘 신호)", "",
          "'가장 잘 맞는 지표' = 신호 5번 이상인 것 중 보수적 승률 하한이 가장 높은 것", "",
          "| 종목 | " + " | ".join(lib_names) + " | 가장 잘 맞는 지표 |",
          "|---" * (len(lib_names) + 2) + "|"]
    detail = []
    today_hits = []
    frames, names = {}, {}
    for w in watch:
        t, name = w["ticker"], w.get("name", w["ticker"])
        df = data.get(t)
        if df is None or len(df) < MIN_DAYS + 5:
            days = 0 if df is None else len(df)
            L.append(f"| {name} | " + " | ".join(["-"] * len(lib_names))
                     + f" | 데이터 부족 (상장 {MIN_DAYS}거래일 미만) |")
            detail += [f"### {name} ({t})", "", f"- 상장 {MIN_DAYS}거래일이 안 돼 아직 지표를 계산할 수 없음. "
                       "충분히 쌓이면 자동으로 포함.", ""]
            continue
        f = S.indicators(df)
        f["ATR_ABS"] = S._atr(df) / df["Close"]
        f["regime"] = reg.reindex(f.index, method="ffill")
        f["fear"] = fear_series(f.index)
        f = f.dropna(subset=list(S.INDICATORS) + ["regime"])
        df = df.loc[f.index]
        frames[t], names[t] = (df, f), name
        cells, rows, best = [], [], None
        for nm, (desc, fn, tg, hold) in LIBRARY.items():
            sig = fn(f)
            wn, n, w3, n3, last_day, live = evaluate(df, sig, tg, hold)
            now = bool(sig.iloc[-1])
            if now:
                today_hits.append(f"{name}: {nm}")
            rate = f"{wn / n * 100:.0f}% ({wn}/{n})" if n else "신호 없음"
            cells.append(("🔔 " if now else "") + (f"{wn / n * 100:.0f}%·{n}" if n else "-"))
            r3 = f"{w3 / n3 * 100:.0f}% ({w3}/{n3})" if n3 else "-"
            lastd = f"{last_day:%Y-%m-%d}" if last_day is not None else "-"
            note = (f"진행 중 {live}건" if live else "") + (" · 🔔 오늘" if now else "")
            rows.append(f"| {nm} (+{int(tg * 100)}%·{hold}일) | {rate} | {r3} | {lastd} | {note} |")
            if n >= 5 and (best is None or wilson_low(wn, n) > best[0]):
                best = (wilson_low(wn, n), nm, wn, n)
        # 새벽 연구 상위 조합 중 이 종목에 가장 잘 맞는 것
        fit = []
        for _, c in combos.iterrows():
            sig = combo_signal(f, c["combo"], c["regime"])
            wn, n, w3, n3, last_day, live = evaluate(df, sig, c["target"] / 100, S.HOLD)
            if n >= 10:
                fit.append((wilson_low(wn, n), c, wn, n, bool(sig.iloc[-1])))
        fit.sort(key=lambda x: -x[0])
        best_txt = f"{best[1]} {best[2] / best[3] * 100:.0f}% ({best[3]}번)" if best else "신호 부족"
        L.append(f"| {name} | " + " | ".join(cells) + f" | {best_txt} |")
        detail += [f"### {name} ({t}) · 데이터 {df.index[0]:%Y-%m-%d} ~ {df.index[-1]:%Y-%m-%d}", "",
                   "| 보조지표 | 전체 승률 | 최근 3년 | 마지막 신호 | 비고 |", "|---|---|---|---|---|"] + rows
        if fit:
            detail += ["", "새벽 연구 상위 조합 중 이 종목에서 성적이 좋은 것 (신호 10번 이상). "
                       "수백 개 중 이 종목에 맞춰 고른 것이라 실제보다 좋게 보일 수 있음:"]
            for sc, c, wn, n, now in fit[:3]:
                detail.append(f"- {'🔔 오늘 신호 · ' if now else ''}[+{c['target']}% · {'상승장' if c['regime'] == 'up' else '하락장'}] "
                              f"{S.describe(c['combo'])}: {wn / n * 100:.0f}% ({wn}/{n})")
        detail.append("")

    L += ["", "## 오늘 신호", ""] + ([f"- 🔔 {h}" for h in today_hits] or ["- 없음"])

    # ---- 매일 새벽 할 일 4가지 (2026-12-25 사장님 지시)
    L += [""] + D.update_log(out, frames, names, today, other_key=D.KEY3)
    L += [""] + D.update_log(out, frames, names, today, key=D.KEY3, label="하락장 2번", fname="signals_log3.csv",
                             since="2026-12-30", other_key=D.BASE_KEY)
    L += [""] + D.update_log(out, frames, names, today, key=D.KEY_DOWN3, label="하락장 3번", fname="signals_log_d3.csv",
                             since="2027-01-01")
    L += [""] + D.update_log(out, frames, names, today, key=D.KEY_UP_A, label="상승장 a", fname="signals_log_a.csv",
                             since="2027-01-01")
    # 사장님(2027-01-01): 새로 발견한 지표는 위젯에 넣지 말고 추적 관찰만
    L += [""] + D.update_log(out, frames, names, today, key=D.KEY_UP_B_CAND, label="상승장 b 후보",
                             fname="signals_log_bcand.csv", since="2027-01-02")
    L += [""] + D.update_log(out, frames, names, today, key=D.KEY_DOWN_CAND, label="하락장 후보",
                             fname="signals_log_dcand.csv", since="2027-01-02")
    hold_frames = {}
    try:
        hold_t = [t for t in S.HOLDOUT if t not in frames]
        hdata, _ = S.fetch(hold_t)
        for t, hdf in hdata.items():
            hf = S.indicators(hdf)
            hf["regime"] = reg.reindex(hf.index, method="ffill")
            hf = hf.dropna(subset=list(S.INDICATORS) + ["regime"])
            hold_frames[t] = (hdf.loc[hf.index], hf)
    except Exception as e:  # noqa: BLE001
        print(f"다른 대형주 시세 실패: {e}", file=sys.stderr)
    L += D.research_variants(out, frames, hold_frames, today)
    L += D.research_second(out, frames, hold_frames, today)
    L += D.watch_analysts(out, cfg.get("extra") or [], analyst, today)

    # 분석가 의견
    L += ["", "## 분석가 의견 (Yahoo Finance, 이번 달 의견 분포)", "",
          "Yahoo는 '적극 추천'을 다른 곳(S&P Global 등)보다 훨씬 적게 집계함. 비율은 종목끼리 비교용으로만 볼 것.", "",
          "| 종목 | 적극 추천 비율 | 분포 |", "|---|---|---|"]
    for w in watch:
        a = analyst(w["ticker"])
        L.append(f"| {w.get('name', w['ticker'])} | " + (f"{a[0] / a[1] * 100:.0f}% ({a[0]}/{a[1]})" if a else "-")
                 + f" | {a[2] if a else '자료 없음'} |")
    picks = []
    have = {w["ticker"] for w in watch}
    for t in cfg.get("screen", []):
        if t in have:
            continue
        a = analyst(t)
        if a and a[1] >= 10:
            picks.append((a[0] / a[1], t, a))
    picks.sort(reverse=True)
    n50 = sum(r >= 0.5 for r, _, _ in picks)
    L += ["", f"### 적극 추천 비율 상위 (후보 {len(cfg.get('screen', []))}개 중 분석가 10명 이상, 절반 이상 {n50}개)", ""]
    L += [f"- {'⭐ ' if r >= 0.5 else ''}{t}: {r * 100:.0f}% ({a[0]}/{a[1]}) · {a[2]}" for r, t, a in picks[:15]] or ["- 없음"]

    L += ["", "## 종목별 상세", ""] + detail
    L += ["## 보조지표 설명", ""] + [f"- **{k}**: {v[0]} → +{int(v[2] * 100)}% 목표, 최대 {v[3]}거래일"
                                    for k, v in LIBRARY.items()]
    L += ["", "> 과거 데이터 결과. 수수료·슬리피지 미반영. 투자 권유 아님."]
    md = "\n".join(L) + "\n"
    (out / f"{today}.md").write_text(md, encoding="utf-8")
    (out / "latest.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
