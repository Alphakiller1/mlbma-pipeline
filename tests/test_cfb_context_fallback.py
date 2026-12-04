import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CfbContextFallbackTests(unittest.TestCase):
    def render(self, game):
        source = (ROOT/'dashboard/public_game_detail.js').read_text(encoding='utf-8')
        functions = []
        for name in ('cfbScheduleBody','cfbXFactorBody'):
            start = source.index('  function '+name+'(')
            functions.append(source[start:source.index('\n  }', start)+4])
        harness = """
const esc=String, pending=t=>'<p>'+t+'</p>', cfbName=(s,g,side)=>g[side+'_name']||side;
const cfbCell=v=>'<td>'+JSON.stringify(v)+'</td>',cfbTeamMetric=v=>v;
const nflSplitTable=(heads,rows)=>heads.join('|')+rows.join('');
const xFactorBody=()=> 'EXISTING_SCORE';
""" + '\n'.join(functions) + '\nconst game='+json.dumps(game)+";console.log(JSON.stringify([cfbScheduleBody('cfb',game),cfbXFactorBody('cfb',game)]));"
        p=subprocess.run(['node','-e',harness],text=True,encoding='utf-8',capture_output=True,check=True)
        return json.loads(p.stdout)

    def test_schedule_uses_available_power_without_calling_it_sp_plus(self):
        schedule,_=self.render({'away_name':'Texas Tech','home_name':'Utah','__cfbPower':{'through_week':13},
            'away_power':{'schedule':{'value':10.18,'rank':38,'of':138}},
            'home_power':{'schedule':{'value':9.98,'rank':43,'of':138}},
            'away_adjusted_efficiency':{'overall':{'value':19.4,'rank':13,'of':138}},
            'home_adjusted_efficiency':{'overall':{'value':21.7,'rank':10,'of':138}}})
        self.assertIn('Schedule Faced · Opponent-Adjusted',schedule)
        self.assertIn('including FCS',schedule)
        self.assertIn('Through Week 13',schedule)
        self.assertIn('Next Opponent · This Matchup',schedule)
        self.assertIn('10.18',schedule);self.assertIn('21.7',schedule)
        self.assertNotIn('not published',schedule)

    def test_neutral_game_shows_actual_travel_and_rest_without_fabricated_score(self):
        _,xf=self.render({'neutral':True,'kickoff_utc':'2026-12-05T01:00Z',
            'away_travel':'292 miles','home_travel':'983 miles',
            'away_rest_days':7,'home_rest_days':8,
            'away_game_log':{'games':[{'date':'2026-11-28T01:00Z'},{'date':'2026-12-10T01:00Z'}]},
            'home_game_log':{'games':[{'date':'2026-11-27T01:00Z'}]}})
        self.assertIn('Not Scored',xf);self.assertIn('Neutral Site',xf)
        for value in ('292 miles','983 miles','7.0 days','8.0 days'):self.assertIn(value,xf)
        self.assertNotIn('not published',xf)

    def test_existing_scored_games_keep_the_existing_renderer(self):
        _,xf=self.render({'away_x_factor':{'score':1.2}})
        self.assertEqual(xf,'EXISTING_SCORE')


if __name__=='__main__':unittest.main()
