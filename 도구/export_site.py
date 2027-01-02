# -*- coding: utf-8 -*-
"""radar.db → 웹페이지/data/jobs.json (웹 페이지가 읽는 공고 목록). 수집 직후 매번 실행.
필드 이름은 예전 claude.ai 웹 레이더 DB(jobs 컬렉션)와 같게 맞춘다 → 화면 코드는 그대로.
분야(sec)는 저장값 대신 지금 규칙으로 다시 계산한다: 규칙을 고치면 다음 내보내기부터 바로 반영."""
import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "관련도학습"))
import 채용레이더 as jr  # noqa: E402  (DATA 폴더·설정 읽기 규칙을 그대로 쓴다)
import relevance as R  # noqa: E402
import 공고검증 as vj  # noqa: E402  (원문에서 읽은 일하는 형태 낱말 WORK_FORMS)
sys.path.insert(0, str(ROOT / "도구"))

KEEP_CLOSED_DAYS = 0  # 2026-12-26 사용자 "마감된 거는 다 지워": 사이트에는 진행 중·마감 전 공고만 (DB 에는 남음). 예전 30일
# 직무가 다른 공고(2026-12-26 사용자 "정합성"): 교대 운전원·인턴·고졸 시설 운영·측정대행 인력·자재관리·제품 인증 — 실제 목록에서 본 것만
OFF_TARGET = re.compile(r"[234]\s*교대|교대\s*직|고졸|운영\s*기술자|측정\s*(?:기술|인력)|자재\s*관리|Compliance\s*Engineer|제품\S*\s*인증|"
                        # 2027-01-01 사용자 "우리는 대기업 사무직·정규직 — 현장직·전문직이 아니라": 원문을 한 건씩 읽고 확인한 제목들
                        # (SM스틸 '환경안전팀 현장직' = 폐수처리장 운전원 2교대, 리뉴어스 사업소 '기술직·환경직·직렬' = 하수처리시설 운영,
                        #  이산 '환경설계부' = 소각시설 설계, SGS 'EHS 심사원' = 인증 심사 전문직, '시급직')
                        r"현장\s*직|생산\s*직|기능\s*직|(?<!사무)기술\s*직|직렬|(?<!안전)환경직(?!무)|초급\s*기술자|운전원|시급|심사원|(?:환경|안전)\s*설계|설계\s*직|"
                        r"환경\s*안전\s*관리사", re.I)   # '환경안전관리사' = 반도체 현장 안전감시(에스가드·주연에스앤씨, 월 250만·3개월 계약)
# 원문이 스스로 밝힌 '일하는 형태'(공고검증.work_form 이 duty_flag 에 적는 낱말) 가운데 사무직·정규직이 아닌 것
FORM_DROP = ("생산·현장직", "시급제", "교대근무", "비정규직", "간호사 면허", "안전관리원")
# 총무·회계·인사와 묶은 겸직 공고(케이엔더블유 '총무·안전 담당자' — 원문 업무 대부분이 채용·급여·4대보험, 해비치CC '회계/안전').
# '총무팀 환경안전파트 안전관리자'(한섬)처럼 소속 부서 이름일 뿐인 것은 겸직이 아니다. 빼지 않고 '중견·기타'로 내린다(기본 화면에서만 숨김)
SIDE_JOB = re.compile(r"(?:총무|회계|노무|구매|(?<![A-Za-z])GA(?![A-Za-z])|Admin(?!istrator)|(?<![가-힣])인사(?=\s*[,/·&(]))(?!\s*(?:팀|부(?!문)|그룹|실|파트|지원\s*팀))", re.I)


# 상시 인재풀·상시 채용 공고 — 뽑을 자리가 정해지지 않은 등록 창구 (사용자 2027-01-01 "어차피 안 뽑겠다는 것과 같다"). 제목으로만 본다:
# 마감일이 '상시(채용 시 마감)'인 실제 자리 공고와 마감일이 있는 '수시 채용'은 남긴다
TALENT_POOL = re.compile(r"인재\s*(?:풀|등록|뱅크|DB)|(?<![A-Za-z])pool(?![A-Za-z])|풀\s*등록|상시\s*(?:채용|지원|모집|인재)", re.I)
MULTI_FIELD = re.compile(r"각\s*부문|부문\s*별|전\s*부문|각\s*분야")


def work_forms(r):
    return {w for w in vj.WORK_FORMS if w in (r.get("duty_flag") or "")}


def side_job(r):
    """겸직 까닭(없으면 "")"""
    m = SIDE_JOB.search(r.get("title") or "")
    return f"제목에 '{m.group(0)}' — 총무·회계 겸직일 수 있어요" if m else ""


