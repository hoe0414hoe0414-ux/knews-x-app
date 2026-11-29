# K마켓 X 게시 도우미

한국 주식·가상자산 기사를 해외(유럽) 투자자용 영문 글로 정리하고, ChatGPT로 사진을 만들어, 휴대폰 앱에서 점검한 뒤 X에 직접 올리는 시스템. 컴퓨터가 꺼져 있어도 돌아간다.

- 휴대폰 앱: https://hoe0414hoe0414-ux.github.io/knews-x-app/
- 원칙: [PRINCIPLES.md](PRINCIPLES.md)

## 흐름

| 시각 (한국) | 하는 일 | 어디서 |
|---|---|---|
| 09:40, 12:40, 15:40 | 기사 수집·요약·영문 글·사진 프롬프트 작성 → Google 시트와 `data/posts.json`에 추가 | Claude 예약 작업 (클라우드) |
| 위 작업 직후 | ChatGPT 이미지 API로 사진 생성 → 앱 다시 배포 | GitHub Actions |
| 16:00~17:00 | 앱에서 글 점검·수정 → 사진+글을 X 앱으로 보내 게시 | 사용자 휴대폰 |

## 구성

- `data/posts.json` — 게시글 초안 (예약 작업이 추가)
- `scripts/generate_images.py` — ChatGPT(OpenAI) 이미지 API로 사진 생성
- `.github/workflows/build.yml` — 사진 생성 + 앱 배포 (posts.json이 바뀌면 자동 실행, 예비로 하루 3번)
- `app/` — 휴대폰 앱 (홈 화면에 추가해서 사용)
- `images` 브랜치 — 사진 보관 (최근 21일치만, 기록 없이 덮어씀)

## 설정 (한 번만)

1. Settings → Secrets and variables → Actions → New repository secret: `OPENAI_API_KEY`
2. Settings → Pages → Source: **GitHub Actions**
3. (선택) Settings → Secrets and variables → Actions → Variables: `OPENAI_IMAGE_MODEL` (비우면 gpt-image-2 → gpt-image-1.5 → gpt-image-1 순서로 시도)

## 휴대폰에 앱 설치

- 아이폰: Safari로 앱 주소 열기 → 공유 → 홈 화면에 추가
- 안드로이드: Chrome으로 앱 주소 열기 → 메뉴 → 홈 화면에 추가 (앱 설치)

## 주의

- 이 저장소는 공개라서 게시글 초안과 사진은 누구나 볼 수 있다. 비밀번호나 키는 절대 파일에 넣지 않는다 (키는 GitHub Secret에만).
- 앱의 "게시 완료" 표시는 휴대폰에만 저장된다.
