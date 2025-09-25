        # Command handlerek hozzáadása
        self.app.add_handler(CommandHandler("import asyncio
import aiohttp
import sqlite3
import json
import logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from bs4 import BeautifulSoup
import re

# Bot konfigurációja
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"
DATABASE_FILE = "football_bot.db"

# Logging beállítása
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

class FootballBot:
    def __init__(self, token):
        self.token = token
        self.app = Application.builder().token(token).build()
        self.init_database()
        self.active_matches = {}
        
        # Football API provider inicializálás
        try:
            from football_api_client import FootballDataProvider
            self.data_provider = FootballDataProvider()
            logger.info("Football API provider inicializálva")
        except ImportError:
            logger.warning("Football API modul nem található, csak scraping lesz elérhető")
            self.data_provider = None
        
    def init_database(self):
        """Adatbázis inicializálása"""
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        
        # Felhasználói beállítások táblája
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Értesítési kritériumok táblája
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS notification_criteria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                match_id TEXT,
                criteria_type TEXT,
                team_filter TEXT,
                value_range TEXT,
                time_range TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES user_settings (user_id)
            )
        ''')
        
        # Mérkőzés adatok táblája
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS match_data (
                match_id TEXT PRIMARY KEY,
                home_team TEXT,
                away_team TEXT,
                league TEXT,
                match_time TEXT,
                status TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Értesítések története
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS notifications_sent (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                match_id TEXT,
                criteria_type TEXT,
                message TEXT,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()
        conn.close()

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Bot indítása és üdvözlés"""
        user_id = update.effective_user.id
        username = update.effective_user.username or update.effective_user.first_name
        
        # Felhasználó regisztrálása
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO user_settings (user_id, username) VALUES (?, ?)",
            (user_id, username)
        )
        conn.commit()
        conn.close()
        
        welcome_message = """
🏈 **Élő Foci Értesítő Bot**

Üdvözöllek! Ezzel a bot-tal beállíthatod, hogy élő foci meccsek során automatikus értesítéseket kapj, ha bizonyos kritériumok teljesülnek.

**Elérhető funkciók:**
⚙️ /settings - Értesítési beállítások
🏆 /matches - Aktuális meccsek
📊 /mystats - Saját statisztikáim
❓ /help - Segítség

Kezdéshez használd a /settings parancsot!
        """
        
        await update.message.reply_text(welcome_message, parse_mode='Markdown')

    async def settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Beállítások menü"""
        keyboard = [
            [InlineKeyboardButton("⏱️ Új kritérium hozzáadása", callback_data="add_criteria")],
            [InlineKeyboardButton("📝 Meglévő kritériumok", callback_data="view_criteria")],
            [InlineKeyboardButton("🏆 Mérkőzések kezelése", callback_data="manage_matches")],
            [InlineKeyboardButton("❌ Minden kritérium törlése", callback_data="delete_all")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        message = "⚙️ **Beállítások**\n\nMit szeretnél csinálni?"
        await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Callback gombok kezelése"""
        query = update.callback_query
        await query.answer()
        
        data = query.data
        
        if data == "add_criteria":
            await self.show_criteria_types(query)
        elif data == "view_criteria":
            await self.show_user_criteria(query)
        elif data == "manage_matches":
            await self.show_active_matches(query)
        elif data.startswith("criteria_"):
            await self.handle_criteria_selection(query, data)
        elif data.startswith("team_filter_"):
            await self.handle_team_filter(query, data)
        elif data.startswith("value_"):
            await self.handle_value_selection(query, data)
        elif data.startswith("time_"):
            await self.handle_time_selection(query, data)
        elif data == "refresh_matches":
            await self.show_active_matches(query)
        elif data == "show_match_stats":
            await self.show_detailed_match_stats(query)
        elif data == "delete_all":
            await self.confirm_delete_all_criteria(query)
        elif data == "confirm_delete_all":
            await self.delete_all_criteria(query)
        elif data == "delete_criteria":
            await self.show_delete_criteria_options(query)
        elif data.startswith("delete_crit_"):
            await self.delete_specific_criteria(query, data)
        elif data == "back_to_settings":
            # Vissza a főmenübe
            await self.show_settings_menu(query)

    async def show_criteria_types(self, query):
        """Kritérium típusok megjelenítése"""
        keyboard = [
            [InlineKeyboardButton("⚽ Kapura lövések", callback_data="criteria_shots_on_target")],
            [InlineKeyboardButton("🎯 Kapura tartó lövések", callback_data="criteria_shots_total")],
            [InlineKeyboardButton("📐 Szögletek", callback_data="criteria_corners")],
            [InlineKeyboardButton("⚡ Veszélyes támadások", callback_data="criteria_dangerous_attacks")],
            [InlineKeyboardButton("⚽ Labdabirtoklás", callback_data="criteria_possession")],
            [InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        message = "📊 **Kritérium típus kiválasztása**\n\nMilyen statisztikára szeretnél értesítést?"
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_criteria_selection(self, query, data):
        """Kritérium kiválasztás kezelése"""
        criteria_type = data.replace("criteria_", "")
        context = query.message.reply_markup  # Ideiglenesen tároljuk
        
        # Csapat szűrő opciók
        if criteria_type == "possession":
            keyboard = [
                [InlineKeyboardButton("🏠 Hazai csapat", callback_data=f"team_filter_{criteria_type}_home")],
                [InlineKeyboardButton("✈️ Vendég csapat", callback_data=f"team_filter_{criteria_type}_away")],
                [InlineKeyboardButton("◀️ Vissza", callback_data="add_criteria")]
            ]
        else:
            keyboard = [
                [InlineKeyboardButton("🏠 Hazai csapat", callback_data=f"team_filter_{criteria_type}_home")],
                [InlineKeyboardButton("✈️ Vendég csapat", callback_data=f"team_filter_{criteria_type}_away")],
                [InlineKeyboardButton("⚽ Mindkét csapat", callback_data=f"team_filter_{criteria_type}_both")],
                [InlineKeyboardButton("◀️ Vissza", callback_data="add_criteria")]
            ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        criteria_names = {
            "shots_on_target": "Kapura lövések",
            "shots_total": "Kapura tartó lövések", 
            "corners": "Szögletek",
            "dangerous_attacks": "Veszélyes támadások",
            "possession": "Labdabirtoklás"
        }
        
        message = f"🎯 **{criteria_names.get(criteria_type)}**\n\nMelyik csapatra vonatkozzon?"
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_team_filter(self, query, data):
        """Csapat szűrő kezelése"""
        parts = data.split("_")
        criteria_type = parts[2]
        team_filter = parts[3]
        
        # Érték tartomány opciók kritérium típus szerint
        value_options = {
            "shots_on_target": ["0-1", "1-2", "2+", "4+", "10+"],
            "shots_total": ["0-1", "1-2", "2+", "4+", "10+"],
            "corners": ["0", "1", "2+", "4+", "8+"],
            "dangerous_attacks": ["5+", "10+", "15+", "20+", "40+"],
            "possession": ["60%+", "70%+", "80%+"]
        }
        
        keyboard = []
        for value in value_options.get(criteria_type, []):
            callback_data = f"value_{criteria_type}_{team_filter}_{value.replace('%', 'pct').replace('+', 'plus')}"
            keyboard.append([InlineKeyboardButton(value, callback_data=callback_data)])
        
        keyboard.append([InlineKeyboardButton("◀️ Vissza", callback_data=f"criteria_{criteria_type}")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        team_names = {"home": "Hazai", "away": "Vendég", "both": "Mindkét"}
        criteria_names = {
            "shots_on_target": "Kapura lövések",
            "shots_total": "Kapura tartó lövések",
            "corners": "Szögletek", 
            "dangerous_attacks": "Veszélyes támadások",
            "possession": "Labdabirtoklás"
        }
        
        message = f"📊 **{criteria_names.get(criteria_type)} - {team_names.get(team_filter)}**\n\nMilyen értéknél szeretnél értesítést?"
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_value_selection(self, query, data):
        """Érték kiválasztás kezelése"""
        parts = data.split("_")
        criteria_type = parts[1]
        team_filter = parts[2] 
        value_range = parts[3].replace("pct", "%").replace("plus", "+")
        
        # Időtartam opciók
        time_options = [
            ("0-15", "0-15 perc"),
            ("15-30", "15-30 perc"), 
            ("30-45", "30-45 perc"),
            ("45-60", "45-60 perc"),
            ("60-75", "60-75 perc"),
            ("75-90", "75-90 perc"),
            ("first_half", "1. félidő (0-45)"),
            ("second_half", "2. félidő (45-90)")
        ]
        
        keyboard = []
        for time_key, time_label in time_options:
            callback_data = f"time_{criteria_type}_{team_filter}_{value_range.replace('%', 'pct').replace('+', 'plus')}_{time_key}"
            keyboard.append([InlineKeyboardButton(time_label, callback_data=callback_data)])
        
        keyboard.append([InlineKeyboardButton("◀️ Vissza", callback_data=f"team_filter_{criteria_type}_{team_filter}")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        message = f"⏰ **Időtartam kiválasztása**\n\nMilyen játékidőben figyeljem a kritériumot?\n\n📊 **Kritérium:** {value_range}"
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_time_selection(self, query, data):
        """Időtartam kiválasztás befejezése és mentése"""
        parts = data.split("_")
        criteria_type = parts[1]
        team_filter = parts[2]
        value_range = parts[3].replace("pct", "%").replace("plus", "+")
        time_range = parts[4]
        
        user_id = query.from_user.id
        
        # Kritérium mentése adatbázisba
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO notification_criteria 
            (user_id, criteria_type, team_filter, value_range, time_range)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, criteria_type, team_filter, value_range, time_range))
        conn.commit()
        conn.close()
        
        # Visszajelzés a felhasználónak
        criteria_names = {
            "shots_on_target": "Kapura lövések",
            "shots_total": "Kapura tartó lövések",
            "corners": "Szögletek",
            "dangerous_attacks": "Veszélyes támadások", 
            "possession": "Labdabirtoklás"
        }
        
        team_names = {"home": "Hazai csapat", "away": "Vendég csapat", "both": "Mindkét csapat"}
        
        time_names = {
            "0-15": "0-15 perc",
            "15-30": "15-30 perc",
            "30-45": "30-45 perc", 
            "45-60": "45-60 perc",
            "60-75": "60-75 perc",
            "75-90": "75-90 perc",
            "first_half": "1. félidő",
            "second_half": "2. félidő"
        }
        
        success_message = f"""
✅ **Kritérium sikeresen beállítva!**

📊 **Típus:** {criteria_names.get(criteria_type)}
👥 **Csapat:** {team_names.get(team_filter)}  
📈 **Érték:** {value_range}
⏰ **Időtartam:** {time_names.get(time_range)}

🔔 Értesítést fogsz kapni, ha ez a kritérium teljesül bármely aktív meccsen!
        """
        
        keyboard = [
            [InlineKeyboardButton("➕ Új kritérium", callback_data="add_criteria")],
            [InlineKeyboardButton("📝 Kritériumaim", callback_data="view_criteria")],
            [InlineKeyboardButton("◀️ Főmenü", callback_data="back_to_settings")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(success_message, reply_markup=reply_markup, parse_mode='Markdown')

    async def show_active_matches(self, query):
        """Aktív meccsek megjelenítése"""
        try:
            matches = await self.get_live_matches()
            
            if not matches:
                message = "🏆 **Aktív meccsek**\n\nJelenleg nincsenek élő meccsek."
                keyboard = [[InlineKeyboardButton("🔄 Frissítés", callback_data="refresh_matches")]]
            else:
                message = "🏆 **Élő meccsek:**\n\n"
                
                for i, match in enumerate(matches[:10], 1):  # Max 10 meccs
                    status_icon = "🟢" if match.get('status') in ['LIVE', '1H', '2H'] else "🟡"
                    message += f"{status_icon} **{i}.** {match['home_team']} vs {match['away_team']}\n"
                    message += f"   📊 {match.get('score', '0-0')} - ⏰ {match.get('time', 0)}'\n"
                    message += f"   🏆 {match.get('league', 'Unknown League')}\n\n"
                
                keyboard = [
                    [InlineKeyboardButton("📊 Statisztikák", callback_data="show_match_stats")],
                    [InlineKeyboardButton("🔄 Frissítés", callback_data="refresh_matches")]
                ]
            
            keyboard.append([InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")])
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Hiba az aktív meccsek megjelenítésekor: {e}")
            error_message = "❌ Hiba történt a meccsek lekérésekor. Próbáld újra később."
            keyboard = [[InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(error_message, reply_markup=reply_markup)

    async def matches_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Meccsek parancs"""
        try:
            matches = await self.get_live_matches()
            
            if not matches:
                message = "🏆 **Élő meccsek**\n\nJelenleg nincsenek élő meccsek."
            else:
                message = "🏆 **Jelenlegi élő meccsek:**\n\n"
                
                for i, match in enumerate(matches[:15], 1):
                    status_icon = "🔴" if match.get('time', 0) > 0 else "🟡"
                    message += f"{status_icon} **{match['home_team']}** vs **{match['away_team']}**\n"
                    message += f"📊 {match.get('score', '0-0')} - ⏰ {match.get('time', 0)}' - 🏆 {match.get('league', 'Unknown')}\n"
                    
                    # Statisztikák ha vannak
                    if match.get('stats'):
                        stats = match['stats']
                        stats_text = []
                        if stats.get('shots_on_target_home') is not None:
                            stats_text.append(f"Kapura: {stats.get('shots_on_target_home', 0)}-{stats.get('shots_on_target_away', 0)}")
                        if stats.get('corners_home') is not None:
                            stats_text.append(f"Szöglet: {stats.get('corners_home', 0)}-{stats.get('corners_away', 0)}")
                        if stats.get('possession_home') is not None:
                            stats_text.append(f"Birtoklás: {stats.get('possession_home', 0)}%-{stats.get('possession_away', 0)}%")
                        
                        if stats_text:
                            message += f"📈 {' | '.join(stats_text)}\n"
                    
                    message += "\n"
            
            await update.message.reply_text(message, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Hiba a meccsek parancsban: {e}")
            await update.message.reply_text("❌ Hiba történt a meccsek lekérésekor.")

    async def mystats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Felhasználó statisztikái"""
        user_id = update.effective_user.id
        
        try:
            conn = sqlite3.connect(DATABASE_FILE)
            cursor = conn.cursor()
            
            # Kritériumok száma
            cursor.execute("SELECT COUNT(*) FROM notification_criteria WHERE user_id = ? AND is_active = 1", (user_id,))
            active_criteria = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM notification_criteria WHERE user_id = ?", (user_id,))
            total_criteria = cursor.fetchone()[0]
            
            # Küldött értesítések
            cursor.execute("SELECT COUNT(*) FROM notifications_sent WHERE user_id = ?", (user_id,))
            total_notifications = cursor.fetchone()[0]
            
            # Ma küldött értesítések
            cursor.execute("""
                SELECT COUNT(*) FROM notifications_sent 
                WHERE user_id = ? AND DATE(sent_at) = DATE('now')
            """, (user_id,))
            today_notifications = cursor.fetchone()[0]
            
            # Leggyakoribb kritérium típus
            cursor.execute("""
                SELECT criteria_type, COUNT(*) as count 
                FROM notification_criteria 
                WHERE user_id = ? 
                GROUP BY criteria_type 
                ORDER BY count DESC 
                LIMIT 1
            """, (user_id,))
            
            favorite_criteria = cursor.fetchone()
            conn.close()
            
            criteria_names = {
                "shots_on_target": "Kapura lövések",
                "shots_total": "Kapura tartó lövések",
                "corners": "Szögletek",
                "dangerous_attacks": "Veszélyes támadások",
                "possession": "Labdabirtoklás"
            }
            
            message = f"""
📊 **Személyes statisztikáid**

🎯 **Kritériumok:**
   • Aktív: {active_criteria}
   • Összes: {total_criteria}

🔔 **Értesítések:**
   • Ma: {today_notifications}
   • Összes: {total_notifications}

❤️ **Kedvenc kritérium:**
   {criteria_names.get(favorite_criteria[0], 'Nincs') if favorite_criteria else 'Nincs beállított kritérium'}

📈 **Átlagos értesítés/nap:**
   {total_notifications / max(1, (datetime.now() - datetime.now().replace(hour=0, minute=0, second=0)).days or 1):.1f}
            """
            
            await update.message.reply_text(message.strip(), parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Hiba a statisztikák lekérésekor: {e}")
    async def show_settings_menu(self, query):
        """Beállítások főmenü megjelenítése"""
        keyboard = [
            [InlineKeyboardButton("⏱️ Új kritérium hozzáadása", callback_data="add_criteria")],
            [InlineKeyboardButton("📝 Meglévő kritériumok", callback_data="view_criteria")],
            [InlineKeyboardButton("🏆 Mérkőzések kezelése", callback_data="manage_matches")],
            [InlineKeyboardButton("❌ Minden kritérium törlése", callback_data="delete_all")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        message = "⚙️ **Beállítások**\n\nMit szeretnél csinálni?"
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def show_detailed_match_stats(self, query):
        """Részletes meccs statisztikák megjelenítése"""
        try:
            matches = await self.get_live_matches()
            
            if not matches:
                message = "📊 **Meccs statisztikák**\n\nNincsenek elérhető élő meccsek."
            else:
                message = "📊 **Részletes statisztikák:**\n\n"
                
                for match in matches[:5]:  # Első 5 meccs részletesen
                    message += f"🏆 **{match['league']}**\n"
                    message += f"⚽ {match['home_team']} vs {match['away_team']}\n"
                    message += f"📊 {match.get('score', '0-0')} - ⏰ {match.get('time', 0)}'\n"
                    
                    if match.get('stats'):
                        stats = match['stats']
                        message += "📈 **Statisztikák:**\n"
                        
                        if stats.get('shots_on_target_home') is not None:
                            message += f"   🎯 Kapura lövések: {stats.get('shots_on_target_home', 0)} - {stats.get('shots_on_target_away', 0)}\n"
                        
                        if stats.get('shots_total_home') is not None:
                            message += f"   ⚽ Összes lövés: {stats.get('shots_total_home', 0)} - {stats.get('shots_total_away', 0)}\n"
                        
                        if stats.get('corners_home') is not None:
                            message += f"   📐 Szögletek: {stats.get('corners_home', 0)} - {stats.get('corners_away', 0)}\n"
                        
                        if stats.get('dangerous_attacks_home') is not None:
                            message += f"   ⚡ Veszélyes támadások: {stats.get('dangerous_attacks_home', 0)} - {stats.get('dangerous_attacks_away', 0)}\n"
                        
                        if stats.get('possession_home') is not None:
                            message += f"   🏆 Labdabirtoklás: {stats.get('possession_home', 0)}% - {stats.get('possession_away', 0)}%\n"
                    
                    message += "\n"
            
            keyboard = [
                [InlineKeyboardButton("🔄 Frissítés", callback_data="show_match_stats")],
                [InlineKeyboardButton("◀️ Vissza", callback_data="manage_matches")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')
            
        except Exception as e:
            logger.error(f"Hiba a részletes statisztikák megjelenítésekor: {e}")
            await query.edit_message_text("❌ Hiba történt a statisztikák lekérésekor.", parse_mode='Markdown')

    async def confirm_delete_all_criteria(self, query):
        """Összes kritérium törlésének megerősítése"""
        user_id = query.from_user.id
        
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM notification_criteria WHERE user_id = ?", (user_id,))
        criteria_count = cursor.fetchone()[0]
        conn.close()
        
        if criteria_count == 0:
            message = "ℹ️ **Nincs mit törölni**\n\nNincsenek beállított kritériumaid."
            keyboard = [[InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")]]
        else:
            message = f"⚠️ **Megerősítés szükséges**\n\nBiztosan törölni szeretnéd mind a {criteria_count} kritériumodat?\n\n❌ **Ez a művelet visszavonhatatlan!**"
            keyboard = [
                [InlineKeyboardButton("✅ Igen, töröld mind", callback_data="confirm_delete_all")],
                [InlineKeyboardButton("❌ Mégsem", callback_data="back_to_settings")]
            ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def delete_all_criteria(self, query):
        """Összes kritérium törlése"""
        user_id = query.from_user.id
        
        try:
            conn = sqlite3.connect(DATABASE_FILE)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM notification_criteria WHERE user_id = ?", (user_id,))
            deleted_count = cursor.rowcount
            conn.commit()
            conn.close()
            
            message = f"✅ **Sikeres törlés**\n\n{deleted_count} kritérium törölve."
            keyboard = [
                [InlineKeyboardButton("➕ Új kritérium hozzáadása", callback_data="add_criteria")],
                [InlineKeyboardButton("◀️ Főmenü", callback_data="back_to_settings")]
            ]
            
        except Exception as e:
            logger.error(f"Hiba a kritériumok törlésekor: {e}")
            message = "❌ **Hiba történt**\n\nNem sikerült törölni a kritériumokat."
            keyboard = [[InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")]]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def show_delete_criteria_options(self, query):
        """Törlendő kritériumok megjelenítése"""
        user_id = query.from_user.id
        
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, criteria_type, team_filter, value_range, time_range, is_active
            FROM notification_criteria 
            WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (user_id,))
        criteria = cursor.fetchall()
        conn.close()
        
        if not criteria:
            message = "ℹ️ **Nincs mit törölni**\n\nNincsenek beállított kritériumaid."
            keyboard = [[InlineKeyboardButton("◀️ Vissza", callback_data="view_criteria")]]
        else:
            message = "🗑️ **Kritérium törlése**\n\nMelyiket szeretnéd törölni?\n\n"
            
            criteria_names = {
                "shots_on_target": "Kapura lövések",
                "shots_total": "Kapura tartó lövések",
                "corners": "Szögletek",
                "dangerous_attacks": "Veszélyes támadások",
                "possession": "Labdabirtoklás"
            }
            
            team_names = {"home": "Hazai", "away": "Vendég", "both": "Mindkét"}
            
            keyboard = []
            for i, (crit_id, crit_type, team_filter, value_range, time_range, is_active) in enumerate(criteria, 1):
                status = "✅" if is_active else "❌"
                label = f"{status} {i}. {criteria_names.get(crit_type)} - {team_names.get(team_filter)} - {value_range}"
                keyboard.append([InlineKeyboardButton(label, callback_data=f"delete_crit_{crit_id}")])
            
            keyboard.append([InlineKeyboardButton("◀️ Vissza", callback_data="view_criteria")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def delete_specific_criteria(self, query, data):
        """Specifikus kritérium törlése"""
        criteria_id = int(data.replace("delete_crit_", ""))
        user_id = query.from_user.id
        
        try:
            conn = sqlite3.connect(DATABASE_FILE)
            cursor = conn.cursor()
            
            # Kritérium adatok lekérése a törlés előtt
            cursor.execute('''
                SELECT criteria_type, team_filter, value_range, time_range
                FROM notification_criteria 
                WHERE id = ? AND user_id = ?
            ''', (criteria_id, user_id))
            
            criteria_data = cursor.fetchone()
            
            if not criteria_data:
                message = "❌ **Hiba**\n\nA kritérium nem található vagy nem a tiéd."
            else:
                # Törlés végrehajtása
                cursor.execute("DELETE FROM notification_criteria WHERE id = ? AND user_id = ?", (criteria_id, user_id))
                conn.commit()
                
                if cursor.rowcount > 0:
                    criteria_names = {
                        "shots_on_target": "Kapura lövések",
                        "shots_total": "Kapura tartó lövések",
                        "corners": "Szögletek",
                        "dangerous_attacks": "Veszélyes támadások",
                        "possession": "Labdabirtoklás"
                    }
                    
                    team_names = {"home": "Hazai", "away": "Vendég", "both": "Mindkét"}
                    
                    crit_type, team_filter, value_range, time_range = criteria_data
                    message = f"✅ **Kritérium törölve**\n\n📊 **Törölt kritérium:**\n{criteria_names.get(crit_type)} - {team_names.get(team_filter)} - {value_range} ({time_range})"
                else:
                    message = "❌ **Hiba történt**\n\nNem sikerült törölni a kritériumot."
            
            conn.close()
            
            keyboard = [
                [InlineKeyboardButton("🗑️ További törlés", callback_data="delete_criteria")],
                [InlineKeyboardButton("📝 Kritériumaim", callback_data="view_criteria")],
                [InlineKeyboardButton("◀️ Főmenü", callback_data="back_to_settings")]
            ]
            
        except Exception as e:
            logger.error(f"Hiba a kritérium törlésekor: {e}")
            message = "❌ **Hiba történt**\n\nNem sikerült törölni a kritériumot."
            keyboard = [[InlineKeyboardButton("◀️ Vissza", callback_data="delete_criteria")]]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Segítség parancs"""
        help_message = """
🤖 **Foci Értesítő Bot - Segítség**

**Parancsok:**
/start - Bot indítása és regisztráció
/settings - Értesítési beállítások menü
/matches - Aktuális élő meccsek listája
/mystats - Személyes használati statisztikák
/help - Ez a segítség

**Beállítható kritériumok:**

⚽ **Kapura lövések**: 0-1, 1-2, 2+, 4+, 10+
🎯 **Kapura tartó lövések**: 0-1, 1-2, 2+, 4+, 10+
📐 **Szögletek**: 0, 1, 2+, 4+, 8+
⚡ **Veszélyes támadások**: 5+, 10+, 15+, 20+, 40+
🏆 **Labdabirtoklás**: 60%+, 70%+, 80%+

**Időtartományok:**
• 0-15, 15-30, 30-45, 45-60, 60-75, 75-90 perc
• 1. félidő (0-45), 2. félidő (45-90)

**Csapat szűrés:**
• Hazai csapat - csak a hazai csapat statisztikái
• Vendég csapat - csak a vendég csapat statisztikái  
• Mindkét csapat - összesített statisztikák

**Használat:**
1. Használd a /settings parancsot
2. Adj hozzá kritériumokat a menü segítségével
3. A bot automatikusan értesít téged, ha teljesül egy kritérium

**Tippek:**
• Több kritériumot is beállíthatsz
• A kritériumok különböző meccseken is működnek
• Az értesítések valós időben érkeznek
• Bármikor módosíthatod a beállításaidat

Ha problémád van, használd újra a /start parancsot!
        """
        
        await update.message.reply_text(help_message.strip(), parse_mode='Markdown')
        """Felhasználó kritériumainak megjelenítése"""
        user_id = query.from_user.id
        
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, criteria_type, team_filter, value_range, time_range, is_active
            FROM notification_criteria 
            WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (user_id,))
        criteria = cursor.fetchall()
        conn.close()
        
        if not criteria:
            message = "📝 **Kritériumaid**\n\nMég nincsenek beállított kritériumaid."
            keyboard = [[InlineKeyboardButton("➕ Első kritérium hozzáadása", callback_data="add_criteria")]]
        else:
            message = "📝 **Aktív kritériumaid:**\n\n"
            
            criteria_names = {
                "shots_on_target": "Kapura lövések",
                "shots_total": "Kapura tartó lövések", 
                "corners": "Szögletek",
                "dangerous_attacks": "Veszélyes támadások",
                "possession": "Labdabirtoklás"
            }
            
            team_names = {"home": "Hazai", "away": "Vendég", "both": "Mindkét"}
            
            for i, (crit_id, crit_type, team_filter, value_range, time_range, is_active) in enumerate(criteria, 1):
                status = "✅" if is_active else "❌"
                message += f"{status} **{i}.** {criteria_names.get(crit_type)} - {team_names.get(team_filter)} - {value_range} ({time_range})\n"
            
            keyboard = [
                [InlineKeyboardButton("➕ Új kritérium", callback_data="add_criteria")],
                [InlineKeyboardButton("🗑️ Kritérium törlése", callback_data="delete_criteria")]
            ]
        
        keyboard.append([InlineKeyboardButton("◀️ Vissza", callback_data="back_to_settings")])
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')

    async def get_live_matches(self):
        """Élő meccsek lekérése (API vagy scraping)"""
        try:
            # Először API-val próbálkozunk
            if hasattr(self, 'data_provider'):
                matches = await self.data_provider.get_live_matches_with_fallback()
                if matches:
                    return matches
            
            # Ha API nem működik, fallback scraping-re
            from flashscore_scraper import FlashScoreScraper
            
            async with FlashScoreScraper() as scraper:
                matches = await scraper.get_live_matches()
                return matches
                
        except Exception as e:
            logger.error(f"Hiba az élő meccsek lekérésekor: {e}")
            return []

    async def check_criteria_and_notify(self):
        """Kritériumok ellenőrzése és értesítések küldése"""
        matches = await self.get_live_matches()
        
        if not matches:
            logger.warning("Nincs elérhető élő meccs")
            return
        
        logger.info(f"Ellenőrzés alatt: {len(matches)} élő meccs")
        
        for match in matches:
            await self.process_match_criteria(match)

    async def process_match_criteria(self, match):
        """Egy meccs kritériumainak feldolgozása"""
        conn = sqlite3.connect(DATABASE_FILE)
        cursor = conn.cursor()
        
        # Aktív kritériumok lekérése
        cursor.execute('''
            SELECT user_id, id, criteria_type, team_filter, value_range, time_range
            FROM notification_criteria
            WHERE is_active = 1
        ''')
        
        criteria_list = cursor.fetchall()
        conn.close()
        
        current_time = int(match.get('time', 0))
        
        for user_id, crit_id, criteria_type, team_filter, value_range, time_range in criteria_list:
            if self.should_check_criteria(current_time, time_range):
                if self.criteria_met(match, criteria_type, team_filter, value_range):
                    await self.send_notification(user_id, match, criteria_type, team_filter, value_range)

    def should_check_criteria(self, current_time, time_range):
        """Ellenőrzi hogy az adott időtartományban vagyunk-e"""
        time_ranges = {
            "0-15": (0, 15),
            "15-30": (15, 30),
            "30-45": (30, 45), 
            "45-60": (45, 60),
            "60-75": (60, 75),
            "75-90": (75, 90),
            "first_half": (0, 45),
            "second_half": (45, 90)
        }
        
        if time_range in time_ranges:
            min_time, max_time = time_ranges[time_range]
            return min_time <= current_time <= max_time
        
        return True

    def criteria_met(self, match, criteria_type, team_filter, value_range):
        """Ellenőrzi hogy teljesül-e a kritérium"""
        stats = match.get('stats', {})
        
        # Érték kinyerése a tartományból
        if '+' in value_range:
            target_value = int(value_range.replace('+', ''))
            compare_fn = lambda x: x >= target_value
        elif '%+' in value_range:
            target_value = int(value_range.replace('%+', ''))
            compare_fn = lambda x: x >= target_value
        elif '-' in value_range:
            min_val, max_val = map(int, value_range.split('-'))
            compare_fn = lambda x: min_val <= x <= max_val
        else:
            target_value = int(value_range)
            compare_fn = lambda x: x == target_value
        
        # Statisztika értékének lekérése
        stat_key_map = {
            'shots_on_target': ['shots_on_target_home', 'shots_on_target_away'],
            'shots_total': ['shots_total_home', 'shots_total_away'],
            'corners': ['corners_home', 'corners_away'],
            'dangerous_attacks': ['dangerous_attacks_home', 'dangerous_attacks_away'],
            'possession': ['possession_home', 'possession_away']
        }
        
        stat_keys = stat_key_map.get(criteria_type, [])
        
        if team_filter == 'both':
            total_value = sum(stats.get(key, 0) for key in stat_keys)
            return compare_fn(total_value)
        elif team_filter == 'home' and len(stat_keys) > 0:
            return compare_fn(stats.get(stat_keys[0], 0))
        elif team_filter == 'away' and len(stat_keys) > 1:
            return compare_fn(stats.get(stat_keys[1], 0))
        
        return False

    async def send_notification(self, user_id, match, criteria_type, team_filter, value_range):
        """Értesítés küldése a felhasználónak"""
        try:
            criteria_names = {
                "shots_on_target": "kapura lövés",
                "shots_total": "kapura tartó lövés",
                "corners": "szöglet", 
                "dangerous_attacks": "veszélyes támadás",
                "possession": "labdabirtoklás"
            }
            
            team_names = {"home": "hazai csapat", "away": "vendég csapat", "both": "összesen"}
            
            message = f"""
🚨 **KRITÉRIUM TELJESÜLT!**

⚽ **Meccs:** {match['home_team']} vs {match['away_team']}
🏆 **Liga:** {match['league']}
⏰ **Játékidő:** {match['time']}'
📊 **Eredmény:** {match.get('score', 'N/A')}

📈 **Kritérium:** {criteria_names.get(criteria_type)} - {team_names.get(team_filter)} - {value_range}
            """
            
            await self.app.bot.send_message(chat_id=user_id, text=message, parse_mode='Markdown')
            
            # Értesítés mentése adatbázisba
            conn = sqlite3.connect(DATABASE_FILE)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO notifications_sent (user_id, match_id, criteria_type, message)
                VALUES (?, ?, ?, ?)
            ''', (user_id, match['match_id'], criteria_type, message))
            conn.commit()
            conn.close()
            
        except Exception as e:
            logger.error(f"Hiba az értesítés küldésekor: {e}")

    async def start_monitoring(self):
        """Monitoring indítása"""
        while True:
            try:
                await self.check_criteria_and_notify()
                await asyncio.sleep(30)  # 30 másodpercenként ellenőriz
            except Exception as e:
                logger.error(f"Hiba a monitoring során: {e}")
                await asyncio.sleep(60)  # Hiba esetén 1 perc várakozás

    def run(self):
        """Bot indítása"""
        # Command handlerek hozzáadása
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("settings", self.settings))
        self.app.add_handler(CommandHandler("matches", self.matches_command))
        self.app.add_handler(CommandHandler("mystats", self.mystats_command))
        self.app.add_handler(CommandHandler("help", self.help_command))
        self.app.add_handler(CallbackQueryHandler(self.handle_callback))
        
        # Monitoring task indítása
        asyncio.create_task(self.start_monitoring())
        
        # Bot futtatása
        print("🤖 Football bot elindult...")
        self.app.run_polling()

if __name__ == "__main__":
    # Bot token beállítása (kérj egy tokent a @BotFather-től)
    TOKEN = "YOUR_BOT_TOKEN_HERE"  # Cseréld ki a saját tokenedre
    
    bot = FootballBot(TOKEN)
    bot.run()