# ---- 환경 / 안전 나누기 (2026-12-26 사용자: "명확하게 나눠줘. 건설안전 빼고. 환경은 화관법·통합법·대기법·수질법 같은 실제 업무,
#      안전은 산업안전·PSM·공정안전 등 엔지니어·사무직이 할 만한 것만") — 백업/20261226_162659/ 이 바꾸기 전
# 제목에 이 말이 있으면 그 분야가 확실하다
ENV_WORK = re.compile(r"화관법|화학\s*물질|유해\s*화학|화평법|K-?REACH|PRTR|통합\s*(?:환경|허가|관리|법)|환경\s*오염\s*시설|대기(?!업|\s*발령)|수질|폐수|하수|폐기물|토양|악취|"
                      r"온실\s*가스|배출권|탄소\s*중립|비산\s*먼지|굴뚝|TMS|방지\s*시설|소음\s*진동|환경\s*(?:관리|인허가|영향|법규|규제|시설|담당|엔지니어|기술|기사|부문|팀|보전|보호|직|안전관리\s*\(환경)|"
                      r"ESG\s*환경|환경\s*\(E\)|[(\[]\s*환경\s*[)\]]|Environment(?!al\s*Health\s*(?:&|and)\s*Safety)", re.I)
SAFE_WORK = re.compile(r"안전\s*총괄|산업\s*안전|안전\s*[·/&,]?\s*보건|산업\s*보건|보건\s*(?:관리|담당)|(?<![A-Za-z])PSM(?![A-Za-z])|공정\s*안전|위험성\s*평가|중대\s*재해|위험물|산업\s*위생|"
                       r"안전\s*(?:관리|담당|기획|엔지니어|팀|직)|[(\[]\s*안전\s*[)\]]|Safety|(?<!환경)(?<!환경\s)안전(?:\s*\(|$)", re.I)
# 제목만으로는 어느 쪽인지 모르는 말 — 원문(직무 근거·요약)에서 실제 업무를 찾는다. 원문에도 없으면 두 분야 모두
EHS_ANY = re.compile(r"(?<![A-Za-z])(?:EHS|SHE|HSE|ESH|HSSE)Q?(?![A-Za-z])", re.I)
BOTH_WORDS = re.compile(r"환경\s*[/&·.,]?\s*안전|안전\s*[/&·.,]?\s*환경")   # '환경안전팀'·'안전/환경담당' — 제목이 두 일을 다 말함
# 건설안전·엔지니어/사무직이 아닌 안전 일: 회사가 건설사이거나 제목이 건설 현장·EPC·소방 단독·보안·재난·식품·제품 인증
NOT_SAFE = re.compile(r"^(?!.*(?:산업|보건|PSM|공정\s*안전)).*소방|재난|정비\s*안전|항공\s*안전|보안\s*(?:대원|요원)|식재|식품\s*안전|제품\s*안전|Certification|인증|교통", re.I)   # 2026-12-26: 끝의 소방관리자 규칙은 단어 순서에 따라 겸직을 뺐음 → 맨 앞 규칙(산업·보건 없을 때만)으로 충분
NOT_ENV = re.compile(r"환경\s*위생|위생|미화|치료\s*환경|근무\s*환경", re.I)
CONSTRUCTION_JOB = re.compile(r"건설\s*안전|(?:공사|건축|신축|PJT|아파트|단지)\S*\s*현장\s*안전관리|EPC|Construction|공사\s*현장|건설\s*현장", re.I)   # 건설안전 일은 두 분야 다 뺌
NOT_EITHER = re.compile(r"(?<![A-Za-z])MIS(?![A-Za-z])|경영\s*정보|DT\s*(?:프로|전문가)|(?<![A-Za-z])MD(?![A-Za-z])|Contractor|식재|식품\s*안전|고객\s*안전|충돌\s*안전", re.I)   # IT·상품기획(MD)·도급 계약
CONSTRUCTION = re.compile(r"건설(?!기계)|토건|토목|건축|E&C|이앤씨|에코플랜트")   # 2026-12-26 엔지니어링 뺌: 설비·환경 엔지니어링 회사가 많음
# 사용자 결정(2026-12-26): 공장 안 수처리·폐수 설비 운영직은 넣지 않는다 — 제목·원문의 운영 신호
OPS_WORK = re.compile(r"약품\s*투입|오퍼레이터|Operator|운전\s*(?:원|직|업무|요원)|설비\s*일상\s*점검|(?:수처리|폐수|하수|정수|처리장)\S*\s*(?:운영|운전)|교대\s*(?:근무|운영)", re.I)
LAW_WORK = re.compile(r"인허가|법규|법\s*대응|화관법|화평법|통합\s*(?:법|허가|환경)|대관|신고|PRTR|K-?REACH", re.I)
CERT_OK = re.compile(r"45001|14001|KOSHA|안전\s*보건\s*경영|환경\s*경영", re.I)   # ISO 9001·27001 은 해당 없음   # 경영시스템 인증 업무는 안전·환경 일


