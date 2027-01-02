# -*- coding: utf-8 -*-
"""직무 관련성 판정: 규칙 v2(넓은 그물) + 학습 모델(오탐 제거). 채용레이더.py 와 실험 코드가 함께 쓴다."""
import re


def text(r):
    return f"{r['title']} || {r.get('company', '')}"


def build_model():
    # scikit-learn 은 여기서만 불러온다. rule_v2(규칙 판정)는 scikit-learn 없이도 돌아야 하기 때문
    # (미설치이거나 스마트 앱 컨트롤이 DLL을 막으면 채용레이더.py 가 규칙만으로 진행한다).
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import make_pipeline, make_union
    from sklearn.linear_model import LogisticRegression
    feats = make_union(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 4), sublinear_tf=True, min_df=2),
        TfidfVectorizer(analyzer="word", token_pattern=r"[가-힣A-Za-z]{2,}", ngram_range=(1, 2), sublinear_tf=True))
    return make_pipeline(feats, LogisticRegression(C=8, class_weight="balanced", max_iter=4000))


_cache = {}
def _re(s, key):
    # 정규식 글자 자체로 캐시한다(예전엔 key·id(dict) 로 캐시 → 설정을 다시 읽으면 다른 설정의 규칙이 섞임, 2026-12-26 시험에서 발견)
    pat = s[key]
    if pat not in _cache:
        _cache[pat] = re.compile(pat, re.I)
    return _cache[pat]


# ---------------------------------------------------------------- 여러 직무를 한 공고로 뽑는 제목 (2027-01-02 지난 공고 백테스트)
# 자소설닷컴 2023~2026 대기업 공고를 다시 통과시켜 보니 환경·안전 직무가 '공고 제목의 다른 낱말' 때문에 떨어지고 있었다:
#   포스코 '신입사원/연구원 채용 | 안전·보건·환경'(연구원), DL케미칼 '경력사원/연구원 대규모 채용 | HSE기획'(연구원),
#   LS MnM '수시채용 [영업, 생산엔지니어, 안전관리] | 환경관리(화학물질)'(영업), 삼성SDI·현대자동차 '신입·인턴 채용 | 안전환경'(인턴)
# 채용 형태를 알려 주는 낱말(인턴·계약·기술직…)만 공고 제목에서 가져오고, 직무 판정은 직무 칸으로 한다.
KIND = re.compile(r"체험형|채용\s*(?:전환|연계)형?|인턴(?:십|사원)?|계약\s*(?:직|사원)|기간제|촉탁|파견|교육생|장학생|아카데미|양성\s*(?:과정|교육)|보훈|고졸|"
                  r"(?<![A-Za-z])Intern(?:ship)?(?![A-Za-z])|(?<!사무)기술직|생산\s*직|현장\s*직|기능\s*직|별정직|시급|교대|아르바이트|알바|상시\s*(?:채용|지원|모집)|인재\s*(?:풀|등록)|(?<![A-Za-z])pool(?![A-Za-z])", re.I)
_DIV = re.compile(r"(?:^|· )((?:신입|경력|인턴|계약직|교육)(?:/(?:신입|경력|인턴|계약직|교육))*)(?= ·|$)")


