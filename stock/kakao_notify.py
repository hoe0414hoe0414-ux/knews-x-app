"""주식 새벽 분석 요약을 카카오톡 '나에게 보내기'로 보낸다.

analyze.py 가 만든 kakao.json(메시지 목록)을 읽어 보낸다.
토큰 처리는 기존 scripts/kakao_send.py 의 함수를 그대로 쓴다
(같은 Secret: KAKAO_REST_KEY, KAKAO_CLIENT_SECRET, KAKAO_REFRESH_TOKEN, GH_SECRET_PAT).

  python stock/kakao_notify.py <kakao.json 경로> <리포트 주소>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from kakao_send import MAX_LEN, env, post_form, save_refresh_token, token_request  # noqa: E402


def main():
    msgs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    url = sys.argv[2]
    if not msgs:
        print("보낼 메시지가 없습니다.")
        return
    res = token_request({"grant_type": "refresh_token", "refresh_token": env("KAKAO_REFRESH_TOKEN")})
    access = res.get("access_token")
    if not access:
        raise SystemExit("액세스 토큰을 받지 못했습니다. 리프레시 토큰이 만료됐으면 kakao-setup을 다시 실행하세요.")
    if res.get("refresh_token"):
        save_refresh_token(res["refresh_token"])
    link = {"web_url": url, "mobile_web_url": url}
    for m in msgs[:5]:
        text = m.strip()[:MAX_LEN]
        obj = {"object_type": "text", "text": text, "link": link, "button_title": "전체 리포트"}
        r = post_form("https://kapi.kakao.com/v2/api/talk/memo/default/send",
                      {"template_object": json.dumps(obj, ensure_ascii=False)}, access)
        if r.get("result_code") != 0:
            raise SystemExit(f"카톡 보내기 실패: {r}")
    print(f"카톡 {min(len(msgs), 5)}건 보냄.")


if __name__ == "__main__":
    main()
