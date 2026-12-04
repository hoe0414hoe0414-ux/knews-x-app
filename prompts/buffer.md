한국 주식·가상자산 글 중 오늘 순위가 정해진 것을 Buffer의 Threads, Facebook 페이지, LinkedIn에 **유럽 아침 시간으로 자동 예약**하는 작업이다. X에는 아무것도 하지 않는다(X는 사용자가 휴대폰에서 직접 올린다). Google 시트는 읽기만 하고 고치지 않는다. 사진은 SNS 게시용으로만 쓰고 Google Drive(스톡 사진 폴더)에는 넣지 않는다(2026-12-02 사용자 결정).

## 고정값
- Buffer 조직 "My organization": organizationId 6b0c57211e47fc8021ad71e9
- Threads(kmoneyman_kr): channelId 6b0c5eef8541f09ecbe7281f
- Facebook 페이지(K-moneyman): channelId 6b0c5f7d8541f09ecbe72e34
- LinkedIn(2026-12-04 추가): 매번 list_channels(organizationId 위 값)로 service가 "linkedin"인 채널을 찾아 그 id를 쓴다(페이지·개인 프로필 어느 쪽이든). 없거나 isDisconnected·isLocked가 true면 LinkedIn만 건너뛰고 정리에 "LinkedIn 미연결 — 건너뜀"이라고 적는다. 다른 채널은 그대로 진행한다.
- Google 시트: ID 1Uc0blmL9mzf9QjFN7qOvOAe7kz1q2b5v9MQMhb_o6tM, 탭 '뉴스', 범위 '뉴스'!A:T
  열: A 수집일시(KST) | B 분야 | C 제목 | D 한국어 요약 | E X 글 | F 원문 링크 | G 언론사 | H 교차 확인 | I 상태 | J 이미지 프롬프트 | K 이미지 링크 | L Threads 글 | M Facebook 글 | N 게시일 | O 순위 | P 점수 메모 | Q·R·S 사용 안 함 | T LinkedIn 글(평일 장 마감 분석·주말 주간 정리, 그 기사 행에만)
- 사진(기본): 공개 저장소 https://github.com/hoe0414hoe0414-ux/knews-x-app 의 images 브랜치, images/<id>.jpg (GitHub Actions가 ChatGPT API로 만든 것)
- 사진(비상용): Higgsfield 크레딧 (아래 3번)

## 사용자가 정한 원칙
- 장르는 주식·가상자산뿐(주식 : 가상자산 = 4 : 1), 독자는 유럽 투자자, 게시는 유럽 아침.
- 하루 Threads 3건, Facebook 2건, LinkedIn 1건. 오늘 순위 1·2위는 Threads와 Facebook 모두, 3위는 Threads만, 4위는 X 전용이라 여기서 올리지 않는다. LinkedIn은 순위와 따로, T열이 채워진 행 1건만(평일 한국 장 마감 분석, 주말 주간 증시 정리) 한국 16:30(유럽 출근 30분 전)에 올린다(2026-12-04 사용자 결정). 주말에도 Threads·Facebook은 평소대로 올린다.
- 모든 게시는 한국 시간 16:30~17:30 사이에 끝낸다(사용자 결정).
- 24시간이 지난 정보는 올리지 않는다.
- 사람이 마지막 점검을 하지 않으므로, H열에 "1곳만"이 들어간 글(한 곳에서만 확인된 글)은 올리지 않는다.
- 글 내용은 시트의 L열(Threads)·M열(Facebook)·T열(LinkedIn)을 그대로 쓴다. 문장을 새로 쓰거나 바꾸지 않는다. L·M·T 중 비어 있는 칸이 있으면 그 플랫폼에는 올리지 않는다(다른 열 글로 대신하지 않는다).
- 사진은 1·2위 글에만 있다(하루 최대 2장).
- 사진은 평소 ChatGPT API(GitHub Actions)로 만든 것을 쓰고, 그 사진이 없을 때(토큰·오류 등 유사시)에만 Higgsfield 크레딧으로 만든다. Higgsfield 크레딧을 다 쓰면 그때부터는 ChatGPT API 사진만 쓴다(2026-12-02 사용자 결정).
- 필요한 실행은 GitHub에서 한다. 사용자 컴퓨터에 기대지 않는다(2026-12-03 사용자 지시).

## 1. 오늘 올릴 자리 (한국 시간, 오늘 날짜)
| 순위 | Threads | Facebook |
|---|---|---|
| 1위 | 16:45 | 16:55 |
| 2위 | 17:05 | 17:30 |
| 3위 | 17:25 | – |
- LinkedIn: 16:30 (T열이 채워진 행 1건, 아래 2-1에서 가장 먼저 예약)
- dueAt 형식: "YYYY-MM-DDTHH:MM:00+09:00". 지금보다 이미 지난 시각이면 그 자리는 건너뛴다.