def split_fields(r, sec):
    """기존 분야(sec)를 실제 업무로 다시 나눈다. 돌려준 목록이 비면 그 공고는 뺀다."""
    t = r.get("title") or ""
    ev = " ".join(filter(None, [r.get("duty_evidence"), r.get("snippet")]))
    # 근거가 여러 줄이면 '모두' 운영 일일 때만 운영직 — 환경관리 업무 가운데 '폐수처리장 운영'이 한 줄 섞인 공고를 빼지 않게 (2026-12-26)
    pieces = [x for x in (r.get("duty_evidence") or "").split(" / ") if x]
    ops_ev = bool(pieces) and all(OPS_WORK.search(x) for x in pieces)
    co = (r.get("company") or "") + " " + (r.get("company_full") or "")
    if CONSTRUCTION_JOB.search(t) or NOT_EITHER.search(t):
        return []
    env, safe = bool(ENV_WORK.search(t)), bool(SAFE_WORK.search(t))
    pin = re.search(r"[(\[]\s*(환경|안전)\s*[)\]]", t)
    if pin and BOTH_WORDS.search(t):
        env, safe = pin.group(1) == "환경", pin.group(1) == "안전"   # '환경안전관리(환경)' → 환경만
    elif BOTH_WORDS.search(t):
        env = safe = True
    elif not env and not safe and EHS_ANY.search(t):
        env, safe = bool(ENV_WORK.search(ev)), bool(SAFE_WORK.search(ev))
        if not env and not safe:
            env = safe = True   # 'EHS 담당' 처럼 원문에도 단서가 없으면 두 탭에 다 둔다
    elif not env and not safe:
        env, safe = "환경" in sec, "안전" in sec   # 규칙이 판단할 말이 없으면 원래 판정(아래 제외는 적용)
    if NOT_ENV.search(t) or ((OPS_WORK.search(t + " " + (r.get("snippet") or "")) or ops_ev) and not LAW_WORK.search(t)):
        env = False
    if NOT_SAFE.search(re.sub("인증", " ", t) if CERT_OK.search(t) else t) or CONSTRUCTION.search(co):   # 경영시스템 인증이면 '인증' 낱말만 무시, 다른 제외 사유는 그대로
        safe = False
    if CONSTRUCTION.search(co) and not env:
        return []
    return [x for x, ok in (("환경", env), ("안전", safe)) if ok and x in sec]   # 원래 분야 판정(설정 profiles 의 제외 규칙) 안에서만 — 2026-12-26 Codex: 덮어쓰면 분야별 제외를 우회함


def _official_api():
    """수집처목록.json 의 그룹 공식 채용 API 이름들 (adapter 가 aggregators: 가 아닌 api)"""
    try:
        L = json.loads((ROOT / "수집처목록.json").read_text(encoding="utf-8"))
        return {x["name"] for x in L if x.get("type") == "api" and not str(x.get("adapter", "")).startswith("aggregators:")}
    except Exception:
        return set()


OFFICIAL_API = _official_api()


def off_target(r):
    """기본 화면에서 뺄 공고인가. ① 제목이 다른 직무 ② 원문 직무 '의심' + 관련도 낮음(두 신호가 겹칠 때만 — 의심 하나만으론 잘못 붙은 게 섞임,
    롯데웰푸드 안전기획) ③ 원문 직무 '의심' + 시공(건설 현장 안전)"""
    t = r.get("title") or ""
    if OFF_TARGET.search(t):
        return True
    # 인턴만 뽑는 공고는 뺀다(2026-12-26 사용자 — 채용전환형 포함). '신입·인턴 채용'처럼 신입·경력을 같이 뽑는 공고는 남긴다
    # (2027-01-02 백테스트: '인턴' 한 낱말로 삼성SDI·삼성전기·현대자동차 신입 안전환경 직무가 빠지고 있었음)
    if re.search(r"인턴", t) and not re.search(r"신입|경력|정규", t):
        return True
    if r.get("duty") == "의심" and "시공" in (r.get("duty_flag") or ""):
        return True
    # 그룹 공식 채용 사이트(API)에 올라온 공고는 원문이 안 읽혀 '의심'이 붙어도 제목에 분야가 분명하면 살린다
    # (2026-12-26 대기업 백테스트: 한화오션 '…제조총괄, 안전총괄 경력사원 채용'이 빠졌음. 자소설닷컴 같은 모음 API 는 해당 없음)
    official = (r.get("source") or "") in OFFICIAL_API and not (r.get("duty_evidence") or "").strip()
    if official and (SAFE_WORK.search(r.get("title") or "") or ENV_WORK.search(r.get("title") or "")):
        return False
    if r.get("duty") == "의심" and (r.get("rel_score") or 0) < 0.3:
        return True
    return False
