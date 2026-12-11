/** Venue conditions for the same fixtures shown on the public research desks. */
import { json } from '../_shared/http.js';
import { NFL_VENUES } from '../_shared/nfl-weather-venues.js';
import { CFB_HOME_PLACES } from '../_shared/cfb-home-places.js';

const ESPN = 'https://site.api.espn.com/apis/site/v2/sports/';
const FEEDS = {
  nfl: 'football/nfl/scoreboard?limit=100',
  cfb: 'football/college-football/scoreboard?groups=80&limit=400',
  nba: 'basketball/nba/scoreboard?limit=100',
  cbb: 'basketball/mens-college-basketball/scoreboard?groups=50&limit=1000'
};
// ESPN marks the NBA Cup's Hinkle fixture outdoor. Butler's venue record
// confirms this is its enclosed basketball arena; correct only this known venue.
const INDOOR_VENUES = {
  'Hinkle Fieldhouse': 'https://butlersports.com/facilities/hinkle-fieldhouse/1'
};
const RETRACTABLE = /^(AT&T Stadium|Lucas Oil Stadium|Mercedes-Benz Stadium|State Farm Stadium|NRG Stadium|Reliant Stadium)$/i;

function number(value, low, high) {
  if (value == null || value === '' || typeof value === 'boolean') return null;
  const n = Number(value);
  return Number.isFinite(n) && n >= low && n <= high ? Math.round(n) : null;
}

function text(value) {
  return typeof value === 'string' && value.trim() ? value.trim().slice(0, 100) : null;
}

function club(side) {
  const t = side.team || {};
  return { abbr: text(t.abbreviation), name: text(t.displayName), location: text(t.location), id: text(String(t.id || '')) };
}

export function weatherGames(payload, now = Date.now()) {
  return (payload?.events || []).flatMap(event => {
    const comp = event.competitions?.[0] || {}, venue = comp.venue || {};
    const away = comp.competitors?.find(c => c.homeAway === 'away');
    const home = comp.competitors?.find(c => c.homeAway === 'home');
    const when = Date.parse(event.date), type = (event.status || comp.status)?.type || {};
    if (!away || !home || !/^\d+$/.test(String(event.id)) || !Number.isFinite(when)) return [];
    const retractable = RETRACTABLE.test(venue.fullName || '');
    const indoorSource = INDOOR_VENUES[venue.fullName];
    const indoor = (venue.indoor === true || !!indoorSource) && !retractable;
    const upcoming = type.state !== 'post' && !/CANCEL|POSTPON/.test(type.name || '') &&
      when >= now - 6 * 3600000 && when <= now + 15 * 86400000;
    const wx = upcoming && !indoor ? (comp.weather || event.weather || {}) : {};
    const condition = [wx.displayValue, wx.conditionId].find(v => typeof v === 'string' && /[a-z]/i.test(v));
    const temp = number(wx.temperature, -120, 140);
    const forecast = temp != null || !!condition;
    const roof = retractable ? 'Retractable roof · Status unconfirmed' : indoor ? 'Indoor' : venue.indoor === false ? 'Outdoor' : null;
    return [{
      id: String(event.id), kickoff_utc: new Date(when).toISOString(), away: club(away), home: club(home),
      venue: text(venue.fullName), roof, neutral: comp.neutralSite === true,
      weather_temp: temp, weather_cond: text(condition), weather_wind: null, weather_precip_pct: null,
      weather_kind: indoor ? 'indoor' : forecast ? 'forecast' : 'unavailable',
      weather_source: indoorSource ? 'Butler Athletics venue record' : forecast ? 'ESPN / AccuWeather' : roof ? 'ESPN venue record' : null,
      weather_source_url: indoorSource || (forecast ? (/^https?:\/\/www\.accuweather\.com\//.test(wx.link?.href || '')
        ? wx.link.href.replace(/^http:/, 'https:') : 'https://www.espn.com/') : null),
      weather_updated_at_utc: new Date(now).toISOString(),
      // Internal eligibility never leaves the endpoint.
      forecast_eligible: upcoming && !indoor
    }];
  });
}

const WMO = { 0: 'Clear', 1: 'Mostly clear', 2: 'Partly cloudy', 3: 'Overcast', 45: 'Fog', 48: 'Freezing fog',
  51: 'Light drizzle', 53: 'Drizzle', 55: 'Heavy drizzle', 56: 'Freezing drizzle', 57: 'Freezing drizzle',
  61: 'Light rain', 63: 'Rain', 65: 'Heavy rain', 66: 'Freezing rain', 67: 'Heavy freezing rain',
  71: 'Light snow', 73: 'Snow', 75: 'Heavy snow', 77: 'Snow grains', 80: 'Light showers', 81: 'Showers',
  82: 'Heavy showers', 85: 'Snow showers', 86: 'Heavy snow showers', 95: 'Thunderstorm', 96: 'Thunderstorm with hail', 99: 'Thunderstorm with hail' };

