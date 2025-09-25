import aiohttp
import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import os

logger = logging.getLogger(__name__)

class FootballAPIClient:
    """
    Többféle Football API-t támogató kliens
    Támogatott API-k:
    - API-Football (RapidAPI)
    - Football-Data.org
    - SportMonks
    """
    
    def __init__(self, api_provider='api-football', api_key=None):
        self.api_provider = api_provider
        self.api_key = api_key or os.getenv('FOOTBALL_API_KEY')
        self.session = None
        
        # API konfigurációk
        self.api_configs = {
            'api-football': {
                'base_url': 'https://v3.football.api-sports.io',
                'headers': {
                    'X-RapidAPI-Key': self.api_key,
                    'X-RapidAPI-Host': 'v3.football.api-sports.io'
                }
            },
            'football-data': {
                'base_url': 'https://api.football-data.org/v4',
                'headers': {
                    'X-Auth-Token': self.api_key
                }
            },
            'sportmonks': {
                'base_url': 'https://api.sportmonks.com/v3/football',
                'headers': {
                    'Authorization': f'Bearer {self.api_key}'
                }
            }
        }
        
        if api_provider not in self.api_configs:
            raise ValueError(f"Nem támogatott API: {api_provider}")
        
        self.config = self.api_configs[api_provider]
        
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(
            connector=connector,
            timeout=timeout,
            headers=self.config['headers']
        )
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def get_live_matches(self, league_ids=None) -> List[Dict]:
        """Élő meccsek lekérése"""
        try:
            if self.api_provider == 'api-football':
                return await self._get_live_matches_api_football(league_ids)
            elif self.api_provider == 'football-data':
                return await self._get_live_matches_football_data(league_ids)
            elif self.api_provider == 'sportmonks':
                return await self._get_live_matches_sportmonks(league_ids)
        except Exception as e:
            logger.error(f"Hiba az élő meccsek lekérésekor: {e}")
            return []

    async def _get_live_matches_api_football(self, league_ids=None) -> List[Dict]:
        """API-Football élő meccsek"""
        try:
            url = f"{self.config['base_url']}/fixtures"
            params = {
                'live': 'all'
            }
            
            if league_ids:
                params['league'] = ','.join(map(str, league_ids))
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"API hiba: {response.status}")
                    return []
                
                data = await response.json()
                matches = []
                
                for fixture in data.get('response', []):
                    match = await self._parse_api_football_fixture(fixture)
                    if match:
                        # Statisztikák lekérése
                        stats = await self._get_match_statistics_api_football(fixture['fixture']['id'])
                        if stats:
                            match['stats'] = stats
                        matches.append(match)
                
                return matches
                
        except Exception as e:
            logger.error(f"Hiba az API-Football meccsek lekérésekor: {e}")
            return []

    async def _parse_api_football_fixture(self, fixture) -> Optional[Dict]:
        """API-Football fixture parse-olása"""
        try:
            if fixture['fixture']['status']['short'] not in ['1H', '2H', 'HT', 'LIVE']:
                return None
            
            return {
                'match_id': str(fixture['fixture']['id']),
                'home_team': fixture['teams']['home']['name'],
                'away_team': fixture['teams']['away']['name'],
                'league': fixture['league']['name'],
                'time': fixture['fixture']['status'].get('elapsed', 0),
                'score': f"{fixture['goals']['home']}-{fixture['goals']['away']}" if fixture['goals']['home'] is not None else '0-0',
                'status': fixture['fixture']['status']['short'],
                'league_id': fixture['league']['id'],
                'last_updated': datetime.now().isoformat()
            }
        except Exception as e:
            logger.error(f"Hiba a fixture parse-olásakor: {e}")
            return None

    async def _get_match_statistics_api_football(self, fixture_id: int) -> Optional[Dict]:
        """API-Football meccs statisztikák"""
        try:
            url = f"{self.config['base_url']}/fixtures/statistics"
            params = {'fixture': fixture_id}
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    return None
                
                data = await response.json()
                stats = {}
                
                for team_stats in data.get('response', []):
                    team_name = team_stats['team']['name']
                    is_home = team_name == data['response'][0]['team']['name']  # Első mindig hazai
                    suffix = 'home' if is_home else 'away'
                    
                    for stat in team_stats.get('statistics', []):
                        stat_type = stat['type'].lower().replace(' ', '_')
                        value = stat['value']
                        
                        # Érték konverziója
                        if value is None:
                            value = 0
                        elif isinstance(value, str):
                            if '%' in value:
                                value = int(value.replace('%', ''))
                            elif value.isdigit():
                                value = int(value)
                            else:
                                continue
                        
                        # Statisztika mapping
                        stat_mappings = {
                            'shots_on_goal': f'shots_on_target_{suffix}',
                            'total_shots': f'shots_total_{suffix}',
                            'corner_kicks': f'corners_{suffix}',
                            'dangerous_attacks': f'dangerous_attacks_{suffix}',
                            'ball_possession': f'possession_{suffix}'
                        }
                        
                        if stat_type in stat_mappings:
                            stats[stat_mappings[stat_type]] = value
                
                return stats
                
        except Exception as e:
            logger.error(f"Hiba a statisztikák lekérésekor: {e}")
            return None

    async def _get_live_matches_football_data(self, league_ids=None) -> List[Dict]:
        """Football-Data.org élő meccsek"""
        try:
            url = f"{self.config['base_url']}/matches"
            params = {
                'status': 'IN_PLAY'
            }
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"Football-Data API hiba: {response.status}")
                    return []
                
                data = await response.json()
                matches = []
                
                for match in data.get('matches', []):
                    parsed_match = self._parse_football_data_match(match)
                    if parsed_match and (not league_ids or parsed_match.get('league_id') in league_ids):
                        matches.append(parsed_match)
                
                return matches
                
        except Exception as e:
            logger.error(f"Hiba a Football-Data meccsek lekérésekor: {e}")
            return []

    def _parse_football_data_match(self, match) -> Optional[Dict]:
        """Football-Data.org match parse-olása"""
        try:
            if match['status'] not in ['IN_PLAY', 'PAUSED']:
                return None
            
            # Játékidő kiszámítása
            match_time = 0
            if match.get('minute'):
                match_time = match['minute']
            
            return {
                'match_id': str(match['id']),
                'home_team': match['homeTeam']['name'],
                'away_team': match['awayTeam']['name'],
                'league': match['competition']['name'],
                'time': match_time,
                'score': f"{match['score']['fullTime']['homeTeam'] or 0}-{match['score']['fullTime']['awayTeam'] or 0}",
                'status': match['status'],
                'league_id': match['competition']['id'],
                'last_updated': datetime.now().isoformat(),
                'stats': {}  # Football-Data nem ad részletes statisztikákat ingyenesen
            }
        except Exception as e:
            logger.error(f"Hiba a Football-Data match parse-olásakor: {e}")
            return None

    async def _get_live_matches_sportmonks(self, league_ids=None) -> List[Dict]:
        """SportMonks élő meccsek"""
        try:
            url = f"{self.config['base_url']}/livescores/inplay"
            params = {
                'include': 'statistics,participants'
            }
            
            if league_ids:
                params['filters'] = f"leagues:{','.join(map(str, league_ids))}"
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    logger.error(f"SportMonks API hiba: {response.status}")
                    return []
                
                data = await response.json()
                matches = []
                
                for fixture in data.get('data', []):
                    parsed_match = self._parse_sportmonks_fixture(fixture)
                    if parsed_match:
                        matches.append(parsed_match)
                
                return matches
                
        except Exception as e:
            logger.error(f"Hiba a SportMonks meccsek lekérésekor: {e}")
            return []

    def _parse_sportmonks_fixture(self, fixture) -> Optional[Dict]:
        """SportMonks fixture parse-olása"""
        try:
            if not fixture.get('state', {}).get('state') == 'inplay':
                return None
            
            # Csapatok
            participants = fixture.get('participants', [])
            home_team = next((p['name'] for p in participants if p.get('meta', {}).get('location') == 'home'), 'Unknown')
            away_team = next((p['name'] for p in participants if p.get('meta', {}).get('location') == 'away'), 'Unknown')
            
            # Eredmény
            scores = fixture.get('scores', [])
            home_score = next((s['score']['goals'] for s in scores if s['participant_id'] == 
                              next((p['id'] for p in participants if p.get('meta', {}).get('location') == 'home'), None)), 0)
            away_score = next((s['score']['goals'] for s in scores if s['participant_id'] == 
                              next((p['id'] for p in participants if p.get('meta', {}).get('location') == 'away'), None)), 0)
            
            # Statisztikák feldolgozása
            stats = {}
            if 'statistics' in fixture:
                stats = self._parse_sportmonks_statistics(fixture['statistics'], participants)
            
            return {
                'match_id': str(fixture['id']),
                'home_team': home_team,
                'away_team': away_team,
                'league': fixture.get('league', {}).get('name', 'Unknown'),
                'time': fixture.get('state', {}).get('minute', 0),
                'score': f"{home_score}-{away_score}",
                'status': 'LIVE',
                'league_id': fixture.get('league', {}).get('id'),
                'last_updated': datetime.now().isoformat(),
                'stats': stats
            }
        except Exception as e:
            logger.error(f"Hiba a SportMonks fixture parse-olásakor: {e}")
            return None

    def _parse_sportmonks_statistics(self, statistics, participants) -> Dict:
        """SportMonks statisztikák parse-olása"""
        stats = {}
        try:
            home_id = next((p['id'] for p in participants if p.get('meta', {}).get('location') == 'home'), None)
            away_id = next((p['id'] for p in participants if p.get('meta', {}).get('location') == 'away'), None)
            
            stat_mappings = {
                'shots_on_target': ['shots_on_target_home', 'shots_on_target_away'],
                'shots_total': ['shots_total_home', 'shots_total_away'],
                'corner_kicks': ['corners_home', 'corners_away'],
                'dangerous_attacks': ['dangerous_attacks_home', 'dangerous_attacks_away'],
                'ball_possession': ['possession_home', 'possession_away']
            }
            
            for stat in statistics:
                stat_type = stat.get('type', {}).get('name', '').lower().replace(' ', '_')
                
                if stat_type in stat_mappings:
                    participant_id = stat.get('participant_id')
                    value = stat.get('value', 0)
                    
                    if participant_id == home_id:
                        stats[stat_mappings[stat_type][0]] = int(value) if str(value).isdigit() else 0
                    elif participant_id == away_id:
                        stats[stat_mappings[stat_type][1]] = int(value) if str(value).isdigit() else 0
            
            return stats
        except Exception as e:
            logger.error(f"Hiba a SportMonks statisztikák parse-olásakor: {e}")
            return {}

    async def get_leagues(self, country=None) -> List[Dict]:
        """Elérhető ligák lekérése"""
        try:
            if self.api_provider == 'api-football':
                return await self._get_leagues_api_football(country)
            elif self.api_provider == 'football-data':
                return await self._get_leagues_football_data()
            elif self.api_provider == 'sportmonks':
                return await self._get_leagues_sportmonks(country)
        except Exception as e:
            logger.error(f"Hiba a ligák lekérésekor: {e}")
            return []

    async def _get_leagues_api_football(self, country=None) -> List[Dict]:
        """API-Football ligák"""
        try:
            url = f"{self.config['base_url']}/leagues"
            params = {}
            
            if country:
                params['country'] = country
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    return []
                
                data = await response.json()
                leagues = []
                
                for league_data in data.get('response', []):
                    leagues.append({
                        'id': league_data['league']['id'],
                        'name': league_data['league']['name'],
                        'country': league_data['country']['name'],
                        'logo': league_data['league']['logo']
                    })
                
                return leagues
        except Exception as e:
            logger.error(f"Hiba az API-Football ligák lekérésekor: {e}")
            return []

    async def _get_leagues_football_data(self) -> List[Dict]:
        """Football-Data ligák"""
        try:
            url = f"{self.config['base_url']}/competitions"
            
            async with self.session.get(url) as response:
                if response.status != 200:
                    return []
                
                data = await response.json()
                leagues = []
                
                for comp in data.get('competitions', []):
                    if comp.get('type') == 'LEAGUE':
                        leagues.append({
                            'id': comp['id'],
                            'name': comp['name'],
                            'country': comp.get('area', {}).get('name', 'International'),
                            'logo': comp.get('emblem')
                        })
                
                return leagues
        except Exception as e:
            logger.error(f"Hiba a Football-Data ligák lekérésekor: {e}")
            return []

    async def _get_leagues_sportmonks(self, country=None) -> List[Dict]:
        """SportMonks ligák"""
        try:
            url = f"{self.config['base_url']}/leagues"
            params = {
                'include': 'country'
            }
            
            if country:
                params['filters'] = f"country.name:{country}"
            
            async with self.session.get(url, params=params) as response:
                if response.status != 200:
                    return []
                
                data = await response.json()
                leagues = []
                
                for league in data.get('data', []):
                    leagues.append({
                        'id': league['id'],
                        'name': league['name'],
                        'country': league.get('country', {}).get('name', 'Unknown'),
                        'logo': league.get('image_path')
                    })
                
                return leagues
        except Exception as e:
            logger.error(f"Hiba a SportMonks ligák lekérésekor: {e}")
            return []

    async def test_connection(self) -> bool:
        """API kapcsolat tesztelése"""
        try:
            if self.api_provider == 'api-football':
                url = f"{self.config['base_url']}/status"
            elif self.api_provider == 'football-data':
                url = f"{self.config['base_url']}/competitions"
            elif self.api_provider == 'sportmonks':
                url = f"{self.config['base_url']}/leagues"
            
            async with self.session.get(url) as response:
                return response.status == 200
        except Exception as e:
            logger.error(f"API kapcsolat teszt hiba: {e}")
            return False

