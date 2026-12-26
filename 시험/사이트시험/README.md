# 사이트 화면 시험 (가짜 자료 · 시험용 열쇠)

진짜 열쇠·진짜 자료 없이 index.html 기능을 브라우저에서 시험한다. 2026-12-26 처음 만듦.

1. 시험 폴더(작업 폴더 밖, 예: 임시 폴더)에 `웹페이지/index.html` 복사, `data/` 만들기
2. `python 가짜자료.py 1 <폴더>/data/jobs.json` → `RADAR_KEY=test-key-only-for-local-test python 도구/seal.py enc <json> <폴더>/data/jobs.enc` → 평문 json 지우기
3. 그 폴더에서 `python -m http.server 47913 --bind 127.0.0.1`, 브라우저로 `http://127.0.0.1:47913/index.html#k=test-key-only-for-local-test`
4. 1회차 확인: 마감 시각 지난 공고 = 마감 / '지원' 다시 눌러도 면접 유지 / 보관본(keep) 저장 / 지원 현황 숫자(탭·옆 상자·보드) 같음 / 추천: 휴지통 빠짐·검색·방향키 / 자소서 두 공고 연속 입력 둘 다 저장 / 백업에 jr-key 없음 / 색감 6개 바탕 다름
5. `python 가짜자료.py 2 …` 로 다음 회차(A 공고 빠짐, F 새로 생김) 자료로 바꾸고 새로고침(#k 다시 붙여서):
   A 가 보관본으로 '내 지원 현황'에 남고 상세·자소서 그대로 / F 만 새 공고 / '다 봤어요' 뒤 F 새것 아님
6. 끝나면 서버 끄고 시험 폴더 지우기

2026-12-26 결과: 위 항목 전부 PASS.