export function hourlyWeather(payload, kickoff) {
  const hourly = payload?.hourly || {}, hour = new Date(kickoff).toISOString().slice(0, 13) + ':00';
  const i = (hourly.time || []).indexOf(hour);
  if (i < 0) return null;
  const temp = number(hourly.temperature_2m?.[i], -120, 140);
  if (temp == null) return null;
  const wind = number(hourly.wind_speed_10m?.[i], 0, 200), gust = number(hourly.wind_gusts_10m?.[i], 0, 250);
  return { weather_temp: temp, weather_cond: WMO[hourly.weather_code?.[i]] || null,
    weather_wind: wind != null ? 'Wind ' + wind + ' mph' + (gust != null ? ', gusts ' + gust : '') : null,
    weather_precip_pct: number(hourly.precipitation_probability?.[i], 0, 100), weather_kind: 'forecast',
    weather_source: 'Open-Meteo', weather_source_url: 'https://open-meteo.com/' };
}

export function neutralTravel(game) {
  const venue = NFL_VENUES[game.venue];
  const out = {};
  for (const side of ['away', 'home']) {
    const origin = CFB_HOME_PLACES[game[side]?.location];
    let km = null;
    if (origin && venue) {
      const rad = n => n * Math.PI / 180;
      const dlat = rad(venue[0]-origin[0]), dlon = rad(venue[1]-origin[1]);
      const h = Math.sin(dlat/2)**2 + Math.cos(rad(origin[0]))*Math.cos(rad(venue[0]))*Math.sin(dlon/2)**2;
      km = Math.round(6371.0088 * 2 * Math.asin(Math.sqrt(Math.min(1,h))));
    }
    out[side + '_travel_km'] = km;
  }
  return out;
}

export function restDays(payload, kickoff) {
  const when = Date.parse(kickoff);
  const previous = (payload?.events || []).filter(event => {
    const type = (event.status || event.competitions?.[0]?.status)?.type || {};
    return type.completed === true && Date.parse(event.date) < when;
  }).map(event => Date.parse(event.date)).filter(Number.isFinite);
  return previous.length ? Math.round((when-Math.max(...previous))/8640000)/10 : null;
}

async function read(url, ttl) {
  try {
    const r = await fetch(url, { cf: { cacheTtl: ttl, cacheEverything: true }, signal: AbortSignal.timeout(6000) });
    return r.ok ? await r.json() : null;
  } catch (_) { return null; }
}

function validDay(day) {
  const iso = day.slice(0, 4) + '-' + day.slice(4, 6) + '-' + day.slice(6, 8);
  return /^\d{8}$/.test(day) && Number.isFinite(Date.parse(iso)) && new Date(iso).toISOString().slice(0, 10) === iso;
}

export async function onRequestGet({ request }) {
  const params = new URL(request.url).searchParams, sport = params.get('sport');
  if (!Object.hasOwn(FEEDS, sport)) return json({ error: 'invalid_sport' }, 400);
  const days = [...new Set((params.get('dates') || '').split(',').filter(Boolean))];
  if (!days.length || days.length > 8 || !days.every(validDay)) return json({ error: 'invalid_date' }, 400);
  const now = Date.now();
  const feeds = await Promise.all(days.map(day => read(ESPN + FEEDS[sport] + '&dates=' + day, 300)));
  if (feeds.every(feed => !Array.isArray(feed?.events))) return json({ games: [], status: 'unavailable' });
  const games = [...new Map(feeds.flatMap(feed => weatherGames(feed, now)).map(g => [g.id, g])).values()];
  if (sport === 'cfb') {
    const schedules = new Map();
    await Promise.all(games.filter(g => g.neutral).slice(0,10).map(async g => {
      Object.assign(g, neutralTravel(g));
      await Promise.all(['away','home'].map(async side => {
        const id = g[side].id, date = new Date(g.kickoff_utc);
        const year = date.getUTCFullYear()-(date.getUTCMonth()<2?1:0);
        if (!/^\d+$/.test(id)) return;
        const key = year + '/' + id;
        if (!schedules.has(key)) schedules.set(key, read(ESPN+'football/college-football/teams/'+id+'/schedule?season='+year,300));
        g[side+'_rest_days'] = restDays(await schedules.get(key),g.kickoff_utc);
      }));
    }));
  }
  // Batch by UTC date. Eight scoreboards, at most seventeen forecast dates
  // in the eligibility window and twenty neutral-team schedules stay below
  // the Pages subrequest limit.
  const groups = new Map();
  games.filter(g => g.forecast_eligible && Object.hasOwn(NFL_VENUES, g.venue)).forEach(g => {
    const day = g.kickoff_utc.slice(0, 10);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day).push(g);
  });
  await Promise.all([...groups].map(async ([day, group]) => {
    const url = new URL('https://api.open-meteo.com/v1/forecast');
    url.search = new URLSearchParams({ latitude: group.map(g => NFL_VENUES[g.venue][0]).join(','),
      longitude: group.map(g => NFL_VENUES[g.venue][1]).join(','), start_date: day, end_date: day, timezone: 'UTC',
      hourly: 'temperature_2m,weather_code,wind_speed_10m,wind_gusts_10m,precipitation_probability',
      temperature_unit: 'fahrenheit', wind_speed_unit: 'mph' });
    const payload = await read(url.href, 900);
    const forecasts = Array.isArray(payload) ? payload : group.length === 1 ? [payload] : [];
    if (forecasts.length === group.length) group.forEach((g, i) => {
      const wx = hourlyWeather(forecasts[i], g.kickoff_utc);
      if (wx) Object.assign(g, wx);
    });
  }));
  return json({ games: games.map(({ forecast_eligible, ...game }) => game) }, 200, { 'cache-control': 'public, max-age=300' });
}
