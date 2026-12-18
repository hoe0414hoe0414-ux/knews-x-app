# K마켓 X 게시 도우미

한국 주식·가상자산 기사를 해외(유럽) 투자자용 영문 글로 정리하는 시스템. X는 휴대폰 앱에서 점검한 뒤 직접 올리고, Threads·Facebook 페이지·LinkedIn은 Buffer로 자동 예약된다. 컴퓨터가 꺼져 있어도 돌아간다.

- 휴대폰 앱: https://hoe0414hoe0414-ux.github.io/knews-x-app/
- 원칙: [PRINCIPLES.md](PRINCIPLES.md)

## 흐름

| 시각 (한국) | 하는 일 | 어디서 |
|---|---|---|
| 15:45 (하루 한 번) | 원칙에 맞는 기사 제목만 모음 → 뜨거움 점수로 베스트 5 선정 → 그 5개 본문만 Opus가 읽고 X/Threads/Facebook 글 작성(장 마감 시황 글은 LinkedIn 분석 글도) → 1·2위 사진 프롬프트 → Google 시트에 오늘 5행만 저장(어제 행 삭제) → 사진 생성 실행 (16:15쯤 끝) | Claude 예약 작업 (클라우드) |
| 09:07~18:37, 30분마다 (+16:22) | 시트에서 최근 24시간 글을 읽어 앱 다시 만들기, 사진 생성(하루 최대 2장) | GitHub Actions |
| 16:15·16:20·16:25 | 사진 생성·앱 배포(build.yml)를 실행시킴 (GitHub 예약 실행이 자주 빠져서 둔 확실한 알람. 토큰은 cron-job.org에만 있음) | cron-job.org (외부 알람) |
| 16:25 | LinkedIn 평일 장 마감 분석(16:30, 유럽 출근 30분 전, 주말은 쉼), 1~3위 Threads(16:45·17:05·17:25), 1~2위 Facebook(16:55·17:30)을 Buffer에 예약 | Claude 예약 작업 (클라우드) |
| 16:30·16:50·17:10·17:30 | 앱에서 1~4위 글 점검 → X에 직접 게시 (휴대폰 캘린더 알림 'X 게시할 시간') | 사용자 휴대폰 |

## 구성

- Google 시트 'K뉴스 영문 요약 (X 게시용)' — 모든 글의 원본 (링크가 있는 사람 보기 가능). '뉴스' 탭 N~P열에 오늘 순위, T열에 LinkedIn 글(평일 장 마감 분석, 그 기사 행에만), '기록' 탭에 날마다 고른 주제(주식:가상자산 비율 확인용)
- `scripts/build_posts.py` — 시트에서 최근 24시간 글을 읽어 `data/posts.json` 생성 (커밋하지 않음)
- `scripts/generate_images.py` — ChatGPT(OpenAI) 이미지 API로 사진 생성
- `.github/workflows/build.yml` — 시트 읽기 + 사진 생성 + 앱 배포 (한국 시간 09:07~18:37, 30분마다, 16:22 한 번 더)
- `app/` — 휴대폰 앱 (홈 화면에 추가해서 사용)
- `images` 브랜치 — 사진 보관 (최근 글의 사진만, 기록 없이 덮어씀)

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

## 주식 새벽 분석 (카톡 알림)

`stock/` 폴더와 `.github/workflows/stock-analysis.yml`. 한국 시간 화~토 07:00(예비 07:30)에 관심 종목을 기술적 지표(이동평균·RSI·MACD·볼린저·거래량·52주 고저)로 분석해서 요약 3건을 카카오톡 '나에게 보내기'로 보내고, 전체 리포트는 `stock-reports` 브랜치(`latest.md`, 날짜별 파일)에 남긴다. 카톡 Secret은 아침 댓글 알림과 같은 것을 쓴다.

- 종목 바꾸기: `stock/watchlist.yaml` (코스피 `005930.KS`, 코스닥 `247540.KQ`, 미국 `AAPL`)
- 바로 실행: Actions → 주식 새벽 분석 (카톡 알림) → Run workflow
- 공개 저장소라 리포트도 누구나 볼 수 있다. 투자 권유가 아닌 참고 자료다.
