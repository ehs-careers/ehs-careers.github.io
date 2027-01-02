# -*- coding: utf-8 -*-
"""마이다스 옛 채용 시스템(<tenant>.recruiter.co.kr/appsite) — 회사 한 곳씩 (2027-01-02).
새 시스템(/career)은 recruiter.py, 옛 시스템은 여기. 읽는 법은 groups._appsite(효성에서 쓰던 것) 그대로.
수집처목록: {"type": "api", "adapter": "appsite", "tenant": "toray", "company": "도레이첨단소재"}"""
from . import groups


def fetch(tenant: str, company: str = "") -> list:
    return groups._appsite(tenant, company or tenant)