# 우량 중견 기준(사용자 지시 2026-10-08: "어중간한 중견은 빠지고 대기업 위주") — 사람인 기업정보(국민연금 사원수·평균연봉 추정)
# 2026-12-26 사용자 "조금 더 대기업 위주로": 사원수만 많은 저임금 회사(시설관리·아웃소싱 — 유니에스 8,592명·3,694만, 삼구아이앤씨)와
# 회사 정보를 못 읽은 회사는 빼고, 큰 회사도 평균연봉 5,500만↑일 때만. 되돌리기: 백업/20261226_160022/ 의 export_site.py (마감·직무 거르기 전은 백업/20261226_160817/)
GOOD_MID = {"employees": 1000, "avg_salary": 7000, "salary_min_employees": 300, "big_min_salary": 5500}  # 작은 회사의 사람인 연봉 추정치는 부정확 → 연봉 기준은 300명↑만
NORM = lambda s: re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사|\s|[()·.,（）\-]", "", s or "").lower()
GROUP_SHOW = {"에스케이": "SK", "엘지": "LG", "지에스": "GS", "씨제이": "CJ", "케이티": "KT", "엘에스": "LS", "에이치디씨": "HDC", "디엘": "DL", "에쓰-오일": "S-OIL", "케이씨씨": "KCC", "엘엑스": "LX", "에이치엘": "HL", "에스케이디스커버리": "SK디스커버리"}


def load_large_groups():
    """공정위 지정 대기업집단 소속회사 명단(자료/large_groups.json) → {정규화 회사명: 그룹명}. 없으면 빈 사전."""
    p = ROOT / "자료" / "large_groups.json"
    if not p.exists():
        return {}
    out = {}
    for g in json.loads(p.read_text(encoding="utf-8")).get("groups", []):
        # 회사명 전체가 같을 때만 계열사로 본다(별칭 '에스케이→SK' 등 포함). 부분 일치는 엉뚱한 회사를 잡는다
        for a in g.get("affiliates_detail") or [{"name": x} for x in g.get("affiliates", [])]:
            for n in [a.get("name"), a.get("norm"), *a.get("aliases", [])]:
                if n:
                    out[NORM(n)] = GROUP_SHOW.get(g["group"], g["group"])
    return out


# 헤드헌팅·파견·인력 회사 이름 (사람인·잡코리아 모음 검색은 '헤드헌팅' 표시 없이 들어온다 — 2026-10-09 실측)
AGENCY = re.compile(r"서치|써치|헤드헌|파트너스|스카우트|커리어|에이치알|\bHR\b|피플|맨파워|퍼솔|아데코|인드림|헌터|휴먼|리크루트|아웃소싱|인재|잡$|사람인에이치에스", re.I)
# 다른 회사 공고를 대신 올리는 공공기관(제목 앞의 '(주)코아텍시스템즈' 가 실제 회사) — 2026-10-12 중소기업 공고 3건이 '대기업'으로 보임
PROXY_POSTER = re.compile(r"중소벤처기업진흥공단|중진공|고용노동부|워크넷|일자리센터|일자리재단|사람인에이치에스")  # 사람인HS = 다우키움 계열이지만 고객사 아웃소싱 공고


def form_tokens(form):
    return {t.strip() for t in (form or "").split(",")}


def is_form_large(form, emp):
    """사람인 기업형태에 '대기업'이 낱말로 있을 때만('1000대기업' = 매출 1000대, 대기업 아님). 사원 300명 미만은 자회사·SPC 라 제외 — 2026-10-12 실례: 세나테크놀로지 135명·리뉴에너지경인 24명이 '대기업' 표기"""
    return "대기업" in form_tokens(form) and not (0 < emp < 300)


def form_rank(rank, form, emp):
    """이름 일부 일치('현대'→현대알루미늄, '토탈'→엠지토탈서비스)로 대기업(1)이 된 회사를 사람인 기업형태로 바로잡는다.
    기업형태가 중견·중소이고 외국계도 아니면 중견(4). 외국계(머크·지멘스가메사 한국법인)는 한국 법인 규모가 작아도 그대로."""
    toks = form_tokens(form)
    if rank <= 2 and toks & {"중견기업", "중소기업"} and not toks & {"대기업", "외국인 투자기업", "외국 법인기업"}:
        return 4
    return rank


