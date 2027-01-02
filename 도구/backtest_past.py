"""지난 공고 백테스트 — 레이더와 독립된 자료(자소설닷컴 2020년~ 대기업 공고)를 지금 규칙에 통과시켜 '놓침'을 센다 (2027-01-01).

왜: backtest_big.py 는 radar.db(레이더가 이미 본 공고, 2026-10~12)만 다시 본다 → 못 본 공고는 셀 수 없고 기간도 석 달.
이 도구는 자소설닷컴이 갖고 있는 7년치 대기업 공고의 직무(field) 하나하나를 수집 때와 같은 길로 보낸다:
  ① 자소설 그물(aggregators.EHS_RE) → ② 후보 그물(설정 candidate_pattern) → ③ judge(직무 규칙·경력·신입) → ④ 화면 규칙(export drop_reason)
  → ⑤ 회사 등급(대기업/우량 중견이면 보임, 중견·기타면 숨김)
넓은 그물(NET)에 걸린 직무 가운데 어디서 빠졌는지 까닭별로 세고, 빠진 것을 전부 파일로 남긴다(사람이 읽고 '정당한 제외/진짜 놓침'을 가른다).

한계(결과를 읽을 때): 자소설닷컴은 신입·인턴 공채 위주라 경력 공고 표본이 적다. 원문 확인(공고검증)·회사 정보(사람인)는 다시 못 돌린다 →
회사 등급은 이름·공정위 명단으로만 본 값이고, 원문으로 빠지는 것(계약직·교대)은 여기 안 잡힌다. 수집 경로(그 공고를 실제로 봤을까)는 이 도구가 재지 못한다.

쓰는 법: python 도구/fetch_jasoseol_past.py 로 원본을 받은 뒤  python 도구/backtest_past.py [--from 2020] [--to 2026] [--out 파일]
"""
import argparse, json, re, sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "도구")); sys.path.insert(0, str(ROOT / "수집처")); sys.path.insert(0, str(ROOT))
import export_site as ex
import aggregators as ag
jr = ex.jr

# 정답 후보를 뽑는 넓은 그물 — 수집기의 그물(EHS_RE·candidate_pattern)보다 넓게 잡아 그물 자체의 구멍도 보이게 한다
NET = re.compile(r"환경|안전|보건|산업\s*위생|(?<![A-Za-z])(?:Q?EHS|SHEQ?|HSEQ?|ESH|HSSE|PSM|ESG|RC)(?![A-Za-z])|공정\s*안전|화학\s*물질|화관법|화평법|유해|위험물|온실가스|탄소|"
                 r"대기|수질|폐수|폐기물|토양|방재|소방|재해|Safety|Environment|Health|Compliance|규제|인허가", re.I)
DIV = {1: "신입", 2: "경력", 3: "인턴", 4: "계약직", 7: "교육"}
# '핵심 직무' = 직무 칸만 읽어도 환경·안전 담당이 분명한 정규 채용(신입·경력). 재현율의 분모 — 수집기 규칙과 따로 정한 잣대라야 한다(같은 규칙이면 순환)
CORE = re.compile(r"환경\s*[/&·.,_]?\s*안전|안전\s*[/&·.,_]?\s*환경|(?<![A-Za-z])(?:EHS|HSE|SHE|ESH|HSSE)Q?(?![A-Za-z])|안전\s*[/·&,]?\s*보건|산업\s*안전|공정\s*안전|"
                  r"(?<![A-Za-z])PSM(?![A-Za-z])|안전\s*관리|환경\s*관리|보건\s*관리|화학\s*물질|화관법|유해\s*화학|대기\s*환경|수질|폐수|폐기물|온실가스|중대\s*재해|산업\s*위생|"
                  r"^\s*(?:환경|안전|보건)\s*$|[_\-\]>)]\s*(?:환경|안전|보건)\s*$", re.I)
