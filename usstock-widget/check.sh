#!/usr/bin/env bash
# 가상 휴대폰에 앱을 설치하고 위젯 시험을 돌린 뒤 화면을 shots/ 에 모은다.
set -u
mkdir -p shots
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell am instrument -w kr.usstock.helper.test/androidx.test.runner.AndroidJUnitRunner | tee shots/test.txt
for n in app widget-real widget-sample; do
  adb exec-out run-as kr.usstock.helper cat "files/$n.png" > "shots/$n.png"
done
grep -q "^OK (" shots/test.txt