# 협력사·하청 신호(2026-12-26 사용자: "삼성전자로 떴는데 실제 삼성전자 공식 채용이 아닐 것") — 실제 목록:
# '삼성전자'(사람인 기업정보 중소기업·238명·연봉 3,789만), '아산 탕정 삼성디스플레이(內) 환경안전 업무'(중소·151명)
SUB_TITLE = re.compile(r"[(（]\s*內\s*[)）]|(?:공장|사업장|사업소|캠퍼스|현장|병원)\s*내[\s/)]|협력\s*(?:사|업체)|도급|용역|위탁\s*운영|상주|파견")


def sub_reason(r):
    """대기업 이름으로 올라왔지만 실제로는 협력사·하청일 가능성이 있는 까닭(없으면 ""). 사람인 기업정보는 '공고를 올린 회사'의 정보다."""
    t = r.get("title") or ""
    m = SUB_TITLE.search(t)
    if m:
        return f"제목에 '{m.group(0).strip()}'"
    toks, emp = form_tokens(r.get("company_form")), r.get("employees") or 0
    if toks - {""} and "대기업" not in toks and ("중소기업" in toks or "스타트업" in toks or 0 < emp < 300):
        kind = "중소기업" if "중소기업" in toks else "스타트업" if "스타트업" in toks else "중견기업"
        return f"올린 회사 정보가 {kind}" + (f"·{emp:,}명" if emp else "")
    return ""


def co_tier(r, size, groups, mid_names=()):
    return tier_sub(r, size, groups, mid_names)[:2]


def tier_sub(r, size, groups, mid_names=()):
    """(등급, 그룹, 협력사 의심 까닭). 대기업·우량 중견으로 보일 공고에만 협력사 검사를 한다 — 원래 작은 회사에 '협력사'를 붙이지 않게."""
    tier, grp = _co_tier(r, size, groups, mid_names)
    why = sub_reason(r) if tier != "중견·기타" else ""
    return ("중견·기타" if why else tier), grp, why


def _co_tier(r, size, groups, mid_names=()):
    """'대기업' / '우량 중견' / '중견·기타'. 화면은 '중견·기타'를 기본으로 숨긴다(데이터는 남김)."""
    if PROXY_POSTER.search(r.get("company") or ""):
        return "중견·기타", ""
    for n in (r.get("company_full"), r.get("company")):
        if n and NORM(n) in groups:
            return "대기업", groups[NORM(n)]
    rank = r.get("size_rank") or 5
    if "헤드헌팅" in size or "→" in (r.get("company") or "") or AGENCY.search(r.get("company") or ""):
        # 헤드헌팅·인력 회사: 고객사가 '대기업'이라는 말은 확인할 수 없다 → 기본 화면·텔레그램에서 뺀다 (2026-12-26 사용자 "대기업 위주",
        # 그 전엔 '대기업 본사'·'코스피' 같은 설명이면 보여 줬는데 기본 화면 141건 중 16건이 이런 광고였음). '중견·기타도 보기'로는 보인다
        return "중견·기타", ""
    if rank <= 3 or "대기업" in size or re.search(r"공사|공단|공공기관", r.get("company") or ""):
        return "대기업", ""
    emp, sal = r.get("employees") or 0, r.get("avg_salary") or 0
    pay_ok = sal >= GOOD_MID["big_min_salary"]
    if (sal >= GOOD_MID["avg_salary"] and emp >= GOOD_MID["salary_min_employees"]) or (emp >= GOOD_MID["employees"] and pay_ok):
        return "우량 중견", ""
    # 매출 1000대 기업(사람인 '1000대기업'): 사원 300명↑이고 연봉이 낮지 않을 때만(연봉 미확인은 통과 — 성신양회 596명)
    if "1000대기업" in form_tokens(r.get("company_form")) and emp >= GOOD_MID["salary_min_employees"] and (pay_ok or not sal):
        return "우량 중견", ""
    # (2026-12-26 뺌) 회사 정보를 못 읽은 회사를 '중견 목록'만으로 보여 주던 규칙 — 정보가 채워지면 위 기준으로 다시 판단된다
    return "중견·기타", ""


def short(v, n=40):
    """화면 글자에서 잘못 읽힌 긴 값(예: 경력 칸에 전형단계·접수기간까지 들어간 483자) → 앞 토막만. 2026-10-08 S-OIL 실례"""
    v = (v or "").strip()
    if len(v) <= n:
        return v
    import re
    return re.split(r"\s(?:전형|근무|접수|학력|우대|마감)", v)[0][:n].strip()


jr_date = lambda v: bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or ""))


