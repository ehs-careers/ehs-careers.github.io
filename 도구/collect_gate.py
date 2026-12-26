"""수집 예약 판정: 가장 최근 수집 기준 시각(08:50·18:50 KST)을 UTC ISO 로 출력한다.
collect.yml 의 gate 가 이 시각 뒤에 이미 시작한 수집이 있으면 스스로 취소한다. (2026-12-26)
사용: python 도구/collect_gate.py [시험용 KST 시각 'YYYY-MM-DD HH:MM']"""
import datetime as dt
import sys

KST = dt.timezone(dt.timedelta(hours=9))
SLOTS = [(8, 50), (18, 50)]


def last_slot(now):
    now = now.astimezone(KST)
    for day in (0, 1):
        d = (now - dt.timedelta(days=day)).date()
        for h, m in reversed(SLOTS):
            s = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=KST)
            if s <= now:
                return s
    raise RuntimeError


if __name__ == "__main__":
    now = dt.datetime.strptime(sys.argv[1], "%Y-%m-%d %H:%M").replace(tzinfo=KST) if len(sys.argv) > 1 else dt.datetime.now(KST)
    s = last_slot(now)
    print(s.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), s.strftime("%Y-%m-%d %H:%M KST"))
