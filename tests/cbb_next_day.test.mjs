import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source=readFileSync(new URL('../dashboard/sports/cbb.js',import.meta.url),'utf8');
const day=n=>new Date(Date.now()+n*86400000).toLocaleDateString('en-CA',{timeZone:'America/New_York'});
const game=(id,n)=>({id,slate_date:day(n),kickoff_utc:day(n)+'T23:00:00Z',away:'1',home:'2'});

async function open(games,date){
 const files={'slate.json':{sport:'cbb',season:2027,games},'teams.json':{teams:{}}};
 const window={location:{search:''}};
 const ctx=vm.createContext({window,URLSearchParams,Date,Promise,Map,Set,console,setTimeout,clearTimeout,AbortSignal,
  fetch:async url=>{const name=Object.keys(files).find(f=>String(url).includes(f));
   return name?{ok:true,json:async()=>structuredClone(files[name])}:{ok:false,status:404,json:async()=>({})};}});
 vm.runInContext(source,ctx);
 const r=await window.ChaseSportCBB.load(date||null);
 return [r.dateIso,r.games.map(g=>g.id)];
}
test('opens on today when today has games',async()=>{
 const [date,ids]=await open([game('10',0),game('11',2)]);
 assert.equal(date,day(0));assert.equal(ids.join(),'10');
});
test('opens on the next day with games when today has none',async()=>{
 const [date,ids]=await open([game('9',-1),game('12',5),game('11',2)]);
 assert.equal(date,day(2));assert.equal(ids.join(),'11');
});
test('keeps a chosen empty date, and today once the season is over',async()=>{
 assert.equal((await open([game('11',2)],day(1)))[0],day(1));
 assert.equal((await open([game('9',-1)]))[0],day(0));
});
