const R={};R.ids=S.all.map(j=>j._id+(j.kept?'(보관)':'')).join(',');
R['3회차 B2 보관본 하나만']=S.all.filter(j=>j.kept&&(j._id==='B2'||j._id==='B')).length===1?'PASS':'FAIL';
R['지원현황']=mineRows().map(j=>j._id).join(',');return R
