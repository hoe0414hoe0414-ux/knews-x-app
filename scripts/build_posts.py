#!/usr/bin/env python3
"""Google 시트('뉴스' 탭)에서 최근 24시간 글을 읽어 data/posts.json 을 만든다.

- 시트는 '링크가 있는 모든 사용자: 보기 가능'으로 공유되어 있어야 한다 (CSV 내보내기 주소를 읽음).
- 24시간이 지난 글은 넣지 않는다 (사용자 원칙: 하루가 지난 정보는 쓰지 않음).
- 상태(I열)가 '보류'·'제외'인 글은 넣지 않는다.
- 이 파일이 만든 posts.json 은 커밋하지 않고 앱 배포와 사진 생성에만 쓴다.

시트 열: A 수집일시 | B 분야 | C 제목 | D 한국어 요약 | E 영문 게시글(X용) | F 원문 링크 | G 언론사
        | H 교차 확인 | I 상태 | J 이미지 프롬프트 | K 이미지 링크 | L Threads 글 | M Facebook 글
"""
import csv
import datetime as dt
import io
import json
import os
import pathlib
import re
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
POSTS = ROOT / "data" / "posts.json"
SHEET_ID = os.environ.get("SHEET_ID", "1Uc0blmL9mzf9QjFN7qOvOAe7kz1q2b5v9MQMhb_o6tM").strip()
SHEET_GID = os.environ.get("SHEET_GID", "0").strip()
MAX_AGE_HOURS = int(os.environ.get("MAX_AGE_HOURS", "24"))
KST = dt.timezone(dt.timedelta(hours=9))
CATEGORIES = {"주식", "가상자산", "주식·가상자산"}
SKIP_STATUS = {"보류", "제외"}
ID_RE = re.compile(r"(\d{8}-\d{4}-\d{2})")


def fetch_csv():
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={SHEET_GID}"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "knews-x-app"})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read().decode("utf-8-sig")
            if raw.lstrip().startswith("<"):
                raise RuntimeError("CSV 대신 HTML이 왔음 (시트 공유 설정 확인 필요)")
            return raw
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5)
    raise RuntimeError(f"시트를 읽지 못함: {last}")


def parse_time(text):
    text = (text or "").strip().lstrip("'")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y. %m. %d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return dt.datetime.strptime(text, fmt).replace(tzinfo=KST)
        except ValueError:
            continue
    return None


def main():
    rows = list(csv.reader(io.StringIO(fetch_csv())))
    now = dt.datetime.now(KST)
    posts, seq = [], {}
    for row in rows[1:]:
        row = (row + [""] * 13)[:13]
        a, b, c, d, e, f, g, h, i, j, k, l, m = [x.strip() for x in row]
        if not e or b not in CATEGORIES or i in SKIP_STATUS:
            continue
        created = parse_time(a)
        if not created or (now - created).total_seconds() > MAX_AGE_HOURS * 3600:
            continue
        found = ID_RE.search(k)
        if found:
            pid = found.group(1)
        else:
            stamp = created.strftime("%Y%m%d-%H%M")
            seq[stamp] = seq.get(stamp, 0) + 1
            pid = f"{stamp}-{seq[stamp]:02d}"
        posts.append({
            "id": pid,
            "created_at": created.isoformat(timespec="minutes"),
            "category": b,
            "title_ko": c,
            "summary_ko": d,
            "post_en": e,
            "link": f,
            "outlet": g,
            "check": h,
            "status": i or "대기",
            "image_prompt": j,
        })
    posts.sort(key=lambda p: (p["created_at"], p["id"]), reverse=True)
    POSTS.parent.mkdir(parents=True, exist_ok=True)
    POSTS.write_text(json.dumps({"updated_at": now.isoformat(timespec="minutes"), "posts": posts},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"최근 {MAX_AGE_HOURS}시간 글 {len(posts)}건, 사진 프롬프트 있는 글 {sum(1 for p in posts if p['image_prompt'])}건")


if __name__ == "__main__":
    sys.exit(main())
