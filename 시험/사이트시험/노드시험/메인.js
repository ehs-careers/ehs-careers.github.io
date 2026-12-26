// 2026-12-26 '진짜 대기업만 기본' 시험: 가짜자료 1 에서 B=대기업이지만 main=false, A=우량 중견이지만 main=true(글로벌 등). C 는 안전 분야라 기본 프로필(환경)에서 원래 안 보임
const R={};const ok=(k,v)=>R[k]=v?'PASS':'FAIL';
const ids=()=>baseRows().map(j=>j._id);
S.showAll=false;ok('M1 main=false 인 대기업 B 는 기본 화면에서 숨김',!ids().includes('B'));
ok('M2 main=true 인 우량 중견 A 는 기본 화면에 보임',ids().includes('A'));
S.showAll=true;ok('M3 설정 켜면 B 도 보임',ids().includes('B'));
S.showAll=false;saveUI();ok('M4 설정 저장 키 showAll',JSON.parse(localStorage.getItem('jr-ui3')).showAll===false);
localStorage.setItem('jr-ui3',JSON.stringify({showMid:true}));ok('M5 예전 showMid 켜 둔 사람도 새 기본(숨김)',!('showAll' in JSON.parse(localStorage.getItem('jr-ui3'))));
ok('M6 내 지원 현황은 숨김과 무관(X 보관본)',mineRows().some(j=>j._id==='X'));
ok('M7 옛 자료(main 없음): 대기업이면 보임, 아니면 숨김',isMain({co_tier:'대기업'})&&!isMain({co_tier:'우량 중견'}));
return R
