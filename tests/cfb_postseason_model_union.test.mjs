import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

test('current model predictions retain every distinct public playoff placeholder', async()=>{
 const slate=JSON.parse(readFileSync(new URL('../data/public/cfb/slate.json',import.meta.url),'utf8'));
 const assigned=slate.games.filter(g=>g.away_name!=='TBD'&&g.home_name!=='TBD');
 const model={season:slate.season,week:slate.week,games:assigned.map(g=>({
   key:g.id,kickoff:g.kickoff_utc,model_margin:3,projected_total:50,
   away:{school:g.away_name,abbreviation:g.away},home:{school:g.home_name,abbreviation:g.home}
 }))};
 class Clock extends Date {constructor(...args){super(...(args.length?args:[`${slate.season}-12-15T20:00:00Z`]));}}
 const ctx=vm.createContext({Date:Clock,fetch:async url=>({ok:true,json:async()=>
   url.endsWith('board.json')?model:url.endsWith('build.json')?{}:slate})});
 vm.runInContext(readFileSync(new URL('../dashboard/sports/cfb.js',import.meta.url),'utf8'),ctx);
 const result=await ctx.ChaseSportCFB.load();
 assert.equal(result.games.length,slate.games.length);
 assert.equal(new Set(result.games.map(g=>g.id)).size,slate.games.length);
 assert.equal(result.games.filter(g=>g.model_margin===3).length,assigned.length);
 assert.equal(result.games.filter(g=>g.away_name==='TBD'||g.home_name==='TBD').length,slate.games.length-assigned.length);
 assert.ok(result.games.filter(g=>g.away_name==='TBD'||g.home_name==='TBD').every(g=>g.model_margin===null));
});

test('Model Center shows assigned forecasts and pending rounds across December and January',()=>{
 const host={innerHTML:''};
 const ctx=vm.createContext({URLSearchParams,location:{search:'?sport=cfb'},
   document:{readyState:'loading',getElementById:id=>id==='mcBoard'?host:{},addEventListener(){}},
   CHASE_MC_NO_BOOT:true});
 ctx.window=ctx;
 vm.runInContext(readFileSync(new URL('../dashboard/sports/chase_board.js',import.meta.url),'utf8'),ctx);
 vm.runInContext(readFileSync(new URL('../dashboard/model_center.js',import.meta.url),'utf8'),ctx);
 ctx.ChaseModelCenter.renderBoard('cfb',{board:{week:17,games:[
   {id:'A@B',away:'A',home:'B',kickoff:'2026-12-18T23:30Z',projected_away_score:20,projected_home_score:27,event_name:'Playoff First Round'},
   {id:'C@D',away:'C',home:'D',kickoff:'2027-01-01T18:00Z',projected_away_score:21,projected_home_score:28,event_name:'Playoff Quarterfinal'}
 ],pending_games:[{event_id:'final',event_name:'National Championship',away:'TBD',home:'TBD',kickoff:'2027-01-25T00:30Z'}]}});
 assert.match(host.innerHTML,/Bowls &amp; Playoff/);
 assert.match(host.innerHTML,/Friday, Dec 18, 2026/);
 assert.match(host.innerHTML,/Friday, Jan 1, 2027/);
 assert.match(host.innerHTML,/Playoff First Round/);
 assert.match(host.innerHTML,/National Championship/);
 assert.match(host.innerHTML,/Prediction pending until both teams are assigned/);
 assert.equal((host.innerHTML.match(/<article class="mc-game"/g)||[]).length,3);
});
