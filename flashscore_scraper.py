import aiohttp
import asyncio
import json
import re
import logging
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from datetime import datetime
import time

logger = logging.getLogger(__name__)

class FlashScoreScraper:
    def __init__(self):
        self.base_url = "https://www.flashscore.com"
        self.session = None
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9,hu;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Cache-Control': 'max-age=0'
        }
        
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300, use_dns_cache=True)
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        self.session = aiohttp.ClientSession(
            connector=connector,
            timeout=timeout,
            headers=self.headers
        )
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def get_live_matches(self):
        """Élő meccsek lekérése FlashScore-ról"""
        try:
            # Főoldal lekérése
            url = f"{self.base_url}/football/"
            
            async with self.session.get(url) as response:
                if response.status != 200:
                    logger.error(f"HTTP {response.status} hiba a főoldal betöltésekor")
                    return []
                
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                # FlashScore dinamikus tartalmat tölt be, ezért keresni kell az AJAX endpoint-okat
                matches = await self._parse_live_matches(soup, html)
                
                # Ha nincsenek meccsek a főoldalon, próbálkozzunk az élő eredmények oldalával
                if not matches:
                    live_url = f"{self.base_url}/football/livescore/"
                    matches = await self._get_live_scores_page(live_url)
                
                return matches
                
        except Exception as e:
            logger.error(f"Hiba az élő meccsek lekérésekor: {e}")
            return []

    async def _parse_live_matches(self, soup, html):
        """HTML-ből élő meccsek kinyerése"""
        matches = []
        
        try:
            # FlashScore specifikus selectorok
            match_elements = soup.find_all(['div'], class_=re.compile(r'event__match|sportName'))
            
            for element in match_elements:
                match_data = await self._extract_match_data(element)
                if match_data:
                    matches.append(match_data)
            
            # JavaScript változókból való kinyerés
            script_matches = self._extract_from_scripts(html)
            matches.extend(script_matches)
            
            return matches
            
        except Exception as e:
            logger.error(f"Hiba a meccsek parse-olásakor: {e}")
            return []

    async def _get_live_scores_page(self, url):
        """Külön élő eredmények oldal feldolgozása"""
        try:
            async with self.session.get(url) as response:
                if response.status != 200:
                    return []
                
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                matches = []
                
                # Élő meccseket tartalmazó konténerek keresése
                live_containers = soup.find_all(['div', 'tr'], class_=re.compile(r'live|inplay|event'))
                
                for container in live_containers:
                    match_data = await self._extract_match_data(container)
                    if match_data and match_data.get('status') in ['LIVE', 'IN_PLAY', '1H', '2H']:
                        # Részletes statisztikák lekérése
                        detailed_match = await self._get_match_details(match_data['match_id'])
                        if detailed_match:
                            matches.append(detailed_match)
                
                return matches
                
        except Exception as e:
            logger.error(f"Hiba az élő eredmények oldalon: {e}")
            return []

    async def _extract_match_data(self, element):
        """Egyedi meccs adatok kinyerése HTML elemből"""
        try:
            match_data = {}
            
            # Csapat nevek
            home_team = element.find(class_=re.compile(r'home|participant.*home'))
            away_team = element.find(class_=re.compile(r'away|participant.*away'))
            
            if home_team and away_team:
                match_data['home_team'] = home_team.get_text(strip=True)
                match_data['away_team'] = away_team.get_text(strip=True)
            else:
                return None
            
            # Meccs ID
            match_id = element.get('id') or element.get('data-id') or element.get('data-match-id')
            if match_id:
                match_data['match_id'] = match_id
            else:
                # Generált ID csapat nevek alapján
                match_data['match_id'] = f"{match_data['home_team']}_{match_data['away_team']}_{int(time.time())}"
            
            # Játékidő
            time_element = element.find(class_=re.compile(r'time|minute|clock'))
            if time_element:
                time_text = time_element.get_text(strip=True)
                match_data['time'] = self._parse_match_time(time_text)
            
            # Eredmény
            score_element = element.find(class_=re.compile(r'score|result'))
            if score_element:
                match_data['score'] = score_element.get_text(strip=True)
            
            # Liga
            league_element = element.find_parent().find(class_=re.compile(r'league|tournament|category'))
            if league_element:
                match_data['league'] = league_element.get_text(strip=True)
            
            # Státusz
            status_element = element.find(class_=re.compile(r'status|live'))
            if status_element:
                match_data['status'] = status_element.get_text(strip=True)
            elif match_data.get('time'):
                match_data['status'] = 'LIVE'
            
            return match_data if match_data.get('home_team') and match_data.get('away_team') else None
            
        except Exception as e:
            logger.error(f"Hiba a meccs adatok kinyerésekor: {e}")
            return None

    def _parse_match_time(self, time_text):
        """Játékidő parse-olása"""
        try:
            # Különböző formátumok kezelése: "75'", "75", "HT", "FT"
            if "'" in time_text:
                return int(time_text.replace("'", ""))
            elif time_text.isdigit():
                return int(time_text)
            elif time_text in ['HT', 'HALF TIME']:
                return 45
            elif time_text in ['FT', 'FULL TIME']:
                return 90
            else:
                # Regex próbálkozás
                match = re.search(r'(\d+)', time_text)
                return int(match.group(1)) if match else 0
        except:
            return 0

    def _extract_from_scripts(self, html):
        """JavaScript változókból meccs adatok kinyerése"""
        matches = []
        try:
            # Keresés JavaScript objektumokra
            script_patterns = [
                r'window\.PAGE_DATA\s*=\s*({.*?});',
                r'var\s+matches\s*=\s*(\[.*?\]);',
                r'window\.initialData\s*=\s*({.*?});'
            ]
            
            for pattern in script_patterns:
                matches_found = re.search(pattern, html, re.DOTALL)
                if matches_found:
                    try:
                        data = json.loads(matches_found.group(1))
                        extracted = self._process_json_data(data)
                        matches.extend(extracted)
                    except json.JSONDecodeError:
                        continue
            
            return matches
        except Exception as e:
            logger.error(f"Hiba a script feldolgozásakor: {e}")
            return []

    def _process_json_data(self, data):
        """JSON adatok feldolgozása"""
        matches = []
        try:
            if isinstance(data, dict):
                # Rekurzív keresés meccs adatokra
                for key, value in data.items():
                    if key in ['matches', 'events', 'games']:
                        if isinstance(value, list):
                            for item in value:
                                match = self._parse_json_match(item)
                                if match:
                                    matches.append(match)
                    elif isinstance(value, (dict, list)):
                        matches.extend(self._process_json_data(value))
            elif isinstance(data, list):
                for item in data:
                    match = self._parse_json_match(item)
                    if match:
                        matches.append(match)
        except Exception as e:
            logger.error(f"Hiba a JSON adatok feldolgozásakor: {e}")
        
        return matches

    def _parse_json_match(self, item):
        """Egyedi JSON meccs objektum parse-olása"""
        try:
            if not isinstance(item, dict):
                return None
            
            match_data = {}
            
            # Különböző mezőnevek próbálása
            home_keys = ['homeTeam', 'home_team', 'participant1', 'team1']
            away_keys = ['awayTeam', 'away_team', 'participant2', 'team2']
            
            for key in home_keys:
                if key in item:
                    match_data['home_team'] = str(item[key])
                    break
            
            for key in away_keys:
                if key in item:
                    match_data['away_team'] = str(item[key])
                    break
            
            if not (match_data.get('home_team') and match_data.get('away_team')):
                return None
            
            # További adatok
            match_data['match_id'] = str(item.get('id', f"{match_data['home_team']}_{match_data['away_team']}"))
            match_data['time'] = item.get('time', item.get('minute', 0))
            match_data['score'] = item.get('score', item.get('result', '0-0'))
            match_data['league'] = item.get('league', item.get('tournament', 'Unknown'))
            match_data['status'] = item.get('status', 'LIVE')
            
            return match_data
        except Exception as e:
            logger.error(f"Hiba a JSON meccs parse-olásakor: {e}")
            return None

    async def _get_match_details(self, match_id):
        """Részletes meccs statisztikák lekérése"""
        try:
            # FlashScore meccs részletek URL
            detail_url = f"{self.base_url}/match/{match_id}/"
            
            async with self.session.get(detail_url) as response:
                if response.status != 200:
                    return None
                
                html = await response.text()
                soup = BeautifulSoup(html, 'html.parser')
                
                stats = await self._parse_match_stats(soup, html)
                
                return {
                    'match_id': match_id,
                    'stats': stats,
                    'last_updated': datetime.now().isoformat()
                }
                
        except Exception as e:
            logger.error(f"Hiba a meccs részletek lekérésekor ({match_id}): {e}")
            return None

    async def _parse_match_stats(self, soup, html):
        """Meccs statisztikák parse-olása"""
        stats = {}
        
        try:
            # Statisztika táblázat keresése
            stat_elements = soup.find_all(['div', 'span', 'td'], class_=re.compile(r'stat|statistic'))
            
            stat_mappings = {
                'shots on target': ['shots_on_target_home', 'shots_on_target_away'],
                'shots': ['shots_total_home', 'shots_total_away'],
                'corner kicks': ['corners_home', 'corners_away'],
                'corners': ['corners_home', 'corners_away'],
                'dangerous attacks': ['dangerous_attacks_home', 'dangerous_attacks_away'],
                'possession': ['possession_home', 'possession_away'],
                'ball possession': ['possession_home', 'possession_away']
            }
            
            for element in stat_elements:
                text = element.get_text(strip=True).lower()
                
                for stat_name, keys in stat_mappings.items():
                    if stat_name in text:
                        # Értékek keresése a szomszédos elemekben
                        values = self._extract_stat_values(element)
                        if len(values) >= 2:
                            stats[keys[0]] = values[0]
                            stats[keys[1]] = values[1]
            
            # JavaScript változókból statisztikák
            script_stats = self._extract_stats_from_scripts(html)
            stats.update(script_stats)
            
            return stats
            
        except Exception as e:
            logger.error(f"Hiba a statisztikák parse-olásakor: {e}")
            return {}

    def _extract_stat_values(self, element):
        """Statisztika értékek kinyerése"""
        values = []
        
        try:
            # Szülő vagy szomszédos elemek keresése
            parent = element.find_parent()
            if parent:
                numbers = re.findall(r'\d+', parent.get_text())
                values = [int(n) for n in numbers]
            
            # Ha nincs eredmény, próbálkozás a következő elemekkel
            if not values:
                next_elements = element.find_next_siblings(limit=3)
                for elem in next_elements:
                    numbers = re.findall(r'\d+', elem.get_text())
                    if numbers:
                        values.extend([int(n) for n in numbers])
                        if len(values) >= 2:
                            break
            
            return values[:2]  # Csak az első két érték
            
        except Exception as e:
            logger.error(f"Hiba az értékek kinyerésekor: {e}")
            return []

    def _extract_stats_from_scripts(self, html):
        """Statisztikák kinyerése JavaScript-ből"""
        stats = {}
        
        try:
            # Statisztika objektumok keresése
            patterns = [
                r'statistics["\']?\s*:\s*({.*?})',
                r'stats["\']?\s*:\s*({.*?})',
                r'matchStats["\']?\s*:\s*({.*?})'
            ]
            
            for pattern in patterns:
                match = re.search(pattern, html, re.DOTALL)
                if match:
                    try:
                        stat_data = json.loads(match.group(1))
                        processed_stats = self._process_stat_json(stat_data)
                        stats.update(processed_stats)
                    except json.JSONDecodeError:
                        continue
            
            return stats
            
        except Exception as e:
            logger.error(f"Hiba a script statisztikák kinyerésekor: {e}")
            return {}

    def _process_stat_json(self, data):
        """JSON statisztika adatok feldolgozása"""
        stats = {}
        
        try:
            if isinstance(data, dict):
                for key, value in data.items():
                    if isinstance(value, list) and len(value) >= 2:
                        # [home_value, away_value] formátum
                        if 'shot' in key.lower() and 'target' in key.lower():
                            stats['shots_on_target_home'] = int(value[0])
                            stats['shots_on_target_away'] = int(value[1])
                        elif 'shot' in key.lower():
                            stats['shots_total_home'] = int(value[0])
                            stats['shots_total_away'] = int(value[1])
                        elif 'corner' in key.lower():
                            stats['corners_home'] = int(value[0])
                            stats['corners_away'] = int(value[1])
                        elif 'possession' in key.lower():
                            stats['possession_home'] = int(value[0])
                            stats['possession_away'] = int(value[1])
                        elif 'dangerous' in key.lower():
                            stats['dangerous_attacks_home'] = int(value[0])
                            stats['dangerous_attacks_away'] = int(value[1])
            
            return stats
            
        except Exception as e:
            logger.error(f"Hiba a statisztika JSON feldolgozásakor: {e}")
            return {}

# Példa használatra
async def main():
    async with FlashScoreScraper() as scraper:
        matches = await scraper.get_live_matches()
        
        for match in matches:
            print(f"Meccs: {match.get('home_team')} vs {match.get('away_team')}")
            print(f"Idő: {match.get('time')}' - Eredmény: {match.get('score')}")
            print(f"Liga: {match.get('league')}")
            
            if 'stats' in match:
                stats = match['stats']
                print(f"Kapura lövések: {stats.get('shots_on_target_home', 0)} - {stats.get('shots_on_target_away', 0)}")
                print(f"Szögletek: {stats.get('corners_home', 0)} - {stats.get('corners_away', 0)}")
                print(f"Labdabirtoklás: {stats.get('possession_home', 0)}% - {stats.get('possession_away', 0)}%")
            
            print("-" * 50)

if __name__ == "__main__":
    asyncio.run(main())
