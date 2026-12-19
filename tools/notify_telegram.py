# -*- coding: utf-8 -*-
"""텔레그램 알림 (2026-12-19). 바빠서 사이트를 안 열어도 좋은 공고가 찾아오게 한다.
  python tools/notify_telegram.py jobs    # 수집 뒤: 새 추천 공고(하루 1번, 최대 3건 표시) + 일요일 요약
  python tools/notify_telegram.py status  # 실행 끝: 고장·복구 알림 (환경변수 RUN_RESULT 등)
  python tools/notify_telegram.py test    # 연결 확인
  python tools/notify_telegram.py sample  # 지금 게시된 자료로 예시 1통 (보낸 기록을 남기지 않음)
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
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://ehs-careers.github.io/?p=env"  # 열쇠(#k=)는 메신저로 보내지 않는다
KST = dt.timezone(dt.timedelta(hours=9))
SHOW = 3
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


def good(j, t):
    n = days_left(j, t)
    return (j["status"] == "open" and ("환경" in j["sec"] or PROCESS.search(j["title"])) and j["co_tier"] in ("대기업", "우량 중견")
            and j["fit"] == "상" and j["duty"] != "의심" and (n is None or n >= 0))


def order(j, t):
    """지원할 시간이 있는 것(D-2↑) > 오늘·내일 마감, 경력 > 신입 전용, 직접 올린 공고 > 헤드헌팅, 대기업 > 우량 중견, 마감 가까운 순(상시·인재풀은 뒤)"""
    n = days_left(j, t)
    return (n is not None and n < 2, j.get("track") == "신입", bool(AGENCY.search(j["company"])), j["co_tier"] != "대기업", 999 if n is None else n)


def line(i, j, t):
    n = days_left(j, t)
    due = "마감일 없음" if n is None else "오늘 마감" if n == 0 else f"D-{n}"
    where = re.split(r"[,(]", j.get("location") or "")[0].strip()
    info = " · ".join(x for x in (where, j.get("exp"), due) if x)
    title = f'<a href="{e(j["link"])}">{e(j["title"])}</a>' if j.get("link") else e(j["title"])
    return f"{i}. <b>{e(j['company'])}</b>\n{title}\n{e(info)}"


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
        pick = (new + [j for j in soon if j not in new])[:SHOW]
        head = (f"📋 <b>이번 주 채용 레이더</b>\n새 추천 {len(fresh)}건 · 지금 지원 가능 {len(pool)}건 · 7일 안에 마감 {len(soon)}건\n"
                f"수집 정상 {m.get('sourcesOk', 0)}/{m.get('sourcesTotal', 0)}곳 ({(m.get('runAt') or '')[5:16].replace('T', ' ')})")
        out.append(("weekly", "\n\n".join([head, *[line(i, j, t) for i, j in enumerate(pick, 1)], f'<a href="{SITE}">전체 보기</a>']), [x for j in new for x in ids(j)]))
    elif new and state.get("jobs") != t.isoformat():
        more = f"그 밖에 {len(new) - SHOW}건 더 · " if len(new) > SHOW else ""
        out.append(("jobs", "\n\n".join([f"🎯 <b>새 추천 공고 {len(new)}건</b>", *[line(i, j, t) for i, j in enumerate(new[:SHOW], 1)],
                                         f'{more}<a href="{SITE}">전체 보기</a>']), [x for j in new for x in ids(j)]))
    return out


def run_jobs(dry=False, now=None, db=None, src=None, sender=send):
    now = now or dt.datetime.now(KST)
    if db is None:
        sys.path.insert(0, str(ROOT))
        import job_radar as jr
        db = jr.DB_PATH
    data = json.loads(Path(src or ROOT / "site" / "data" / "jobs.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE IF NOT EXISTS notified(id TEXT PRIMARY KEY, at TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS notify_state(k TEXT PRIMARY KEY, v TEXT)")
    sent = {r[0] for r in con.execute("SELECT id FROM notified")}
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
            con.commit()
    con.close()
    print(f"알림 {n}건 처리")


def run_sample(dry=False, now=None, src=None, sender=send):
    now = now or dt.datetime.now(KST)
    data = json.loads(Path(src or ROOT / "site" / "data" / "jobs.json").read_text(encoding="utf-8"))
    day = now - dt.timedelta(days=1) if now.weekday() == 6 else now  # 일요일에도 평일 모양으로
    msgs = plan(data, set(), {}, day)
    at = (data["meta"].get("runAt") or "")[:10]
    text = f"🧪 <b>예시입니다</b> ({at} 수집 자료, 이미 닫힌 공고일 수 있음)\n\n" + (msgs[0][1] if msgs else "지금 자료에는 추천 공고가 없습니다.")
    ok = sender(text, False, dry)
    print("예시 전송", "성공" if ok else "실패")
    return ok


def status_text(ok, past, detail, url):
    """past = 앞선 실행들의 결과(최신부터). 고장은 1·2번째와 그 뒤 4번마다(약 이틀), 복구는 한 번만 알린다."""
    streak = next((i for i, c in enumerate(past) if c == "success"), len(past))
    if ok:
        return f"🟢 <b>채용 레이더 복구</b>\n{streak}번 실패한 뒤 정상으로 돌아왔습니다." if streak else ""
    k = streak + 1
    if k > 2 and k % 4:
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
    run_status(dry) if mode == "status" else run_jobs(dry)
