# -*- coding: utf-8 -*-
"""텔레그램 알림 (2026-12-19). 바빠서 사이트를 안 열어도 좋은 공고가 찾아오게 한다.
  python 도구/notify_telegram.py jobs    # 수집 뒤: 새 추천 공고(하루 1번, 최대 3건 표시) + 일요일 요약
  python 도구/notify_telegram.py status  # 실행 끝: 고장·복구 알림 (환경변수 RUN_RESULT 등)
  python 도구/notify_telegram.py test    # 연결 확인
  python 도구/notify_telegram.py sample  # 지금 게시된 자료로 예시 1통 (보낸 기록을 남기지 않음)
  --dry : 보내지 않고 화면에만 출력 (공개 저장소 로그에 공고가 남지 않게 클라우드에서는 쓰지 않는다)
비밀값 TELEGRAM_BOT_TOKEN · TELEGRAM_CHAT_ID 가 없으면 아무것도 하지 않는다. 보낸 공고는 radar.db 의 notified 표에 적어 다시 보내지 않는다."""
import datetime as dt
import html
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://ehs-careers.github.io/?p=env"  # 열쇠(#k=)는 메신저로 보내지 않는다
REC_URL = SITE + "&v=rec"                       # 사이트의 '🎯 추천' 화면 (텔레그램과 같은 목록·같은 순서)
job_url = lambda j: f"{SITE}&j={urllib.parse.quote(str(j['id']), safe='')}"        # 사이트에서 그 공고를 바로 연다
KST = dt.timezone(dt.timedelta(hours=9))
SHOW, MORE = 3, 7
PROCESS = re.compile(r"PSM|공정\s*안전|화학물질|화관법", re.I)  # 안전 분야로만 분류돼도 관심 직무
AGENCY = re.compile(r"서치|써치|헤드헌|파트너스|스카우트|커리어|에이치알|\bHR\b|피플|맨파워|퍼솔|아데코|헌터|리크루트", re.I)
e = lambda s: html.escape(str(s or ""), quote=True)


def send(text, silent=False, dry=False):
    if dry:
        print(text + "\n" + "-" * 30)
        return True
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("텔레그램 비밀값 없음 → 알림 건너뜀")
        return False
    body = json.dumps({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True,
                       "disable_notification": silent}).encode("utf-8")
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return bool(json.load(r).get("ok"))
    except urllib.error.HTTPError as x:
        print("텔레그램 전송 실패: HTTP", x.code)
    except Exception as x:  # 주소(토큰 포함)가 로그에 찍히지 않게 종류만
        print("텔레그램 전송 실패:", type(x).__name__)
    return False


def days_left(j, t):
    try:
        return (dt.date.fromisoformat(j.get("deadline") or "") - t).days
    except ValueError:
        return None


# 사용자 결정(2026-12-26): 추천(사이트 첫 화면·텔레그램)은 충청권 이상(수도권·강원·충청)만, 그 아래 지방은 초대기업만.
# 목록 탭에는 지역과 무관하게 다 남는다.
SOUTH = re.compile(r"부산|대구|울산|광주|전북|전남|전라|경북|경남|경상|제주|여수|광양|순천|목포|군산|익산|전주|포항|구미|경주|창원|거제|통영|진주|김해|양산|사천|"
                   r"Busan|Daegu|Ulsan|Gwangju|Yeosu|Gwangyang|Gunsan|Pohang|Gumi|Changwon|Geoje|Jeju", re.I)
NORTH = re.compile(r"서울|경기|인천|강원|대전|세종|충북|충남|충청|천안|아산|청주|충주|당진|서산|평택|화성|용인|이천|수원|Seoul|Gyeonggi|Incheon|Cheonan|Asan|Pyeongtaek", re.I)
# 초대기업: 공정위 대기업집단 1~10위(농협 제외) + S-OIL, 그리고 이름난 글로벌 화학·반도체 기업
TOP_GROUP = {"삼성", "SK", "에스케이", "현대자동차", "현대차", "LG", "엘지", "한화", "롯데", "포스코", "HD현대", "GS", "지에스", "에쓰-오일", "S-OIL"}
TOP_NAME = re.compile(r"삼성|^SK|에스케이|현대자동차|기아|^LG|엘지|한화|롯데|포스코|POSCO|HD현대|현대오일뱅크|GS칼텍스|S-?OIL|에쓰-?오일|"
                      r"바스프|BASF|^다우(?:케미칼|코리아)?$|\bDow\b|ASML|머크|Merck|에어리퀴드|Air\s*Liquide|린데|Linde", re.I)


