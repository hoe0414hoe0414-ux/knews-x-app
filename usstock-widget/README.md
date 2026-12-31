# 미국주식도우미 (안드로이드 위젯)

미국 정규장이 끝나면 관찰 종목을 분석해 **매수 · 홀딩 · 매도**를 홈 화면 위젯에 보여 준다.

- 분석: `stock/widget_signals.py` → `us-widget` 브랜치 `latest.json` (`.github/workflows/us-widget.yml`, 장 마감 8분 뒤, 예비 실행 포함)
- 보조지표 추가: `stock/widget_indicators.yaml` 의 down(하락장 1·2·3) 또는 up(상승장 a·b·c) 칸에 id 와 key 를 적는다. 앱은 다시 설치하지 않아도 된다.
- 종목 변경: `stock/swing_watchlist.yaml` (새벽 연구와 같이 쓴다)
- 앱 빌드: `.github/workflows/us-widget-app.yml` → `us-widget-build` 브랜치의 서명 전 APK

서명 키는 공개 저장소에 두지 않는다. 같은 키로 서명해야 휴대폰에서 덮어 설치된다.
