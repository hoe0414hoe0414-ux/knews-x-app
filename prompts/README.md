# Claude 예약 작업의 지시문 (백업 사본)

실제로 실행되는 지시문은 Claude의 예약 작업(scheduled task) 안에 저장돼 있다. 이 폴더는 그 사본이다.
지시문을 바꾸면 예약 작업과 이 파일을 함께 고친다.

| 파일 | 예약 작업 | 언제 (한국 시간) |
|---|---|---|
| `collect.md` | K주식·코인 영문 요약 수집 | 매일 08:45, 11:45, 15:45 (15:45에 순위 결정 → GitHub 사진 생성 실행) |
| `buffer.md` | K-Moneyman Threads·Facebook 자동 예약 | 매일 16:25 (사진 없으면 GitHub 사진 생성을 한 번 더 실행, 16:40까지 없으면 Higgsfield) |

비밀번호·API 키는 여기에 없다. OpenAI 키는 GitHub Secrets(`OPENAI_API_KEY`)에만 있다.