def region(j):
    """'north'(충청권 이상) · 'south'(그 아래 지방) · ''(모름). 근무지가 비면 제목에서 찾는다. 둘 다 걸리면 근무지 앞쪽 기준"""
    loc = (j.get("location") or "").strip()
    for text in (loc, j.get("title") or ""):
        s, n = SOUTH.search(text), NORTH.search(text)
        if s or n:
            if s and n:
                return "north" if n.start() < s.start() else "south"
            return "south" if s else "north"
    return ""


def okurl(u):
    """텔레그램 링크는 http(s)만 — 다른 형식이 섞이면 텔레그램이 메시지 전체를 거절한다"""
    return bool(u) and bool(re.match(r"https?://", u))


def big_name(j):
    """사이트 '주요 대기업' 묶음 기준 — 메인 판정(prime)과 같은 이름표: 주력사 또는 상위 그룹(BRAND·BIG_GROUP) 계열"""
    co = j.get("company") or ""
    return bool(flagship(co) or BRAND.search(co) or (j.get("group") or "") in BIG_GROUP)


def top_company(j):
    return (j.get("group") or "") in TOP_GROUP or bool(j.get("co_tier") == "대기업" and TOP_NAME.search(j.get("company") or ""))


# 사용자 결정(2026-12-26): 메인(목록 기본 화면·추천·텔레그램)은 '진짜 대기업'만. 나머지는 사이트 설정 '나머지 공고도 보기'로.
# 진짜 대기업 = 대기업(협력사 의심·헤드헌팅 아님) 중 ① 대기업집단 대표 이름을 단 회사(롯데웰푸드·한화오션) ② 큰 그룹 계열사는 평균연봉 7,000만↑
#   ③ 그룹 밖은 평균연봉 8,000만↑·사원 1,000명↑ ④ 이름난 글로벌 화학·반도체·소재 기업(우량 중견으로 분류돼도)
# 그리고 충청권 이상이거나 초대기업, 현장직·생산직·운전원이 아닌 것. '현대'는 범현대 실제 계열사 이름만(현대성우 같은 남의 회사 제외).
# 2026-12-26 사용자 "세아제강 이런 데가 대기업이야?" → 이름만으로 통과는 재계 상위 그룹(+정유·고연봉 화학 핵심사)만.
#   중위 그룹(세아·동원·KCC·코오롱 등)은 평균연봉 8,000만↑이 확인될 때만. 상위 그룹이라도 연봉이 6,000만 아래로 확인되면 뺀다(신세계푸드 등).
BRAND = re.compile(r"^(?:\(주\)|㈜|주식회사)?\s*(?:삼성|SK(?![A-Za-z])|에스케이|현대(?:자동차|모비스|제철|로템|글로비스|위아|트랜시스|케피코|건설|엔지니어링|오일뱅크|엘리베이터|백화점|홈쇼핑|리바트|중공업|미포|삼호|일렉트릭)|기아|LG(?![A-Za-z])|엘지|롯데|포스코|POSCO|한화|HD현대|GS(?![A-Za-z])|지에스|신세계|이마트|CJ(?![A-Za-z])|씨제이|"
                   r"LS(?![A-Za-z])|엘에스|두산|DL(?![A-Za-z])|디엘|S-?OIL|에쓰-?오일|금호석유|고려아연)", re.I)
