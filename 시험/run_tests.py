# -*- coding: utf-8 -*-
"""회귀 테스트: 가짜 채용 페이지 3종(정적 목록 / JS로 그려지는 포털 / 여러 회사가 섞인 검색)에서
들어와야 할 공고는 들어오고, 빠져야 할 공고는 빠지는지 확인한다. 수집 로직을 고친 뒤 반드시 실행.
사용: python 시험/run_tests.py   (통과 시 exit 0)"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FX = HERE / "예시자료"

MUST_KEEP = {
    "2026년 사무직 신입사원 채용 (안전환경)",      # 대기업 신입·안전환경
    "공정안전(PSM) 담당 경력사원",                 # 경력 3년↑
    "울산 환경안전 경력 채용",                      # JS 포털, 2~7년
    "EHS 신입사원 채용",                            # JS 포털, 대기업 신입
    "울산공장 환경안전 담당자 모집",                # 검색결과, 외국계 대기업
    "EHS 엔지니어",                                 # 검색결과, 중견
    "Safety Engineer (울산공장)",                   # 영어 표기
}
MUST_DROP = {
    "환경안전팀장",                                   # 경력 12년↑
    "울산공장 상주 협력사 안전관리자",               # 협력사 상주
    "환경안전 신입 채용",                            # 작은 회사 신입
    "환경안전 경력직",                               # 마감 지난 공고
    "코오롱글로벌(주) 군산 공동주택 현장 소방안전관리자 채용",  # 건설현장 소방
    "배터리 생산기술 신입",                          # 직무 무관
    "2026년 사무직 신입사원 채용 (재무)",           # 직무 무관
}


# 회사명 판정: (블록, 기대 회사, 기대 대기업 여부). 2026-10-04 실제 오분류(HLB제넥스→HL, '(삼성內)'→삼성)에서 만든 사례
COMPANY_CASES = [
    ("HLB제넥스 환경안전보건(ESH팀) 신규 직원 채용", "", False),
    ("반도체 장비 환경안전(EHS) 담당자 채용(삼성內)", "", False),
    ("SK이노베이션 협력사 환경안전 담당 모집", "", False),
    ("GSK 환경안전 담당", "", False),
    ("SK에너지 울산CLX 환경안전 경력", "SK에너지", True),
    ("LG화학 여수공장 PSM 경력", "LG화학", True),
    ("3M EHS Specialist", "3M", True),
    ("HL만도 환경안전", "HL", True),
    ("[대주KC그룹] 케이씨 환경안전팀 통합환경관리자", "케이씨", False),
    ("EHS 심사원 한국에스지에스 ㈜ 서울 용산구", "", False),                       # SGS ≠ 지에스(GS) (2026-12-26)
    ("[구다우케미칼] 안전환경 (신입/경력/정년퇴직자)", "", False),               # 14명 회사 ≠ 다우
    ("한국머크 환경안전 담당", "머크", True),
]


# 원문 회사와 다를 때 보일 이름: (짐작한 회사, 원문 회사, 제목, 기대) — 2026-12-26 실제 목록
REAL_CO_CASES = [
    ("LS전선", "(주)세종전선", "환경안전 경력직 채용 공고", "(주)세종전선"),
    ("삼성전자", "(주)주연에스앤씨", "평택고덕 현장 환경안전관리사 모집", "(주)주연에스앤씨"),
    ("LS MnM", "엘에스엠앤엠(주)", "각 부문별 상시지원공고", "LS MnM"),
    ("두산", "두산그룹", "EHS 직무 경력직 채용", "두산"),
    ("아데카", "아데카코리아(주)", "환경안전부 채용", "아데카"),
    ("인터플렉스", "퍼펙트커리어 주식회사", "인터플렉스 2026 마지막 공채", "인터플렉스"),
    ("다우", "구다우케미칼", "안전환경", "구다우케미칼"),
    ("LG화학", "(주)LG화학", "PSM 경력", "LG화학"),
    ("한화오션(주)", "", "안전", "한화오션(주)"),
    ("세아제강", "세아제강지주", "안전보건 채용", "세아제강"),
]


def check_company():
    sys.path.insert(0, str(ROOT))
    import 채용레이더 as jr
    st = json.loads((ROOT / "설정.json").read_text(encoding="utf-8"))
    bad = []
    for block, co, large in COMPANY_CASES:
        got = jr.find_company(block, st)
        if got != co or (bool(got) and jr.is_large(got, st)) != large:
            bad.append(f"{block} → {got!r} (기대 {co!r}, 대기업={large})")
    for n, full, ti, want in REAL_CO_CASES:
        got = jr.real_company(n, full, ti)
        if got != want:
            bad.append(f"회사 이름 {n} / {full} → {got!r} (기대 {want!r})")
    import 공고검증 as vj
    v, ev, _ = vj.duty_check(["보건관리자 모집", "[현대로템] 보건관리자 모집"], "[현대로템] 보건관리자 모집\n근무지역 경기 의왕시")
    if v != "제목만" or ev:
        bad.append(f"제목 되풀이를 업무 근거로 봄: {v} / {ev!r}")
    return bad


# 공고 원문(사람인 상세) 경력 값 추출: '학력' 바로 앞의 값만, 머리글의 '경력 채용' 등은 제외
EXP_CASES = {"채용 8 D-6 홈페이지 지원 핵심 정보 경력 경력 5~10년 학력 대졸": "경력 5~10년", "경력 신입 학력 대졸": "신입", "경력 경력 1년 ↑ 학력 고졸": "경력 1년 ↑",
             "경력 신입·경력 학력 무관": "신입·경력", "경력 경력무관 학력 무관": "경력무관", "경력 신입 · 경력 3년 ↑ 학력 무관": "신입 · 경력 3년 ↑",
             "경력 경력 학력 대졸": "경력", "경력 무관 학력 무관": "무관", "경력 3~7년 학력 대졸": "경력 3~7년"}


def check_exp():
    sys.path.insert(0, str(ROOT))
    import 공고검증 as vj
    return [f"{t} → {vj.exp_of(t)!r} (기대 {w!r})" for t, w in EXP_CASES.items() if vj.exp_of(t) != w]


# 공고 본문 직무 판정: (제목, 본문, 기대 판정, 제외 신호에 들어 있어야 할 글자)
DUTY_CASES = [
    ("[OCI] 광양공장 엔지니어 경력직", "모집분야 환경 엔지니어\n담당업무 대기·수질 인허가 및 배출시설 관리", "확인", ""),
    ("각 부문 신입/경력 채용", "모집분야\n(마감)화학물질관리, 인사 Payroll, 생산엔지니어", "의심", "마감"),
    ("안전관리자 경력 채용", "", "제목만", ""),
    ("각 부문 경력 채용", "모집분야 생산 엔지니어, 회계, 구매", "의심", ""),
    ("현장 안전관리자 채용", "담당업무\n아파트 건설현장 안전관리 및 공정 점검", "의심", "건설"),  # 건설현장 안전관리자 = 제외 유형
    ("HSE Manager 경력직 채용", "담당업무\nHSE 시스템 운영 및 법규 대응\n회사소개 영업 네트워크 전국 30개", "확인", ""),  # 본문 다른 곳 '영업' 은 경고 아님
    ("ESG 환경(E) 담당 경력사원 채용 2026/09/29 ~ 2026/10/12", "", "제목만", ""),  # 실제 사례(효성)
    ("환경", "", "제목만", ""),  # 실제 사례(금호석유화학 포털 직무 탭)
    ("부문별 신입/경력사원 수시채용 (안전)", "", "제목만", ""),  # 실제 사례(KCC글라스)
    ("2026년 하반기 대졸 신입 및 경력사원 채용 (환경)", "", "제목만", ""),  # 실제 사례(팜한농)
    ("[앰코코리아] 신입, 경력 사원 수시 채용", "", "의심", ""),  # 근거 없음 → 의심 유지
    # 실제 사례(영풍, 잡코리아): 한 줄로 이어진 본문 + 사이트 문구 + 마감 분야와 열린 분야가 섞임
    ("각 부문 신입/경력 정규직 채용", "채용정보에 잘못된 내용이 있을 경우 문의 해주세요. 모집요강 모집분야 공정시설 엔지니어, (마감)생산엔지니어, 인사(Payroll), (마감)화학물질관리, 토양/지하수 정화관리, 지속가능경영(ESG)", "확인", "마감"),
]


# 공고 후보가 실제 공고인지 (2026-10-04 실제 수집 결과에서 뽑은 사례): (title, href, block, 남아야 하는지)
POSTING_CASES = [
    ("우대자격증 : 화공기사, 산업안전기사", "", "우대자격증 : 화공기사, 산업안전기사", False),
    ("산업안전보건법 관련 업무", "", "산업안전보건법 관련 업무", False),
    ("환경", "", "환경담당업무환경 및 화학물질 관련 법규 이행공정 개선 검토, 환경목표 및 실적 관리회사/근무지금호석유화학 / 여수관련전공환경공학 / 화학공학학력학사우대사항필수자격증 : 대기환경기사", True),
    ("안전관리자", "https://www.saramin.co.kr/zf_user/jobs/list/job-category?cat_kewd=2037", "안전관리자", False),
    ("유한환경산업(주)", "https://www.saramin.co.kr/zf_user/company-info/view?csn=LzBV", "유한환경산업(주) 관심기업 등록", False),
    ("안전관리자 신규 채용", "https://www.saramin.co.kr/zf_user/jobs/relay/view?view_type=search&rec_idx=55100290", "[안전관리자] 안전관리자 신규 채용", True),
    ("EHS 신입사원 채용", "", "EHS 신입사원 채용 대기업 울산", True),
    # 그룹 채용 포털의 홍보 문구 링크
    ("친환경소재의 대중화를 꿈꾸는 당신의 동료 정용복 책임", "https://careers.lg.com/people/123", "친환경소재의 대중화를 꿈꾸는 당신의 동료 정용복 책임", False),
    ("근무환경소개", "https://ecoprorecruit.co.kr/env", "근무환경소개", False),
    ("ESG 환경(E) 담당 경력사원 채용", "https://hyosung.recruiter.co.kr/job/1", "ESG 환경(E) 담당 경력사원 채용 2026/09/29", True),
]


def check_posting():
    import 채용레이더 as jr
    bad = []
    for ti, href, block, keep in POSTING_CASES:
        why = jr.not_a_posting({"title": ti, "href": href, "block": block}, {})
        if (why == "") != keep:
            bad.append(f"공고 판정 {ti!r} → {why or '공고'} (기대 {'공고' if keep else '공고 아님'})")
    return bad


def check_duty():
    import 공고검증 as vj
    bad = []
    for ti, body, want, flag in DUTY_CASES:
        v, ev, ex = vj.duty_check(ti, body)
        if v != want or (flag and flag not in ex):
            bad.append(f"직무 판정 {ti!r} → {v}/{ex!r} (기대 {want}/{flag!r})")
    return bad


# 마감일 읽기 (2026-10-08 실제 오류에서 만든 사례): (블록, 오늘, 기대값)
DEADLINE_CASES = [
    ("접수기간 2026.10.01 (수) 09:00 ~ 2026.10.15 18:00", "2026-10-08", "2026-10-15"),  # 기간이면 끝 날짜 (시작일을 마감으로 읽어 '마감 지남' 처리되던 문제)
    ("2026.10.01(수) ~ 2026.10.15(목)", "2026-10-08", "2026-10-15"),
    ("09/29 ~ 10/12", "2026-10-08", "2026-10-12"),
    ("2026.10.20(화) 마감", "2026-10-08", "2026-10-20"),
    ("채용시스템에서 지원 ~10.20", "2026-10-08", "2026-10-20"),  # '채용시스템' ≠ 채용시 마감
    ("채용시작 2026.10.01 ~ 2026.10.31", "2026-10-08", "2026-10-31"),
    ("채용시 마감", "2026-10-08", "상시"),
    ("채용시까지", "2026-10-08", "상시"),
    ("~ 03.15", "2026-10-08", "2027-03-15"),   # 해 넘김: 10월에 3월 → 내년
    ("~ 12.20", "2026-02-10", "2025-12-20"),   # 2월에 12월 → 작년
    ("~ 11.30", "2026-10-08", "2026-11-30"),
    ("경력 2~7년 D-5", "2026-10-08", "2026-10-13"),  # 경력 범위를 날짜로 읽지 않음
    ("접수기간: 2026년 10월 03일(토) ~ 2026년 10월 12일(월) | 남은일: 4", "2026-10-08", "2026-10-12"),  # SK 채용 API 표기
    ("모집기간 10월 1일 ~ 10월 20일", "2026-10-08", "2026-10-20"),
    ("근무 6개월 이상", "2026-10-08", ""),
]

CANON_CASES = [
    ("https://www.saramin.co.kr/zf_user/jobs/relay/view?view_type=search&rec_idx=55100290&t_ref=x", "saramin:55100290"),
    ("https://www.saramin.co.kr/zf_user/search?searchword=환경안전", ""),
    ("https://www.jobkorea.co.kr/Recruit/GI_Read/48012345?Oem_Code=C1", "jobkorea:48012345"),
    ("https://job.incruit.com/jobdb_info/jobpost.asp?job=2510080001234", "incruit:2510080001234"),
    ("https://careers.lg.com/apply/123", ""),
]


def check_parsing():
    import datetime as dt
    import 채용레이더 as jr
    bad = []
    for block, today, want in DEADLINE_CASES:
        got = jr.parse_deadline(block, dt.date.fromisoformat(today))
        if got != want:
            bad.append(f"마감일 {block!r} (오늘 {today}) → {got!r} (기대 {want!r})")
    for link, want in CANON_CASES:
        if jr.canon_key(link) != want:
            bad.append(f"공고 번호 {link} → {jr.canon_key(link)!r} (기대 {want!r})")
    return bad


def check_merge():
    """merge 규칙: 같은 공고 번호는 기존 행에 합침 / 원문 확인 값은 화면 값으로 안 덮음 / 원문상 마감은 다시 안 엶 /
    실패한 소스의 공고는 7일 규칙으로 안 닫음 (2026-10-08)"""
    import datetime as dt
    import 채용레이더 as jr
    old_path = jr.DB_PATH
    jr.DB_PATH = ":memory:"
    try:
        con = jr.db_open()
    finally:
        jr.DB_PATH = old_path
    t = dt.date(2026, 10, 8)
    old = "2026-09-28"
    ver_id = jr.job_id({"company": "LG화학", "title": "PSM 경력"})  # 링크에 공고 번호가 없으면 회사|제목 해시로 찾는다
    cols = "id,company,title,track,exp,posted,deadline,link,source,snippet,first_seen,last_seen,status,verify,verified_at"
    rows = [
        ("j-dup", "S-OIL", "환경안전 경력", "경력", "3년", "", "2026-10-30", "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=111", "A", "", old, old, "open", "", ""),
        (ver_id, "LG화학", "PSM 경력", "경력", "경력 3~7년", "2026-10-01", "2026-10-20", "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=222", "A", "", old, old, "open", "사람인 원문 확인", "2026-10-07"),
        ("j-cls", "SK에너지", "안전 경력", "경력", "", "", "", "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=333", "A", "", old, old, "closed", "마감됨 · 사람인 원문 확인", "2026-10-07"),
        ("j-fail", "GS칼텍스", "환경 경력", "경력", "", "", "상시", "https://x.example/1", "실패소스", "", old, old, "open", "", ""),
        ("j-gone", "한화솔루션", "환경 경력", "경력", "", "", "상시", "https://x.example/2", "정상소스", "", old, old, "open", "", ""),
    ]
    con.executemany(f"INSERT INTO jobs({cols}) VALUES({','.join('?' * 15)})", rows)
    base = dict(track="경력", snippet="", size_rank=1, size="대기업", rel_score=0.5, tier="추천", posted="", source="A")
    jobs = [
        dict(base, company="S-OIL", title="[S-OIL] 환경안전 경력직 채용", exp="경력", deadline="", link="https://www.saramin.co.kr/zf_user/jobs/relay/view?view_type=list&rec_idx=111"),
        dict(base, company="LG화학", title="PSM 경력", exp="경력", deadline="2026-10-09", link="https://www.saramin.co.kr/zf_user/search?searchword=x"),
        dict(base, company="SK에너지", title="안전 경력", exp="경력", deadline="", link="https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=333"),
    ]
    new_ids = jr.merge(con, jobs, t, failed_sources=["실패소스"])
    got = {r[0]: r[1:] for r in con.execute("SELECT id, status, link, deadline, exp FROM jobs")}
    bad = []
    if new_ids or len(got) != 5:
        bad.append(f"같은 공고 번호인데 새 행이 생김: {new_ids}")
    if got["j-dup"][0] != "open" or "rec_idx=111" not in got["j-dup"][1]:
        bad.append(f"공고 번호로 기존 행 갱신 안 됨: {got['j-dup']}")
    got["j-ver"] = got.pop(ver_id)
    if got["j-ver"][1:] != ("https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=222", "2026-10-20", "경력 3~7년"):
        bad.append(f"원문 확인 값이 화면 값으로 덮임: {got['j-ver']}")
    if got["j-cls"][0] != "closed":
        bad.append("원문상 마감 공고가 다시 열림")
    if got["j-fail"][0] != "open":
        bad.append("실패한 소스의 공고가 7일 규칙으로 닫힘")
    if got["j-gone"][0] != "closed":
        bad.append("정상 소스에서 7일 넘게 안 보인 공고가 안 닫힘")
    con.close()
    return bad


# 분야 판정 (문서/profiles_spec.md 의 사용자 원문 기준): (제목, 회사, 규모 등급, 기대 분야)
SECTION_CASES = [
    # 2026-10-12 공개 목록 점검 오탐: 영문 약어가 단어 속에 걸림(mESH→ESH), '환경'·'안전'이 일반 낱말, 현장·운영직·대행
    ("다자간 음성통신 인터컴(mesh intercom) 펌웨어 개발", "(주)세나테크놀로지", 4, []),
    ("Warehouse Operations Manager", "쿠팡", 1, []),
    ("에쓰-오일토탈에너지스윤활유(주) HSEQ팀 경력직", "에쓰-오일토탈에너지스윤활유", 1, ["환경", "안전"]),
    ("워라벨/근무환경최상/급여만족-정규 상담직 채용", "(주)아인텔레서비스", 4, []),
    ("(주)코웨이 수면환경관리 홈케어닥터 26년 10월 공개모집", "코웨이", 4, []),
    ("반도채 소재 대기업 계열사 가스 안전관리자 경력직 채용", "㈜글로벌스카우트", 4, []),  # '대기업'의 '대기'가 환경 낱말로 걸리던 것
    ("기능안전 엔지니어", "한국에스지에스(주)", 1, []),
    ("고객에게 안전한 식품을 제공할 인재 채용", "(주)선인", 4, []),
    ("하이버스 수소충전소(수원고색) 안전관리원 모집", "하이버스 주식회사", 4, []),
    ("삼성이앤에이(주) 온양 전자 O5L PJT 현장안전보조 모집 공고", "삼성이앤에이（주）", 1, []),
    ("HL D&I한라 남부내륙철도6-2공구 현장 보건관리자를 모집합니다.", "에이치엘디앤아이한라", 4, []),
    ("(주)넥스트워터 양주하수사업소 전기/기계/환경 직원 채용", "(주)넥스트워터", 4, []),
    ("현대제철 당진 안전관리자 채용_기간의 정함이 있음 (1명)", "현대제철", 1, []),
    ("각 부문 신입/경력 정규직 채용 — 토양/지하수 정화관리", "(주)영풍", 1, ["환경"]),       # '지하수'는 하수처리장 아님
    ("리뉴어스(주) 화성하수사업소 기술직(안전/경력직) 채용", "리뉴어스(주)", 4, ["안전"]),
    # 사용자 확정(2026-10-12): 처리장 운영직·안전관리원·레저 안전요원은 뺀다
    ("리뉴어스(주) hynix용인사업소 실험분석(환경) 채용", "리뉴어스(주)", 4, []),
    ("리뉴어스(주) 완주사업소 기술직(기계, 환경)", "리뉴어스(주)", 4, []),
    ("정릉 CNG충전소 안전관리원", "(주)예스코이에스", 4, []),
    ("라이프가드 및 피트니스 운영 직원 모집", "해비치호텔앤드리조트(주)", 4, []),
    ("워터파크 안전관리, 대여소 정규직 채용", "신안종합리조트(주)", 4, []),
    ("골프장 안전관리자 직원모집", "㈜디비월드", 4, []),
    ("(주)호텔롯데 롯데리조트 속초 안전관리자(정규직) 경력 채용 공고", "(주)호텔롯데 롯데리조트", 1, ["안전"]),  # 리조트 사업장 안전관리자는 유지  # 처리장 '안전' 담당은 안전 분야로 남김
    ("동부엔텍 환경기초시설 운영사업 본사 안전보건팀 경력직 채용", "동부엔텍", 4, ["환경", "안전"]),
    ("환경안전팀 경력 채용", "(주)LG화학", 1, ["환경", "안전"]),
    ("화학물질관리 담당", "한화솔루션", 1, ["환경"]),
    ("PSM 공정안전 담당", "S-OIL", 1, ["안전"]),
    ("보건관리자(산업위생) 채용", "삼성전자", 1, ["안전"]),
    ("보건관리자(간호사) 채용", "삼성전자", 1, []),            # 간호사 제외
    ("소방안전관리자", "롯데케미칼", 1, []),                    # 소방 제외
    ("안전관리자 채용(본사)", "현대건설", 1, ["안전"]),          # 대기업 건설사 사무직
    ("안전관리자 채용(본사)", "○○건설", 5, []),                 # 대기업 아닌 건설사
    ("○○아파트 신축공사 현장 안전관리자", "현대건설", 1, []),   # 현장 채용
    ("EHS Specialist (Environment)", "Dow", 2, ["환경", "안전"]),
    ("전기 안전관리자 채용 공고", "롯데엔지니어링플라스틱", 1, []),  # 전기안전관리자(전기 면허 직무)는 산업안전 아님
    # 2026-10-08 사람인·잡코리아 대기업 필터 검색에서 실제로 섞여 들어온 다른 직무
    ("산업 위생 담당", "LG화학", 1, ["안전"]),                   # '위생' 제외가 산업위생을 막으면 안 됨
    ("식품위생안전 담당자", "세스코", 4, []),
    ("열차안전원 채용", "김포골드라인", 4, []),
    ("안전보조원(안전지킴이) 채용", "현대건설", 1, []),
    ("자동차 안전부품 품질관리", "아시모리코리아", 4, []),
    # 2026-10-09 클라우드 첫 수집에서 섞인 다른 직무
    ("안전유리 수주/판촉 직무 신입 채용", "KCC글라스", 1, []),
    ("2026 4분기 신입사원 채용 | (코딩) Frontend Developer_안전 통합 시스템 개발", "현대오토에버", 1, []),
    ("LG이노텍 멕시코 법인 안전환경 분야 경력사원 채용", "LG이노텍", 1, []),
    ("2026년 하반기 계약사원 채용 | 보건관리자", "KT&G", 1, []),
    ("부문별 신입/경력사원 수시채용 (안전)", "KCC글라스", 1, ["안전"]),
    # 2026-10-09 누락 점검(독립 검색)에서 규칙 때문에 빠지던 공고
    ("산업안전&소방안전 담당 대리급", "에드워드코리아", 2, ["안전"]),      # 소방 겸직 → 살림
    ("소방안전관리자", "롯데케미칼", 1, []),                                # 소방 단독 → 제외 유지
    ("환경안전 담당", "HD건설기계", 1, ["환경", "안전"]),                  # '건설기계'는 건설사 아님
    ("공정운전 PSM 담당", "LG화학", 1, ["안전"]),                          # '운전' 제외가 공정운전을 막으면 안 됨
    ("환경안전연구원 채용", "SK이노베이션", 1, ["환경", "안전"]),
    ("방사선안전관리자(RSO)", "삼성전자", 1, ["안전"]),
    ("작업환경측정 요원 모집", "OO측정", 5, []),                           # 측정 대행 요원은 제외 유지
    # 계약직은 대기업이어도 제외 (사용자 2026-10-09 "계약직은 빼자")
    ("2026년 SK에코플랜트 안전관리자 경력직(촉탁직) 채용", "SK에코플랜트", 1, []),
    ("[HD건설기계] 산업안전보건관리(안전) 기간제 채용(분당/GRC)", "HD건설기계", 1, []),
    ("[계약] 공사성 프로젝트 현장 안전관리자", "CJ올리브네트웍스", 1, []),
    ("[제조총괄] 안전팀 경력사원(계약직) 채용", "한화오션", 1, []),  # Environment 의 'rn' 이 간호(RN) 제외에 걸리면 안 됨
]


# 회사 등급(사용자 지시 2026-10-08 "어중간한 중견은 빠지고 대기업 위주"): (행, 규모 글자, 기대 등급)
TIER_CASES = [
    ({"company": "LG화학", "size_rank": 1}, "대기업", "대기업"),
    ({"company": "일진에너지", "size_rank": 4, "employees": 300, "avg_salary": 6463}, "중견", "중견·기타"),
    ({"company": "케이씨", "size_rank": 4, "employees": 1200, "avg_salary": 5000}, "중견", "중견·기타"),  # 2026-12-26: 사원수만 많고 연봉 5,500만 미만은 뺌
    ({"company": "OO화학", "size_rank": 4, "employees": 400, "avg_salary": 7500}, "중견", "우량 중견"),
    ({"company": "OO소재", "size_rank": 4, "employees": 17, "avg_salary": 8519}, "중견", "중견·기타"),  # 작은 회사 연봉 추정치만으로는 안 됨
    ({"company": "OO화학", "size_rank": 4}, "중견", "중견·기타"),            # 2026-12-26: 회사 정보 미확인이면 '중견 목록' 회사라도 숨김
    ({"company": "(주)유니에스", "size_rank": 4, "employees": 8592, "avg_salary": 3694}, "중견", "중견·기타"),  # 시설관리·아웃소싱
    ({"company": "OO전자", "size_rank": 4, "employees": 2800, "avg_salary": 6100}, "중견", "우량 중견"),
    ({"company": "XX물산", "size_rank": 4}, "중견", "중견·기타"),            # 목록에 없고 정보도 없으면 숨김 (모음 검색으로 들어온 회사)
    ({"company": "(주)맨파워코리아", "title": "산업안전관리 (물류센터)", "size_rank": 4}, "중견", "중견·기타"),  # 파견·인력 회사
    ({"company": "㈜피플케어코리아", "title": "EHS (안전관리 수석급) - 최고 대기업", "size_rank": 4}, "중견", "중견·기타"),  # 2026-12-26: 헤드헌팅은 고객사가 대기업이라 해도 기본 숨김
    ({"company": "OO산업", "size_rank": 5}, "기타", "중견·기타"),
    ({"company": "에이치알그룹 → 대기업 본사", "title": "EHS 과차장급", "size_rank": 6}, "헤드헌팅(고객사 비공개)", "중견·기타"),
    ({"company": "엘림써치 → 용접재료 중견기업", "title": "환경안전팀장", "size_rank": 6}, "헤드헌팅(고객사 비공개)", "중견·기타"),
    # 2026-10-12 점검: 남의 공고를 대신 올리는 기관·아웃소싱, 매출 1000대(대기업 아님)
    ({"company": "중소벤처기업진흥공단", "title": "(주)코아텍시스템즈 안전,환경(ESH) 관리자 모집", "size_rank": 3}, "공기업", "중견·기타"),
    ({"company": "(주)사람인에이치에스", "title": "제조업 EHS팀 안전관리자 채용", "size_rank": 4}, "중견", "중견·기타"),
    # 2026-12-26 협력사·하청 의심: 이름은 대기업이지만 올린 회사 정보가 중소기업이거나 제목에 '(內)'
    ({"company": "삼성전자", "title": "평택고덕 현장 환경안전관리사 모집", "size_rank": 1, "employees": 238, "avg_salary": 3789, "company_form": "중소기업, 주식회사"}, "대기업", "중견·기타"),
    ({"company": "삼성디스플레이", "title": "아산 탕정 삼성디스플레이(內) 환경안전 업무", "size_rank": 1}, "대기업", "중견·기타"),
    ({"company": "(주)고암", "title": "(주)고암(농심부산공장 내 환경직 / 주간)", "size_rank": 4, "employees": 2078, "avg_salary": 7000}, "중견", "중견·기타"),
    ({"company": "해비치컨트리클럽㈜", "title": "운영지원팀 회계/안전 정규직 채용", "size_rank": 1, "employees": 159, "company_form": "대기업, 외부감사법인"}, "대기업", "대기업"),  # 기업정보가 대기업이면 작아도 계열사
    ({"company": "롯데웰푸드", "title": "안전(안전기획) 경력채용", "size_rank": 1, "employees": 3594, "company_form": "1000대기업, 대기업, 코스피"}, "대기업", "대기업"),
    ({"company": "(주)경보제약", "size_rank": 4, "employees": 572, "avg_salary": 5000, "company_form": "1000대기업, 중견기업, 코스피"}, "중견", "중견·기타"),  # 연봉 5,500만 미만
    ({"company": "성신양회㈜", "size_rank": 4, "employees": 596, "company_form": "1000대기업, 중견기업"}, "중견", "우량 중견"),  # 연봉 미확인은 통과
]


OFF_CASES = [  # 2026-12-26 실제 목록: (제목, duty, rel_score, duty_flag, 빼야 하나)
    ("신촌세브란스병원(암병원) 환경기사 모집(4교대)", "확인", .11, "", True),
    ("2027년 상반기 일반직 채용전환형 인턴 수시채용", "제목만", .12, "", True),
    ("스템코(주) 12월 환경부문 신입 채용 (환경시설 운영, 고졸)", "제목만", .54, "", True),
    ("건설 안전시설물설치업 자재관리 담당자 모집합니다", "의심", .05, "", True),
    ("한국오션플랫폼(주) 안전관리자 채용(경력)", "의심", .58, "시공", True),
    ("2026년도 12월 롯데웰푸드 안전(안전기획) 경력채용", "의심", .81, "", False),   # 의심 하나만으론 안 뺌
    ("충주공장 환경안전팀 수시채용 - 소방(과장급)", "제목만", .86, "", False),
    ("ESH 엔지니어 채용", "확인", .24, "", False),                               # 관련도만 낮은 건 안 뺌(모델이 틀리는 일 많음)
]


SPLIT_CASES = [  # 2026-12-26 환경/안전 나누기 (제목, 원문 근거, 원래 분야, 기대)
    ("SHE_대기환경관리(금산)", "", ["환경", "안전"], ["환경"]),
    ("환경안전 담당자 채용", "", ["안전"], ["안전"]),   # 분야 규칙이 환경을 뺐으면 제목에 환경이 있어도 되살리지 않음(덮어쓰기 금지)
    ("천안공장 안전관리자(경력) 채용", "", ["환경", "안전"], ["안전"]),
    ("공장 안전/환경담당 경력직 모집 (경기 수원)", "", ["환경", "안전"], ["환경", "안전"]),
    ("EHS 직무 경력직 채용", "담당업무: 위험성평가, 산업안전보건법 대응", ["환경", "안전"], ["안전"]),
    ("EHS 직무 경력직 채용", "", ["환경", "안전"], ["환경", "안전"]),            # 단서 없으면 둘 다
    ("이수페타시스 환경, 소방안전 경력직 채용(6공장)", "", ["환경", "안전"], ["환경"]),
    ("Construction EHS Engineer", "", ["환경", "안전"], []),                     # 건설안전
    ("안전하고 편안한 치료 환경을 책임지는 보안대원을 모집합니다.", "", ["환경", "안전"], []),
    ("반도체 영역 중심 제조 MIS/SHE 영역 DT 프로 전문가 영입", "", ["환경", "안전"], []),
    ("아워홈 안전환경실 식재안전 담당자 채용", "", ["환경", "안전"], []),
    # 2026-12-26 Codex 2차 검토로 고친 것
    ("Air Emissions Permit Engineer (대기 인허가)", "", ["환경", "안전"], ["환경"]),   # MIS 가 Emissions 에 걸리면 안 됨
    ("생산현장 안전관리 담당", "", ["환경", "안전"], ["안전"]),                       # 건설 '현장 안전관리'와 다름
    ("ISO 45001 인증 운영 안전보건 담당", "", ["환경", "안전"], ["안전"]),           # 경영시스템 인증은 안전 일
]


def check_tiers():
    sys.path.insert(0, str(ROOT / "도구"))
    import export_site as ex
    mids = ("OO화학",)
    bad = [] if ex.split_fields({"title": "환경안전 담당", "company": "OO엔지니어링"}, ["환경", "안전"]) == ["환경", "안전"] else ["분야 나누기: 엔지니어링 회사를 건설사로 봄"]
    bad += [f"분야 나누기: {t} → {ex.split_fields({'title': t, 'duty_evidence': ev}, sec)}" for t, ev, sec, want in SPLIT_CASES if ex.split_fields({"title": t, "duty_evidence": ev}, sec) != want]
    # 그룹 공식 API 공고: 원문 못 읽어 '의심'이어도 제목에 분야가 있으면 살림 / 모음 API·분야 없는 제목은 그대로 뺌 (2026-12-26 한화오션)
    for t, src, want in [("NES사업부, AX사업부, 제조총괄, 안전총괄 경력사원 채용", "한화 채용 (API)", False),
                         ("사내 문화 및 편의 즐겁고 활력 넘치는 업무 환경", "삼성 채용 (API)", True),
                         ("현장 안전관리자 모집", "자소설닷컴 (API)", True)]:
        if ex.off_target({"title": t, "duty": "의심", "rel_score": .12, "duty_flag": "", "source": src}) != want:
            bad.append(f"직무 거르기(공식 API): {t}")
    bad += [f"직무 거르기: {t}" for t, du, sc, fl, want in OFF_CASES if ex.off_target({"title": t, "duty": du, "rel_score": sc, "duty_flag": fl}) != want]
    return bad + [f"등급 {r['company']} → {ex.co_tier(r, s, {}, mids)[0]} (기대 {w})" for r, s, w in TIER_CASES if ex.co_tier(r, s, {}, mids)[0] != w]


# 화면용 중복 합치기 (2026-10-09 실제 사례): (공고 A, 공고 B, 합쳐야 하나)
DUP_CASES = [
    (("LS MnM", "각 부문별 상시지원공고 (환경관리)"), ("엘에스엠앤엠", "각 부문별 상시채용(환경관리)"), True),   # 2027-01-01 사람인·잡코리아 같은 공고
    (("㈜NAVER", "산업보건 담당 (경력)"), ("네이버(주)", "산업보건 담당 (경력)"), True),
    (("에이치디현대삼호㈜", "크레인 안전관리 경력사원 채용"), ("HD현대삼호", "크레인 안전관리 경력사원 채용"), True),
    (("쿠팡풀필먼트서비스(유)", "물류센터 EHS(안전, 보건, 소방, 환경)"), ("쿠팡풀필먼트서비스(쿠팡CFS)", "[쿠팡CFS] 물류센터 EHS(안전, 보건, 소방, 환경)"), True),
    (("㈜글로벌스카우트", "반도채 소재 대기업 계열사 가스 안전관리자 경력직 채용중"), ("㈜글로벌스카우트", "반도채 소재 대기업 계열사 가스 안전관리자 경력직 채용"), True),
    (("엘에스엠앤엠", "각 부문별 상시채용(안전관리)"), ("엘에스엠앤엠", "각 부문별 상시채용(보건관리)"), "묶음"),   # 다른 분야 = 다른 공고지만 같은 채용 → 한 장에 분야별로
    (("LS전선", "환경안전 경력직 채용 공고"), ("(주)세종전선", "[세종전선(LS전선 관계사)] 환경안전 경력직 채용 공고"), False),  # 다른 회사
    (("DS단석", "DS단석 평택공장 친환경에너지 바이오디젤 공무팀(기계) 채용"), ("DS단석", "DS단석 평택공장 친환경에너지 바이오디젤 생산직 채용"), False),
    # 2026-10-09 2차: 순서·날짜·칸막이만 다른 같은 공고 / 지역·분야·직급만 다른 다른 공고
    (("S-OIL", "2026년 사무직 신입사원 채용 | 안전환경"), ("S-OIL", "2026년 S-OIL 사무직 신입사원 채용 (안전환경)"), True),
    (("콜마비앤에이치", "콜마비앤에이치 환경안전 신입/경력 채용(음성)"), ("콜마비앤에이치", "콜마비앤에이치㈜ 음성공장 환경안전 신입/경력 채용"), True),
    (("효성티앤씨㈜", "ESG 환경(E) 담당 경력사원 채용"), ("효성", "ESG 환경(E) 담당 경력사원 채용 2026/09/29 ~ 2026"), True),
    (("엘앤피자동차코리아유한책임회사", "인사총무(EHS·총무·IT 지원)"), ("엘앤피자동차코리아 유한책임회사", "인사총무사무원 (EHS·총무·IT 지원)"), True),
    (("퍼솔코리아(유)", "안전관리자 (신입~경력) / 창원 근무"), ("퍼솔코리아(유)", "안전관리자 (신입~경력) / 천안 근무"), False),
    (("신라에이치엠㈜", "본사(HQ) 안전환경그룹 인재 채용"), ("신라에이치엠㈜", "본사(HQ) 안전환경그룹 그룹장 채용"), "묶음"),
    (("LS ELECTRIC", "2026년 신입사원 공개채용 | 안전환경_사업장 안전관리자 선임"), ("LS일렉트릭", "2026년 하반기 신입사원 공개채용_경영지원 (안전환경)"), "묶음"),  # 영문/한글 표기 + 같은 공채
    (("쿠팡(주)", "물류 안전·보건 관리자 모집"), ("쿠팡풀필먼트서비스(유)", "물류운영, 엔지니어, 경영지원,EHS 경력 채용"), "따로"),  # 다른 회사는 묶지 않음
    (("㈜피플케어코리아", "EHS (환경관리 수석급) - 최고 대기업"), ("㈜피플케어코리아", "EHS (안전관리 수석급) - 최고 대기업"), False),
    (("동원그룹", "공장 안전/환경담당 경력직 모집 (경기 수원)"), ("동원산업(주)", "공장 안전/환경담당 경력직 모집 (경기 수원)"), True),
    (("㈜한솔홈데코", "안전담당 경력사원 채용"), ("스틸싸이클에스씨(주)", "안전담당 경력사원 채용"), False),
]


def check_dups():
    sys.path.insert(0, str(ROOT / "도구"))
    import dedup_view as dv
    bad = []
    for (ca, ta), (cb, tb), want in DUP_CASES:
        jobs = [{"id": "a", "company": ca, "title": ta, "status": "open", "sec": ["안전"], "firstSeen": "2026-10-08", "link": "", "deadline": ""},
                {"id": "b", "company": cb, "title": tb, "status": "open", "sec": ["안전"], "firstSeen": "2026-10-08", "link": "", "deadline": ""}]
        out = dv.merge_duplicates(jobs)[0]
        got = "따로" if len(out) == 2 else ("묶음" if out[0].get("roles") else "합침")
        want = {True: "합침", False: "따로"}.get(want, want)
        if got != want:
            bad.append(f"중복 판정 {ca}/{ta} ↔ {cb}/{tb} → {got} (기대 {want})")
    return bad


# 그룹 채용 사이트 본문(직무 목록)에서 환경·안전 직무를 읽는지 (2026-10-09 백테스트: HD 경력 공고 누락 사례)
API_FIELD_CASES = [("경력 | 상시 | 안전/보건/환경 | 울산", True), ("PM/PM(친환경), 영업/친환경영업", False), ("신입 채용 (안전)", True),
                   ("경력/안전환경, 경력/환경기술", True), ("설계/연구/친환경설계", False), ("경영지원/HR, 영업/AM영업", False)]


def check_api_field():
    import 채용레이더 as jr
    return [f"직무 목록 {b!r} → {bool(jr.API_FIELD.search(b))} (기대 {w})" for b, w in API_FIELD_CASES if bool(jr.API_FIELD.search(b)) != w]


def check_aggregator_block():
    """모음 검색 공고는 본문의 '검색:환경안전' 기록 때문에 통과하면 안 된다 (2026-10-11 실제 사고: 1,350건 유입)"""
    import datetime as dt
    import 채용레이더 as jr
    s = jr.load_settings()
    src = {"type": "api", "name": "t", "url": "https://x", "company": "", "adapter": "aggregators:사람인 대기업·공기업·외국계", "default_rank": 4}
    bad = []
    for title in ["식음업장 홀서비스·조리사 채용(경북)", "주간고정.야간고정 보안사원", "GS칼텍스 인재개발원 룸메이드 모집"]:
        item = {"title": title, "block": "~ 10/30 · 경력무관 · 정규직 · 검색:환경안전", "href": "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1", "company": "(주)풀무원푸드앤컬처"}
        j, why = jr.judge(src, item, s, dt.date(2026, 10, 11))
        if j:
            bad.append(f"모음 검색 기록으로 통과: {title}")
    return bad


# 2026-12-26 사용자 "SK하이닉스·삼성전자·삼성바이오로직스·현대오일뱅크·S-OIL 같은 진짜 대기업은 경력·신입 모두 놓치지 않게"
# 대기업 회사 페이지에 이런 제목이 올라오면 후보 → 수집 → 화면까지 다 통과해야 한다 (제목은 실제 공고 형식을 본뜬 것)
BIG_RECALL = [("SK하이닉스", "[SK하이닉스] ESH 경력 채용"), ("SK하이닉스", "2026 SK하이닉스 신입 Engineer 채용 (ESH/Safety)"),
    ("삼성전자", "삼성전자 DS부문 환경안전 경력사원 채용"), ("삼성전자", "2026 하반기 3급 신입사원 채용 (환경안전)"),
    ("삼성바이오로직스", "삼성바이오로직스 EHS팀 경력사원 모집"), ("삼성바이오로직스", "온실가스·탄소중립 담당"),
    ("HD현대오일뱅크", "HD현대오일뱅크 안전환경 신입사원 채용"), ("HD현대오일뱅크", "대산공장 공정안전(PSM) 경력 채용"),
    ("S-OIL", "2026 S-OIL 사무직 신입사원 채용 (안전관리)"), ("S-OIL", "S-OIL 환경 엔지니어 경력직"), ("GS칼텍스", "GS칼텍스 여수공장 환경팀 경력 채용"),
    ("LG화학", "LG화학 여수공장 환경안전 경력"), ("LG화학", "산업위생 담당 경력"), ("LG화학", "위험성평가·중대재해 대응 담당"),
    ("롯데케미칼", "롯데케미칼 대산공장 PSM 담당"), ("LG에너지솔루션", "LG에너지솔루션 ESH 경력"), ("삼성전기", "삼성전기 환경안전그룹 수질 담당"),
    ("셀트리온", "셀트리온 EHS팀 환경담당"), ("SK이노베이션", "SK이노베이션 울산CLX 안전보건 신입"), ("SKC", "SKC 울산공장 화학물질관리 담당"),
    ("삼성디스플레이", "삼성디스플레이 공정안전(PSM) 경력"), ("포스코", "포스코 환경에너지실 대기환경 담당"), ("현대제철", "현대제철 당진 환경관리 경력"),
    ("LG디스플레이", "LG디스플레이 파주 환경 Engineer"), ("기아", "기아 오토랜드 광명 안전보건 경력"), ("효성화학", "효성화학 용연공장 공정안전 신입"),
    ("삼성SDI", "PRTR·K-REACH 화학물질 등록 담당"), ("SK하이닉스", "Safety Engineer (산업안전)")]


# 사용자 결정(2026-12-26): 대기업이라도 공장 안 수처리·폐수 설비 '운영직'은 넣지 않는다 (법 대응이 아닌 설비 운영)
BIG_DROP = [("삼성바이오로직스", "Environmental Engineer (수처리/Utility)"), ("한화토탈에너지스", "환경 수처리 운영 경력"),
    ("SK실트론", "Utility(폐수처리) 엔지니어"), ("LG화학", "폐수처리장 운영 담당"), ("롯데케미칼", "하수처리 운영직")]


# 2026-12-26 Codex 3차 반박 검토에서 실제 파이프라인으로 확인한 것: (회사, 제목, 덮어쓸 값, 들어와야 하나)
PIPE_CASES = [("삼성전자", "환경 인허가 신입사원 채용", {}, True), ("SK하이닉스", "환경 인허가 경력사원 채용", {}, True),
    ("S-OIL", "대기환경 인허가 서류 작성 및 법규 대응", {}, True), ("SK하이닉스", "화평법 대응 경력 채용", {}, True),
    ("삼성바이오로직스", "K-REACH 담당자 모집", {}, True), ("HD현대오일뱅크", "PRTR 보고 담당자 채용", {}, True),
    ("LG화학", "통합법 대응 담당자 채용", {}, True), ("LG화학", "통합허가 담당 경력사원 모집", {}, True), ("SK이노베이션", "배출권거래제 담당자 모집", {}, True),
    ("SK하이닉스", "반도체 FAB 현장 안전관리 경력 채용", {}, True), ("S-OIL", "정유공장 현장 안전관리 담당", {}, True),
    ("삼성전자", "산업안전 및 소방안전관리자 채용", {}, True), ("삼성전자", "소방안전관리자 및 산업안전 담당자 채용", {}, True),
    ("삼성바이오로직스", "Environmental Compliance 매니저", {}, True), ("LG화학", "공정안전 PSM 책임", {}, True), ("지에스", "EHS 심사원", {}, False),   # 2027-01-01 사용자: 심사원은 전문직 — 뺀다
    ("OO제조", "ISO 45001 산업안전보건 경영시스템 담당", {}, True),
    ("삼성전자", "수질관리 담당자 채용", {"duty_evidence": "공장 수질 점검 및 약품 투입, 설비 일상점검"}, False),   # 운영직
    ("외부운영서비스", "환경관리 담당자 채용", {"source": "원티드(API)", "duty": "의심", "rel_score": .01}, False),  # 공식 그룹 API 아님
    ("OO제조", "ISO 9001 제품안전관리 담당자", {}, False), ("OO건설", "아파트 신축 현장 안전관리", {}, False),
    ("OO엔지니어링", "안전관리 담당자 경력 채용", {"duty_flag": "건설현장", "duty_evidence": "플랜트 신축 현장 안전관리"}, False),
    ("금호석유화학", "금호석유화학 환경 오소영 대리", {}, False),   # 직원 소개 문구
    # 2027-01-01 사용자 "우리는 대기업 사무직·정규직 — 현장직·전문직이 아니라" (원문을 한 건씩 읽고 확인한 실제 공고)
    ("에스엠스틸", "군산공장 환경안전팀 현장직 채용공고", {}, False), ("리뉴어스", "제천사업소 기술직(환경,전기,기계,안전) 채용", {}, False),
    ("리뉴어스", "울진사업소 환경/전기 직렬 채용", {}, False), ("리뉴어스", "양산바이오 초급기술자(안전) 정규직 채용", {}, False),
    ("인터플렉스", "제품관리-안전환경 정규직 채용", {"duty_flag": "생산·현장직 · 시급제 · 정규·계약 혼재"}, False),
    ("동원", "공장 안전/환경담당 경력직 모집", {"duty_flag": "비정규직"}, False), ("위버스컴퍼니", "보건관리자 채용", {"duty_flag": "정규·계약 혼재 · 간호사 면허"}, False),
    ("솔브레인", "ESH 엔지니어 채용", {"duty_flag": "정규·계약 혼재"}, True),   # 혼재는 표시만 하고 남긴다
    ("리뉴어스", "안성사업소 환경관리 담당 채용", {"duty_flag": "하수처리시설 운영"}, False), ("넥스트워터", "청주하수 안전관리 경력 채용", {"duty_flag": "하수처리시설 운영"}, True),
    ("한섬", "총무팀 환경안전파트 안전관리자 경력채용", {}, True), ("현대제철", "환경안전팀 환경관리 담당 경력 채용", {}, True)]


def pipe(co, ti, over=None):
    """후보 → 수집(judge) → 화면(drop_reason) 을 실제 규칙으로. 분야 목록 또는 빠진 단계 글자"""
    import datetime as dt, re as _re
    import 채용레이더 as jr
    sys.path.insert(0, str(ROOT / "도구"))
    import export_site as ex
    s = jr.load_settings()
    if not _re.search(s["candidate_pattern"], ti, _re.I):
        return "후보 단계"
    src = {"name": co, "type": "company", "url": "https://www.saramin.co.kr/zf_user/company-info/view-inner-recruit/csn/x", "company": co}
    j, why = jr.judge(src, {"title": ti, "block": ti + " 정규직", "href": "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1", "company": co}, s, dt.date(2026, 10, 11))
    if not j:
        return "수집 " + why
    w, sec = ex.drop_reason({**j, "emp_type": "정규직", "verify": "", "source": "x", "snippet": ti, "duty": "확인", "rel_score": .8, **(over or {})}, s)
    return ("화면 " + w) if w else sec


CONTRACT_CASES = [("계약직 1년, 정규직 전환 가능", True), ("계약직 정규직 전환 가능", True), ("정규직", False), ("정규직 수습기간 3개월", False), ("파견직", True)]


def check_contract():
    sys.path.insert(0, str(ROOT / "도구"))
    import export_site as ex
    import 채용레이더 as jr
    s = jr.load_settings()
    bad = []
    for emp, drop in CONTRACT_CASES:
        w, _ = ex.drop_reason({"id": "t", "company": "OO화학", "title": "환경관리 담당자 채용", "emp_type": emp, "sec": "환경", "duty": "확인", "rel_score": .8, "verify": "", "source": "x", "snippet": "", "exp": "경력무관", "duty_evidence": ""}, s)
        if (w == "계약직") != drop:
            bad.append(f"고용형태 {emp} → {w} (기대 {'계약직으로 빠짐' if drop else '남음'})")
    return bad


# 사용자 결정(2026-12-26): 추천은 충청권 이상, 지방은 초대기업만 — (근무지, 제목, 회사, 그룹, 추천에 남아야 하나)
REGION_CASES = [("서울특별시 마포구", "안전보건 관리자", "세아제강", "세아", True), ("세종특별자치시", "환경안전 경력", "LS전선", "LS", True),
    ("충남 당진시", "환경안전실 담당자", "엔씨케이(주)", "", True), ("", "충주공장 환경안전팀", "현대성우", "", True),
    ("울산 남구", "안전환경 관리 담당", "태광산업", "태광", False), ("경남 진주시", "공정(환경) 채용", "리뉴어스(주)", "", False),
    ("", "Gunsan 공장 환경 담당", "OO케미칼", "", False), ("울산 남구", "환경 담당", "SK에너지", "SK", True),
    ("경북 포항시", "환경기술직", "(주)포스코와이드", "포스코", True), ("전남 여수시", "안전환경", "다우", "", True),
    ("전남 여수시", "안전환경", "다우기술", "", False), ("", "환경관리 경력사원", "신세계푸드", "신세계", True)]


def check_region():
    import datetime as dt
    sys.path.insert(0, str(ROOT / "도구"))
    import notify_telegram as N
    bad = []
    for loc, ti, co, grp, want in REGION_CASES:
        j = {"status": "open", "sec": ["환경"], "title": ti, "co_tier": "대기업", "fit": "상", "duty": "확인", "deadline": "", "location": loc, "company": co, "group": grp,
             "avg_salary": 9000, "employees": 2000}   # 회사 품질은 통과시켜 지역만 본다
        if N.good(j, dt.date(2026, 12, 26)) != want:
            bad.append(f"추천 지역 {loc or '(근무지 없음)'} {co} {ti} → {'추천' if not want else '빠짐'} (기대 {'추천' if want else '빠짐'})")
    return bad


# 사용자 결정(2026-12-26): 메인은 '진짜 대기업'만 — (회사, 그룹, 등급, 연봉, 사원, 근무지, 제목, 메인에 보여야 하나)
PRIME_CASES = [("롯데웰푸드", "롯데", "대기업", 6032, 3594, "", "안전기획 경력", False),
    ("한화오션(주)", "한화", "대기업", 9699, 10232, "경남 거제시", "HSE 경력", True),       # 지방이어도 초대기업
    ("현대스틸산업㈜", "현대자동차", "대기업", 9292, 213, "서울 종로구", "안전", False),     # 작은 자회사(사원 213명)
    ("한솔제지", "한솔", "대기업", 8000, 1642, "충남 천안시", "안전관리자", True),
    ("한국하니웰(주)", "", "우량 중견", 9632, 442, "서울 마포구", "Senior HSE Engineer", True),   # 글로벌
    ("리뉴어스(주)", "", "대기업", 6134, 2220, "경기 파주시", "안전관리자", False),          # 그룹 밖, 연봉 8,000 아래
    ("(주)아워홈", "한화", "대기업", 5206, 7249, "서울 강서구", "물류센터 안전관리자", False),  # 계열사인데 연봉 7,000 아래
    ("해비치컨트리클럽㈜", "현대자동차", "대기업", 5710, 159, "경기 남양주시", "회계/안전", False),
    ("현대성우", "", "대기업", 8978, 97, "", "충주공장 환경안전팀", False),                 # '현대'로 시작해도 범현대 아님
    ("해태에이치티비(주)", "LG", "대기업", 9088, 600, "충남 천안시", "천안공장 현장직 채용 (폐수 관리)", False),
    ("에이에스엠케이(주)", "", "우량 중견", 9912, 623, "경기 화성시", "EHS Specialist", False),
    ("태광산업", "태광", "대기업", 8740, 0, "울산 남구", "안전환경 관리 담당", False),          # 지방 + 초대기업 아님
    ("OO서치펌", "", "대기업", 0, 0, "서울", "대기업 환경팀", False),
    ("세아제강", "세아", "대기업", 0, 0, "서울 마포구", "안전보건/소방/환경관리자", False),  # 중위 그룹 + 연봉 확인 안 됨
    ("동원그룹", "", "대기업", 0, 0, "경기 수원", "공장 안전/환경담당", False),
    ("신세계푸드", "신세계", "대기업", 5038, 2023, "", "환경관리 경력", False),            # 상위 그룹 이름이어도 연봉 6,000 아래
    ("OCI", "오씨아이", "대기업", 9833, 0, "", "환경안전", True),                         # 중위 그룹 + 연봉 8,000↑
    ("금호석유", "", "대기업", 0, 0, "", "환경안전", True),
    ("(주)포스코와이드", "포스코", "대기업", 0, 0, "경북 포항시", "환경기술직", False),       # 자회사
    ("SK에어플러스", "SK", "대기업", 0, 0, "", "청주공장 안전 담당", False),
    ("(주)지에스리테일", "GS", "대기업", 6333, 5433, "서울", "산업안전파트 안전관리자", False),
    ("두산", "두산", "대기업", 13472, 157, "서울 중구", "EHS 경력", True),                   # 그룹 주력(지주)
    ("현대로템", "현대자동차", "대기업", 12017, 4398, "경기 의왕시", "보건관리자", True),
    ("SK하이닉스", "SK", "대기업", 0, 0, "경기 이천", "환경 엔지니어", True),
    ("LS전선", "LS", "대기업", 0, 41, "세종", "[세종전선(LS전선 관계사)] 환경안전 경력직 채용 공고", False)]


def check_prime():
    sys.path.insert(0, str(ROOT / "도구"))
    import notify_telegram as N
    bad = []
    for co, grp, tier, sal, emp, loc, ti, want in PRIME_CASES:
        j = {"company": co, "group": grp, "co_tier": tier, "avg_salary": sal, "employees": emp, "location": loc, "title": ti}
        if bool(N.prime(j)) != want:
            bad.append(f"진짜 대기업 판정 {co} {ti} → {'메인' if not want else '숨김'} (기대 {'메인' if want else '숨김'})")
    return bad


# 원문에서 읽는 '일하는 형태' (2027-01-01, 실제 공고 원문 문구) — (본문, 기대 신호)
FORM_CASES = [("모집분야 완제품창고 안전환경팀 생산직 모집 📋 주요업무 • PCB 전공정 … 입사후 10개월 이후 시급인상 지급", ["생산·현장직", "시급제"]),
    ("근무조건 ㆍ근무형태 : 비정규직 (1년 후 정규직 전환 심사 진행) ㆍ근무일시 : 주 5일", ["비정규직"]),
    ("근무조건 • 고용형태 : 정규직 (수습 3개월), 계약직 12개월(정규직 전환 가능, 기간제) • 급여 : 면접 후 결정", ["정규·계약 혼재"]),
    ("근무조건 • 고용형태 : 정규직 (수습 3개월) • 급여 : 면접 후 결정 • 근무지 : 충북", []),
    ("자격요건 [필수 자격요건] • 간호사 면허증 소지자 • 경력 무관", ["간호사 면허"]), ("우대사항 • 간호사 면허 소지자 우대", []),
    ("모집요강 모집분야 회계, 안전관리원 모집인원 ○ 명 고용형태 정규직 (수습 3개월) 급여 회사 내규에 따름", ["안전관리원"]),
    ("주요업무 • 영월공공하수처리시설 공정 운영 - 수처리운영, 수질관리 및 보고서 작성", ["하수처리시설 운영"]),
    ("지원자격 ㆍ경력 : 5년 이상 ㆍ교대근무 가능자(2교대 07:00~15:00, 15:00~23:00) 담당업무 ㆍ 폐수처리장(4종) 시설 운영", ["교대근무"]),
    ("주요업무 - 임직원 건강검진, 기능직 배치전 검진 관리 - 생산직 근로자 안전교육 - 폐수처리시설 운영 관리 및 인허가", [])]   # 업무 설명 속 낱말은 신호가 아님
SIDE_CASES = [("케이엔더블유 총무·안전 담당자 경력 채용 공고", True), ("운영지원팀 회계/안전 정규직 채용", True), ("AMO그룹 총무(EHS) 경력 채용", True),
    ("Safety & GA Specialist (대리-과장급)", True), ("인사,노무(HR) / 총무/안전보건관리/구매", True),
    ("총무팀 환경안전파트 안전관리자 경력채용(2~4년)", False), ("인사총무팀 보건관리자 채용", False), ("리뉴어스(주) hynix용인사업소 안전보건직 채용", False),
    ("HSE Administrator (창고 안전관리 담당자) 정규직", False), ("(주)대현 총무부 안전관리자 직원 채용", False), ("환경안전 부문 경력직 채용", False)]


def check_forms():
    sys.path.insert(0, str(ROOT / "도구"))
    import export_site as ex
    import 공고검증 as vj
    bad = [f"일하는 형태: {b[:30]}… → {vj.work_form(b)} (기대 {w})" for b, w in FORM_CASES if vj.work_form(b) != w]
    bad += [f"겸직 판정: {t} → {bool(ex.side_job({'title': t}))} (기대 {w})" for t, w in SIDE_CASES if bool(ex.side_job({"title": t})) != w]
    v, ev, fl = vj.duty_check("안전환경 정규직 채용", FORM_CASES[0][0])
    if not fl.startswith("생산·현장직 · 시급제"):
        bad.append(f"직무 확인이 일하는 형태를 주의 칸에 적지 않음: {fl}")
    return bad


def check_pipe():
    bad = []
    for co, ti, over, want in PIPE_CASES:
        got = pipe(co, ti, over)
        if isinstance(got, list) != want:
            bad.append(f"파이프라인 {co} {ti} → {got} (기대 {'포함' if want else '제외'})")
    return bad


def check_big_recall():
    import datetime as dt, re as _re
    import 채용레이더 as jr
    sys.path.insert(0, str(ROOT / "도구"))
    import export_site as ex
    s = jr.load_settings()
    bad = []
    for co, ti in BIG_RECALL:
        src = {"name": co, "type": "company", "url": "https://www.saramin.co.kr/zf_user/company-info/view-inner-recruit/csn/x", "company": co}
        if not _re.search(s["candidate_pattern"], ti, _re.I):
            bad.append(f"대기업 놓침(후보 단계): {co} {ti}"); continue
        j, why = jr.judge(src, {"title": ti, "block": ti + " 정규직", "href": "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1", "company": co}, s, dt.date(2026, 10, 11))
        if not j:
            bad.append(f"대기업 놓침(수집 {why}): {co} {ti}"); continue
        why2, _ = ex.drop_reason(dict(j, emp_type="정규직", verify="", source="x", snippet=ti), s)
        if why2:
            bad.append(f"대기업 놓침(화면 {why2}): {co} {ti}")
    for co, ti in BIG_DROP:
        src = {"name": co, "type": "company", "url": "https://www.saramin.co.kr/zf_user/company-info/view-inner-recruit/csn/x", "company": co}
        j, _ = jr.judge(src, {"title": ti, "block": ti + " 정규직", "href": "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=1", "company": co}, s, dt.date(2026, 10, 11))
        if j and not ex.drop_reason(dict(j, emp_type="정규직", verify="", source="x", snippet=ti), s)[0]:
            bad.append(f"수처리·폐수 운영직이 들어옴: {co} {ti}")
    return bad


def check_sections():
    sys.path.insert(0, str(ROOT / "관련도학습"))
    import relevance as R
    st = json.loads((ROOT / "설정.json").read_text(encoding="utf-8"))
    return [f"분야 {t} / {c} → {R.sections({'title': t, 'company': c}, st, rk)} (기대 {w})"
            for t, c, rk, w in SECTION_CASES if R.sections({"title": t, "company": c}, st, rk) != w]


def check_breaker():
    """같은 사이트가 연달아 응답 없음 → 쉬었다 두 번까지만 떠 보고 나머지는 건너뛴다 (2026-10-12 아침: 사람인 무응답으로 150초×수십 곳 → 전체 한도 초과)"""
    import asyncio
    import 채용레이더 as jr
    calls, real = [], jr._fetch_page

    async def fake(ctx, src, pattern, timeout, debug, static, block_re, res):
        calls.append(src["url"])
        if "dead" in src["url"]:
            await asyncio.sleep(1)
        else:
            res.update(ok=True)

    async def go():
        srcs = [{"name": f"d{i}", "type": "company", "url": f"https://dead.example/{i}"} for i in range(12)] +                [{"name": f"o{i}", "type": "company", "url": f"https://ok.example/{i}"} for i in range(3)]
        run = {"source_timeout": 0.05, "cool_sec": 0.05}
        sem, locks = asyncio.Semaphore(4), {}
        return await asyncio.gather(*[jr.fetch_source(None, s, "", 1, False, sem, locks, {"default": 0}, (), None, run) for s in srcs])
    jr._fetch_page = fake
    try:
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            out = asyncio.run(go())
    finally:
        jr._fetch_page = real
    dead = sum("dead" in u for u in calls)
    bad = []
    if dead > 5:
        bad.append(f"연속 실패 차단기: 죽은 사이트를 {dead}번 시도(기대 5번 이하)")
    if sum(r["ok"] for r in out) != 3:
        bad.append("연속 실패 차단기: 다른 사이트까지 막힘")
    return bad


def check_notify():
    """텔레그램 알림: 같은 공고 재발송 금지 · 하루 1번 · 의심·마감·중견기타 제외 · 일요일 요약은 0건이어도 · 전송 실패 시 기록 안 함 · 고장 반복 억제"""
    import datetime as dt, contextlib, io
    sys.path.insert(0, str(ROOT / "도구"))
    import notify_telegram as N
    base = {"status": "open", "sec": ["환경"], "co_tier": "대기업", "fit": "상", "duty": "확인", "deadline": "2026-12-30", "company": "A<사>", "title": "환경안전", "exp": "", "location": "", "link": "https://x.kr/?a=1&b=2", "firstSeen": "2026-12-18", "avg_salary": 9000, "employees": 2000}   # 진짜 대기업 기준 통과용
    J = [dict(base, id=f"n{i}") for i in range(5)] + [dict(base, id="x1", duty="의심"), dict(base, id="x2", deadline="2026-12-01"), dict(base, id="x3", co_tier="중견·기타"), dict(base, id="x4", sec=["안전"]), dict(base, id="x5", status="closed")]
    tmp, got, bad = Path(tempfile.mkdtemp(prefix="jobradar_notify_")), [], []
    src, db = tmp / "j.json", tmp / "r.db"
    def go(jobs, day, hour=20, ok=True):
        src.write_text(json.dumps({"meta": {}, "jobs": jobs}), encoding="utf-8"); got.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            N.run_jobs(now=dt.datetime(2026, 12, day, hour, tzinfo=N.KST), db=db, src=src, sender=lambda t, s, d: got.append((t, s)) or ok)
        return list(got)
    def want(c, msg):
        if not c: bad.append("알림: " + msg)
    go(J, 18, ok=False)
    r = go(J, 18)
    want(len(r) == 1 and "추천 공고 5건" in r[0][0] and "이어서 2건" in r[0][0] and "A&lt;사&gt;" in r[0][0] and not r[0][1], "첫 알림 내용(실패 뒤 재시도 포함)")
    J2 = J + [dict(base, id="n9")]
    want(not go(J2, 18), "하루에 두 번 보냄")
    r = go(J2, 19, hour=23)
    want(len(r) == 1 and "추천 공고 1건" in r[0][0] and r[0][1], "다음 날 새 공고만·밤에는 무음")
    want(not go([dict(base, id="m1", aliases=["n9"])] + J, 21), "합쳐진 공고(aliases)를 다시 보냄")
    r = go([], 20)
    want(len(r) == 1 and "이번 주" in r[0][0], "일요일 요약은 0건이어도 보냄"); want(not go([], 20), "일요일 요약 두 번")
    t0 = dt.date(2026, 12, 18)
    txt = N.line(1, dict(base, id="d", company_full="(주)세종전선", group="LS", location="경기 용인시, 고양시, 안산시", exp="경력 3년 ↑", edu="대졸(2,3년제) 이상", emp_type="정규직 우대사항 3건", avg_salary=8657, employees=42, deadline="2026-12-20", deadline_time="17:00", duty_evidence="#안전보건관리자", verify="원문 확인 필요"), t0)
    for x in ("세종전선</b> (LS 계열)", "12/20(일) 17:00 · D-2", "경기 용인시 외 2곳", "경력 3년 ↑ · 초대졸↑ · 정규직\n", "평균연봉 8,657만(추정) · 사원 42명", "원문 미확인"):
        want(x in txt, f"공고 한 건 표시에 {x!r} 없음")
    want("📝" not in txt and "📍" not in N.line(1, dict(base, id="d"), t0), "정보 없는 항목은 빼야 함")
    o = sorted([dict(base, id="today", deadline="2026-12-18"), dict(base, id="later"), dict(base, id="tomorrow", deadline="2026-12-19")], key=lambda j: N.order(j, t0))
    want([j["id"] for j in o] == ["tomorrow", "later", "today"], "내일 마감이 맨 앞, 오늘 마감은 뒤")
    many = N.cards([dict(base, id=str(k), title="환경안전 담당자 " * 6) for k in range(30)], t0)
    want("그 밖에 20건" in many[-1] and len("\n\n".join(many)) < 4096, "공고가 많을 때 길이·남은 건수")
    # 사이트와 텔레그램 일치(2026-12-26): 추천 순번(rec)은 텔레그램과 같은 기준·순서, 보낸 날짜(tg), 사이트 바로 열기 링크
    d = N.annotate({"meta": {}, "jobs": [dict(J[1]), dict(J[5]), dict(base, id="tomorrow", deadline="2026-12-19"), dict(base, id="al", aliases=["n0"])]}, {"n0": "2026-12-18T20:00"}, t0)
    rec = {j["id"]: j.get("rec") for j in d["jobs"]}
    want(rec == {"n1": 2, "x1": None, "tomorrow": 1, "al": 3} and d["meta"]["recCount"] == 3, f"추천 순번이 텔레그램과 다름: {rec}")
    want(d["jobs"][3].get("tg") == "2026-12-18" and "tg" not in d["jobs"][0], "보낸 날짜(tg)는 보낸 공고(합쳐진 옛 id 포함)에만")
    want("?p=env&amp;j=d\">사이트에서 보기" in N.line(1, dict(base, id="d"), t0) and "&amp;v=rec\">추천 전체 보기" in many[-1], "사이트 링크(공고 바로 열기·추천 화면)")
    S = lambda ok, past: bool(N.status_text(ok, past, "x", "u"))
    F = ["failure"]
    want([S(False, F * k + ["success"]) for k in range(8)] == [False, True, False, True, False, False, False, True], "고장 알림은 2번 연속부터, 그 뒤 4번마다")
    want(S(True, F * 2 + ["success"]) and not S(True, F + ["success"]) and not S(True, ["success"]) and not S(True, []), "복구 알림(알린 고장만)")
    shutil.rmtree(tmp, ignore_errors=True)
    return bad


def check_unseen():
    """목록에서 사라진 열린 공고는 원문을 열어 마감이면 닫는다 / 열려 있으면 살려 둔다 / 못 읽으면 닫지 않는다 / 오늘 본 공고·바로 못 여는 링크는 건드리지 않는다 / 연달아 3번 실패하면 그만둔다 (2027-01-01)"""
    import datetime as dt
    import 채용레이더 as jr
    import 공고검증 as vj
    old_path = jr.DB_PATH
    jr.DB_PATH = ":memory:"
    try:
        con = jr.db_open()
    finally:
        jr.DB_PATH = old_path
    t = dt.date(2026, 10, 8)
    ts, old = t.isoformat(), "2026-10-06"
    sm = "https://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx="
    cols = "id,company,title,track,link,source,first_seen,last_seen,status,verify,verified_at,deadline"
    rows = [("u-closed", "A", "환경", "경력", sm + "1", "S", old, old, "open", "사람인 원문 확인 10.05", "2026-10-05", "2026-10-30"),
            ("u-past", "A", "안전", "경력", sm + "2", "S", old, old, "open", "", "", "상시"),
            ("u-open", "A", "보건", "경력", sm + "3", "S", old, old, "open", "", "", "2026-10-30"),
            ("u-err", "A", "PSM", "경력", sm + "4", "S", old, old, "open", "", "", ""),
            ("u-seen", "A", "EHS", "경력", sm + "5", "S", old, ts, "open", "", "", ""),
            ("u-search", "A", "SHE", "경력", "https://www.saramin.co.kr/zf_user/search?searchword=x", "S", old, old, "open", "", "", ""),
            ("u-today", "A", "HSE", "경력", sm + "7", "S", old, old, "open", "사람인 원문 확인 10.08", ts, "")]
    con.executemany(f"INSERT INTO jobs({cols}) VALUES({','.join('?' * 12)})", rows)
    ans = {"1": {"closed": True, "source_site": "사람인"}, "2": {"deadline": "2026-10-07", "source_site": "사람인"}, "3": {"deadline": "2026-11-15", "source_site": "사람인"}}
    calls, real, real_sleep = [], vj.detail_for, jr.time.sleep

    def fake(link, company="", title="", search=True):
        k = link.rsplit("=", 1)[-1]
        calls.append((k, search))
        if k not in ans:
            raise RuntimeError("HTTP 500")
        return dict(ans[k]), "링크"
    vj.detail_for, jr.time.sleep = fake, lambda s: None
    bad = []
    try:
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            tried, closed = jr.recheck_unseen(con, {"verify": {"gap_sec": 0}}, t)
            first = {c[0] for c in calls}
            again = jr.recheck_unseen(con, {"verify": {"gap_sec": 0}}, t)
            for i in range(10, 16):   # 사이트 무응답: 6건이 있어도 3번 실패하면 그만
                con.execute(f"INSERT INTO jobs({cols}) VALUES({','.join('?' * 12)})", (f"u-dead{i}", "B", f"환경{i}", "경력", sm + str(i), "S", old, "2026-10-07", "open", "", "", ""))
            n0 = len(calls)
            jr.recheck_unseen(con, {"verify": {"gap_sec": 0}}, t)
            dead_calls = len(calls) - n0
            calls.clear()
            jr.recheck_unseen(con, {"verify": {"gap_sec": 0, "unseen_max_per_run": 1}}, dt.date(2026, 10, 9))
            capped = len(calls)
    finally:
        vj.detail_for, jr.time.sleep = real, real_sleep
    got = {r[0]: r[1:] for r in con.execute("SELECT id, status, verify, verified_at, deadline FROM jobs")}
    seen_on = dict(con.execute("SELECT id, last_seen FROM jobs"))
    if seen_on["u-open"] != ts or seen_on["u-err"] != old or seen_on["u-closed"] != old:
        bad.append(f"안 보인 공고 확인: 원문이 열려 있는 공고만 본 날을 오늘로(7일 규칙에 안 닫히게) — {seen_on['u-open']}, {seen_on['u-err']}, {seen_on['u-closed']}")
    if (tried, closed) != (4, 2):
        bad.append(f"안 보인 공고 확인: 시도·마감 수 {tried, closed} (기대 4, 2)")
    if got["u-closed"][0] != "closed" or not got["u-closed"][1].startswith("마감됨") or got["u-past"][0] != "closed":
        bad.append(f"안 보인 공고 확인: 원문이 마감·마감일 지남인데 안 닫힘 {got['u-closed'][:2]} {got['u-past'][:2]}")
    if got["u-open"] != ("open", got["u-open"][1], ts, "2026-11-15") or "열려 있음" not in got["u-open"][1]:
        bad.append(f"안 보인 공고 확인: 열려 있는 공고 처리 {got['u-open']}")
    if got["u-err"][0] != "open" or got["u-err"][2]:
        bad.append(f"안 보인 공고 확인: 원문을 못 읽었는데 닫거나 확인한 것으로 적음 {got['u-err']}")
    if any(got[k][0] != "open" for k in ("u-seen", "u-search", "u-today")) or first != {"1", "2", "3", "4"} or any(c[1] for c in calls):   # 사람인 검색(search=True)으로 넘어가면 안 된다
        bad.append("안 보인 공고 확인: 오늘 본 공고·검색 링크·오늘 확인한 공고를 건드림")
    if again[0] != 0:
        bad.append(f"안 보인 공고 확인: 같은 날 다시 돌렸더니 {again[0]}건 시도(기대 0 — 실패한 것도 하루 1번)")
    if dead_calls != 3:
        bad.append(f"안 보인 공고 확인: 연달아 실패인데 {dead_calls}번 시도(기대 3)")
    if capped != 1:
        bad.append(f"안 보인 공고 확인: 한도 1인데 {capped}번 시도")
    OPEN = [("https://www.saramin.co.kr/zf_user/jobs/relay/view?view_type=list&rec_idx=9", True), ("https://www.jobkorea.co.kr/Recruit/GI_Read/123?stext=환경", True),
            ("https://www.saramin.co.kr/zf_user/search?searchword=x", False), ("https://www.wanted.co.kr/wd/1", False), ("", False), ("file:///x.html", False)]
    bad += [f"바로 열 수 있는 링크 판정: {u} → {vj.openable(u)} (기대 {w})" for u, w in OPEN if vj.openable(u) != w]
    return bad


def check_export(tmp, env):
    """연기 시험: 수집이 만든 DB 로 export_site.main() 을 끝까지 돌린다(진짜 jobs.json 이 아니라 임시 파일로).
    2027-01-01: 줄 하나가 주석에 먹혀 main() 이 KeyError 로 죽었는데, 시험은 drop_reason 같은 함수만 불러서 PASS 였다.
    마감·마감일 지남·계약직·교대근무 행을 넣어 '빼는 길'과 '지난 공고 보관(archive)' 길도 지나가게 한다."""
    db, out = tmp / "data" / "radar.db", tmp / "jobs_export.json"
    con = sqlite3.connect(db); con.row_factory = sqlite3.Row
    base = con.execute("select * from jobs where title=?", ("공정안전(PSM) 담당 경력사원",)).fetchone()
    if not base:
        con.close(); return ["내보내기 시험: 기준 공고(공정안전 PSM)가 DB 에 없음"]
    base = dict(base)
    extra = {"_c": dict(status="closed", title="공정안전(PSM) 담당 경력사원 (닫힘)"), "_d": dict(deadline="2026-10-01", title="공정안전(PSM) 담당 경력사원 (기한 지남)"),
             "_k": dict(emp_type="계약직", title="공정안전(PSM) 담당 경력사원 (2차)"), "_s": dict(duty_flag="교대근무", title="공정안전(PSM) 담당 경력사원 (3차)"),
             "_p": dict(title="상시 인재등록 Pool(공정안전)"), "_q": dict(title="경력사원 상시채용 (공정안전)")}   # 제목은 멀쩡하게 — 고용형태·일하는 형태 규칙 하나로만 빠지도록
    for suf, over in extra.items():
        row = dict(base, id=base["id"] + suf, link=(base["link"] or "") + suf, **over)
        con.execute(f"insert into jobs ({','.join(row)}) values ({','.join('?' * len(row))})", list(row.values()))
    con.commit(); con.close()
    code = "import sys; sys.path.insert(0, sys.argv[1]); import export_site as ex; from pathlib import Path; ex.main(Path(sys.argv[2]))"
    r = subprocess.run([sys.executable, "-c", code, str(ROOT / "도구"), str(out)], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not out.exists():
        return ["내보내기(export_site.main) 실행 오류: " + (r.stderr.strip().splitlines() or ["(오류 글 없음)"])[-1]]
    try:
        d = json.loads(out.read_text(encoding="utf-8"))
        jobs, meta = d["jobs"], d["meta"]
    except (ValueError, KeyError) as e:
        return [f"내보내기 결과를 못 읽음: {e!r}"]
    bad, titles = [], {j.get("title") for j in jobs}
    if titles != MUST_KEEP:
        bad.append(f"내보내기 공고 목록이 다름: 빠짐 {sorted(MUST_KEEP - titles)} · 더 들어옴 {sorted(titles - MUST_KEEP)}")
    ids = {j.get("id") for j in jobs} | {a for j in jobs for a in j.get("aliases", [])}   # 합쳐져 들어온 것도 잡는다
    for suf, what in (("_k", "계약직"), ("_s", "교대근무"), ("_p", "상시 인재풀"), ("_q", "상시 채용"), ("_c", "닫힌 공고"), ("_d", "마감일 지난 공고")):
        if base["id"] + suf in ids:
            bad.append(f"내보내기에 빠져야 할 공고가 들어옴: {what}")
    need = {"id", "sec", "status", "co_tier", "company", "title", "track", "size", "deadline", "link", "fit", "verify", "firstSeen", "lastSeen"}
    for j in jobs:
        if need - set(j) or not j.get("sec"):
            bad.append(f"내보내기 공고에 빠진 칸: {j.get('title')} {sorted(need - set(j))}"); break
    arch = {a.get("id") for a in meta.get("archive", [])}
    if arch != {base["id"] + "_c", base["id"] + "_d"}:
        bad.append(f"내보내기 지난 공고 보관(archive)이 다름: {sorted(arch)}")
    if meta.get("runDate") != "2026-10-04" or meta.get("counts", {}).get("안전") != 7 or not meta.get("recCount"):
        bad.append(f"내보내기 요약(meta)이 다름: runDate {meta.get('runDate')} · counts {meta.get('counts')} · recCount {meta.get('recCount')}")
    return bad


# 2027-01-02 지난 공고 백테스트(자소설닷컴 2023~2026 대기업 공고)에서 실제로 놓치고 있던 것: (회사, '공고 제목 | 직무', 구분, 보여야 하나)
BUNDLE_CASES = [
    ("포스코", "2026년 하반기 신입사원/연구원 채용 | 안전·보건·환경", "신입", True),            # 공고 제목의 '연구원'
    ("DL케미칼", "2024년 상반기 경력사원/연구원 대규모 채용 | HSE기획", "경력", True),
    ("LS MnM", "수시채용 [영업, 생산엔지니어, 안전관리] | 환경관리(화학물질)", "경력", True),     # '영업'
    ("현대자동차", "3월 신입·인턴 채용 | 안전환경_안전관리(울산공장)", "신입", True),             # '인턴'
    ("삼성전기", "2024년 상반기 3급 신입사원 채용 | 안전환경직", "신입", True),                   # '환경직'
    ("삼양그룹", "2023년 6월 신입사원 채용 | [식품/삼양사] 환경관리", "신입", True),              # 자소설닷컴 '대기업' 표기(우리 목록에 없는 회사)
    ("한화에어로스페이스", "2024년 하반기 대규모 신입사원 채용 | 경영지원_안전/환경/보건", "인턴", True),   # 신입 채용의 전환형 인턴
    ("LG화학", "2023년 대학생 Internship 채용 | 생명과학_환경안전", "인턴", False),               # 인턴만 뽑는 공고
    ("동국제강", "2026년 신입&경력 공개채용 | 안전보건 지원", "계약직", False),
    ("현대자동차", "연구개발본부 상반기 경력사원 채용 | 차량개발_충돌안전 성능 개발", "경력", False),
    ("현대자동차", "3월 신입·인턴 채용 | 생산/제조_고객안전", "신입", False),
    # 2020~2022년 구간에서 더 찾은 것
    ("현대자동차", "9월 신입 채용 | 디자인/전략지원_환경관리 (울산공장)", "신입", True),          # 소속 이름 '디자인'
    ("현대자동차", "안전관리 경력 채용 | [R&D] 안전관리", "경력", True),
    ("대우조선해양", "2022년 하반기 사무기술직 신입/경력 공채 | 보건안전(HSE)", "신입/경력", True),   # '사무기술직'은 기술직이 아님
    ("애경케미칼", "경력직 및 계약직 모집 | 환경관리(통합환경/대기총량 관리 등)", "경력", True),
    ("GS파워", "2023년 신입/경력사원 공개채용 | 기술직(대졸)_안전/보건", "경력", False),
    ("코오롱베니트", "경력사원 08월 정기공채 | 보안전문가_개인정보", "경력", False),
]


def check_routes():
    """경로끼리 맞대 보기(도구/route_check.py): 같은 공고를 본 경로를 합쳐 세고, 저장 때 본 수집처를 모두 적는다."""
    bad = []
    sys.path.insert(0, str(ROOT / "도구"))
    import route_check as rc
    import datetime as dt
    srcs = [{"name": "사람인 모음", "type": "api", "adapter": "aggregators:사람인", "url": "https://www.saramin.co.kr/x"},
            {"name": "S-OIL", "type": "company", "url": "https://www.saramin.co.kr/zf_user/company-info/view-inner-recruit?csn=1", "company": "S-OIL"},
            {"name": "자소설", "type": "api", "adapter": "aggregators:자소설닷컴", "url": "https://jasoseol.com/"},
            {"name": "LG 채용 (API)", "type": "api", "adapter": "lg", "url": "https://careers.lg.com", "company": "LG"},
            {"name": "세아 (recruiter)", "type": "api", "adapter": "recruiter", "tenant": "seahsteel", "url": "https://seahsteel.recruiter.co.kr", "company": "세아제강"}]
    if [rc.route_of(x) for x in srcs] != ["검색", "검색", "자소설", "공식", "공식"]:
        bad.append(f"경로 분류: {[rc.route_of(x) for x in srcs]}")
    rows = [{"company": "세아제강", "title": "안전보건 관리자 채용", "source": "사람인 모음", "seen_by": ""},
            {"company": "(주)세아제강", "title": "[세아제강] 안전보건 관리자 채용", "source": "세아 (recruiter)", "seen_by": ""},   # 같은 공고, 다른 경로 → 둘 다
            {"company": "LG화학", "title": "환경안전 경력 채용", "source": "사람인 모음", "seen_by": ""},                            # 공식 수집처 있는 회사인데 검색에만
            {"company": "미원상사", "title": "환경안전 담당", "source": "자소설", "seen_by": ""},                                    # 자소설에만
            {"company": "한일시멘트", "title": "안전관리자", "source": "자소설", "seen_by": "자소설|사람인 모음"},                    # seen_by 로 둘 다
            {"company": "동네회사", "title": "안전관리자", "source": "사람인 모음", "seen_by": ""}]
    s = rc.summarize(rows, srcs)
    want = {"total": 5, "both": 2, "onlyOfficial": 1, "onlySearch": 2, "officialLeak": 1}
    got = {k: s[k] for k in want}
    if got != want:
        bad.append(f"경로 맞대기 집계: {got} (기대 {want})")
    if "공식 수집기가 놓친 듯 1" not in rc.line(s) or rc.line({}) != "":
        bad.append(f"경로 맞대기 한 줄: {rc.line(s)!r}")
    # 제목이 달라도 같은 회사·같은 마감일·직무 낱말이 겹치면 한 채용 건으로(경로마다 제목이 다른 회사)
    rows2 = [{"company": "여주에너지서비스(주)", "title": "2027년 안전보건직무 경력구성원 영입", "source": "사람인 모음", "seen_by": "", "deadline": "2027-01-15"},
             {"company": "여주에너지서비스", "title": "경력/신입사원 채용 | 안전/보건관리", "source": "자소설", "seen_by": "", "deadline": "2027-01-15"},
             {"company": "여주에너지서비스", "title": "환경관리 담당", "source": "자소설", "seen_by": "", "deadline": "2027-01-15"},       # 직무 낱말 안 겹침 → 따로
             {"company": "여주에너지서비스", "title": "안전관리자", "source": "자소설", "seen_by": "", "deadline": "상시"}]               # 날짜 아님 → 따로
    s2 = rc.summarize(rows2, srcs)
    if (s2["total"], s2["both"], s2["onlyOfficial"]) != (3, 1, 2):
        bad.append(f"느슨한 묶기: {s2}")
    # 같은 회사·같은 마감일이어도 근무지가 다르거나 직무 낱말이 서로 어긋나면 다른 자리
    L = lambda t: {"company": "가", "title": t, "deadline": "2027-01-10", "tok": rc._tok(t)}
    got = [rc.same_posting_loose(L(x), L(y)) for x, y in (("청주공장 Project 안전 담당", "용인 Project 안전 담당"), ("HSE팀 보건관리자 모집", "부산공장 HSE팀(안전,환경) 모집"),
                                                           ("물류센터 안전관리자(오산/양산) 경력 채용", "물류센터 안전관리자(오산)"), ("안전보건/소방/환경관리자 채용", "세아제강 환경 채용"))]
    if got != [False, False, True, True]:
        bad.append(f"느슨한 묶기(다른 자리 구분): {got}")
    # 공식 수집기가 실제로 돌려준 회사 이름이 있으면 그것으로만 '공식 수집처 있음'을 판단(그룹 이름 어림 금지)
    seen = {"LG 채용 (API)": {"LG화학", "LG전자"}, "__company__": {"LG"}}
    names = rc.official_names(srcs)
    got = [rc.has_official(c, names, lambda c: "엘지" if c.startswith("LG") else "", seen) for c in ("LG화학", "LG생활건강", "세아제강", "동네회사")]
    if got != [True, False, True, False]:
        bad.append(f"공식 수집처 판단: {got}")
    # 연속 실패·새 공식 사이트
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE runs(run_at TEXT, health TEXT)")
    con.execute("CREATE TABLE jobs(company TEXT, snippet TEXT, first_seen TEXT, size_rank INTEGER DEFAULT 1)")
    H = lambda lg, sa: json.dumps([{"name": "LG 채용 (API)", "ok": lg, "error": "" if lg else "HTTP 500"}, {"name": "사람인 모음", "ok": sa, "error": ""}])
    for i, (lg, sa) in enumerate([(True, False), (False, False), (False, False), (False, False)]):   # 오래된 것부터
        con.execute("INSERT INTO runs VALUES(?,?)", (f"2026-10-0{i + 1}", H(lg, sa)))
    f = rc.failing(con, srcs)
    if [x[:2] for x in f] != [["LG 채용 (API)", 3]]:
        bad.append(f"연속 실패: {f}")
    con.execute("INSERT INTO jobs VALUES('GS칼텍스','… · 원 채용페이지:https://recruit2026-gscaltex.com/apply','2026-10-03',1)")
    con.execute("INSERT INTO jobs VALUES('세아제강','… · 원 채용페이지:https://seahsteel.recruiter.co.kr/career/jobs/1','2026-10-03',1)")
    con.execute("INSERT INTO jobs VALUES('아무개','… · 원 채용페이지:https://www.saramin.co.kr/x','2026-10-03',1)")
    con.execute("INSERT INTO jobs VALUES('작은회사','… · 원 채용페이지:https://small.example.kr/x','2026-10-03',5)")
    nh = rc.new_hosts(con, srcs, "2026-10-01")
    if nh != [["GS칼텍스", "recruit2026-gscaltex.com"]]:
        bad.append(f"새 공식 사이트: {nh}")
    con.close()
    if rc.extra_lines({"failing": f, "newHosts": nh}) == [] or rc.extra_lines({}) != []:
        bad.append("요약 덧붙는 줄")
    # Workday 목록: 원문 주소는 사이트 주소 + externalPath
    from 수집처 import workday
    wd = workday.parse({"total": 1, "jobPostings": [{"title": "삼양사 울산공장 환경안전 담당", "externalPath": "/job/Ulsan/x_R1", "locationsText": "Ulsan Plant", "postedOn": "Posted Today"}]},
                       "https://samyang.wd3.myworkdayjobs.com/Samyang", "삼양그룹")
    if [(x["href"], x["company"]) for x in wd] != [("https://samyang.wd3.myworkdayjobs.com/Samyang/job/Ulsan/x_R1", "삼양그룹")]:
        bad.append(f"workday 목록: {wd}")
    # applyin 목록: 접수 끝난 공고는 빼고, 접수기간이 block 에 들어가 마감일로 읽힌다
    from 수집처 import applyin
    ap = applyin.parse({"data": [{"id": 1, "title": "[경력] 울산공장 '환경안전' 담당 모집", "start": "2026-10-01 00:00:00", "end": "2026-10-20 23:59:59", "categories": [{"text": "경력"}]},
                                 {"id": 2, "title": "지난 공고", "start": "2026-09-01 00:00:00", "end": "2026-09-10 23:59:59", "categories": []}]},
                       "aekyungchemical", "애경케미칼", dt.datetime(2026, 10, 4))
    if [x["href"] for x in ap] != ["https://aekyungchemical.applyin.co.kr/jobs/1"] or "~ 2026.10.20" not in ap[0]["block"]:
        bad.append(f"applyin 목록: {ap}")
    # 화면 읽기(포털)의 마감일은 그 공고 글자에서 먼저 — 옆 공고의 '상시채용'에 끌리지 않는다
    import importlib as _il
    _jr = _il.import_module("채용레이더")
    _t = dt.date(2026, 12, 30)
    own = "[한솔제지] 천안공장 안전관리자(경력) 채용 경력 5년 이상 | 정규직 | 2026.12.23 ~ 2027.01.05 23:59 | D-3"
    d = _jr.parse_deadline(own, _t) or _jr.parse_deadline(own + " [한솔케미칼] 경력사원 상시채용(인재Pool)", _t)
    if d != "2027-01-05" or _jr.normalize_title(own) != "천안공장 안전관리자(경력) 채용":
        bad.append(f"포털 마감일·제목 꼬리표: {d} / {_jr.normalize_title(own)}")
    # 저장: 같은 공고를 두 수집처가 보면 seen_by 에 둘 다 남는다
    import importlib
    jr = importlib.import_module("채용레이더")
    tmp = Path(tempfile.mkdtemp(prefix="jobradar_routes_"))
    old = jr.DB_PATH
    try:
        jr.DB_PATH = tmp / "radar.db"
        con = jr.db_open()
        base = {"company": "세아제강", "title": "안전보건 관리자 채용", "track": "경력", "exp": "", "posted": "", "deadline": "", "link": "",
                "snippet": "", "size_rank": 1, "size": "대기업", "rel_score": 0.9, "tier": "A"}
        jr.merge(con, [dict(base, source="사람인 모음"), dict(base, source="세아 (recruiter)")], dt.date(2026, 10, 4))
        jr.merge(con, [dict(base, source="자소설")], dt.date(2026, 10, 5))
        got = con.execute("select seen_by from jobs").fetchall()
        con.close()
        if got != [("사람인 모음|세아 (recruiter)|자소설",)]:
            bad.append(f"seen_by 저장: {got}")
    finally:
        jr.DB_PATH = old
    return bad


def check_bundle():
    import datetime
    sys.path.insert(0, str(ROOT / "도구")); sys.path.insert(0, str(ROOT / "수집처"))
    import backtest_past as bt
    import aggregators as ag
    bad = [] if ag.EHS_RE.search("중대재해 예방 기획") else ["자소설 그물: '중대재해 예방 기획'이 안 걸림"]
    for co, title, div, want in BUNDLE_CASES:
        it = {"company": co, "title": title, "href": "https://jasoseol.com/recruit/1", "block": f"2026-03-02 10:00 ~ 2026-03-16 17:00 · {div} · 기업형태:대기업"}
        got = bt.verdict(it, datetime.date(2026, 3, 3))
        if (got == "보임") != want:
            bad.append(f"묶음 공고: {co} {title} [{div}] → {got}")
    return bad


def main():
    bad_co = check_routes() + check_bundle() + check_notify() + check_company() + check_exp() + check_duty() + check_posting() + check_parsing() + check_merge() + check_sections() + check_tiers() + check_dups() + check_api_field() + check_aggregator_block() + check_breaker() + check_big_recall() + check_pipe() + check_contract() + check_region() + check_prime() + check_forms() + check_unseen()
    for b in bad_co: print("  ✗ 회사명 판정:", b)
    tmp = Path(tempfile.mkdtemp(prefix="jobradar_test_"))
    src = [
        {"name": "테스트 S-OIL", "type": "company", "url": (FX / "company.html").as_uri(), "company": "S-OIL"},
        {"name": "테스트 SK 포털", "type": "portal", "url": (FX / "portal.html").as_uri(), "company": "SK"},
        {"name": "테스트 검색", "type": "search", "url": (FX / "search.html").as_uri()},
    ]
    sp = tmp / "sources_test.json"
    sp.write_text(json.dumps(src, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, JOBRADAR_DATA=str(tmp / "data"), PYTHONIOENCODING="utf-8",
               JOBRADAR_TODAY="2026-10-04")  # fixtures 를 만든 날. 고정하지 않으면 마감일이 지나 테스트가 깨지고 수집 전체가 멈춘다(2026-10-15~12-19 실제 사고)
    r = subprocess.run([sys.executable, str(ROOT / "채용레이더.py"), "--sources", str(sp), "--no-notify"],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-2000:]); print("FAIL: 수집기 실행 오류"); sys.exit(1)
    con = sqlite3.connect(tmp / "data" / "radar.db")
    got = {t for (t,) in con.execute("select title from jobs where status='open'")}
    con.close()
    miss = sorted(t for t in MUST_KEEP if t not in got)
    wrong = sorted(t for t in MUST_DROP if t in got)
    print(f"수집된 공고 {len(got)}건")
    for t in miss: print("  ✗ 들어와야 하는데 빠짐:", t)
    for t in wrong: print("  ✗ 빠져야 하는데 들어옴:", t)
    bad_ex = check_export(tmp, env)
    for b in bad_ex: print("  ✗", b)
    shutil.rmtree(tmp, ignore_errors=True)
    if miss or wrong or bad_co or bad_ex:
        print("FAIL"); sys.exit(1)
    print("PASS: 회귀 테스트 통과")


if __name__ == "__main__":
    main()
