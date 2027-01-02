# -*- coding: utf-8 -*-
"""applyin.co.kr 채용 시스템(<tenant>.applyin.co.kr) 공고 목록 — 표준 라이브러리만 (2027-01-02).
화면(Vue)이 부르는 목록 주소  GET https://<tenant>.applyin.co.kr/x/jobs  → {"data": [{id, title, start, end, status, categories…}]}
 - 지난 공고까지 한꺼번에 준다 → 접수 마감(end)이 지나지 않은 것만 돌려준다.
 - robots.txt: 'User-agent: *  Disallow:'(전체 허용, GPTBot 만 금지) — 2027-01-02 확인.
 - 공고 원문: https://<tenant>.applyin.co.kr/jobs/<id>
수집처목록: {"type": "api", "adapter": "applyin", "tenant": "aekyungchemical", "company": "애경케미칼"}"""
import datetime as dt
import json
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def parse(data: dict, tenant: str, company: str, now: dt.datetime) -> list:
    out = []
    for x in data.get("data") or []:
        end = (x.get("end") or x.get("close") or "")[:19]
        try:
            if end and dt.datetime.strptime(end, "%Y-%m-%d %H:%M:%S") < now:
                continue   # 접수 끝난 공고
        except ValueError:
            pass
        cats = " ".join(c.get("text") or "" for c in x.get("categories") or [])
        period = f"{(x.get('start') or '')[:10].replace('-', '.')} ~ {end[:10].replace('-', '.')}" if end else "상시채용"
        out.append({"title": x.get("title") or "", "href": f"https://{tenant}.applyin.co.kr/jobs/{x.get('id')}",
                    "company": company, "block": f"{company} {cats} 접수기간 {period}".strip()})
    return out


def fetch(tenant: str, company: str = "", now: dt.datetime = None) -> list:
    req = urllib.request.Request(f"https://{tenant}.applyin.co.kr/x/jobs",
                                 headers={"User-Agent": UA, "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    if not isinstance(data.get("data"), list):
        raise RuntimeError(f"{tenant}: applyin 목록 형식이 바뀜")
    kst = dt.timezone(dt.timedelta(hours=9))
    return parse(data, tenant, company or tenant, now or dt.datetime.now(kst).replace(tzinfo=None))