MID_BRAND = re.compile(r"^(?:\(주\)|㈜|주식회사)?\s*(?:LX(?![A-Za-z])|효성|코오롱|OCI(?![A-Za-z])|오씨아이|KCC(?![A-Za-z])|영풍|세아|동원|한국타이어|셀트리온|아모레|한솔|태광|유진)", re.I)
# 2026-12-26 사용자 "자회사도 대기업 아니지 않나?" → 그룹 이름을 달아도 주력사(아래 목록)이거나 연봉 7천↑·사원 1천명↑인 곳만. 작은 자회사(포스코와이드·SK에어플러스·현대스틸산업 등)는 뺀다.
FLAGSHIP = re.compile(r"^(?:삼성(?:전자|SDI|바이오로직스|디스플레이|전기|물산|중공업|E&A|엔지니어링)|SK(?:하이닉스|이노베이션|에너지|온|케미칼|실트론|지오센트릭|엔무브|텔레콤|스페셜티)|"
                      r"현대자동차|기아|현대(?:모비스|제철|로템|오일뱅크|건설|엘리베이터|글로비스|위아)|HD현대(?:오일뱅크|중공업|일렉트릭|미포|삼호|건설기계)?|HD한국조선해양|"
                      r"LG(?:화학|에너지솔루션|전자|디스플레이|이노텍|유플러스)|롯데(?:케미칼|정밀화학|에너지머티리얼즈)|한화(?:오션|에어로스페이스|솔루션|토탈에너지스|시스템)|"
                      r"포스코(?:퓨처엠|인터내셔널|이앤씨)?|POSCO|GS(?:칼텍스|건설|EPS)|지에스칼텍스|두산(?:에너빌리티|밥캣)?|S-?OIL|에쓰-?오일|금호석유(?:화학)?|고려아연|"
                      r"LS(?:전선|일렉트릭|엠앤엠|MnM)|엘에스(?:전선|일렉트릭|엠앤엠)|CJ제일제당|DL(?:케미칼|이앤씨)|여천NCC|이마트|신세계)$", re.I)
def flagship(co):
    return bool(FLAGSHIP.match(re.sub(r"\(주\)|㈜|주식회사|\s", "", co or "")))
BIG_GROUP = {"삼성", "SK", "현대자동차", "LG", "롯데", "포스코", "한화", "HD현대", "GS", "신세계", "CJ", "LS", "두산", "DL", "에쓰-오일", "S-OIL", "금호석유화학", "고려아연"}
MID_GROUP = {"효성", "코오롱", "오씨아이", "OCI", "KCC", "영풍", "세아", "한국앤컴퍼니그룹(舊 한국타이어)", "LX", "셀트리온", "동원", "아모레퍼시픽", "한솔", "태광", "유진"}
GLOBAL = re.compile(r"바스프|BASF|^다우(?:케미칼|코리아)?$|\bDow\b|ASML|머크|Merck|버슘|Versum|에어리퀴드|Air\s*Liquide|린데|Linde|Applied\s*Material|어플라이드|"
                    r"하니웰|Honeywell|램리서치|Lam\s*Research|KLA|도쿄일렉트론|Tokyo\s*Electron|듀폰|DuPont|3M|지멘스|Siemens|보쉬|Bosch|에드워드|Edwards|인테그리스|Entegris", re.I)
LOW_JOB = re.compile(r"현장직|생산직|운전원|기능직|오퍼레이터|Operator", re.I)
AGENCY_CO = re.compile(r"서치|써치|헤드헌|파트너스|스카우트|커리어|에이치알|\bHR\b|피플|맨파워|퍼솔|아데코|헌터|리크루트", re.I)


def prime(j):
    co = j.get("company") or ""
    if j.get("sub") or "헤드헌팅" in (j.get("size") or "") or AGENCY_CO.search(co) or LOW_JOB.search(j.get("title") or ""):
        return False
    if re.search(r"[(\[]\s*[^)\]]{0,20}(?:관계사|협력사|자회사|파트너사|도급사|하청)\s*[)\]]", (j.get("title") or "") + " " + (j.get("snippet") or "")[:80] + " " + (j.get("company_full") or "")):
        return False   # '[세종전선(LS전선 관계사)]' 처럼 제목이 스스로 본사가 아니라고 밝힌 공고
    sal, emp = j.get("avg_salary") or 0, j.get("employees") or 0
    if GLOBAL.search(co) and j.get("co_tier") in ("대기업", "우량 중견"):
        q = True
    elif j.get("co_tier") != "대기업":
        q = False
    else:
        g = j.get("group") or ""
        if flagship(co):
            q = not (0 < sal < 6000)
        elif BRAND.search(co) or g in BIG_GROUP:
            q = sal >= 7000 and emp >= 1000   # 주력사가 아니면 큰 계열사만(작은 자회사 제외)
        elif MID_BRAND.search(co) or g in MID_GROUP:
            q = sal >= 8000 and (emp == 0 or emp >= 1000)
        else:
            q = sal >= 8000 and emp >= 1000
    return q and (region(j) != "south" or top_company(j))


