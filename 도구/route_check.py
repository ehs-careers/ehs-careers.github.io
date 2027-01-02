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
import re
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


def has_official(company, names, group_of=lambda c: "", seen=None):
    """그 회사에 공식 수집처가 있는가.
    seen = {공식 수집처 이름: 그 수집기가 실제로 돌려준 회사 이름들}(수집 기록 runs.health 의 companies) 이 있으면 그것으로만 판단한다
    — '현대자동차 채용'은 현대자동차 공고만 싣고 현대로템·해비치는 안 싣는다는 것이 자료로 드러난다.
    기록이 없는 수집처(화면 읽기 포털 등)만 이름 앞부분·그룹 이름으로 어림한다."""
    if seen:
        if any(same_company(company, c) for k, cs in seen.items() if k != "__company__" for c in cs):
            return True
        names = [n for n in names if n not in {norm_co(k) for k in seen.get("__company__", ())}]
    c, g = norm_co(company), norm_co(group_of(company) or "")
    return any(len(n) >= 2 and (c.startswith(n) or g == n) for n in names)


EHS_TOK = re.compile(r"안전|환경|보건|소방|방재|화학\s*물질|폐수|대기|수질|(?<![A-Za-z])(?:EHS|HSE|SHE|ESH|PSM)(?![A-Za-z])", re.I)


def _tok(title):
    return {re.sub(r"\s", "", m.group(0)).upper() for m in EHS_TOK.finditer(title or "")}


def same_posting_loose(a, b):
    """제목이 달라도 같은 공고로 볼 것인가: 같은 회사 + 같은 마감일(날짜) + 직무 낱말이 겹침.
    경로마다 제목을 다르게 올리는 회사(사람인 '안전보건직무 경력구성원 영입' / 자소설 '경력/신입사원 채용 | 안전/보건관리')용."""
    da, db = a.get("deadline") or "", b.get("deadline") or ""
    if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", da) and da == db and a["tok"] & b["tok"]):
        return False
    # 다른 자리를 한 건으로 세지 않기: 직무 낱말은 한쪽이 다른 쪽에 다 들어 있어야 하고(보건관리자 ↔ HSE팀(안전,환경) 은 따로),
    # 양쪽 다 근무지가 적혀 있으면 겹쳐야 한다(청주공장 ↔ 용인 은 따로)
    if not (a["tok"] <= b["tok"] or b["tok"] <= a["tok"]):
        return False
    pa, pb = _place(a["title"]), _place(b["title"])
    return not (pa and pb and not (pa & pb))


PLACE = re.compile("서울|부산|대구|인천|광주|대전|울산|세종|수원|용인|성남|판교|화성|동탄|평택|안산|시흥|안성|이천|여주|파주|김포|오산|부천|안양|기흥|천안|아산|당진|서산|대산|청주|오창|충주|음성|진천|증평|"
                   "전주|군산|익산|완주|새만금|여수|광양|순천|목포|영암|나주|포항|구미|경주|경산|김천|영주|창원|김해|양산|거제|진주|사천|함안|밀양|온산|원주|춘천|강릉|제주|마곡|송도|청라")


def _place(title):
    return set(PLACE.findall(title or ""))


def summarize(rows, sources, group_of=lambda c: "", keep=lambda r: True, seen=None):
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
            items.append({"company": r["company"], "title": r["title"], "core": title_core(r["title"], r["company"]), "routes": rt,
                          "deadline": r.get("deadline") or "", "tok": _tok(r["title"])})
    groups = []   # 같은 공고(제목 핵심·회사 같음)는 한 묶음
    for it in items:
        for g in groups:
            if same_company(g["company"], it["company"]) and (same_title(g["core"], it["core"]) or same_posting_loose(g, it)):
                g["routes"] |= it["routes"]
                g["tok"] = g["tok"] | it["tok"]
                break
        else:
            groups.append(dict(it, routes=set(it["routes"])))
    only_off = [g for g in groups if "검색" not in g["routes"]]
    only_search = [g for g in groups if g["routes"] == {"검색"}]
    leak = [g for g in only_search if has_official(g["company"], names, group_of, seen)]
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
    srcs = load_sources()
    return dict(summarize(rows, srcs, jr.large_group_of, keep, observed(con, srcs)), days=days)


def _health(con, runs=40):
    out = []
    for (h,) in con.execute("SELECT health FROM runs ORDER BY run_at DESC LIMIT ?", (runs,)):
        try:
            out.append({x["name"]: x for x in json.loads(h or "[]")})
        except Exception:
            out.append({})
    return out   # 최신부터


