#!/usr/bin/env python3
"""게시글마다 ChatGPT(OpenAI) 이미지 API로 사진을 만든다.

- data/posts.json 에서 image_prompt 가 있고 아직 사진이 없는 글을 찾는다.
- 사진은 work/images/<id>.jpg 로 저장하고, work/images.json 에 기록한다.
- 사진은 main 브랜치가 아니라 images 브랜치에 따로 보관한다 (저장소 용량 관리).
- 오래된 사진(KEEP_DAYS 일 초과)은 지운다.
- 하루(한국 날짜)에 새로 만드는 사진은 MAX_PER_DAY 장까지만 (사용자 원칙: 하루 최대 2장, 순위 1·2위 글).
- 사진마다 메타데이터(제목·설명·키워드·AI 생성 표시)를 JPG 안에 넣고, images/<id>.json 으로도 남긴다.

필요한 환경 변수
  OPENAI_API_KEY      GitHub 저장소 Secret
  OPENAI_IMAGE_MODEL  (선택) 쓸 모델. 비우면 아래 MODELS 순서대로 시도
"""
import base64
import datetime as dt
import io
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

import image_meta

ROOT = pathlib.Path(__file__).resolve().parent.parent
POSTS = ROOT / "data" / "posts.json"
WORK = pathlib.Path(os.environ.get("WORK_DIR", ROOT / "work"))
IMG_DIR = WORK / "images"
INDEX = WORK / "images.json"