def good(j, t):
    n = days_left(j, t)
    return (j["status"] == "open" and ("환경" in j["sec"] or PROCESS.search(j["title"])) and j["co_tier"] in ("대기업", "우량 중견")
            and j["fit"] == "상" and j["duty"] != "의심" and (n is None or n >= 0)
            and prime(j))


def order(j, t):
    """내일 이후 마감 > 오늘 마감(2026-12-20: 내일 마감 삼성SDI 가 뒤로 밀려 안 보였음), 경력 > 신입 전용, 직접 올린 공고 > 헤드헌팅, 대기업 > 우량 중견, 마감 가까운 순(상시·인재풀은 뒤)"""
    n = days_left(j, t)
    return (n == 0, j.get("track") == "신입", bool(AGENCY.search(j["company"])), j["co_tier"] != "대기업", 999 if n is None else n)


def place(v):
    """'경기 용인시, 고양시, 안산시…' → '경기 용인시 외 2곳', 긴 주소는 앞 세 마디만"""
    xs = [x.strip() for x in re.sub(r"\([^)]*\)?", "", v or "").split(",") if x.strip()]
    return " ".join(xs[0].split()[:3]) + (f" 외 {len(xs) - 1}곳" if len(xs) > 1 else "") if xs else ""


def edu(v):
    v = v or ""
    for pat, name in ((r"무관", "학력무관"), (r"고교|고졸", "고졸↑"), (r"2,3년|초대졸|전문", "초대졸↑"), (r"대졸|4년|대학교|학사", "대졸↑"), (r"석사", "석사↑")):
        if re.search(pat, v):
            return name
    return ""


def emp(v):
    """'정규직 우대사항 3건 우대사항' → '정규직' (원문에서 딸려 온 글자 제거)"""
    return "/".join(dict.fromkeys(re.findall(r"정규직|계약직|인턴|파견직", v or "")))


def due(j, t, full=True):
    n = days_left(j, t)
    if n is None:
        return "상시·마감일 없음" if full else "상시"
    d = "오늘 마감" if n == 0 else f"D-{n}"
    if not full:
        return d
    x = dt.date.fromisoformat(j["deadline"])
    tm = j.get("deadline_time") or ""
    year = f"{x.year}/" if x.year != t.year else ""
    return f"{year}{x.month}/{x.day}({'월화수목금토일'[x.weekday()]}){' ' + tm if tm and tm != '23:59' else ''} · {d}"


def name(j):
    """원문의 정식 회사명이 있으면 그것을(모음 검색은 'LS전선'인데 실제는 세종전선 같은 경우)"""
    return re.sub(r"\(주\)|㈜|주식회사|\(유\)", "", j.get("company_full") or j["company"]).strip()


def duty(j):
    """담당업무 근거 문장. 제목 반복·해시태그·양식 글자는 정보가 없어 뺀다"""
    v = re.sub(r"\s+", " ", j.get("duty_evidence") or "").strip(" ㆍ·•-*○■▶")
    flat = lambda x: re.sub(r"[^0-9A-Za-z가-힣]", "", x)
    if len(v) < 15 or v.startswith(("#", "모집요강")) or flat(v) in flat(j["title"]) or flat(j["title"]) in flat(v) or re.search(r"채용|모집", v):
        return ""
    return v if len(v) <= 90 else v[:88].rstrip() + "…"


