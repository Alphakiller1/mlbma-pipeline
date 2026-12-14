import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const source=readFileSync(new URL('../dashboard/public_game_detail.js',import.meta.url),'utf8');
function declaration(name){const start=source.indexOf(`  function ${name}(`); assert.ok(start>=0); return source.slice(start,source.indexOf('\n  }',start)+4);}
function render(away,home,year=2027){
 const pool=['0-5','0-2','0-1','1-3','2-6','1-1','2-2','3-3','3-1','6-2','1-0','4-0'];
 const sandbox=vm.createContext({esc:String,global:{ChaseSportCBB:{baseline:(y,g,k)=>{assert.equal(y,year);assert.equal(g,'quadrants');assert.match(k,/^q[1-4]$/);return pool;}}},
  cbbYear:()=>year,cbbTeam:(game,side)=>({resume:{net:{value:50},quadrants:side==='away'?away:home}}),
  cbbSchool:(game,side)=>side,cfbCell:()=>'<td>NET</td>',pending:text=>`<p>${text}</p>`,injuryDate:String,
  cbbMissing:text=>`<span>${text}</span>`,ordinal:()=> 'th',rankTone:(rank)=>rank<=2?'c-elite':'c-poor',
  rankBadge:(place,tone,label)=>`<b class="${tone}" data-rank="${place.rank}" data-of="${place.of}" title="${label}">${place.rank}</b>`,
  nflSplitTable:(heads,rows)=>rows.join('')});
 for(const name of ['cbbPlace','cbbRanked','cbbResume'])vm.runInContext(declaration(name),sandbox);
 return sandbox.cbbResume('cbb',{});
}
test('played quadrant records receive a rank and the matching color',()=>{
 const html=render({q1:'1-0',q2:'0-2'},{q1:'4-0',q2:'0-5'});
 assert.match(html,/ca-basketball-value c-elite">1-0/);
 assert.match(html,/data-rank="1" data-of="12"/);
 assert.match(html,/ca-basketball-value c-poor">0-5/);
 assert.match(html,/data-rank="12" data-of="12"/);
 assert.match(html,/win percentage, then more wins, then fewer losses; identical records share rank/);
});
test('unplayed records remain neutral without an invented rank',()=>{
 const html=render({q1:'0-0'},{q1:'0-0'});
 assert.match(html,/ca-basketball-value c-na">0-0/);
 assert.doesNotMatch(html,/data-rank=/);
});
test('missing records do not turn into zero-zero records',()=>{
 const html=render({}, {}, 2026);
 assert.match(html,/Not Published/);
 assert.doesNotMatch(html,/ca-basketball-value/);
});

test('identical records share rank while win-rate ties use the complete record',()=>{
 const tied=render({q1:'4-0'},{q1:'4-0'});
 assert.equal((tied.match(/data-rank="1"/g)||[]).length,2);
 const zero=render({q1:'0-2'},{q1:'0-5'});
 assert.match(zero,/data-rank="11" data-of="12"/);
 assert.match(zero,/data-rank="12" data-of="12"/);
});
