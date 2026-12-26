// 사이트 스크립트를 DOM 없이 노드에서 돌리는 시험대 (모든 DOM 접근은 아무 일도 안 하는 프록시)
const fs=require('fs'),vm=require('vm');
const html=fs.readFileSync(process.argv[2],'utf8');
const code=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m=>m[1]).join('\n;\n');
const mk=()=>{const f=function(){};return new Proxy(f,{get:(t,k)=>k===Symbol.toPrimitive?()=>'':k==='then'?undefined:k==='length'?0:k===Symbol.iterator?function*(){}:(k in t&&k!=='prototype'?t[k]:mk()),apply:()=>mk(),construct:()=>mk(),set:()=>true})};
const store=new Map(JSON.parse(process.env.LS||'[]'));
const ls={getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k),key:i=>[...store.keys()][i],get length(){return store.size},clear:()=>store.clear()};
const doc=mk();
const ctx={console,setTimeout,clearTimeout,setInterval,clearInterval,TextEncoder,TextDecoder,URLSearchParams,Date,Math,JSON,Promise,
  crypto:require('crypto').webcrypto,localStorage:ls,sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},
  document:doc,location:{hash:'#k=test-key-only-for-local-test',search:process.env.Q||'',href:'http://x/',pathname:'/index.html'},history:{replaceState(){}},
  navigator:{},matchMedia:()=>({matches:false,addEventListener(){}}),addEventListener(){},removeEventListener(){},requestAnimationFrame:f=>setTimeout(f,0),
  getComputedStyle:()=>mk(),innerWidth:1200,HTMLElement:function(){},Node:function(){},
  fetch:async u=>{const b=fs.readFileSync(process.argv[3]);return{ok:true,status:200,arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.length),text:async()=>b.toString()}}};
ctx.window=ctx;ctx.self=ctx;ctx.globalThis=ctx;
vm.createContext(ctx);
vm.runInContext(code+'\n;globalThis.__S=S;',ctx,{timeout:5000});
setTimeout(async()=>{const t=fs.readFileSync(process.argv[4],'utf8');
  try{const r=await vm.runInContext('(async()=>{'+t+'})()',ctx,{timeout:5000});console.log(JSON.stringify(r,null,1));
  fs.writeFileSync('ls_out.json',JSON.stringify([...store]))}catch(e){console.log('ERR',e.message)} process.exit(0)},1500);