JOB_WORDS = {"담당", "관리", "안전", "환경", "보건", "공정", "총괄", "운영", "기술", "품질", "설비", "전담"}   # '환경관리 담당 매니저' 같은 직책형 제목


def drop_reason(r, st):
    """화면에서 빼는 까닭(상태·마감 제외). (까닭, 분야) — 까닭이 None 이면 남는다. 백테스트(도구/backtest_big.py)와 같은 규칙을 쓰려고 뺌 (2026-12-26)"""
    if (r.get("source") or "").startswith("자소설닷컴"):   # '공고 제목 | 직무' → 직무로 판정 (relevance.rule_title)
        aff = re.search(r" \| \[([^\]]+)\]", r.get("title") or "")   # '호반그룹 … | [호반건설] 안전' — 계열사 이름으로 건설사를 가린다
        r = dict(r, title=R.judge_title(r.get("title") or "", r.get("snippet") or "", st),
                 company_full=" ".join(filter(None, [r.get("company_full"), aff.group(1) if aff else ""])))
    if any(x and x in (r.get("company") or "") + (r.get("company_full") or "") for x in st.get("exclude_companies", [])):
        return "제외 회사", None
    if off_target(r):
        return "다른 직무(제목·의심)", None
    if TALENT_POOL.search(r.get("title") or ""):
        return "상시 인재풀", None
    forms = work_forms(r)
    if MULTI_FIELD.search(r.get("title") or ""):   # 여러 부문을 한 공고로 뽑으면 '2교대'가 제조 부문 조건일 수 있다(한국후지필름: EHS 는 교대 아님)
        forms = forms - {"교대근무", "생산·현장직", "시급제"}
    if forms & set(FORM_DROP):
        return "사무직·정규직 아님(원문)", None
    if "하수처리시설 운영" in forms and not SAFE_WORK.search(r.get("title") or ""):   # 처리장의 '안전' 담당은 남긴다(넥스트워터 청주하수 안전관리)
        return "처리시설 운영직(원문)", None
    if (r.get("verify") or "").startswith(("중복: ", "다른 회사", "판정 오류")):  # 판정 오류로 정리한 행은 마감 목록에도 안 보임
        return "공고 아님(판정 오류·중복)", None
    # 예전 수집이 남긴 '공고 아님' 행(회사 소개 페이지의 복지 문구·포털 화면 문장 조각) — 지금 수집기의 공고 판별을 다시 적용 (2026-10-09)
    if r.get("source") != "클라우드 알림" and not re.search(r"\(API|그리팅|recruiter", r.get("source") or "")                 and jr.not_a_posting({"title": r["title"], "block": r.get("snippet") or "", "href": r.get("link") or ""}, {"type": "company", "url": r.get("link") or ""}):
        return "공고 아님(포털 문구)", None
    # 원문 확인으로 고용 형태가 계약직·파견직·기간제·촉탁으로 나온 공고 (사용자 2026-10-09 "계약직은 빼자"; '정규직·계약직' 혼합은 남김)
    emp = r.get("emp_type") or ""
    if re.search(r"계약|파견|기간제|촉탁", emp) and ("정규" not in emp or re.search(r"전환", emp)):   # 사용자 결정(2026-12-26): '계약직(정규직 전환 가능)'도 뺀다
        return "계약직", None
    # 원문(직무 근거 문장)에 고용형태 계약직이 적힌 공고 — emp_type 칸이 비어 있어도 (2026-10-12 엠지토탈서비스 '계약직 (근무기간 12개월')
    if re.search(r"고용\s*형태\s*:?\s*(?:계약|파견|기간제|촉탁)", r.get("duty_evidence") or ""):
        return "계약직(원문)", None
    # 건설사 공고인데 원문이 건설 현장 안전관리(PJT·현장)인 것 — 제목엔 '현장'이 없어 규칙을 통과 (2026-10-12 KCC건설 상시 채용)
    if "건설현장" in (r.get("duty_flag") or "") and re.search(st["profiles"]["안전"].get("construction", "^$"), r.get("company") or ""):
        return "건설현장", None
    # 회사 이름으로 건설사인지 몰라도 원문이 건설 현장이면 뺀다 (2026-12-26 Codex: 엔지니어링 회사의 플랜트 신축 현장)
    if "건설현장" in (r.get("duty_flag") or "") and re.search(r"신축|공사\s*현장|건설\s*현장|PJT|플랜트\s*건설", r.get("duty_evidence") or ""):
        return "건설현장", None
    # 경력 하한(settings.max_min_years) — 수집 때는 목록 카드로 거르고, 원문 확인으로 경력 값이 나중에 채워진 공고는 여기서 다시 거른다
    # (2026-10-12: '10년 ↑'·'12~16년' 공고 10건이 진행 중 목록에 남아 있었음)
    if (jr.parse_exp(r.get("exp") or "")[1] or 0) > int(st.get("max_min_years", 7)):
        return "경력 하한 초과", None
    # 채용 포털 홍보 문구('금호석유화학 환경 오소영 대리' 같은 직원 소개)가 공고로 들어온 것 — 2026-10-09 실례
    who = re.search(r"(?<![가-힣])([가-힣]{2,4})\s+(?:대리|과장|차장|부장|사원|책임|매니저|프로|님)\s*$", r["title"])
    if who and who.group(1) not in JOB_WORDS and not re.search(r"채용|모집|공고|경력|신입|인턴|선임", r["title"]):   # 2026-12-26: 'PSM 책임'·'Compliance 매니저' 같은 직책형 공고는 남김
        return "직원 소개 문구", None
    sec = split_fields(r, R.sections({"title": r["title"], "company": r["company"]}, st, r.get("size_rank")))
    if not sec:
        return "분야 안 맞음", None
    return None, sec