def line(i, j, t):
    """공고 한 건: 값이 있는 항목만 한 줄씩"""
    kind = f"{j['group']} 계열" if j.get("group") else j["co_tier"] if "헤드헌팅" not in (j.get("size") or "") and not AGENCY.search(j["company"]) else "헤드헌팅"
    firm = " · ".join(x for x in (f"평균연봉 {j['avg_salary']:,}만(추정)" if j.get("avg_salary") else "", f"사원 {j['employees']:,}명" if j.get("employees") else "") if x)
    cond = " · ".join(x for x in (j.get("exp") if j.get("exp") != "확인 불가" else "", edu(j.get("edu")), emp(j.get("emp_type"))) if x)
    title = f'<a href="{e(j["link"])}">{e(j["title"])}</a>' if okurl(j.get("link")) else e(j["title"])
    rows = [f"<b>{i}. {e(name(j))}</b> ({e(kind)})", title, "🗓 " + e(due(j, t))]
    for icon, v in (("📍", place(j.get("location"))), ("💼", cond), ("🏢", "" if kind == "헤드헌팅" else firm), ("📝", duty(j))):
        if v:
            rows.append(f"{icon} {e(v)}")
    if "원문 확인 필요" in (j.get("verify") or ""):
        rows.append("⚠️ 원문 미확인, 조건은 링크에서 확인")
    rows.append(f'<a href="{e(job_url(j))}">사이트에서 보기</a>')
    return "\n".join(rows)


def cards(jobs, t):
    """앞 SHOW 건은 자세히, 다음 MORE 건은 접힌 목록으로, 나머지는 건수만"""
    out = [line(i, j, t) for i, j in enumerate(jobs[:SHOW], 1)]
    rest = jobs[SHOW:SHOW + MORE]
    if rest:
        rows = []
        for j in rest:
            ti = j["title"] if len(j["title"]) <= 38 else j["title"][:36].rstrip() + "…"
            rows.append(f"• <b>{e(name(j))}</b> " + (f'<a href="{e(j["link"])}">{e(ti)}</a>' if okurl(j.get("link")) else e(ti)) + f" · {e(due(j, t, False))}")
        out.append(f"<b>이어서 {len(rest)}건</b>\n<blockquote expandable>" + "\n".join(rows) + "</blockquote>")
    left = len(jobs) - SHOW - MORE
    out.append((f"그 밖에 {left}건 더 · " if left > 0 else "") + f'<a href="{e(REC_URL)}">추천 전체 보기</a>')
    return out


def annotate(data, sent_at, t):
    """사이트와 텔레그램을 같은 목록으로: 추천 공고에 rec=순번(텔레그램과 같은 기준·순서), 보낸 공고에 tg=보낸 날짜를 적는다.
    export_site.py(rec) 와 run_jobs(보낸 뒤 tg) 가 같이 쓴다 — 추천 기준을 바꿀 때는 good()/order() 한 곳만 고친다."""
    for j in data["jobs"]:
        j.pop("rec", None)
        j["main"] = prime(j)
        j["top"] = big_name(j)  # 사이트 '주요 대기업' 묶음도 이 기준 하나로(사이트 자체 이름 목록과 어긋나지 않게)   # 사이트 목록 기본 화면에 보일지(설정 '나머지 공고도 보기'를 켜면 다 보임)
        at = next((sent_at[i] for i in ids(j) if i in sent_at), "")
        if at:
            j["tg"] = at[:10]
    for n, j in enumerate(sorted((j for j in data["jobs"] if good(j, t)), key=lambda j: order(j, t)), 1):
        j["rec"] = n
    data["meta"]["recCount"] = sum(1 for j in data["jobs"] if j.get("rec"))
    return data


def ids(j):
    return [j["id"], *(j.get("aliases") or [])]


