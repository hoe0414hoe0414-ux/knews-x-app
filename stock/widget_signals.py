"""미국주식도우미 휴대폰 위젯용 분석 (미국 정규장 마감 직후 실행).

관찰 종목(swing_watchlist.yaml)에 보조지표(widget_indicators.yaml: 하락장 1·2·3, 상승장 a·b·c)를 모두 적용해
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
from itertools import combinations
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stop_price as P  # noqa: E402
import swing_research as S  # noqa: E402
import watch_daily as D  # noqa: E402

ROOT = Path(__file__).resolve().parent
NY = ZoneInfo("America/New_York")
MIN_DAYS = 65  # watch_scoreboard.py 와 같은 기준 (지표 백분위 60일 + 여유)
OVERLAP_TARGET = 0.05  # 겹침 승률을 재는 목표 (10거래일 안 +5%)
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
            return {"state": "buy", "p": p, "close": c[end]}
        if p + hold < end:
            return None
        entry = o[p + 1]
        goal = entry * (1 + target)
        hit = next((i for i in range(p + 1, end + 1) if h[i] >= goal), None)
        base = {"p": p, "entry": entry, "goal": goal, "close": c[end], "entry_day": df.index[p + 1], "day": end - p}
        if hit is None:
            left = p + hold - end
            if left > 0:
                stop, why = P.stop_price(df, p, entry)
                base |= {"stop": stop, "stop_why": why, "stopped": bool(df["Low"].to_numpy()[p + 1:].min() <= stop)}
            return base | ({"state": "hold", "left": left} if left > 0 else {"state": "sell", "why": "기한"})
        if hit == end:
            return base | {"state": "sell", "why": "목표"}
        # 목표에 이미 닿아 끝난 신호 → 더 앞선 신호가 아직 살아 있는지 본다
    return None


REGIMES = {"down": "하락장", "up": "상승장"}


def label(i: str) -> str:
    return f"{i}번" if i.isdigit() else i


def load_indicators(path: Path = ROOT / "widget_indicators.yaml") -> list[dict]:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for regime in REGIMES:
        for ind in cfg.get(regime) or []:
            if ind.get("key") and D.parse_key(ind["key"])[2] != regime:
                sys.exit(f"{REGIMES[regime]} 칸의 {ind['id']} 지표에 다른 국면의 key 가 적혀 있음: {ind['key']}")
            out.append(ind | {"id": str(ind["id"]), "regime": regime})
    return out


def overlap_days(a: pd.Series, b: pd.Series) -> pd.Series:
    """두 지표 신호가 D.BOTH_DAYS 거래일 안에 함께 난 것을 그날 알 수 있는 날 (나중 신호가 난 날)."""
    def recent(s):
        return s.astype(int).rolling(D.BOTH_DAYS + 1, min_periods=1).max().astype(bool)
    return (a & recent(b)) | (b & recent(a))


def item(ticker: str, name: str, ind: dict, st: dict, rate: str, both: str = "") -> dict:
    """휴대폰에 보일 문구까지 여기서 만든다 (문구를 바꿔도 앱을 다시 설치하지 않게)."""
    tag = label(ind["id"])
    if st["state"] == "buy":
        right = f"${st['close']:,.2f}"
        sub = f"{tag} · 다음 장 시작가에 매수 · 산 값 +{ind['target'] * 100:.0f}%에 매도"
    else:
        ret = st["close"] / st["entry"] - 1
        right = f"{ret * 100:+.1f}%"
        bought = f"{st['entry_day']:%-m/%-d} ${st['entry']:,.2f} 매수"
        if st["state"] == "hold":
            left = "다음 장이 마지막 날" if st["left"] == 1 else f"{st['left']}거래일 남음"
            sub = (f"{tag} · {bought} · {left}"
                   + f"\n수익실현가 ${st['goal']:,.2f}\n손절가 ${st['stop']:,.2f}"
                   + f" ({(st['stop'] / st['entry'] - 1) * 100:.0f}%, {st['stop_why']})"
                   + ("\n⚠ 손절가에 닿았어요" if st["stopped"] else ""))
        elif st["why"] == "목표":
            right = f"+{ind['target'] * 100:.0f}%"
            sub = f"{tag} · 목표가 ${st['goal']:,.2f} 도달 · {bought}"
        else:
            sub = f"{tag} · {ind['hold']}거래일 끝 · 다음 장 시작가에 매도 · {bought}"
    if both:
        name, sub = f"⭐ {name}", f"{sub}\n⭐ {both}"
    return {"ticker": ticker, "name": name, "right": right, "sub": sub,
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


def old_app_rows(inds: list, groups: dict) -> list:
    """앱 1.0 은 숫자 번호만 '1번'으로 보여 줄 수 있어, 상승장 지표는 마지막 줄 설명에 붙인다. 1.1 부터는 groups 를 쓴다."""
    rows = [{"no": int(i["id"]), "name": f"하락장 · {i['name']}", "text": r["text"]}
            for i, r in zip([i for i in inds if i["regime"] == "down"], groups["down"]["rows"])]
    for r in groups["up"]["rows"]:
        rows[-1]["text"] += f"\n\n상승장 {r['title']}: {r['text']}"
    return rows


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

    sigs = {}  # {지표 id: {종목: 신호}}
    for ind in inds:
        if ind.get("key"):
            legs, th, regime, _ = D.parse_key(ind["key"])
            sigs[ind["id"]] = {t: D.signal(f, legs, th, regime) for t, (_, _, f) in frames.items()}
    pairs = {}  # {(id, id): 과거 겹침 승률 문구}. 같은 국면끼리만 (하락장·상승장 신호는 함께 날 수 없다)
    for x, y in combinations([i for i in inds if i["id"] in sigs], 2):
        if x["regime"] != y["regime"]:
            continue
        a, b = x["id"], y["id"]
        res = [r for t, (_, df, _) in frames.items()
               for _, r in D.outcomes(df, overlap_days(sigs[a][t], sigs[b][t]), OVERLAP_TARGET) if r is not None]
        pairs[a, b] = rate_text(sum(res), len(res))

    groups = {r: {"title": f"{REGIMES[r]} 지표", "rows": []} for r in REGIMES}
    for ind in inds:
        me = ind["id"]
        row = {"title": f"{label(me)}  {ind['name'] or ''}".strip(), "text": "연구 중"}
        groups[ind["regime"]]["rows"].append(row)
        if me not in sigs:
            continue
        target = D.parse_key(ind["key"])[3]
        ind = ind | {"target": target}
        wins = total = 0
        for t, (name, df, _) in frames.items():
            sig = sigs[me][t]
            res = [r for _, r in D.outcomes(df, sig, target, ind["hold"]) if r is not None]
            wins, total = wins + sum(res), total + len(res)
            st = classify(df, sig, target, ind["hold"])
            if not st:
                continue
            near = slice(max(st["p"] - D.BOTH_DAYS, 0), st["p"] + D.BOTH_DAYS + 1)
            both = [f"{label(a)}+{label(b)} 겹침 · 겹쳤을 때 과거 승률 {txt}" for (a, b), txt in pairs.items()
                    if me in (a, b) and sigs[b if me == a else a][t].iloc[near].any()]
            add(out[st["state"]], item(t, name, ind, st, rate_text(sum(res), len(res)), "\n⭐ ".join(both)))
        row["text"] = f"과거 승률 {rate_text(wins, total)} · +{target * 100:.0f}% 목표, {ind['hold']}거래일"
        for (a, b), txt in pairs.items():
            if me == b:
                row["text"] += f"\n⭐ {label(a)}과 겹치면 {txt}"
    out["groups"] = list(groups.values())
    out["indicators"] = old_app_rows(inds, groups)
    return out


def main():
    cfg = yaml.safe_load((ROOT / "swing_watchlist.yaml").read_text(encoding="utf-8"))
    watch = cfg["watch"] + (cfg.get("extra") or [])
    inds = load_indicators()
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
