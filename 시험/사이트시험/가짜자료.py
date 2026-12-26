import json,sys,datetime as dt
v=sys.argv[1]; out=sys.argv[2]
today=dt.date.today().isoformat(); fut=(dt.date.today()+dt.timedelta(days=10)).isoformat()
def J(i,co,ti,sec,rec=0,dl=fut,dtm="",fs=today,tier="대기업",aliases=()):
    return {"id":i,"sec":sec,"status":"open","co_tier":tier,"group":"","sub":"","company":co,"company_full":co,"size":"대기업","track":"경력","title":ti,"exp":"경력 3년↑","edu":"","emp_type":"정규직","location":"울산","posted":today,"deadline":dl,"deadline_time":dtm,"link":"https://example.com/"+i,"fit":"상","tier":"추천","reason":"","verify":"원문 확인","duty":"확인","duty_evidence":"","duty_flag":"","source":"t","snippet":"","avg_salary":8000,"employees":3000,"salary_year":2025,"company_form":"대기업","firstSeen":fs,"lastSeen":today,"aliases":list(aliases),**({"rec":rec} if rec else {})}
jobs=[J("A","가나화학","환경 인허가 담당","환경 안전".split(),rec=1),J("B","다라전자","화학물질 관리","환경".split(),rec=2),
      J("C","마바에너지","공정안전 PSM","안전".split()),J("D","사아케미칼","대기 환경 담당","환경".split(),dl=today,dtm="00:01")]
run="2026-12-26T08:00+09:00"
archive=[{"id":"X","company":"옛날화학","title":"예전에 지원한 환경 공고","link":"https://example.com/X","deadline":"2026-12-01","track":"경력"}]
if v=="2":   # 다음 회차: A 마감으로 빠짐, B 는 id 가 B2 로 바뀜(별칭), F 새로
    b2=J("B2","다라전자","화학물질 관리","환경".split(),rec=2,aliases=["B"])
    jobs=[j for j in jobs if j["id"] not in("A","B")]+[b2,J("F","자차제약","수질 환경 엔지니어","환경".split())]; run="2026-12-26T18:00+09:00"
if v=="3":   # 그다음 회차: B2 도 마감으로 빠짐 → 보관본이 하나만 남아야 함
    jobs=[j for j in jobs if j["id"] not in("A","B")]+[J("F","자차제약","수질 환경 엔지니어","환경".split())]; run="2026-12-27T08:00+09:00"
if len(sys.argv)>3 and sys.argv[3]=="메인":   # 메인.js 용: B=대기업이지만 main=false, A=우량 중견이지만 main=true
    for j in jobs:
        j["main"]=j["id"]!="B"
        if j["id"]=="A": j["co_tier"]="우량 중견"
json.dump({"meta":{"runDate":today,"runTime":run[11:16],"runAt":run,"new":0,"open":len(jobs),"sourcesOk":1,"sourcesTotal":1,"counts":{"환경":3,"안전":1},"recCount":2,"archive":archive},"jobs":jobs},open(out,"w",encoding="utf-8"),ensure_ascii=False)