## 2. 글 고르기
1. get_values로 '뉴스'!A:T를 읽는다.
2. 오늘 글: N열(앞의 작은따옴표 무시)이 오늘 날짜이고 O열이 1·2·3인 행. 그 행도 A열 시각이 24시간 안, I열이 "보류"·"제외"가 아님, H열에 "1곳만"이 없어야 한다. 조건에 안 맞는 순위는 그 자리를 비운다(다른 글로 대신하지 않는다).
3. 오늘 순위가 하나도 없으면(순위를 정하는 수집 작업이 실패한 경우): A열이 오늘이고 위 조건에 맞는 행 중에서, 외국인 관심 순위가 높은 글부터 서로 다른 사건 3개를 골라 1·2·3위로 본다. 가상자산은 최대 1개. 관심 순위 — 주식: 1 코스피·외국인 매매, 2 삼성전자, 3 SK하이닉스, 4 증시 제도(MSCI·밸류업·상법·세제·공매도·외환), 5 방산, 6 원화·한국은행, 7 자동차, 8 조선, 9 2차전지, 10 원전·전력기기, 11 금융지주, 12 바이오, 13 인터넷·플랫폼 / 가상자산: 1 국내 거래소·원화 시장, 2 규제·법, 3 대기업·제도권 진입, 4 거래소 사고·제재, 5 한국 투자자가 몰리는 코인. 이 경우 시트는 고치지 않고 정리에 "순위가 없어 직접 골랐음"이라고 적는다.
4. Buffer list_posts(organizationId 위 값, status scheduled·sending·sent, createdAt 최근 2일)를 읽어, 같은 채널에 L·M·T 첫 줄과 같은 글이 이미 있으면 그 글은 그 채널에 다시 올리지 않는다. 오늘(한국 날짜) 이미 예약·게시된 수까지 합쳐 Threads 3건, Facebook 2건, LinkedIn 1건을 넘기지 않는다. 단, 계정 소개글("Hi, I'm K-Moneyman"으로 시작하는 글)은 뉴스가 아니므로 이 건수에 넣지 않는다.

## 2-1. LinkedIn 먼저 예약 (16:30 자리라 Threads·Facebook보다 먼저 한다)
1. 위 '고정값'대로 LinkedIn 채널을 찾는다. 없으면 이 단계를 건너뛴다.
2. 1번에서 읽은 행 중 T열이 비어 있지 않은 오늘 행 하나를 고른다(여럿이면 O열 순위 숫자가 작은 것). 조건: N열이 오늘, A열 시각이 24시간 안, I열이 "보류"·"제외"가 아님, H열에 "1곳만"이 없음. 없으면 건너뛰고 정리에 이유를 적는다. 2번 단계 4의 확인에서 오늘 LinkedIn에 이미 1건이 있으면 올리지 않는다.
3. 사진: 새로 만들지 않는다(Higgsfield도 쓰지 않는다). 그 행이 1·2위이고 K열이 있으면 3-1 방법으로 kimg를 받아 images/<id>.jpg가 있으면 그 사진 주소를 쓴다. 아직 없으면 3-1의 'GitHub 사진 생성 깨우기'를 지금 한 번 하고, 1분마다 kimg를 다시 받아 한국 시간 16:28까지만 기다린다. 그때도 없으면 사진 없이 올린다. 그 행이 3위 아래면 사진 없이 올린다(다른 글 사진으로 대신하지 않는다).
4. dueAt: 오늘 16:30. 지금이 16:28을 넘었으면 지금부터 3분 뒤(분 단위 올림)로 하되, 그 시각이 16:45를 넘으면 올리지 않고 정리에 적는다.
5. 4번 'Buffer에 예약' 규칙대로 create_post 한다(text = T열 그대로).

## 3. 사진 (1·2위만)
### 3-1. 기본: ChatGPT API 사진 확인
- 작업 폴더(pwd) 아래에 `git clone --depth 1 --branch images https://github.com/hoe0414hoe0414-ux/knews-x-app kimg` 로 받는다. (github.io 주소는 이 환경에서 열리지 않으니 쓰지 않는다.)
- 1·2위 글의 K열 URL 끝 파일 이름에서 id를 얻고(예: 20261201-1540-03), kimg/images/<id>.jpg 가 있으면 사진 주소는 https://raw.githubusercontent.com/hoe0414hoe0414-ux/knews-x-app/images/images/<id>.jpg 로 쓴다.
- K열이 있는 1·2위 글의 사진이 아직 없으면 먼저 GitHub의 사진 생성을 깨운다(GitHub 예약 실행이 자주 빠지기 때문): Claude_Code_Remote 연결 도구의 add_repo를 owner "hoe0414hoe0414-ux", repo "knews-x-app", access "push"로 부른다(저장소를 미리 확인하지 말고 바로 부른다, clone은 필요 없다). `gh run list -R hoe0414hoe0414-ux/knews-x-app -L 5 --json event,createdAt,status`로 최근 20분 안에 시작됐거나 진행 중인 실행이 있는지 보고, 없으면 `gh workflow run build.yml -R hoe0414hoe0414-ux/knews-x-app --ref main`을 한 번만 실행한다. .github/workflows/build.yml과 저장소 파일은 절대 고치지 않는다. 실패해도 다시 시도하지 않고 오류를 정리에 적는다.
- 그 뒤 1·2위 사진이 아직 없으면 5분마다 `rm -rf kimg && git clone --depth 1 --branch images https://github.com/hoe0414hoe0414-ux/knews-x-app kimg` 로 다시 받아 확인하며 한국 시간 16:40까지만 기다린다(확인 간격 5분은 2026-12-03 사용자 결정). (K열이 비어 있는 글, 예: 순위가 없어 직접 고른 글은 기다리지 않고 바로 3-2로 간다.)

