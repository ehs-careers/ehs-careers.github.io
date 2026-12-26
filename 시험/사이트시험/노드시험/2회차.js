const R={};const ok=(k,v)=>R[k]=v?'PASS':'FAIL';
const ids=S.all.map(j=>j._id+(j.kept?'(보관)':''));R.ids=ids.join(',');
ok('2회차 A 보관본으로 남음',S.all.some(j=>j._id==='A'&&j.kept));
ok('B→B2 별칭: 보관본 중복 없음',!S.all.some(j=>j._id==='B'&&j.kept)&&S.all.some(j=>j._id==='B2'&&!j.kept));
ok('B 표시가 B2 로 옮겨짐',S.marks.B2==='지원'||S.stage.B2);
ok('자소서 B 유지',!!(S.app?.B2||localStorage.getItem('jr:data/users/me/app_B2')||localStorage.getItem('jr:data/users/me/app_B')));
ok('F만 새 공고',[...S.all].filter(j=>!j.kept&&isNew(j)).map(j=>j._id).join()==='F');
await saveUser();R.keep=Object.keys(S.keep).join(',');return R