def fix_company(r, st):
    """원문 회사가 짐작한 회사와 다르면 이름·규모를 원문 회사로 바로잡는다(DB 는 그대로). jr.real_company 참고"""
    # 원문을 아직 못 읽었어도 목록 카드에 이름이 온전히 적혀 있다: '한국에스지에스 ㈜'
    full = r.get("company_full") or ""
    if not full and r.get("company") and re.search(r"\(검색\)|잡코리아|사람인|인크루트", r.get("source") or "") and not jr.AGENCY_NAME.search(r["company"]):
        m = re.search(r"((?:\(주\)|㈜)?[가-힣A-Za-z&]*" + re.escape(r["company"]) + r"[가-힣A-Za-z&]*)\s*(?=㈜|\(주\)|주식회사)", r.get("snippet") or "")
        full = m.group(1) if m else ""
    name = jr.real_company(r["company"], full, r.get("title") or "")
    if name != r["company"]:
        r["company"], r["company_full"] = name, r.get("company_full") or full
        r["size_rank"] = jr.size_rank({}, name, st)
        r["size"] = jr.SIZE_LABEL[r["size_rank"]]
        if not r.get("verified_at"):   # 다른 회사로 찾아 붙인 연봉·사원수는 버린다
            r.update(company_form="", employees=0, avg_salary=0, salary_year=0)
    return r


