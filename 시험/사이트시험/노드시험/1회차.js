const R={};const ok=(k,v)=>R[k]=v?'PASS':'FAIL';
ok('J09 손상된 jr-seenids 에도 정상 로드',S.loaded&&S.all.filter(j=>!j.kept).length===4);
const X=S.all.find(j=>j._id==='X');ok('J01b 개편 전 마감 공고 X 복원',!!X&&X.kept&&mineRows().some(j=>j._id==='X'));
ok('X 보관본 저장됨',!!(JSON.parse(localStorage.getItem('jr:data/users/me/marks'))||{}).keep?.X);
ok('마감 시각 지남 D',closed(S.all.find(j=>j._id==='D')));
await setStage('A','관심',true);await setStage('A','면접');
await setStage('A','지원',true);ok('J11 빠른 지원: 면접 유지',S.stage.A==='면접');
await setStage('A','관심',true);ok('J11 빠른 관심: 면접 유지',S.stage.A==='면접');
await setStage('A','지원');ok('J10 상세에서 지원으로 되돌림',!S.stage.A&&S.marks.A==='지원');
await setStage('A','면접');await setStage('B','지원');
const realC=S.db.collection;let fail=1;
S.db={...S.db,collection:p=>({doc:k=>{const d=realC(p).doc(k);return{...d,set:async v=>{if(fail-->0)throw new Error('quota');return d.set(v)}}}})};
editApp('A',a=>{a.items=[{q:'q',a:'A답'}]});editApp('B',a=>{a.items=[{q:'q',a:'B답'}]});
flushApp();await new Promise(r=>setTimeout(r,100));
const afterFail=[...appQ];R.afterFail=afterFail.join(',');
flushApp();await new Promise(r=>setTimeout(r,100));
ok('J06 실패한 건이 대기열에 남음',afterFail.length>=1);
ok('J06 다시 저장 → A·B 둘 다',!!localStorage.getItem('jr:data/users/me/app_A')&&!!localStorage.getItem('jr:data/users/me/app_B')&&appQ.size===0);
S.db={...S.db,collection:realC};
const o={};for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(/^jr[:-]/.test(k)&&k!=="jr-key")o[k]=localStorage.getItem(k)}
const keepN=Object.keys(S.keep).length;
S.all=S.all.filter(j=>!j.kept);localStorage.removeItem('jr:data/users/me/marks');loadMarks();
Object.entries(o).forEach(([k,v])=>{if(k!=="jr-key")localStorage.setItem(k,v)});loadMarks();S.all=S.all.filter(j=>!j.kept);addKept();applyProf();
ok('J03 백업 복원 즉시 X 표시',mineRows().some(j=>j._id==='X')&&Object.keys(S.keep).length===keepN);
R.keep=Object.keys(S.keep).join(',');R.seen=localStorage.getItem('jr-seenids');R.mine=mineRows().map(j=>j._id).join(',');return R
