# K마켓 X 게시 도우미

한국 주식·가상자산 기사를 해외(유럽) 투자자용 영문 글로 정리하는 시스템. X는 휴대폰 앱에서 점검한 뒤 직접 올리고, Threads·Facebook 페이지는 Buffer로 자동 예약된다. 컴퓨터가 꺼져 있어도 돌아간다.

- 휴대폰 앱: https://hoe0414hoe0414-ux.github.io/knews-x-app/
- 원칙: [PRINCIPLES.md](PRINCIPLES.md)

## 흐름

| 시각 (한국) | 하는 일 | 어디서 |
|---|---|---|
| 09:05, 12:05, 16:05 | 기사 수집(최대 주식 4 + 가상자산 1)·X/Threads/Facebook 글 작성 → Google 시트에 추가, 24시간 지난 행 삭제 | Claude 예약 작업 (클라우드) |
| 16:05 실행 끝 무렵 (16:30쯤) | 외국인 관심 순위와 뜨거움 점수로 오늘 올릴 4개 주제(1~4위) 결정, 1·2위에만 사진 프롬프트 | Claude 예약 작업 (클라우드) |
| 09:07~18:37, 30분마다 (+16:22) | 시트에서 최근 24시간 글을 읽어 앱 다시 만들기, 사진 생성(하루 최대 2장) | GitHub Actions |
| 16:45 | 1~3위 Threads(17:00·18:00·19:00), 1~2위 Facebook(17:30·19:30)을 Buffer에 예약, 새 사진을 Google Drive '생성된 사진' 폴더에 복사 | Claude 예약 작업 (클라우드) |
| 16:50·17:10·17:30·17:50 | 앱에서 1~4위 글 점검 → X에 직접 게시 (또는 16:30쯤 x.com 예약 기능으로 한 번에 예약) | 사용자 휴대폰 |

## 구성

- Google 시트 'K뉴스 영문 요약 (X 게시용)' — 모든 글의 원본 (링크가 있는 사람 보기 가능). '뉴스' 탭 N~P열에 오늘 순위, '기록' 탭에 날마다 고른 주제(주식:가상자산 비율 확인용)
- `scripts/build_posts.py` — 시트에서 최근 24시간 글을 읽어 `data/posts.json` 생성 (커밋하지 않음)
- `scripts/generate_images.py` — ChatGPT(OpenAI) 이미지 API로 사진 생성
- `.github/workflows/build.yml` — 시트 읽기 + 사진 생성 + 앱 배포 (한국 시간 09:07~18:37, 30분마다, 16:22 한 번 더)
- `app/` — 휴대폰 앱 (홈 화면에 추가해서 사용)
- `images` 브랜치 — 사진 보관 (최근 글의 사진만, 기록 없이 덮어씀). 같은 사진이 Google Drive '생성된 사진' 폴더에도 복사됨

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