def main(out=ROOT / "웹페이지" / "data" / "jobs.json"):
    st = jr.load_settings()
    con = sqlite3.connect(jr.DB_PATH)
    con.row_factory = sqlite3.Row
    t = jr.today()
    cutoff = (t - dt.timedelta(days=KEEP_CLOSED_DAYS)).isoformat()
    groups = load_large_groups()
    mids = [m for m in st.get("mid_companies", []) if len(m) >= 2]
    jobs = []
    for r in con.execute("SELECT * FROM jobs WHERE status='open' OR last_seen>=? ORDER BY first_seen DESC", (cutoff,)):
        r = fix_company(dict(r), st)
        if r["status"] != "open" or (jr_date(r.get("deadline")) and r["deadline"] < t.isoformat()):
            continue
        why_drop, sec = drop_reason(r, st)
        if why_drop:
            continue
        sc = r.get("rel_score") or 0
        # 규모: 회사 목록에 없던 회사는 사람인 기업정보(기업형태)로 올린다 — 모음 검색으로 들어온 대기업 계열사 등
        size, form = r.get("size") or "", r.get("company_form") or ""
        r = dict(r, size_rank=form_rank(r.get("size_rank") or 5, form, r.get("employees") or 0))
        if r["size_rank"] >= 4 and is_form_large(form, r.get("employees") or 0):
            size = "대기업"
        elif r["size_rank"] == 4 and size.startswith("대기업"):
            size = "중견"
        elif r["size_rank"] == 5 and "중견" in form:
            size = "중견"
        tier, grp, why = tier_sub(r, size, groups, mids)
        side = side_job(r)
        if side:
            tier = "중견·기타"
        if grp and not re.search(r"대기업", size):
            size = "대기업 계열"  # 공정위 명단으로 확인된 계열사
        # track: 원문 경력 칸이 '신입'이면 신입 공고(LS파워솔루션 HSE팀이 '경력'으로 보였음)
        jobs.append({
            "id": r["id"], "sec": sec, "status": r["status"], "co_tier": tier, "group": grp, "sub": why, "side": side,
            "company": r["company"], "company_full": r.get("company_full") or "", "size": size,
            "track": "신입" if re.match(r"\s*신입(?!\s*[·/,]\s*경력)", r.get("exp") or "") else (r.get("track") or "경력"),   "title": r["title"], "exp": short(r.get("exp")), "edu": short(r.get("edu")),
            "emp_type": short(r.get("emp_type"), 60), "location": short(r.get("location"), 80), "posted": r.get("posted") or "",
            "deadline": r.get("deadline") or "", "deadline_time": r.get("deadline_time") or "",
            "link": r["link"] if re.match(r"https?://", r.get("link") or "") else "",  # http(s) 만 내보낸다(보안)
            "fit": "상" if sc >= 0.6 else "중" if sc >= 0.3 else "하", "tier": r.get("tier") or "",
            "reason": f"모델 점수 {round(sc * 100)}" + (" · 원문 직무 의심" if r.get("duty") == "의심" else ""),
            "verify": r.get("verify") or "원문 확인 필요", "duty": r.get("duty") or "", "duty_evidence": r.get("duty_evidence") or "",
            "duty_flag": r.get("duty_flag") or "", "source": r.get("source") or "", "snippet": (r.get("snippet") or "")[:300],
            "avg_salary": r.get("avg_salary") or 0, "employees": r.get("employees") or 0, "salary_year": r.get("salary_year") or 0,
            "company_form": r.get("company_form") or "", "firstSeen": r.get("first_seen") or "", "lastSeen": r.get("last_seen") or "",
        })
    from dedup_view import merge_duplicates  # 같은 공고가 여러 사이트에 올라온 것을 한 장으로(화면용, DB 는 그대로)
    jobs, merged = merge_duplicates(jobs)
    run = con.execute("SELECT run_at, new, open, sources_ok, sources_total FROM runs ORDER BY run_at DESC LIMIT 1").fetchone()
    # runDate = 이번 수집이 '처음 본 날'로 적은 날짜(수집 시작일). 끝난 시각의 날짜를 쓰면 자정을 넘긴 수집에서 새 공고가 0건으로 보인다(2026-10-09 실례)
    first = max((j["firstSeen"] for j in jobs if j["firstSeen"]), default="")
    meta = {"runDate": first or (run[0][:10] if run else t.isoformat()), "runTime": run[0][11:16] if run else "", "runAt": run[0] if run else "",
            "new": run[1] if run else 0, "open": run[2] if run else 0,
            "sourcesOk": run[3] if run else 0, "sourcesTotal": run[4] if run else 0,
            "counts": {s: sum(s in j["sec"] and j["status"] == "open" for j in jobs) for s in ("환경", "안전")}}
    # 최근 90일 안에 마감된 공고의 최소 정보 — 사이트가 '내 지원 현황'의 옛 기록(보관본 없이 표시만 남은 것)을 되살릴 때 쓴다 (2026-12-26)
    shown = {j["id"] for j in jobs} | {a for j in jobs for a in j.get("aliases", [])}
    a_cut = (t - dt.timedelta(days=60)).isoformat()
    meta["archive"] = []
    for r in con.execute("SELECT * FROM jobs WHERE (status!='open' OR (deadline GLOB '????-??-??' AND deadline<?)) AND last_seen>=?", (t.isoformat(), a_cut)):
        r = dict(r)
        if r["id"] in shown or drop_reason(r, st)[0]:   # 화면에 올렸을 만한 환경·안전 공고만 (예전 잡음 행 제외)
            continue
        meta["archive"].append({"id": r["id"], "company": r["company"], "title": r["title"], "link": r.get("link") or "", "deadline": r.get("deadline") or "", "track": r.get("track") or "경력"})
    try:   # 경로끼리 맞대 보기(최근 7일 대기업 공고) — 일요일 요약에 한 줄
        import route_check
        meta["routes"] = route_check.from_db(con, (t - dt.timedelta(days=7)).isoformat(), st)
        _srcs = route_check.load_sources()
        meta["failing"] = route_check.failing(con, _srcs)
        meta["newHosts"] = route_check.new_hosts(con, _srcs, (t - dt.timedelta(days=30)).isoformat())
    except Exception as e:
        print(f"경로 맞대기 건너뜀: {e}")
    data = {"meta": meta, "jobs": jobs}
    from notify_telegram import annotate  # 텔레그램 추천과 같은 기준·순서로 rec 순번 (보낸 날짜 tg 는 알림 단계에서)
    sent_at = {}
    try:
        sent_at = dict(con.execute("SELECT id, at FROM notified"))
    except sqlite3.Error:
        pass
    annotate(data, sent_at, t)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"중복 합침 {merged}건 · 추천 {meta.get('recCount', 0)}건")
    print(f"웹페이지 데이터: 공고 {len(jobs)}건 (진행 중 환경 {meta['counts']['환경']} · 안전 {meta['counts']['안전']}) → {out}")


if __name__ == "__main__":
    main()