def rule_title(title, block=""):
    """자소설닷컴의 '공고 제목 | 직무' → 판정에 쓸 글('직무 (채용 형태 낱말)'). 그 밖의 제목은 그대로.
    block 은 수집기가 붙인 '기간 · 신입/경력 · 기업형태…' — 그 직무가 신입·경력이면 공고 제목의 '인턴'은 다른 직무 얘기라 버린다."""
    if " | " not in title:
        return title
    head, field = title.split(" | ", 1)
    kinds = ["인턴" if k.lower().startswith("intern") else k for k in (m.group(0) for m in KIND.finditer(head))]
    m = _DIV.search(block or "")
    div = m.group(1).split("/") if m else []
    if "신입" in div or "경력" in div:
        kinds = [k for k in kinds if not re.search(r"인턴|체험형|전환|연계", k)]
        if "계약직" not in div:   # '경력직 및 계약직 모집'(애경케미칼): 이 직무의 구분이 경력이면 계약직은 다른 직무 얘기
            kinds = [k for k in kinds if not re.search(r"계약|기간제|촉탁|파견", k)]
    if re.search(r"사무\s*직|정규\s*직|일반\s*직|\d\s*급", head):   # '정규직/기술직 채용', '6급 및 사료기술직 채용': 기술직만 뽑는 공고가 아니다
        kinds = [k for k in kinds if not re.search(r"기술직|기능\s*직|생산\s*직|현장\s*직", k)]
    # 구분이 '인턴'뿐이어도 공고 제목이 '신입사원 채용'이면 그대로 둔다 — 한화·현대엘앤씨처럼 채용 전환형 인턴으로 신입을 뽑는 회사
    if "계약직" in div and not ("신입" in div or "경력" in div):
        kinds.append("계약직")
    if not _RND_FIELD.search(field):   # '디자인/전략지원_환경관리', 'R&D부문_안전환경', '[R&D] 안전관리': 소속(본부·부문) 이름이 제외 낱말에 걸리지 않게 직무 조각만
        segs = [x for x in re.split(r"_|\s-\s|(?<=[가-힣A-Za-z])-(?=[가-힣])", re.sub(r"^\s*\[\s*R&D\s*\]\s*", "", field)) if x.strip()]
        hit = [x for x in segs if _EHS_SEG.search(x)]
        rest = " ".join(x for x in segs if x not in hit)
        if hit and not re.search(r"영업|마케팅|건설|시공|현장", rest):   # '해외영업 아라미드_안전'은 영업 직무, '시공_안전'·'건설-현장안전관리'는 건설 현장
            field = " ".join(hit)
            kinds += ["인턴" if k.lower().startswith("intern") else k for k in (m.group(0) for m in KIND.finditer(rest))]   # '기술직_안전관리', '채용연계형 인턴-생산-안전관리'
    if _RND_FIELD.search(field):   # 연구·개발·설계 직무('충돌안전 성능 개발', '친환경차 배터리 개발')는 예전처럼 공고 제목까지 보고 판정
        return f"{title} ({' '.join(dict.fromkeys(kinds))})" if kinds else title
    if re.search(r"(?:^|[\s_\-\]>/·,])보건\s*$", field):   # 직무 칸이 '보건' 한 낱말(포스코 '안전/보건', 대우건설 '보건') = 보건관리자
        field += "관리"
    return f"{field} ({' '.join(dict.fromkeys(kinds))})" if kinds else field


_EHS_SEG = re.compile(r"(?<!보)안전|환경|보건|(?<![A-Za-z])(?:EHS|HSE|SHE|ESH|PSM)(?![A-Za-z])|화학\s*물질")
_RND_FIELD = re.compile(r"개발|연구|설계|(?<![A-Za-z])CAE(?![A-Za-z])|친환경|분석|Sustainability|고객\s*안전|충돌|Voltage|품질|(?<![A-Za-z])FM\s*운영|기능\s*안전|Functional|배터리|시험|(?<![A-Za-z])Test(?![A-Za-z])", re.I)


def judge_title(title, block, s):
    """판정에 쓸 제목. 직무만으로 통과하면 직무로, 아니면 예전처럼 공고 제목 전체로(보이던 공고를 잃지 않게 — '안전보건/소방/환경관리자 채용 | 소방/안전')."""
    t = rule_title(title, block)
    if t == title or " | " in t or sections_loose({"title": t, "company": ""}, s):
        return t
    m = re.search(r" \(([^()]*)\)$", t)
    return f"{title} ({m.group(1)})" if m and KIND.search(m.group(1)) else title


_LIST = re.compile(r"[\[(（]([^\[\]()（）]*)[\])）]")


def _own_fields(title, inc):
    """'[영업, 생산엔지니어, 안전관리]' 처럼 괄호 안에 직무를 셋 이상 늘어놓은 제목에서 이 분야가 아닌 직무를 지운다(제외 낱말 검사용).
    채용 형태 낱말(계약직·인턴)이 든 항목은 남긴다 — 그건 공고 전체에 걸리는 말이다."""
    def fix(m):
        items = [x for x in re.split(r"\s*,\s*", m.group(1)) if x.strip()]   # 쉼표로 늘어놓은 것만 — '(설비/공사/환경 관리)'는 한 직무의 업무 목록이다(광동제약 공무담당)
        if len(items) < 3:
            return m.group(0)
        keep = [x for x in items if inc.search(x) or KIND.search(x)]
        return m.group(0) if not any(inc.search(x) for x in items) or len(keep) == len(items) else "[" + ", ".join(keep) + "]"
    return _LIST.sub(fix, title)


