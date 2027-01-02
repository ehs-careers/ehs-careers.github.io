# -*- coding: utf-8 -*-
"""Workday 채용 사이트(<host>.myworkdayjobs.com/<site>) 공고 목록 — 표준 라이브러리만 (2027-01-02).
화면이 부르는 공개 목록  POST https://<host>.myworkdayjobs.com/wday/cxs/<회사키>/<site>/jobs
  본문 {"appliedFacets": {}, "limit": 20, "offset": N, "searchText": ""} → {"total": n, "jobPostings": [{title, externalPath, locationsText, postedOn}]}
 - 목록에 마감일은 없다(원문 확인 단계에서 읽는다). 주말 점검 때는 JSON 대신 점검 화면(HTML)이 온다 → 실패로 알린다.
 - robots.txt(samyang.wd3): Allow /Samyang/, Disallow /refreshFacet/ 뿐 — 2027-01-02 확인.
수집처목록: {"type": "api", "adapter": "workday", "tenant": "samyang.wd3/Samyang", "company": "삼양그룹"}"""
import json
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
LIMIT, MAX_PAGES, DELAY = 20, 10, 4.0


def parse(data: dict, base: str, company: str) -> list:
    return [{"title": x.get("title") or "", "href": base + (x.get("externalPath") or ""), "company": company,
             "block": " ".join(str(v) for v in (company, x.get("locationsText") or "", x.get("postedOn") or "") if v)}
            for x in data.get("jobPostings") or []]


def fetch(tenant: str, company: str = "") -> list:
    host, _, site = tenant.partition("/")
    key = host.split(".")[0]
    base = f"https://{host}.myworkdayjobs.com/{site}"
    out, total = [], None
    for page in range(MAX_PAGES):
        if page:
            time.sleep(DELAY)
        req = urllib.request.Request(f"https://{host}.myworkdayjobs.com/wday/cxs/{key}/{site}/jobs",
                                     data=json.dumps({"appliedFacets": {}, "limit": LIMIT, "offset": page * LIMIT, "searchText": ""}).encode(),
                                     headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(45)   # Workday 는 짧은 간격의 호출을 429 로 막는다(2027-01-02 실측: 몇 분 간격이면 통과) — 한 번만 쉬었다 다시
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read().decode("utf-8", "replace")
        if not raw.lstrip().startswith("{"):
            raise RuntimeError(f"{host}: 목록 대신 화면이 옴(점검 중이거나 주소가 바뀜)")
        d = json.loads(raw)
        total = d.get("total") if total is None else total   # 둘째 쪽부터는 total 이 0 으로 오기도 한다
        got = parse(d, base, company or key)
        out += got
        if not got or len(out) >= (total or 0):
            break
    return out
