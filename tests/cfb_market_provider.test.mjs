import assert from 'node:assert/strict';
import {test} from 'node:test';
import {isDraftKings, marketLines} from '../functions/_shared/market-lines.js';

test('production bookmaker labels retain exact identity across whitespace variations',()=>{
 for(const label of ['DraftKings','Draft Kings',' DRAFT\tKINGS ']) assert.ok(isDraftKings(label));
 for(const label of [null,'','OtherBook','Not DraftKings','DraftKings Other']) assert.equal(isDraftKings(label),false);
});

test('CFB lines prefer Draft Kings over a different provider listed first',()=>{
 const quote=(name,spread,total)=>({provider:{name},pointSpread:{home:{close:{line:spread}}},total:{over:{close:{line:total}}}});
 const lines=marketLines({odds:[quote('OtherBook',10,41),quote('Draft Kings',-3.5,57.5)]},'cfb');
 assert.equal(lines.provider,'Draft Kings');
 assert.equal(lines.home_current,-3.5);
 assert.equal(lines.total_current,57.5);
});