# Konfigurációs osztály a bot integrációhoz
class FootballDataProvider:
    def __init__(self):
        self.providers = []
        self.active_provider = None
        
        # API kulcsok környezeti változókból
        api_configs = [
            ('api-football', os.getenv('API_FOOTBALL_KEY')),
            ('football-data', os.getenv('FOOTBALL_DATA_KEY')),
            ('sportmonks', os.getenv('SPORTMONKS_KEY'))
        ]
        
        for provider, key in api_configs:
            if key:
                self.providers.append((provider, key))
    
    async def get_best_provider(self):
        """Legjobb elérhető provider kiválasztása"""
        for provider, key in self.providers:
            try:
                async with FootballAPIClient(provider, key) as client:
                    if await client.test_connection():
                        self.active_provider = (provider, key)
                        logger.info(f"Aktív provider: {provider}")
                        return client
            except Exception as e:
                logger.warning(f"Provider {provider} nem elérhető: {e}")
                continue
        
        logger.error("Nincs elérhető football API provider!")
        return None
    
    async def get_live_matches_with_fallback(self, league_ids=None):
        """Élő meccsek lekérése fallback logikával"""
        for provider, key in self.providers:
            try:
                async with FootballAPIClient(provider, key) as client:
                    matches = await client.get_live_matches(league_ids)
                    if matches:
                        logger.info(f"Meccsek lekérve {provider} provider-ből: {len(matches)} meccs")
                        return matches
            except Exception as e:
                logger.warning(f"Hiba {provider} provider-nél: {e}")
                continue
        
        logger.error("Egyetlen provider sem működik!")
        return []