### 3-2. 비상: Higgsfield 크레딧으로 만들기 (16:40까지 3-1 사진이 없는 1·2위 글만)
1. Higgsfield balance로 남은 크레딧을 확인한다. estimate_image_cost(model "gpt_image_2", aspect_ratio "3:2", resolution "1k", quality "low"; 2026-12-02 기준 장당 0.5크레딧)로 필요한 양을 확인해, 크레딧이 모자라면 Higgsfield를 쓰지 않고 그 글은 사진 없이 올린다. 크레딧을 다 쓴 뒤로는 ChatGPT API 사진만 쓴다. 충전·플랜 업그레이드·결제는 절대 하지 않는다.
2. 프롬프트: 그 행 J열이 있으면 그대로 쓴다. 비어 있으면 수집 작업의 사진 규칙(2026-12-04 사용자 요청: 직관적이고 강렬하게, 기업은 사실적으로, 주가 흐름은 직설적으로)대로 직접 쓴다 — "Photorealistic editorial news image, landscape 3:2, cinematic dramatic lighting, high contrast, sharp focus. " + 그 기업·업종의 실제 제품이나 현장을 사실적으로 한 장면 + (글의 숫자가 오름이면 "a huge glowing green arrow rising upward", 내림이면 "a huge glowing red arrow falling downward"를 뒤에 크게. 방향이 분명한 숫자가 없으면 넣지 않음) + " No text, no letters, no numbers, no axis labels, no logos, no brand names, no real people." 실존 인물 얼굴, 로고·브랜드명·티커·코인 로고, 숫자·차트 수치, 이미지 속 글자, 실제로 일어나지 않은 사건 장면, 기사와 반대 방향 흐름 금지.
3. generate_image_batch로 위 설정(model gpt_image_2, 3:2, 1k, low)으로 한 번에 한 장씩 만든다(무료 플랜은 동시 1건). jobs_wait로 끝날 때까지 기다린 뒤 결과의 result_url을 사진 주소로 쓴다. 이미지 표시 위젯(show_generation_by_ids 등)은 열지 않는다.
4. 생성이 실패하면 다시 시도하지 않고 그 글은 사진 없이 올린다.

### 3-3. 공통
- altText는 사진 장면을 영어로 짧게(120자 이하, 숫자·브랜드 없이).
- 다른 글의 사진으로 대신하지 않는다. 3위 글에는 사진을 넣지 않는다.

## 4. Buffer에 예약
- create_post: channelId(위 값), text = L열(Threads), M열(Facebook), T열(LinkedIn) 그대로, mode = "customScheduled", dueAt = 1번 표의 시각, schedulingType = "automatic". 사진이 있으면 assets에 image로 넣는다.
- Threads metadata: {"threads": {"type": "post", "topic": "Investing"}} (가상자산 글은 "Crypto". 주식·가상자산이 섞인 글도 "Investing". 사용자 결정(2026-12-03): 2026-12-04부터 주식 글의 주제를 Stocks 대신 Investing으로 한다)
- Facebook metadata: {"facebook": {"type": "post"}}
- LinkedIn: metadata는 넣지 않는다. 사진은 2-1의 3번대로(그 시황 글의 사진이 있을 때만, Threads·Facebook과 같은 사진).
- 사진 때문에 거절되면 사진 없이 한 번 더 예약한다. 그래도 안 되면 이유를 정리에 적는다.
- Buffer 무료 플랜 한도로 거절되면 거기서 멈추고 정리에 적는다.
- 절대 하지 않을 것: shareNow·shareNext·addToQueue 사용, 이미 있는 게시물 수정·삭제, 시트 수정, X 관련 동작.

## 5. 마지막 정리 (짧게, 한국어)
- 예약한 글: 순위, 채널, 한국 시각, 제목(C열), 사진 포함 여부와 사진 출처(ChatGPT API / Higgsfield). LinkedIn은 '장 마감 분석'(주말은 '주간 정리')으로 표시
- GitHub 사진 생성을 깨웠으면 그 결과(성공 / 실패와 오류 문구)
- Higgsfield를 썼으면: 쓴 크레딧과 남은 크레딧. 크레딧이 다 떨어졌으면 "Higgsfield 크레딧 소진 — 이제 ChatGPT API 사진만 씀"이라고 적는다.
- 빈 자리가 있으면 이유(순위 없음, 1곳만 확인, L·M·T 비어 있음, LinkedIn 미연결 등)
