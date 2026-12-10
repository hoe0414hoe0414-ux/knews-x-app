"""카카오톡 '나에게 보내기'로 아침 댓글 알림을 보낸다.

두 가지 방식으로 쓴다.
  python scripts/kakao_send.py setup   처음 한 번: 인가 코드로 토큰을 받아 GitHub Secret에 저장하고 시험 메시지를 보낸다.
  python scripts/kakao_send.py send    매일: Google 시트 '댓글알림' 탭에서 오늘 날짜 메시지를 읽어 보낸다.

환경 변수 (모두 GitHub Secrets에서 들어온다. 파일·로그에 값을 남기지 않는다)
  KAKAO_REST_KEY        카카오 앱의 REST API 키
  KAKAO_CLIENT_SECRET   (선택) 카카오 앱에서 Client Secret을 켰을 때만
  KAKAO_REFRESH_TOKEN   send 때 쓰는 리프레시 토큰 (setup이 저장)
  KAKAO_CODE            setup 때 쓰는 인가 코드 (한 번 쓰면 끝)
  KAKAO_REDIRECT_URI    카카오 앱에 등록한 Redirect URI
  GH_SECRET_PAT         리프레시 토큰을 Secret에 다시 저장할 때 쓰는 GitHub 토큰 (Secrets 읽기·쓰기)
  GITHUB_REPOSITORY     Actions가 넣어 준다
  STATE_FILE            마지막으로 보낸 날짜를 적는 파일 (같은 날 두 번 보내지 않게)

카카오 공식 문서 기준 (2026-12-10 확인)
  - 보내기: POST https://kapi.kakao.com/v2/api/talk/memo/default/send, 동의항목 talk_message 필요
  - 텍스트 템플릿은 최대 200자
  - 리프레시 토큰은 2개월, 1개월 미만 남았을 때 갱신하면 새 리프레시 토큰이 나온다
"""
import csv
import datetime as dt
import io
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

SHEET_ID = os.environ.get("SHEET_ID", "1Uc0blmL9mzf9QjFN7qOvOAe7kz1q2b5v9MQMhb_o6tM").strip()
SHEET_GID = os.environ.get("KAKAO_SHEET_GID", "1201000").strip()
KST = dt.timezone(dt.timedelta(hours=9))
LINK = {"web_url": "https://www.threads.com", "mobile_web_url": "https://www.threads.com"}
MAX_LEN = 200


def post_form(url, data, token=None):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:300]
        raise SystemExit(f"카카오 요청 실패 {url}: HTTP {e.code} {msg}")


def get_json(url, token):
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:300]
        raise SystemExit(f"카카오 요청 실패 {url}: HTTP {e.code} {msg}")


def env(name, required=True):
    v = os.environ.get(name, "").strip()
    if required and not v:
        raise SystemExit(f"{name} 가 비어 있습니다. GitHub Secrets를 확인하세요.")
    return v


def save_refresh_token(token):
    """새 리프레시 토큰을 GitHub Secret에 저장한다 (값은 로그에 찍지 않는다)."""
    repo = env("GITHUB_REPOSITORY")
    pat = env("GH_SECRET_PAT")
    subprocess.run(
        ["gh", "secret", "set", "KAKAO_REFRESH_TOKEN", "-R", repo],
        input=token.encode(), check=True, env={**os.environ, "GH_TOKEN": pat},
    )
    print("리프레시 토큰을 GitHub Secret(KAKAO_REFRESH_TOKEN)에 저장했습니다.")


def token_request(extra):
    data = {"client_id": env("KAKAO_REST_KEY"), **extra}
    secret = env("KAKAO_CLIENT_SECRET", required=False)
    if secret:
        data["client_secret"] = secret
    return post_form("https://kauth.kakao.com/oauth/token", data)


def send_text(access, text):
    text = text.strip()
    if len(text) > MAX_LEN:
        text = text[: MAX_LEN - 1] + "…"
    obj = {"object_type": "text", "text": text, "link": LINK, "button_title": "Threads 열기"}
    res = post_form("https://kapi.kakao.com/v2/api/talk/memo/default/send",
                    {"template_object": json.dumps(obj, ensure_ascii=False)}, access)
    if res.get("result_code") != 0:
        raise SystemExit(f"카톡 보내기 실패: {res}")


def setup():
    res = token_request({"grant_type": "authorization_code",
                         "redirect_uri": env("KAKAO_REDIRECT_URI"),
                         "code": env("KAKAO_CODE")})
    access, refresh = res.get("access_token"), res.get("refresh_token")
    if not access or not refresh:
        raise SystemExit(f"토큰을 받지 못했습니다: { {k: v for k, v in res.items() if 'token' not in k} }")
    if "talk_message" not in res.get("scope", ""):
        print("경고: 동의 범위에 talk_message가 없습니다. 카카오 앱 동의항목에서 '카카오톡 메시지 전송'을 켰는지 확인하세요.")
    # 카카오 안내: 연결을 유지하려면 사용자 정보 API를 한 번 호출해야 한다
    get_json("https://kapi.kakao.com/v2/user/me", access)
    save_refresh_token(refresh)
    send_text(access, "K-Moneyman 카톡 연결 성공! 내일 아침부터 Threads 댓글 알림이 여기로 옵니다.")
    print("시험 메시지를 보냈습니다.")


def read_today_messages(today):
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={SHEET_GID}"
    with urllib.request.urlopen(url, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))[1:]
    msgs = []
    for row in rows:
        if len(row) < 3:
            continue
        date = row[0].strip().lstrip("'")
        if date != today or not row[2].strip():
            continue
        try:
            order = float(row[1])
        except ValueError:
            order = 99
        msgs.append((order, row[2]))
    return [m for _, m in sorted(msgs)]


def send():
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    state = os.environ.get("STATE_FILE", "kakao-state/last_sent.txt")
    if os.path.exists(state) and open(state).read().strip() == today:
        print(f"{today} 알림은 이미 보냈습니다. 건너뜁니다.")
        return
    msgs = read_today_messages(today)
    if not msgs:
        print(f"시트 '댓글알림'에 {today} 메시지가 아직 없습니다. 다음 실행 때 다시 봅니다.")
        return
    res = token_request({"grant_type": "refresh_token", "refresh_token": env("KAKAO_REFRESH_TOKEN")})
    access = res.get("access_token")
    if not access:
        raise SystemExit("액세스 토큰을 받지 못했습니다. 리프레시 토큰이 만료됐으면 kakao-setup을 다시 실행하세요.")
    if res.get("refresh_token"):
        save_refresh_token(res["refresh_token"])
    for m in msgs[:10]:
        send_text(access, m)
    os.makedirs(os.path.dirname(state) or ".", exist_ok=True)
    with open(state, "w") as f:
        f.write(today + "\n")
    print(f"카톡 {min(len(msgs), 10)}건 보냄 ({today}).")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "send"
    {"setup": setup, "send": send}.get(mode, lambda: sys.exit(f"모르는 방식: {mode}"))()
