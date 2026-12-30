"""미국주식도우미 휴대폰 위젯용 분석 (미국 정규장 마감 직후 실행).

관찰 종목(swing_watchlist.yaml)에 번호 붙은 보조지표(widget_indicators.yaml)를 모두 적용해
  매수: 방금 끝난 장에서 새 신호가 뜬 종목 → 다음 장 시작가에 매수
  홀딩: 앞서 신호가 떠서 매수한 것으로 보고, 목표가에도 기한에도 아직 닿지 않은 종목
  매도: 방금 끝난 장에서 목표가에 닿았거나 보유 기한이 끝난 종목
을 WIDGET_DIR/latest.json 으로 저장한다. 휴대폰 앱은 이 파일만 읽어 그대로 보여 준다.

매번 시세 전체로 처음부터 다시 계산하므로 하루를 건너뛰어도 상태가 어긋나지 않는다.
실제 계좌가 아니라 신호 기준이다. 과거 데이터 규칙이며 투자 권유가 아니다.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swing_research as S  # noqa: E402
import watch_daily as D  # noqa: E402

ROOT = Path(__file__).resolve().parent
NY = ZoneInfo("America/New_York")
MIN_DAYS = 65  # watch_scoreboard.py 와 같은 기준 (지표 백분위 60일 + 여유)
WEEKDAY = "월화수목금토일"


# ---------------------------------------------------------------- 시세

def chart(ticker: str, rng: str) -> dict:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(ticker)}?range={rng}&interval=1d"
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["chart"]["result"][0]
        except Exception as e:  # noqa: BLE001
            print(f"{ticker} 시세 재시도 {i + 1}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"{ticker} 시세를 받지 못함")


def chart_frame(ticker: str) -> pd.DataFrame:
    """yfinance auto_adjust=True 와 같은 배당·분할 조정 일봉."""
    r = chart(ticker, "10y")
    q = r["indicators"]["quote"][0]
    idx = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(NY).tz_localize(None).normalize()
    df = pd.DataFrame({k.capitalize(): q[k] for k in ("open", "high", "low", "close", "volume")}, index=idx)
    adj = r["indicators"].get("adjclose")
    if adj:
        ratio = pd.Series(adj[0]["adjclose"], index=idx) / df["Close"]
        for c in ("Open", "High", "Low", "Close"):
            df[c] = df[c] * ratio
    df = df.dropna()
    return df[~df.index.duplicated(keep="last")]


def load(tickers: list[str]) -> tuple[dict[str, pd.DataFrame], pd.Series]:
    data = {}
    for t in tickers:
        try:
            data[t] = chart_frame(t)
        except Exception as e:  # noqa: BLE001
            print(f"{t} 실패: {e}", file=sys.stderr)
    return data, chart_frame(S.NASDAQ)["Close"]


def seconds_to_close(now: float, period: dict) -> float:
    """정규장이 열려 있으면 마감 8분 뒤(마감 동시호가 반영)까지 남은 초, 아니면 0."""
    return period["end"] + 480 - now if period["start"] <= now < period["end"] + 480 else 0


def wait_for_close():
    """장중에 시작됐으면 마감까지 기다린다. GitHub 예약 실행은 보통 4시간쯤 늦게 시작해서, 일찍 걸어 두고
    일찍 시작된 날은 여기서 맞춘다."""
    left = seconds_to_close(time.time(), chart(S.NASDAQ, "5d")["meta"]["currentTradingPeriod"]["regular"])
    if left > 0:
        print(f"장 마감까지 {left / 60:.0f}분 기다림", flush=True)
        time.sleep(left)


def unfinished_day(now: float) -> pd.Timestamp | None:
    """정규장이 아직 안 끝났으면 그날 날짜. 끝나지 않은 봉으로 신호를 내지 않기 위해 쓴다 (단축 거래일도 반영)."""
    p = chart(S.NASDAQ, "5d")["meta"]["currentTradingPeriod"]["regular"]
    if p["start"] <= now < p["end"]:
        return pd.Timestamp(datetime.fromtimestamp(p["start"], NY).date())
    return None


# ---------------------------------------------------------------- 신호 → 매수/홀딩/매도

def starts(sig: pd.Series) -> list[int]:
    """독립 신호의 위치. watch_daily.outcomes 와 같이 10거래일 안에 이어진 신호는 하나로 묶는다."""
    out, last = [], -99
    for p in sig.to_numpy().nonzero()[0]:
        if p - last > D.GAP:
            out.append(int(p))
        last = p
    return out


def classify(df: pd.DataFrame, sig: pd.Series, target: float, hold: int) -> dict | None:
    """마지막 봉 기준 상태. 없으면 None."""
    o, h, c = (df[k].to_numpy() for k in ("Open", "High", "Close"))
    end = len(df) - 1
    for p in reversed(starts(sig)):
        if p == end:
            return {"state": "buy", "close": c[end]}
        if p + hold < end:
            return None
        entry = o[p + 1]
        goal = entry * (1 + target)
        hit = next((i for i in range(p + 1, end + 1) if h[i] >= goal), None)
        base = {"entry": entry, "goal": goal, "close": c[end], "entry_day": df.index[p + 1], "day": end - p}
        if hit is None:
            left = p + hold - end
            again = bool(sig.iloc[end])
            return base | ({"state": "hold", "left": left, "again": again} if left > 0 else {"state": "sell", "why": "기한"})
        if hit == end:
            return base | {"state": "sell", "why": "목표"}
        # 목표에 이미 닿아 끝난 신호 → 더 앞선 신호가 아직 살아 있는지 본다
    return None


def item(ticker: str, name: str, ind: dict, st: dict, rate: str) -> dict:
    """휴대폰에 보일 문구까지 여기서 만든다 (문구를 바꿔도 앱을 다시 설치하지 않게)."""
    tag = f"{ind['num']}번"
    if st["state"] == "buy":
        right = f"${st['close']:,.2f}"
        sub = f"{tag} · 다음 장 시작가에 매수 · 산 값 +{ind['target'] * 100:.0f}%에 매도"
    else:
        ret = st["close"] / st["entry"] - 1
        right = f"{ret * 100:+.1f}%"
        bought = f"{st['entry_day']:%-m/%-d} ${st['entry']:,.2f} 매수"
        if st["state"] == "hold":
            left = "다음 장이 마지막 날" if st["left"] == 1 else f"{st['left']}거래일 남음"
            sub = f"{tag} · {bought} · 목표 ${st['goal']:,.2f} · {left}" + (" · 오늘 신호 또 뜸" if st["again"] else "")
        elif st["why"] == "목표":
            right = f"+{ind['target'] * 100:.0f}%"
            sub = f"{tag} · 목표가 ${st['goal']:,.2f} 도달 · {bought}"
        else:
            sub = f"{tag} · {ind['hold']}거래일 끝 · 다음 장 시작가에 매도 · {bought}"
    return {"ticker": ticker, "name": name, "no": ind["num"], "right": right, "sub": sub,
            "rate": f"{tag} 이 종목 과거 승률 {rate}"}


def add(rows: list, new: dict):
    """같은 종목이 여러 지표에서 똑같은 매매로 나오면 한 줄로 합친다 (종목 수가 부풀지 않게)."""
    tag, rest = new["sub"].split(" · ", 1)
    for r in rows:
        tags, body = r["sub"].split(" · ", 1)
        if r["ticker"] == new["ticker"] and body == rest:
            r["sub"] = f"{tags}+{tag} · {body}"
            r["rate"] += f", {new['rate']}"
            return
    rows.append(new)


def rate_text(w: int, n: int) -> str:
    return f"{w / n * 100:.0f}% ({w}/{n})" if n else "기록 없음"


def analyze(data: dict, nq: pd.Series, watch: list, inds: list, now: float) -> dict:
    reg = S.regime(nq)
    session = nq.index[-1]
    out = {"version": 1, "session": f"{session:%Y-%m-%d}",
           "session_label": f"{session:%-m/%-d}({WEEKDAY[session.weekday()]}) 미국장 마감",
           "checked_at": int(now), "regime": "상승장" if reg.iloc[-1] == "up" else "하락장",
           "buy": [], "hold": [], "sell": [], "indicators": [], "waiting": [], "failed": []}
    frames = {}
    for w in watch:
        t, name = w["ticker"], w.get("name", w["ticker"])
        df = data.get(t)
        if df is None or df.empty:
            out["failed"].append(name)
            continue
        if len(df) < MIN_DAYS:
            out["waiting"].append(name)
            continue
        if df.index[-1] != session:  # 시세가 하루 늦게 온 종목으로 '오늘' 신호를 내지 않는다
            out["failed"].append(name)
            continue
        f = S.indicators(df)
        f["regime"] = reg.reindex(f.index, method="ffill")
        f = f.dropna(subset=list(S.INDICATORS) + ["regime"])
        if f.empty or f.index[-1] != session:
            out["failed"].append(name)
            continue
        frames[t] = (name, df.loc[f.index], f)

    for ind in inds:
        info = {"no": ind["num"], "name": ind["name"], "active": bool(ind.get("key"))}
        if not info["active"]:
            info["text"] = "연구 중"
            out["indicators"].append(info)
            continue
        legs, th, regime, target = D.parse_key(ind["key"])
        ind = ind | {"target": target}
        wins = total = 0
        for t, (name, df, f) in frames.items():
            sig = D.signal(f, legs, th, regime)
            res = [r for _, r in D.outcomes(df, sig, target, ind["hold"]) if r is not None]
            wins, total = wins + sum(res), total + len(res)
            st = classify(df, sig, target, ind["hold"])
            if st:
                add(out[st["state"]], item(t, name, ind, st, rate_text(sum(res), len(res))))
        info["text"] = f"과거 승률 {rate_text(wins, total)} · +{target * 100:.0f}% 목표, {ind['hold']}거래일"
        out["indicators"].append(info)
    return out


def main():
    cfg = yaml.safe_load((ROOT / "swing_watchlist.yaml").read_text(encoding="utf-8"))
    watch = cfg["watch"] + (cfg.get("extra") or [])
    inds = yaml.safe_load((ROOT / "widget_indicators.yaml").read_text(encoding="utf-8"))["indicators"]
    if os.getenv("WAIT_FOR_CLOSE") == "1":
        wait_for_close()
    now = time.time()
    data, nq = load([w["ticker"] for w in watch])
    cut = unfinished_day(now)
    if cut is not None:
        print(f"{cut:%Y-%m-%d} 장이 아직 안 끝나 전날까지로 분석")
        nq = nq[nq.index < cut]
        data = {t: d[d.index < cut] for t, d in data.items()}
    out = analyze(data, nq, watch, inds, now)
    if len(out["failed"]) > len(watch) / 2:
        sys.exit(f"시세를 절반 넘게 못 받아 지난 결과를 그대로 둠: {out['failed']}")
    d = Path(os.getenv("WIDGET_DIR", "us-widget"))
    d.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(out, ensure_ascii=False, indent=1)
    (d / "latest.json").write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