MODELS = [m for m in [os.environ.get("OPENAI_IMAGE_MODEL", "").strip(), "gpt-image-2", "gpt-image-1.5", "gpt-image-1"] if m]
SIZE = "1536x1024"          # X 가로형
QUALITY = os.environ.get("OPENAI_IMAGE_QUALITY", "medium")
MAX_PER_RUN = int(os.environ.get("MAX_PER_RUN", "12"))
MAX_PER_DAY = int(os.environ.get("MAX_PER_DAY", "2"))
KEEP_DAYS = int(os.environ.get("KEEP_DAYS", "21"))
SAFE_SUFFIX = " No text, no letters, no numbers, no logos, no brand names, no real people."
KST = dt.timezone(dt.timedelta(hours=9))


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def call_openai(model, prompt, key):
    body = {"model": model, "prompt": prompt, "size": SIZE, "quality": QUALITY, "n": 1}
    req = urllib.request.Request(
        "https://api.openai.com/v1/images/generations",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=240) as r:
        data = json.loads(r.read())
    item = data["data"][0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as r:
            return r.read()
    raise RuntimeError("응답에 이미지가 없음")


def to_jpeg(raw):
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    if im.width > 1200:
        im = im.resize((1200, round(im.height * 1200 / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True, progressive=True)
    return buf.getvalue()


def generate(prompt, key, state):
    """모델을 순서대로 시도한다. 모델 이름 문제면 다음 모델로 넘어간다."""
    last = None
    for model in [state.get("model")] + MODELS if state.get("model") else MODELS:
        if model in state["bad_models"]:
            continue
        for attempt in range(2):
            try:
                raw = call_openai(model, prompt, key)
                state["model"] = model
                return to_jpeg(raw), model
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:500]
                last = f"{model}: HTTP {e.code} {msg}"
                low = msg.lower()
                if e.code in (400, 404) and ("model" in low and ("not found" in low or "does not exist" in low or "invalid" in low or "unknown" in low)):
                    state["bad_models"].add(model)
                    break
                if e.code in (401, 403) and "model" not in low:
                    raise SystemExit(f"OpenAI 인증 실패: {last}")
                if e.code == 400 and ("safety" in low or "policy" in low or "moderation" in low):
                    raise ValueError(f"안전 정책으로 거절됨: {msg[:200]}")
                if e.code in (429, 500, 502, 503) and attempt == 0:
                    time.sleep(20)
                    continue
                break
            except (urllib.error.URLError, TimeoutError) as e:
                last = f"{model}: {e}"
                if attempt == 0:
                    time.sleep(10)
                    continue
                break
    raise RuntimeError(last or "사용할 수 있는 모델이 없음")


def main():
    posts = load_json(POSTS, {"posts": []}).get("posts", [])
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    index = load_json(INDEX, {"images": {}, "errors": {}})
    index.setdefault("images", {})
    index.setdefault("errors", {})

    # 오래된 글의 사진 정리
    now = dt.datetime.now(KST)
    keep_ids = set()
    for p in posts:
        try:
            created = dt.datetime.fromisoformat(p.get("created_at", ""))
        except ValueError:
            created = now
        if (now - created).days <= KEEP_DAYS:
            keep_ids.add(p.get("id"))
    for pid in list(index["images"]):
        if pid not in keep_ids:
            f = IMG_DIR / index["images"][pid]["file"].split("/")[-1]
            f.unlink(missing_ok=True)
            f.with_suffix(".json").unlink(missing_ok=True)
            f.with_suffix(".csv").unlink(missing_ok=True)
            del index["images"][pid]
    for pid in list(index["errors"]):
        if pid not in keep_ids:
            del index["errors"][pid]

    key = os.environ.get("OPENAI_API_KEY", "").strip()
    todo = [p for p in posts if p.get("id") in keep_ids and p.get("image_prompt") and p["id"] not in index["images"]
            and not str(index["errors"].get(p["id"], "")).startswith("안전 정책")]
    todo.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    todo.sort(key=lambda p: p.get("rank") or 99)   # 순위 높은 글부터
    today = now.strftime("%Y-%m-%d")
    made_today = sum(1 for v in index["images"].values() if str(v.get("created_at", "")).startswith(today))
    left_today = max(0, MAX_PER_DAY - made_today)
    if len(todo) > left_today:
        print(f"오늘 이미 {made_today}장 만듦 → 하루 한도 {MAX_PER_DAY}장이라 {len(todo) - left_today}건은 건너뜀")
    todo = todo[:min(MAX_PER_RUN, left_today)]

    made, failed = 0, 0
    if not key:
        print("OPENAI_API_KEY 가 없어 사진 생성을 건너뜀 (Settings → Secrets and variables → Actions 에 추가하세요)")
    else:
        state = {"model": None, "bad_models": set()}
        for p in todo:
            prompt = p["image_prompt"].strip()
            if "no real people" not in prompt.lower():
                prompt += SAFE_SUFFIX
            try:
                jpg, model = generate(prompt, key, state)
            except ValueError as e:
                index["errors"][p["id"]] = str(e)
                failed += 1
                print(f"[거절] {p['id']}: {e}")
                continue
            except RuntimeError as e:
                index["errors"][p["id"]] = str(e)[:300]
                failed += 1
                print(f"[실패] {p['id']}: {e}")
                continue
            name = f"{p['id']}.jpg"
            created = now.isoformat(timespec="minutes")
            meta = image_meta.build_meta(p, model, created)
            jpg = image_meta.embed(jpg, meta)
            (IMG_DIR / name).write_bytes(jpg)
            (IMG_DIR / f"{p['id']}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            (IMG_DIR / f"{p['id']}.csv").write_text(image_meta.to_csv(meta), encoding="utf-8")
            index["images"][p["id"]] = {"file": f"images/{name}", "model": model, "created_at": created}
            index["errors"].pop(p["id"], None)
            made += 1
            print(f"[완료] {p['id']} ({model}, {len(jpg)//1024} KB)")

    # 메타데이터가 없는 사진(예전에 만든 것)에 채워 넣기, 시트에서 사진 제목·키워드가 바뀌면 다시 넣기
    by_id = {p.get("id"): p for p in posts}
    for pid, v in index["images"].items():
        f = IMG_DIR / v["file"].split("/")[-1]
        side = f.with_suffix(".json")
        if not f.exists() or pid not in by_id:
            continue
        meta = image_meta.build_meta(by_id[pid], v.get("model"), v.get("created_at"))
        old = load_json(side, None)
        same = old and {k: old.get(k) for k in ("title", "keywords", "adobe_category")} == {k: meta[k] for k in ("title", "keywords", "adobe_category")}
        if same and image_meta.has_meta(f.read_bytes()) and f.with_suffix(".csv").exists():
            continue
        f.write_bytes(image_meta.embed(f.read_bytes(), meta))
        side.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        f.with_suffix(".csv").write_text(image_meta.to_csv(meta), encoding="utf-8")
        print(f"[메타데이터] {pid}: {meta['title']} / 키워드 {len(meta['keywords'])}개")

    index["updated_at"] = now.isoformat(timespec="minutes")
    INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"사진 생성 {made}장, 실패 {failed}장, 대기 {max(0, len(todo) - made - failed)}장")


if __name__ == "__main__":
    sys.exit(main())
