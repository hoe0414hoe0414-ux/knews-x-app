# Claude 예약 작업의 지시문 (백업 사본)

실제로 실행되는 지시문은 Claude의 예약 작업(scheduled task) 안에 저장돼 있다. 이 폴더는 그 사본이다.
지시문을 바꾸면 예약 작업과 이 파일을 함께 고친다.

| 파일 | 예약 작업 | 언제 (한국 시간) |
|---|---|---|
| `collect.md` | K주식·코인 베스트5 글 작성 | 매일 15:45 한 번 (제목 수집 → 베스트 5 → Opus 본문 → 시트 5행 → GitHub 사진 생성 실행) |
| `buffer.md` | K-Moneyman Threads·Facebook·LinkedIn 자동 예약 | 매일 16:25 (LinkedIn 장 마감 분석을 16:30에 먼저 예약, 사진 없으면 GitHub 사진 생성을 한 번 더 실행, 16:40까지 없으면 Higgsfield) |

모델 (2026-12-03 사용자 결정): 두 작업 모두 Sonnet 5.5로 돌고, 수집 작업의 본문 글(C·D·E·L·M)만 Opus 5.5 하위 에이전트가 기사 본문을 직접 읽고 쓴다.

비밀번호·API 키는 여기에 없다. OpenAI 키는 GitHub Secrets(`OPENAI_API_KEY`)에만 있다.
