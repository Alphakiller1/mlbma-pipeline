import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const source=readFileSync(new URL('../dashboard/matchup_card.js',import.meta.url),'utf8');
const start=source.indexOf('  function datedFeed('),end=source.indexOf('\n  }',start)+4;
test('all bowl dates hydrate in bounded groups including January',async()=>{
 const calls=[];
 const ctx=vm.createContext({loadJson:async url=>{calls.push(url);return {games:[{id:String(calls.length)}]};}});
 vm.runInContext(source.slice(start,end),ctx);
 const days=Array.from({length:20},(_,i)=>`2026-12-${String(i+10).padStart(2,'0')}`).concat(['2027-01-01','2027-01-25']);
 const result=await ctx.datedFeed('/api/market-lines','cfb',days);
 assert.equal(calls.length,3);assert.equal(result.games.length,3);
 const sent=calls.flatMap(u=>new URL(u,'https://chase.test').searchParams.get('dates').split(','));
 assert.deepEqual(sent,days.map(d=>d.replaceAll('-','')));
 assert.ok(calls.every(u=>new URL(u,'https://chase.test').searchParams.get('dates').split(',').length<=8));
});
test('one date-group outage preserves the others',async()=>{
 let n=0;const ctx=vm.createContext({loadJson:async()=>{if(++n===1)throw Error('outage');return {games:[{id:'late'}]};}});
 vm.runInContext(source.slice(start,end),ctx);
 const result=await ctx.datedFeed('/api/game-weather','cfb',Array.from({length:9},(_,i)=>`2026-12-${i+10}`));
 assert.equal(result.games[0].id,'late');
});