# Példa használat és tesztelés
async def main():
    """Példa használat"""
    # Környezeti változókban kell lennie az API kulcsoknak:
    # export API_FOOTBALL_KEY="your_api_football_key"
    # export FOOTBALL_DATA_KEY="your_football_data_key"  
    # export SPORTMONKS_KEY="your_sportmonks_key"
    
    provider = FootballDataProvider()
    
    # Automatikus provider kiválasztás
    matches = await provider.get_live_matches_with_fallback()
    
    print(f"Talált élő meccsek: {len(matches)}")
    
    for match in matches[:5]:  # Első 5 meccs
        print(f"\n🏆 {match['league']}")
        print(f"⚽ {match['home_team']} vs {match['away_team']}")
        print(f"🕐 {match['time']}' - 📊 {match['score']}")
        
        if match.get('stats'):
            stats = match['stats']
            print(f"📈 Statisztikák:")
            print(f"   Kapura lövések: {stats.get('shots_on_target_home', 0)} - {stats.get('shots_on_target_away', 0)}")
            print(f"   Szögletek: {stats.get('corners_home', 0)} - {stats.get('corners_away', 0)}")
            print(f"   Labdabirtoklás: {stats.get('possession_home', 0)}% - {stats.get('possession_away', 0)}%")

if __name__ == "__main__":
    asyncio.run(main())