NONCORE = re.compile(r"기능\s*안전|식품|정보\s*보안|보안|소방|방재|전기\s*안전|전기|가스|설계|시공|현장|연구|개발|품질|영업|친환경|시설|(?<![A-Za-z])FM|컨설팅|오퍼레이터|운영|운전|인프라|건축|토목|"
                     r"플랜트|고객\s*안전|기술직|기능직|고졸|보훈|별정|전문직|계약|인턴|Functional|차량|항공|운항|철도|선박|해사|해상|의료|간호|약|임상|제품\s*안전|안전성|교육", re.I)
BUILD = re.compile(r"건설|이앤씨|E&C|엔지니어링|에코플랜트|토건|산업개발|(?<![A-Za-z])E&A|자이|건축|주택|호반|중흥|부영|대방|한양|태영|계룡|쌍용건설|한신공영|금호건설|동부건설|두산에너빌리티", re.I)


def core_kind(rec):
    """'' 핵심 아님 / '핵심' / '핵심(건설)' — 건설사는 사용자 기준(현장 안전 제외)이라 따로 센다"""
    f, div = rec["field"] or rec["title"], rec["div"]
    if not ("신입" in div or "경력" in div) or not CORE.search(f) or NONCORE.search(f) or NONCORE.search(rec["title"] if not rec["field"] else ""):
        return ""
    return "핵심(건설)" if BUILD.search(rec["company"] + " " + f) else "핵심"


