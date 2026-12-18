"""매일 새벽 실행되는 주식 기술적 분석 리포트 생성기.

watchlist.yaml 에 적힌 지수와 종목의 최근 1년 시세를 받아서
이동평균, RSI, MACD, 볼린저밴드, 거래량, 52주 고저 위치를 계산하고
reports/YYYY-MM-DD.md 와 reports/latest.md 로 저장합니다.

※ 이 리포트는 기술적 지표를 기계적으로 정리한 참고 자료이며 투자 권유가 아닙니다.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent
KST = timezone(timedelta(hours=9))


# ---------------------------------------------------------------- 지표 계산

def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100)


def macd(close: pd.Series):
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    line = ema12 - ema26
    signal = line.ewm(span=9, adjust=False).mean()
    return line, signal, line - signal


@dataclass
class Analysis:
    ticker: str
    name: str
    date: str
    close: float
    chg_1d: float
    chg_5d: float
    chg_20d: float
    ma: dict
    rsi: float
    macd_hist: float
    macd_cross: str | None
    bb_pos: float
    vol_ratio: float | None
    high_52w: float
    low_52w: float
    score: int = 0
    signals: list = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if self.score >= 3:
            return "🟢 강세"
        if self.score >= 1:
            return "🟡 약강세"
        if self.score <= -3:
            return "🔴 약세"
        if self.score <= -1:
            return "🟠 약약세"
        return "⚪ 중립"


def analyze(ticker: str, name: str, df: pd.DataFrame) -> Analysis:
    df = df.dropna(subset=["Close"])
    if len(df) < 30:
        raise ValueError(f"데이터 부족 ({len(df)}일)")
    close = df["Close"]
    last = float(close.iloc[-1])

    def pct(n):
        return (last / float(close.iloc[-1 - n]) - 1) * 100 if len(close) > n else float("nan")

    ma = {n: float(close.rolling(n).mean().iloc[-1]) for n in (5, 20, 60, 120) if len(close) >= n}
    r = float(rsi(close).iloc[-1])
    line, sig, hist = macd(close)
    cross = None
    if hist.iloc[-2] <= 0 < hist.iloc[-1]:
        cross = "골든크로스"
    elif hist.iloc[-2] >= 0 > hist.iloc[-1]:
        cross = "데드크로스"

    mid = close.rolling(20).mean().iloc[-1]
    sd = close.rolling(20).std().iloc[-1]
    upper, lower = mid + 2 * sd, mid - 2 * sd
    bb_pos = float((last - lower) / (upper - lower) * 100) if upper != lower else 50.0

    vol_ratio = None
    if "Volume" in df and df["Volume"].iloc[-21:-1].mean() > 0:
        vol_ratio = float(df["Volume"].iloc[-1] / df["Volume"].iloc[-21:-1].mean())

    window = close.iloc[-252:]
    a = Analysis(
        ticker=ticker, name=name, date=str(df.index[-1].date()), close=last,
        chg_1d=pct(1), chg_5d=pct(5), chg_20d=pct(20), ma=ma, rsi=r,
        macd_hist=float(hist.iloc[-1]), macd_cross=cross, bb_pos=bb_pos,
        vol_ratio=vol_ratio, high_52w=float(window.max()), low_52w=float(window.min()),
    )
    score_signals(a)
    return a


def score_signals(a: Analysis) -> None:
    s, out = 0, []
    if 20 in a.ma:
        if a.close > a.ma[20]:
            s += 1; out.append("20일선 위")
        else:
            s -= 1; out.append("20일선 아래")
    if all(n in a.ma for n in (5, 20, 60)):
        if a.ma[5] > a.ma[20] > a.ma[60]:
            s += 1; out.append("정배열(5>20>60)")
        elif a.ma[5] < a.ma[20] < a.ma[60]:
            s -= 1; out.append("역배열(5<20<60)")
    if a.rsi >= 70:
        s -= 1; out.append(f"RSI 과열({a.rsi:.0f})")
    elif a.rsi <= 30:
        s += 1; out.append(f"RSI 과매도({a.rsi:.0f})")
    if a.macd_cross == "골든크로스":
        s += 2; out.append("MACD 골든크로스")
    elif a.macd_cross == "데드크로스":
        s -= 2; out.append("MACD 데드크로스")
    elif a.macd_hist > 0:
        s += 1; out.append("MACD 상승 모멘텀")
    else:
        s -= 1; out.append("MACD 하락 모멘텀")
    if a.bb_pos >= 100:
        out.append("볼린저 상단 돌파")
    elif a.bb_pos <= 0:
        out.append("볼린저 하단 이탈")
    if a.vol_ratio and a.vol_ratio >= 2:
        out.append(f"거래량 급증(평소의 {a.vol_ratio:.1f}배)")
    if a.close >= a.high_52w * 0.98:
        out.append("52주 신고가 근접")
    elif a.close <= a.low_52w * 1.02:
        out.append("52주 신저가 근접")
    a.score, a.signals = s, out


# ---------------------------------------------------------------- 데이터

def fetch(tickers: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    data = {}
    for t in tickers:
        try:
            df = yf.Ticker(t).history(period="1y", auto_adjust=True)
            if not df.empty:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                data[t] = df
        except Exception as e:  # noqa: BLE001
            print(f"[경고] {t} 조회 실패: {e}", file=sys.stderr)
    return data


# ---------------------------------------------------------------- 리포트

def fmt_price(v: float, ticker: str) -> str:
    return f"{v:,.0f}" if ticker.endswith((".KS", ".KQ")) or v >= 1000 else f"{v:,.2f}"


def fmt_pct(v: float) -> str:
    if v != v:  # NaN
        return "-"
    arrow = "▲" if v > 0 else "▼" if v < 0 else ""
    return f"{arrow}{v:+.2f}%"


def run_all(cfg: dict, data: dict[str, pd.DataFrame]):
    errors: list[str] = []

    def run(items):
        res = []
        for it in items or []:
            t, n = it["ticker"], it.get("name", it["ticker"])
            if t not in data:
                errors.append(f"{n}({t}): 시세를 받지 못함"); continue
            try:
                res.append(analyze(t, n, data[t]))
            except Exception as e:  # noqa: BLE001
                errors.append(f"{n}({t}): {e}")
        return res

    idx = run(cfg.get("indices"))
    stk = sorted(run(cfg.get("stocks")), key=lambda a: a.score, reverse=True)
    return idx, stk, errors


def build_report(idx, stk, errors, now: datetime) -> str:
    lines = [
        f"# 📈 주식 일일 분석 리포트 — {now:%Y-%m-%d} ({'월화수목금토일'[now.weekday()]})",
        "",
        f"_생성 시각: {now:%Y-%m-%d %H:%M} KST · 데이터: Yahoo Finance (전 거래일 종가 기준)_",
        "",
    ]
    if idx:
        lines += ["## 🌐 시장 지수", "", "| 지수 | 종가 | 1일 | 5일 | 20일 | RSI | 판단 |", "|---|---:|---:|---:|---:|---:|---|"]
        for a in idx:
            lines.append(f"| {a.name} | {fmt_price(a.close, a.ticker)} | {fmt_pct(a.chg_1d)} | {fmt_pct(a.chg_5d)} | {fmt_pct(a.chg_20d)} | {a.rsi:.0f} | {a.verdict} |")
        lines.append("")

    if stk:
        lines += ["## 📊 관심 종목 요약", "", "| 종목 | 종가 | 1일 | 20일 | RSI | 점수 | 판단 |", "|---|---:|---:|---:|---:|---:|---|"]
        for a in stk:
            lines.append(f"| {a.name} | {fmt_price(a.close, a.ticker)} | {fmt_pct(a.chg_1d)} | {fmt_pct(a.chg_20d)} | {a.rsi:.0f} | {a.score:+d} | {a.verdict} |")
        lines.append("")

        notable = [a for a in stk if a.macd_cross or a.rsi >= 70 or a.rsi <= 30 or (a.vol_ratio or 0) >= 2]
        if notable:
            lines += ["## 🔔 오늘 눈여겨볼 신호", ""]
            for a in notable:
                keys = [s for s in a.signals if any(k in s for k in ("크로스", "RSI", "거래량", "52주"))]
                lines.append(f"- **{a.name}**: {', '.join(keys)}")
            lines.append("")

        lines += ["## 🔍 종목별 상세", ""]
        for a in stk:
            ma_txt = " · ".join(f"{n}일 {fmt_price(v, a.ticker)}" for n, v in a.ma.items())
            from_high = (a.close / a.high_52w - 1) * 100
            lines += [
                f"### {a.name} ({a.ticker}) {a.verdict}",
                "",
                f"- 종가 **{fmt_price(a.close, a.ticker)}** ({a.date}) · 1일 {fmt_pct(a.chg_1d)} · 5일 {fmt_pct(a.chg_5d)} · 20일 {fmt_pct(a.chg_20d)}",
                f"- 이동평균: {ma_txt}",
                f"- RSI(14) {a.rsi:.1f} · MACD 히스토그램 {a.macd_hist:+.2f} · 볼린저 위치 {a.bb_pos:.0f}%"
                + (f" · 거래량 평소 대비 {a.vol_ratio:.1f}배" if a.vol_ratio else ""),
                f"- 52주 고가 {fmt_price(a.high_52w, a.ticker)} (현재 {from_high:+.1f}%) · 52주 저가 {fmt_price(a.low_52w, a.ticker)}",
                f"- 신호: {', '.join(a.signals)}",
                "",
            ]

    if errors:
        lines += ["## ⚠️ 조회 실패", ""] + [f"- {e}" for e in errors] + [""]

    lines += [
        "---",
        "점수 기준: 20일선 위/아래 ±1, 이동평균 정배열/역배열 ±1, RSI 과매도 +1·과열 −1, MACD 크로스 ±2(아니면 모멘텀 ±1).",
        "",
        "> ⚠️ 기술적 지표를 기계적으로 정리한 참고 자료입니다. 투자 판단과 책임은 본인에게 있습니다.",
        "",
    ]
    return "\n".join(lines)


def kakao_messages(idx, stk, now: datetime, limit: int = 200) -> list[str]:
    """카카오톡 '나에게 보내기'용 짧은 요약 (메시지 하나에 200자 이하)."""
    msgs = []
    head = f"📈 {now:%m/%d} 주식 새벽 분석\n"
    if idx:
        msgs.append(head + "\n".join(f"{a.name} {fmt_price(a.close, a.ticker)} {fmt_pct(a.chg_1d)}" for a in idx))
    if stk:
        body = "\n".join(f"{a.verdict[:1]} {a.name} {fmt_pct(a.chg_1d)} (점수 {a.score:+d})" for a in stk)
        msgs.append("📊 관심 종목\n" + body)
        notes = []
        for a in stk:
            keys = [s for s in a.signals if any(k in s for k in ("크로스", "RSI", "거래량", "52주", "볼린저"))]
            if keys:
                notes.append(f"• {a.name}: {', '.join(keys)}")
        msgs.append("🔔 눈여겨볼 신호\n" + ("\n".join(notes) if notes else "특이 신호 없음"))
    out = []
    for m in msgs:
        out.append(m if len(m) <= limit else m[: limit - 1] + "…")
    return out


def main() -> int:
    import json

    cfg = yaml.safe_load((ROOT / "watchlist.yaml").read_text(encoding="utf-8"))
    tickers = [i["ticker"] for i in (cfg.get("indices") or []) + (cfg.get("stocks") or [])]
    data = fetch(tickers)
    if not data:
        print("시세를 하나도 받지 못했습니다.", file=sys.stderr)
        return 1

    now = datetime.now(KST)
    idx, stk, errors = run_all(cfg, data)
    report = build_report(idx, stk, errors, now)
    out_dir = Path(os.environ.get("REPORT_DIR", ROOT / "reports"))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{now:%Y-%m-%d}.md").write_text(report, encoding="utf-8")
    (out_dir / "latest.md").write_text(report, encoding="utf-8")
    (out_dir / "kakao.json").write_text(
        json.dumps(kakao_messages(idx, stk, now), ensure_ascii=False, indent=1), encoding="utf-8")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
