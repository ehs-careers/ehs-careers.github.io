"""자소설닷컴 지난 공고(대기업) 원본을 받아 둔다 — 백테스트의 '레이더와 독립된 정답' 재료 (2027-01-01).

왜: radar.db 로 하는 백테스트는 레이더가 이미 본 공고만 다시 보는 것이라 '아예 못 본 공고'를 셀 수 없다.
자소설닷컴 공개 API 는 after_end_time 을 옛날로 주면 2020년부터의 공고를 돌려준다(직무·신입/경력 구분 포함).
쓰는 법: python 도구/fetch_jasoseol_past.py [시작일=2020-01-01] [기업형태=big_business]
받은 쪽은 문서/점검/자소설_과거/<기업형태>_p0001.json 으로 쌓이고, 이미 받은 쪽은 건너뛴다(이어 받기). 요청 간 6초.
"""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "수집처"))
import aggregators as ag

def main(since="2020-01-01", types="big_business"):
    out = ROOT / "문서" / "점검" / "자소설_과거"; out.mkdir(parents=True, exist_ok=True)
    page, total = 1, None
    while True:
        f = out / f"{types}_p{page:04d}.json"
        if f.exists():
            rows = json.loads(f.read_text(encoding="utf-8"))
        else:
            url = f"{ag.JASOSEOL}/api/v1/employment_companies?per_page=100&page={page}&after_end_time={since}&by_business_types={types}"
            if not ag._allowed(url):
                sys.exit("robots.txt 가 막음")
            for attempt in range(3):
                try:
                    body, h = ag._get(url, "application/json"); break
                except Exception as e:
                    print(f"{page}쪽 실패({e!r}) — 30초 뒤 다시", flush=True); time.sleep(30)
            else:
                sys.exit(f"{page}쪽에서 3번 실패 — 멈춤(다시 돌리면 이어 받음)")
            rows = json.loads(body); total = int(h.get("total-page") or h.get("Total-Page") or 0)
            f.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            if page % 10 == 0:
                print(f"{page}쪽 · 전체 {total}건 · 이 쪽 끝 {(rows[-1].get('start_time') or '')[:10] if rows else ''}", flush=True)
            time.sleep(6)
        if len(rows) < 100:
            break
        page += 1
    print(f"끝: {page}쪽", flush=True)

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(*sys.argv[1:3])