def plan(data, sent, state, now):
    """보낼 메시지를 정한다(전송 없음) → [(종류, 글, 이번에 처리한 공고 id들)]"""
    t, out = now.date(), []
    pool = sorted((j for j in data["jobs"] if good(j, t)), key=lambda j: order(j, t))
    new = [j for j in pool if not any(i in sent for i in ids(j))]
    if now.weekday() == 6 and state.get("weekly") != t.isoformat():
        m, week = data["meta"], (t - dt.timedelta(days=6)).isoformat()
        fresh = [j for j in pool if (j.get("firstSeen") or "") >= week]
        soon = sorted((j for j in pool if days_left(j, t) is not None and days_left(j, t) <= 7), key=lambda j: days_left(j, t))
        pick = pool  # 2026-12-26 사용자 "사이트랑 텔레그램 일치": 주간 요약은 사이트 '추천' 탭과 같은 목록·순서 전체
        head = (f"📋 <b>이번 주 채용 레이더</b>\n새 추천 {len(fresh)}건 · 지금 지원 가능 {len(pool)}건 · 7일 안에 마감 {len(soon)}건\n"
                f"수집 정상 {m.get('sourcesOk', 0)}/{m.get('sourcesTotal', 0)}곳 ({(m.get('runAt') or '')[5:16].replace('T', ' ')})")
        try:
            import route_check
            rl = "\n".join(x for x in [route_check.line(m.get("routes")), *route_check.extra_lines(m)] if x)
        except Exception:
            rl = ""
        if rl:
            head += "\n" + rl
        out.append(("weekly", "\n\n".join([head, *cards(pick, t)]), [x for j in new for x in ids(j)]))
    elif new and state.get("jobs") != t.isoformat():
        out.append(("jobs", "\n\n".join([f"🎯 <b>새 추천 공고 {len(new)}건</b>", *cards(new, t)]), [x for j in new for x in ids(j)]))
    # 공식 수집처가 3번 연속 실패하면 그날 한 번 알린다(같은 곳은 복구됐다가 다시 고장 날 때만 또) — 일요일엔 요약 안의 줄로 대신
    bad = [x[0] for x in (data["meta"].get("failing") or [])]
    try:
        told = set(json.loads(state.get("broken_names") or "[]"))
    except Exception:
        told = set()
    fresh_bad = [n for n in bad if n not in told]
    if fresh_bad and now.weekday() != 6:
        rows = [x for x in data["meta"]["failing"] if x[0] in fresh_bad]
        out.append(("broken", "⚠ <b>공식 채용 사이트 수집이 계속 실패합니다</b>\n" + "\n".join(f"· {html.escape(n)} — {k}번 연속 ({html.escape(e)})" for n, k, e in rows[:8])
                    + "\n이 회사 공고는 그동안 사람인·자소설 쪽으로만 잡힙니다.", []))
    return out


