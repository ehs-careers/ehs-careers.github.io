"""대기업 놓침 백테스트 (2026-12-26 사용자: SK하이닉스·삼성전자·삼성바이오로직스·현대오일뱅크·S-OIL 같은 진짜 대기업 환경·안전 공고를
경력·신입 모두 놓치지 않게).

DB 에 쌓인 모든 공고(마감 포함, 전 기간)를 지금 화면 규칙(export_site.drop_reason + 등급)에 다시 통과시켜,
대기업 공고가 어디서 빠지는지 센다. 환경·안전 공고인데 빠진 것만 사람이 보면 된다.
쓰는 법: RADAR_KEY·JOBRADAR_DATA 를 잡고 radar.db 를 풀어 둔 뒤  python 도구/backtest_big.py  [--all]
"""
import re, sqlite3, sys
from collections import Counter, defaultdict
sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
import export_site as ex

BIG = [("SK하이닉스", r"SK\s*하이닉스|하이닉스"), ("삼성전자", r"삼성전자"), ("삼성바이오로직스", r"삼성\s*바이오"),
       ("현대오일뱅크", r"현대\s*오일뱅크|HD현대오일뱅크"), ("S-OIL", r"S-?OIL|에쓰\s*-?\s*오일"), ("SK이노베이션·에너지", r"SK\s*(?:이노베이션|에너지|지오센트릭|엔무브)"),
       ("GS칼텍스", r"GS\s*칼텍스"), ("LG화학", r"LG\s*화학"), ("LG에너지솔루션", r"LG\s*에너지"), ("롯데케미칼", r"롯데\s*케미칼"),
       ("한화솔루션·토탈", r"한화\s*(?:솔루션|토탈|임팩트)"), ("포스코", r"포스코|POSCO"), ("현대자동차·기아", r"현대\s*자동차|기아(?![가-힣])"),
       ("삼성SDI", r"삼성\s*SDI"), ("삼성디스플레이", r"삼성\s*디스플레이"), ("LG디스플레이", r"LG\s*디스플레이"), ("삼성전기", r"삼성\s*전기"),
       ("SK실트론·SKC", r"SK\s*실트론|SKC"), ("금호석유화학", r"금호\s*석유"), ("효성", r"효성"), ("셀트리온", r"셀트리온"), ("OCI", r"(?<![A-Za-z])OCI(?![A-Za-z])"),
       ("현대제철", r"현대\s*제철"), ("LS", r"(?<![A-Za-z])LS(?![A-Za-z])"), ("KCC", r"(?<![A-Za-z])KCC(?![A-Za-z])")]
EHS = re.compile(r"환경|안전|보건|EHS|SHE|HSE|ESH|PSM|공정\s*안전|화학\s*물질|대기|수질|폐수|폐기물|온실가스|위험성|산업위생|Safety|Environment", re.I)


def main(show_all=False):
    st = ex.jr.load_settings()
    con = sqlite3.connect(ex.jr.DB_PATH); con.row_factory = sqlite3.Row
    groups = ex.load_large_groups(); mids = [m for m in st.get("mid_companies", []) if len(m) >= 2]
    tally, lost = defaultdict(Counter), defaultdict(list)
    for r in con.execute("SELECT * FROM jobs ORDER BY first_seen DESC"):
        r = dict(r)
        name = (r.get("company") or "") + " " + (r.get("company_full") or "")
        hit = next((n for n, p in BIG if re.search(p, name, re.I)), None)
        if not hit:
            continue
        why, sec = ex.drop_reason(r, st)
        if not why:
            tier, _, sub = ex.tier_sub(dict(r, size_rank=ex.form_rank(r.get("size_rank") or 5, r.get("company_form") or "", r.get("employees") or 0)), r.get("size") or "", groups, mids)
            why = f"숨김: {tier}" + (f" ({sub})" if sub else "") if tier == "중견·기타" else None
        tally[hit]["전체"] += 1
        tally[hit][why or "보임"] += 1
        if why and (show_all or EHS.search(r["title"] or "")):
            lost[hit].append((why, r.get("track") or "", r["first_seen"], r["company"], r["title"]))
    for n, _ in BIG:
        c = tally.get(n)
        if not c:
            print(f"■ {n}: DB 에 공고 0건 (그동안 환경·안전 공고가 없었거나, 수집처가 못 봄 — 수집처 상태 확인)")
            continue
        print(f"■ {n}: 전체 {c['전체']} · 보임 {c['보임']} · " + " · ".join(f"{k} {v}" for k, v in c.items() if k not in ("전체", "보임")))
        for why, tr, fs, co, ti in lost.get(n, [])[:12]:
            print(f"    - [{why}] {tr} {fs} {co} | {ti}")


if __name__ == "__main__":
    main("--all" in sys.argv)