def load(since, until):
    seen = {}
    for f in sorted((ROOT / "문서" / "점검" / "자소설_과거").glob("big_business_p*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            y = int((r.get("start_time") or "0000")[:4])
            if since <= y <= until:
                seen[r["id"]] = r
    return list(seen.values())


def units(r):
    """공고 1건 → 정답 후보(직무) 목록. 수집기(fetch_jasoseol)가 만드는 항목과 같은 모양의 item 도 같이 만든다(그물에 안 걸리면 item=None)."""
    cg = r.get("company_group") or {}
    size = ag._JS_SIZE.get(cg.get("business_size") or "", cg.get("business_size") or "")
    period = f"{(r.get('start_time') or '')[:16].replace('T', ' ')} ~ {(r.get('end_time') or '')[:16].replace('T', ' ')}"
    emps = r.get("employments") or []
    hits = [e for e in emps if ag.EHS_RE.search(e.get("field") or "")]
    title_hit = bool(ag.EHS_RE.search(r.get("title") or ""))

    def item(e):
        div = "/".join(DIV.get(d, str(d)) for d in (e or {}).get("division") or [])
        return {"company": r.get("name") or "", "title": f"{r.get('title')} | {e.get('field')}" if e else (r.get("title") or ""),
                "href": f"{ag.JASOSEOL}/recruit/{r['id']}",
                "block": " · ".join(x for x in [period, div, f"기업형태:{size}" if size else "", f"그룹:{cg.get('name')}" if cg.get("name") else "",
                                                f"원 채용페이지:{r.get('employment_page_url')}" if r.get("employment_page_url") else ""] if x)}
    out = []
    for e in emps:
        if NET.search(e.get("field") or ""):
            out.append((e, item(e) if e in hits else None))
    if not out and NET.search(r.get("title") or ""):   # 직무 칸엔 없고 공고 제목에만 있는 것
        out.append((None, item(None) if (title_hit and not hits) else None))
    return out


_ctx = {}
def verdict(it, t):
    """수집기가 만든 항목 1개를 지금 규칙(후보 그물 → judge → 화면 제외 → 회사 등급)에 통과시킨다. 돌려주는 값: '보임' 또는 떨어진 까닭. 회귀 테스트도 이것을 쓴다."""
    if not _ctx:
        st = jr.load_settings()
        _ctx.update(st=st, src=next(s for s in jr.load_json("수집처목록.json") if s.get("name") == "자소설닷컴 (API)"), cand=re.compile(st["candidate_pattern"], re.I),
                    groups=ex.load_large_groups(), mids=[m for m in st.get("mid_companies", []) if len(m) >= 2])
    st = _ctx["st"]
    if not _ctx["cand"].search(it["title"] + " " + it["block"]):
        return "② 후보 그물 밖"
    j, why = jr.judge(_ctx["src"], it, st, t)
    if not j:
        return "③ " + why
    j.update(id="x", status="open", first_seen=t.isoformat(), last_seen=t.isoformat())
    why, _sec = ex.drop_reason(j, st)
    if why:
        return "④ 화면: " + why
    tier, _, sub = ex.tier_sub(j, j.get("size") or "", _ctx["groups"], _ctx["mids"])
    return ("⑤ 숨김(회사 등급 중견·기타" + (f" · {sub}" if sub else "") + ")") if tier == "중견·기타" else "보임"


def run(since, until, out_path):
    rows, tally = [], defaultdict(Counter)
    posts = load(since, until)
    for r in posts:
        y = (r.get("start_time") or "")[:4]
        try:
            t = date.fromisoformat((r.get("start_time") or "")[:10])
        except ValueError:
            continue
        for e, it in units(r):
            div = "/".join(DIV.get(d, str(d)) for d in (e or {}).get("division") or []) or "-"
            rec = {"id": r["id"], "year": y, "company": r.get("name") or "", "title": r.get("title") or "", "field": (e or {}).get("field") or "", "div": div,
                   "start": (r.get("start_time") or "")[:10], "end": (r.get("end_time") or "")[:10]}
            why = "① 자소설 그물 밖" if it is None else verdict(it, t)
            rec["why"] = why or "보임"
            rec["core"] = core_kind(rec)
            rows.append(rec)
            tally[y][rec["why"]] += 1; tally["전체"][rec["why"]] += 1
    out_path.write_text(json.dumps({"_설명": "backtest_past.py 결과 — why 가 '보임'이 아닌 것이 사람이 볼 목록", "posts": len(posts), "rows": rows}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"자소설닷컴 대기업 공고 {len(posts):,}건({since}~{until}) · 넓은 그물에 걸린 직무 {len(rows):,}개 → {out_path}")
    for y in sorted(tally):
        c = tally[y]; n = sum(c.values())
        print(f"\n[{y}] 직무 {n:,}개 · 보임 {c['보임']:,} ({c['보임'] / n:.0%})")
        for k, v in c.most_common():
            if k != "보임":
                print(f"   {v:>5}  {k}")
    print("\n== 핵심 직무(직무 칸이 환경·안전 담당인 신입·경력 정규 채용, 건설사 제외) 가운데 지금 규칙으로 보이는 비율 ==")
    for y in sorted({r["year"] for r in rows}) + ["전체"]:
        xs = [r for r in rows if r["core"] == "핵심" and (y == "전체" or r["year"] == y)]
        if xs:
            def rate(ys): return f"{sum(1 for r in ys if r['why'] == '보임')}/{len(ys)}" + (f" ({sum(1 for r in ys if r['why'] == '보임') / len(ys):.0%})" if ys else "")
            print(f"  [{y}] {rate(xs)} · 신입 {rate([r for r in xs if '신입' in r['div']])} · 경력 {rate([r for r in xs if '경력' in r['div']])}")
    xs = [r for r in rows if r["core"] == "핵심(건설)"]
    print(f"  (건설사 핵심 직무 {len(xs)}개 중 보임 {sum(1 for r in xs if r['why'] == '보임')} — 건설 현장 제외는 사용자 기준)")
    miss = Counter(r["why"] for r in rows if r["core"] == "핵심" and r["why"] != "보임")
    print("  놓친 까닭:", ", ".join(f"{k} {v}" for k, v in miss.most_common()))
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="since", type=int, default=2020); ap.add_argument("--to", dest="until", type=int, default=2100)
    ap.add_argument("--out", default=str(ROOT / "문서" / "점검" / "백테스트_자소설_과거.json"))
    a = ap.parse_args()
    run(a.since, a.until, Path(a.out))