def run_jobs(dry=False, now=None, db=None, src=None, sender=send):
    now = now or dt.datetime.now(KST)
    if db is None:
        sys.path.insert(0, str(ROOT))
        import 채용레이더 as jr
        db = jr.DB_PATH
    data = json.loads(Path(src or ROOT / "웹페이지" / "data" / "jobs.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS notified(id TEXT PRIMARY KEY, at TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS notify_state(k TEXT PRIMARY KEY, v TEXT)")
    sent_at = dict(con.execute("SELECT id, at FROM notified"))
    sent = set(sent_at)
    state = dict(con.execute("SELECT k, v FROM notify_state"))
    silent = now.hour >= 22 or now.hour < 8  # 밤에 끝난 수집은 소리 없이
    n = 0
    for kind, text, done in plan(data, sent, state, now):
        if not sender(text, silent, dry):
            continue
        n += 1
        if not dry:
            con.executemany("INSERT OR IGNORE INTO notified VALUES(?,?)", [(i, now.isoformat(timespec="minutes")) for i in done])
            con.execute("INSERT OR REPLACE INTO notify_state VALUES(?,?)", (kind, now.date().isoformat()))
            if kind == "weekly":
                con.execute("INSERT OR REPLACE INTO notify_state VALUES('jobs',?)", (now.date().isoformat(),))
            if kind in ("weekly", "broken"):   # 알린 고장 목록(복구된 곳은 빠져서 다시 고장 나면 또 알린다)
                con.execute("INSERT OR REPLACE INTO notify_state VALUES('broken_names',?)",
                            (json.dumps([x[0] for x in (data["meta"].get("failing") or [])], ensure_ascii=False),))
            con.commit()
            sent_at.update({i: now.isoformat(timespec="minutes") for i in done})
    con.close()
    if src is None and not dry:   # 사이트 자료에 추천 순번·보낸 날짜를 적는다 (잠그기 전에)
        p = ROOT / "웹페이지" / "data" / "jobs.json"
        p.write_text(json.dumps(annotate(data, sent_at, now.date()), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"알림 {n}건 처리")


def run_sample(dry=False, now=None, src=None, sender=send):
    now = now or dt.datetime.now(KST)
    data = json.loads(Path(src or ROOT / "웹페이지" / "data" / "jobs.json").read_text(encoding="utf-8"))
    day = now - dt.timedelta(days=1) if now.weekday() == 6 else now  # 일요일에도 평일 모양으로
    msgs = plan(data, set(), {}, day)
    at = (data["meta"].get("runAt") or "")[:10]
    text = f"🧪 <b>예시입니다</b> ({at} 수집 자료, 이미 닫힌 공고일 수 있음)\n\n" + (msgs[0][1] if msgs else "지금 자료에는 추천 공고가 없습니다.")
    ok = sender(text, False, dry)
    print("예시 전송", "성공" if ok else "실패")
    return ok


def run_full(dry=False, now=None, src=None, sender=send, note=""):
    """지금 사이트 '추천' 탭과 똑같은 목록(같은 기준·순서)을 한 통으로. 기준을 바꾼 뒤 맞춰 줄 때 쓴다. 보낸 기록은 바꾸지 않음"""
    now = now or dt.datetime.now(KST)
    data = json.loads(Path(src or ROOT / "웹페이지" / "data" / "jobs.json").read_text(encoding="utf-8"))
    t = now.date()
    pool = sorted((j for j in data["jobs"] if good(j, t)), key=lambda j: order(j, t))
    head = f"📌 <b>지금 추천 전체 {len(pool)}건</b> — 사이트 '추천' 탭과 같은 목록·순서" + (f"\n{e(note)}" if note else "")
    ok = sender("\n\n".join([head, *cards(pool, t)]), False, dry)
    print("전체 목록 전송", "성공" if ok else "실패")
    return ok


def status_text(ok, past, detail, url):
    """past = 앞선 실행들의 결과(최신부터). 고장은 2번 연속부터(1번은 사람인 일시 무응답이 대부분 — 2026-12-31 사용자),
    그 뒤 4번마다(약 이틀). 복구는 고장을 알린 적이 있을 때(2번 이상 실패 뒤)만 한 번."""
    streak = next((i for i, c in enumerate(past) if c == "success"), len(past))
    if ok:
        return f"🟢 <b>채용 레이더 복구</b>\n{streak}번 실패한 뒤 정상으로 돌아왔습니다." if streak >= 2 else ""
    k = streak + 1
    if k < 2 or (k > 2 and k % 4):
        return ""
    return (f"🔴 <b>채용 레이더 이상</b> ({k}번 연속)\n{e(detail)}\n새 공고가 빠질 수 있습니다.\n"
            f'<a href="{e(url)}">실행 기록</a>')


def run_status(dry=False):
    g = os.environ.get
    res = {"수집": g("COLLECT_RESULT", ""), "웹 게시": g("DEPLOY_RESULT", "")}
    bad = [f"{k} 실패" for k, v in res.items() if v != "success"]
    if g("TESTS_OUTCOME") == "failure":
        bad.append("회귀 테스트 실패(수집은 계속함)")
    if g("HEALTH_OUTCOME") == "failure":
        bad.append("건강 검진 이상(사이트 다수 실패)")
    past = []
    try:
        repo, api = g("GITHUB_REPOSITORY", ""), g("GITHUB_API_URL", "https://api.github.com")
        req = urllib.request.Request(f"{api}/repos/{repo}/actions/workflows/{g('WORKFLOW_FILE')}/runs?status=completed&per_page=30",
                                     headers={"Authorization": f"Bearer {g('GH_TOKEN', '')}", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            past = [x["conclusion"] for x in json.load(r)["workflow_runs"] if x["conclusion"] in ("success", "failure", "timed_out")]
    except Exception as x:
        print("앞선 실행 조회 실패:", type(x).__name__)  # 조회를 못 하면 첫 고장으로 보고 알린다
    text = status_text(not bad, past, " · ".join(bad), f"https://github.com/{g('GITHUB_REPOSITORY', '')}/actions/runs/{g('GITHUB_RUN_ID', '')}")
    if text:
        send(text, dry=dry)
    print("상태:", "정상" if not bad else " · ".join(bad), "· 알림", "보냄" if text else "없음")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    mode, dry = (sys.argv[1:] or ["jobs"])[0], "--dry" in sys.argv
    if mode == "test":
        sys.exit(0 if send("✅ 채용 레이더 알림이 연결됐습니다.", dry=dry) else 1)
    if mode == "sample":
        sys.exit(0 if run_sample(dry) else 1)
    if mode == "full":
        sys.exit(0 if run_full(dry, note=os.environ.get("FULL_NOTE", "")) else 1)
    run_status(dry) if mode == "status" else run_jobs(dry)
