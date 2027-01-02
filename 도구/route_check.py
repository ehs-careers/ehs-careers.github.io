# -*- coding: utf-8 -*-
"""경로끼리 맞대 보기 (2027-01-02 사용자: "최대한 누락 없이").
같은 공고를 서로 독립인 경로가 각각 잡았는지 세어, 한 경로가 새는 것을 숫자로 본다.
  - 검색: 사람인·잡코리아·인크루트(모음 검색 + 사람인 안의 회사 페이지)
  - 공식: 회사·그룹 공식 채용 사이트(포털, 공식 API)
  - 자소설: 자소설닷컴
읽는 법
  - '공식·자소설에만' = 검색 쪽이 놓친 공고. 많으면 그 회사들의 공식 사이트를 더 붙여야 한다.
  - '검색에만(공식 수집처 있는 회사)' = 공식 수집기가 놓친 공고. 수집기 고장·다른 채용 사이트 사용을 의심.
DB 의 seen_by(그 공고를 본 수집처 이름들)를 쓰고, 없으면 source 한 칸으로 센다(그때는 '둘 다'가 적게 나온다).
  python 도구/route_check.py [--days 7] [--db 경로]
"""
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dedup_view import norm_co, same_company, same_title, title_core  # noqa: E402


def load_sources(path=ROOT / "수집처목록.json"):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return []


def route_of(src):
    """수집처 한 곳 → '검색' | '공식' | '자소설' | ''(모름)"""
    if not src:
        return ""
    ad, url = str(src.get("adapter") or ""), src.get("url") or ""
    if "jasoseol" in url or "jasoseol" in ad:
        return "자소설"
    if ad.startswith("aggregators:") or src.get("type") in ("search", "company"):
        return "검색"
    if src.get("type") in ("api", "portal"):
        return "공식"
    return ""


def official_names(sources):
    return [norm_co(s.get("company") or "") for s in sources if not s.get("disabled") and route_of(s) == "공식" and s.get("company")]


def has_official(company, names, group_of=lambda c: ""):
    """그 회사(또는 그 회사의 그룹)에 공식 수집처가 있는가 — 이름 앞부분 일치(어림)."""
    c, g = norm_co(company), norm_co(group_of(company) or "")
    return any(len(n) >= 2 and (c.startswith(n) or g == n) for n in names)


def summarize(rows, sources, group_of=lambda c: "", keep=lambda r: True):
    """rows: dict(company,title,source,seen_by,first_seen…) 목록 → 요약 dict"""
    by = {s["name"]: route_of(s) for s in sources}
    names = official_names(sources)
    items = []
    for r in rows:
        if not keep(r):
            continue
        srcs = {x for x in (r.get("seen_by") or "").split("|") if x} | {r.get("source") or ""}
        rt = {by.get(x, "") for x in srcs} - {""}
        if rt:
            items.append({"company": r["company"], "title": r["title"], "core": title_core(r["title"], r["company"]), "routes": rt})
    groups = []   # 같은 공고(제목 핵심·회사 같음)는 한 묶음
    for it in items:
        for g in groups:
            if same_company(g["company"], it["company"]) and same_title(g["core"], it["core"]):
                g["routes"] |= it["routes"]
                break
        else:
            groups.append(dict(it, routes=set(it["routes"])))
    only_off = [g for g in groups if "검색" not in g["routes"]]
    only_search = [g for g in groups if g["routes"] == {"검색"}]
    leak = [g for g in only_search if has_official(g["company"], names, group_of)]
    show = lambda L: [f"{g['company']} · {g['title'][:30]}" for g in L[:8]]
    return {"total": len(groups), "both": len(groups) - len(only_off) - len(only_search),
            "onlyOfficial": len(only_off), "onlySearch": len(only_search), "officialLeak": len(leak),
            "onlyOfficialList": show(only_off), "officialLeakList": show(leak)}


def from_db(con, since, st=None, days=7):
    """since(YYYY-MM-DD) 이후 처음 본 공고 중 화면에 올릴 만한 대기업(계열) 공고만"""
    import 채용레이더 as jr
    import export_site as ex
    st = st or jr.load_settings()
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM jobs WHERE first_seen>=?", (since,))]

    def keep(r):
        return (r.get("size_rank") or 5) <= 2 and not ex.drop_reason(r, st)[0]
    return dict(summarize(rows, load_sources(), jr.large_group_of, keep), days=days)


def line(s):
    """일요일 요약에 붙는 한 줄"""
    if not s or not s.get("total"):
        return ""
    return (f"경로 맞대기({s.get('days', 7)}일·대기업 {s['total']}건): 둘 다 {s['both']} · 공식·자소설에만 {s['onlyOfficial']} · 검색에만 {s['onlySearch']}"
            + (f" · ⚠ 공식 수집기가 놓친 듯 {s['officialLeak']}" if s.get("officialLeak") else ""))


if __name__ == "__main__":
    import argparse
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--db")
    a = ap.parse_args()
    import 채용레이더 as jr
    con = sqlite3.connect(a.db or jr.DB_PATH)
    s = from_db(con, (jr.today() - dt.timedelta(days=a.days)).isoformat(), days=a.days)
    print(line(s) or "대상 공고 없음")
    for k, label in (("onlyOfficialList", "공식·자소설에만(검색 쪽이 놓침)"), ("officialLeakList", "검색에만 — 공식 수집처가 있는 회사(공식 수집기가 놓침?)")):
        if s.get(k):
            print(f"\n[{label}]")
            for x in s[k]:
                print("  ", x)