def rule_v2(r, s):
    inc = _re(s, "rule_v2_include")
    return bool(inc.search(r["title"])) and not _re(s, "rule_v2_exclude").search(_own_fields(r["title"], inc) + " " + r.get("company", ""))


# ---------------------------------------------------------------- 분야(환경 / 안전) — settings.profiles, 요구사항 원문은 문서/profiles_spec.md
def _pre(p, key):
    pat = p.get(key)
    if not pat:
        return None
    if pat not in _cache:
        _cache[pat] = re.compile(pat, re.I)
    return _cache[pat]


def _profile_ok(name, p, r, s, rank):
    title = r["title"]
    if p.get("base_rule") and not rule_v2(r, s):  # 환경: 기존 규칙 v2 를 그대로 통과해야 함
        return False
    inc, exc = _pre(p, "include"), _pre(p, "exclude")
    if inc and not inc.search(title):
        return False
    both = (_own_fields(title, inc) if inc else title) + " " + r.get("company", "")
    if exc:
        text = both
        rf, ri = _pre(p, "rescue_from"), _pre(p, "rescue_if")
        if rf and ri and ri.search(title):   # '산업안전&소방안전' 겸직: 소방 때문에 버리지 않는다
            text = rf.sub(" ", text)
        if exc.search(text):
            return False
    gate = _pre(p, "construction")
    if gate and gate.search(both):  # 건설: 대기업 건설사의 본사·사무직만 (현장 채용 제외)
        if rank is not None and rank > int(p.get("construction_max_rank", 2)):
            return False
        site = _pre(p, "construction_site")
        if site and site.search(title):
            return False
    return True


def _profiles(s):
    return [(n, p) for n, p in (s.get("profiles") or {}).items() if isinstance(p, dict)]  # '_설명' 같은 글 항목은 건너뜀


def sections_loose(r, s):
    """회사 규모를 모를 때의 1차 거르기: 어느 분야든 통과 가능성이 있으면 True."""
    return any(_profile_ok(n, p, r, s, None) for n, p in _profiles(s)) if _profiles(s) else rule_v2(r, s)


def sections(r, s, rank=None):
    """이 공고가 들어갈 분야 목록. profiles 설정이 없으면 예전처럼 규칙 v2 하나(['환경'])."""
    if not _profiles(s):
        return ["환경"] if rule_v2(r, s) else []
    return [n for n, p in _profiles(s) if _profile_ok(n, p, r, s, rank)]


# ---------------------------------------------------------------- 배포용: 학습 데이터 + 내 피드백으로 학습
import json as _json
from pathlib import Path as _Path

ML_DIR = _Path(__file__).resolve().parent
USER_LABELS = ML_DIR / "user_labels.json"
_model = None


def load_user_labels():
    try:
        return _json.loads(USER_LABELS.read_text(encoding="utf-8"))
    except Exception:
        return []


def merge_feedback(paths):
    """리포트에서 내보낸 radar_feedback*.json 을 user_labels.json 에 합친다. 같은 공고는 최신 표시로 덮어쓴다."""
    cur = {f"{r['company']}|{r['title']}": r for r in load_user_labels()}
    n = 0
    for p in paths:
        try:
            for r in _json.loads(_Path(p).read_text(encoding="utf-8")):
                if r.get("label") in (0, 1) and r.get("title"):
                    cur[f"{r.get('company', '')}|{r['title']}"] = {"title": r["title"], "company": r.get("company", ""), "label": int(r["label"])}
                    n += 1
        except Exception as e:
            print("  피드백 파일 읽기 실패:", p, e)
    USER_LABELS.write_text(_json.dumps(list(cur.values()), ensure_ascii=False, indent=0), encoding="utf-8")
    return n


def get_model():
    """기본 라벨 1,190건 + 내 피드백(3배 가중)으로 학습. 실행마다 수 초."""
    global _model
    if _model is None:
        base = _json.loads((ML_DIR / "labeled_data.json").read_text(encoding="utf-8"))
        user = load_user_labels()
        rows = base + user * 3
        _model = build_model().fit([text(r) for r in rows], [r["label"] for r in rows])
        print(f"  관련성 모델 학습: 기본 {len(base)}건 + 내 피드백 {len(user)}건")
    return _model


def score(items):
    return list(get_model().predict_proba([text(r) for r in items])[:, 1]) if items else []
