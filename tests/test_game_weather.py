"""Live weather uses the right fixture/hour and respects indoor and unknown roofs."""
import json
from pathlib import Path
import subprocess
import unittest

from outputs.nfl_venues import VENUES

ROOT = Path(__file__).resolve().parents[1]


class GameWeatherTests(unittest.TestCase):
    def run_js(self, harness):
        source = (ROOT/'functions/api/game-weather.js').read_text(encoding='utf-8')
        source = source.replace("import { json } from '../_shared/http.js';", 'const json=(body,status=200)=>({body,status});')
        source = source.replace("'../_shared/nfl-weather-venues.js'", repr((ROOT/'functions/_shared/nfl-weather-venues.js').as_uri()))
        source = source.replace("'../_shared/cfb-home-places.js'", repr((ROOT/'functions/_shared/cfb-home-places.js').as_uri()))
        result = subprocess.run(['node','--input-type=module','-e',source+'\n'+harness], text=True,
                                encoding='utf-8', capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_coordinates_stay_in_sync_with_existing_registry(self):
        s=(ROOT/'functions/_shared/nfl-weather-venues.js').read_text(encoding='utf-8')
        coords=json.loads(s.split(' = ',1)[1].rstrip(';\n'))
        self.assertTrue(all(coords[k]==list(v[:2]) for k,v in VENUES.items()))
        source=(ROOT/'functions/_shared/cfb-home-places.js').read_text(encoding='utf-8')
        places=json.loads(source.split(' = ',1)[1].rstrip(';\n'))
        registry=json.loads((ROOT/'outputs/cfb_home_places.json').read_text(encoding='utf-8'))
        self.assertEqual(places,{k:[v['lat'],v['lon']] for k,v in registry.items()})

    def test_both_neutral_sides_travel_to_the_confirmed_venue(self):
        out=self.run_js("console.log(JSON.stringify(neutralTravel({venue:'AT&T Stadium',away:{location:'Texas Tech'},home:{location:'Utah'}})));")
        self.assertGreater(out['away_travel_km'],400)
        self.assertLess(out['away_travel_km'],600)
        self.assertGreater(out['home_travel_km'],1500)
        self.assertLess(out['home_travel_km'],1800)

    def test_rest_uses_latest_completed_fixture_not_a_future_schedule_entry(self):
        out=self.run_js("""
const event=(date,completed)=>({date,competitions:[{status:{type:{completed}}}]});
console.log(JSON.stringify(restDays({events:[event('2026-11-21T01:00Z',true),event('2026-11-27T01:00Z',true),
 event('2026-12-01T01:00Z',false),event('2026-12-10T01:00Z',true)]},'2026-12-05T01:00Z')));
""")
        self.assertEqual(out,8.0)

    def test_indoor_retractable_future_and_finished_games(self):
        out=self.run_js("""
const now=Date.parse('2026-12-04T22:00Z');
const event=(id,name,indoor,state='pre',date='2026-12-06T18:00Z')=>({id,date,status:{type:{state}},
 weather:{temperature:0,displayValue:'Snow',win_probability:.9},competitions:[{
 venue:{fullName:name,indoor},competitors:[{homeAway:'away',team:{abbreviation:'A'}},{homeAway:'home',team:{abbreviation:'B'}}]}]});
console.log(JSON.stringify(weatherGames({events:[event('1','Ford Field',true),event('2','AT&T Stadium',true),
 event('3','MetLife Stadium',false),event('4','MetLife Stadium',false,'post'),
 event('5','MetLife Stadium',false,'pre','2027-03-01T18:00Z')]},now)));
""")
        self.assertEqual(out[0]['weather_kind'],'indoor')
        self.assertIsNone(out[0]['weather_temp'])
        self.assertIn('unconfirmed',out[1]['roof'])
        self.assertEqual(out[1]['weather_kind'],'forecast')
        self.assertEqual(out[2]['weather_temp'],0)
        self.assertEqual(out[3]['weather_kind'],'unavailable')
        self.assertEqual(out[4]['weather_kind'],'unavailable')
        self.assertNotIn('win_probability',json.dumps(out))

    def test_hinkle_venue_record_overrides_incorrect_outdoor_flag(self):
        out=self.run_js("""
const now=Date.parse('2026-12-11T23:00Z');
const event={id:'401909456',date:'2026-12-12T01:00Z',competitions:[{
 venue:{fullName:'Hinkle Fieldhouse',indoor:false},weather:{temperature:25,displayValue:'Snow'},
 competitors:[{homeAway:'away',team:{abbreviation:'SA'}},{homeAway:'home',team:{abbreviation:'BOS'}}]}]};
console.log(JSON.stringify(weatherGames({events:[event]},now)[0]));
""")
        self.assertEqual(out['roof'],'Indoor')
        self.assertEqual(out['weather_kind'],'indoor')
        self.assertIsNone(out['weather_temp'])
        self.assertFalse(out['forecast_eligible'])
        self.assertEqual(out['weather_source'],'Butler Athletics venue record')
        self.assertEqual(out['weather_source_url'],'https://butlersports.com/facilities/hinkle-fieldhouse/1')

    def test_forecast_reads_the_kickoff_hour_in_utc_and_preserves_zero(self):
        out=self.run_js("""
const hourly={time:['2026-12-06T18:00','2026-12-06T19:00'],temperature_2m:[0,30],
 weather_code:[73,0],wind_speed_10m:[0,15],wind_gusts_10m:[5,25],precipitation_probability:[0,100]};
console.log(JSON.stringify([hourlyWeather({hourly},'2026-12-06T13:45:00-05:00'),
 hourlyWeather({hourly},'2026-12-06T20:00Z'),hourlyWeather({hourly:{...hourly,temperature_2m:[999]}},'2026-12-06T18:00Z')]));
""")
        self.assertEqual(out[0]['weather_temp'],0)
        self.assertEqual(out[0]['weather_cond'],'Snow')
        self.assertEqual(out[0]['weather_wind'],'Wind 0 mph, gusts 5')
        self.assertEqual(out[0]['weather_precip_pct'],0)
        self.assertIsNone(out[1]);self.assertIsNone(out[2])

    def test_bad_requests_and_upstream_outage(self):
        out=self.run_js("""
let calls=0;globalThis.fetch=async()=>{calls++;throw Error('outage');};
const call=q=>onRequestGet({request:new Request('https://chase.test/api/game-weather?'+q)});
const replies=[];
for(const q of ['sport=nfl&dates=20260230','sport=bad&dates=20261204','sport=nfl',
 'sport=nfl&dates=20261201,20261202,20261203,20261204,20261205,20261206,20261207,20261208,20261209'])replies.push(await call(q));
const rejectedCalls=calls;replies.push(await call('sport=nfl&dates=20261204'));
console.log(JSON.stringify({replies,rejectedCalls}));
""")
        self.assertEqual([r['status'] for r in out['replies']],[400,400,400,400,200])
        self.assertEqual(out['rejectedCalls'],0)
        self.assertEqual(out['replies'][-1]['body'],{'games':[],'status':'unavailable'})


if __name__ == '__main__':unittest.main()