def observed(con, sources, runs=40):
    """공식 수집기가 최근 수집들에서 실제로 돌려준 회사 이름. '__company__' = 기록이 있는 수집처의 company 칸(어림에서 뺄 이름)."""
    off = {s["name"]: s for s in sources if route_of(s) == "공식"}
    seen = {}
    for h in _health(con, runs):
        for name, x in h.items():
            if name in off and x.get("companies"):
                seen.setdefault(name, set()).update(x["companies"])
    if seen:
        seen["__company__"] = {off[n].get("company") or "" for n in seen}
    return seen


def failing(con, sources, need=3):
    """공식 사이트·자소설 수집처 가운데 최근 need 번 연속 실패한 곳 → [(이름, 연속 횟수, 오류)].
    LS 공식 수집기가 이틀 동안 실패한 것을 아무도 몰랐다(2027-01-02) — 검색 쪽 일시 실패는 잦아 빼고, 독립 경로만 본다."""
    watch = {s["name"] for s in sources if not s.get("disabled") and route_of(s) in ("공식", "자소설")}
    hs = _health(con, 30)
    out = []
    for name in sorted(watch):
        n, err = 0, ""
        for h in hs:
            x = h.get(name)
            if x is None or x.get("ok"):
                break
            n += 1
            err = err or (x.get("error") or "")
        if n >= need:
            out.append([name, n, err[:60]])
    return out


SKIP_HOST = re.compile(r"jasoseol|saramin|jobkorea|incruit|naver\.|litt\.ly|linktr|notion|google|youtube|instagram|kakao|catch\.co|wanted|rapa\.or", re.I)


def new_hosts(con, sources, since):
    """자소설 공고에 적힌 '원 채용 페이지' 가운데 우리 수집처 목록에 없는 주소 → [[회사, 호스트]].
    GS칼텍스·현대로템처럼 공채 때마다 주소를 새로 여는 회사는 고정 수집처로 못 잡는다 — 열리는 날 알아채는 용도."""
    have = set()
    for s in sources:
        h = re.sub(r"https?://([^/?#]+).*", r"\1", s.get("url") or "").lower()
        if h:
            have.add(h)
        if s.get("tenant"):
            have.add(f"{s['tenant']}.recruiter.co.kr".lower())
            have.add(f"{s['tenant']}.career.greetinghr.com".lower())
    base = lambda h: ".".join(h.split(".")[-3:] if h.endswith((".co.kr", ".or.kr", ".go.kr")) else h.split(".")[-2:])
    have_base = {base(h) for h in have if not re.search(r"recruiter\.co\.kr|greetinghr\.com|careerlink\.kr|applyin\.co\.kr|myworkdayjobs|ninehire", h)}
    out, done = [], set()
    for co, snip in con.execute("SELECT company, snippet FROM jobs WHERE first_seen>=? AND size_rank<=2 AND snippet LIKE '%원 채용페이지:%'", (since,)):
        m = re.search(r"원 채용페이지:\s*https?://([^/?#\s·]+)", snip or "")
        if not m:
            continue
        h = m.group(1).lower()
        if h in have or base(h) in have_base or SKIP_HOST.search(h) or h in done:
            continue
        done.add(h)
        out.append([co, h])
    return out



def line(s):
    """일요일 요약에 붙는 한 줄"""
    if not s or not s.get("total"):
        return ""
    return (f"경로 맞대기({s.get('days', 7)}일·대기업 {s['total']}건): 둘 다 {s['both']} · 공식·자소설에만 {s['onlyOfficial']} · 검색에만 {s['onlySearch']}"
            + (f" · ⚠ 공식 수집기가 놓친 듯 {s['officialLeak']}" if s.get("officialLeak") else ""))


def _h(s):
    """텔레그램 HTML 글에 들어가는 이름 — &, <, > 가 섞이면 글 전체가 거절돼 요약이 통째로 빠진다"""
    import html
    return html.escape(str(s or ""), quote=False)


def extra_lines(m):
    """일요일 요약에 덧붙는 줄들: 연속 실패 중인 공식 수집처, 새로 보인 공식 채용 사이트"""
    out = []
    if m.get("failing"):
        out.append("⚠ 공식 수집처 연속 실패: " + ", ".join(f"{_h(n)}({k}번)" for n, k, _ in m["failing"][:6]))
    if m.get("newHosts"):
        out.append("🆕 목록에 없는 공식 채용 사이트: " + ", ".join(f"{_h(c)} {_h(h)}" for c, h in m["newHosts"][:5]))
    return out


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
