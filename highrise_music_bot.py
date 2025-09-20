#!/usr/bin/env python3
"""
Highrise Music Bot with YouTube Live Streaming and Zeno.fm Integration
Connects to Highrise virtual world and provides music streaming functionality
"""

import asyncio
import logging
import json
import os
import threading
import time
from typing import Optional, Dict, Any
from urllib.parse import urlparse, parse_qs

import aiohttp
import requests
from sseclient import SSEClient

from highrise import BaseBot, User, Position
from highrise.models import SessionMetadata, AnchorPosition
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class HighriseMusicBot(BaseBot):
    """
    Advanced Highrise bot with YouTube live streaming and Zeno.fm integration
    """
    
    def __init__(self):
        super().__init__()
        
        # Bot configuration from environment variables
        self.ROOM_ID = os.getenv('HIGHRISE_ROOM_ID')
        self.BOT_TOKEN = os.getenv('HIGHRISE_BOT_TOKEN')
        self.BOT_ID = os.getenv('HIGHRISE_BOT_ID')
        
        # Validate required environment variables
        if not all([self.ROOM_ID, self.BOT_TOKEN]):
            raise ValueError("Missing required environment variables: HIGHRISE_ROOM_ID, HIGHRISE_BOT_TOKEN")
        self.ZENO_STREAM_URL = "https://stream.zeno.fm/wqnjrwbxbxttv"
        
        # Extract Zeno station ID from URL
        self.ZENO_STATION_ID = "wqnjrwbxbxttv"
        self.ZENO_METADATA_URL = f"https://api.zeno.fm/mounts/metadata/subscribe/{self.ZENO_STATION_ID}"
        
        # YouTube API configuration
        self.YOUTUBE_SCOPES = [
            'https://www.googleapis.com/auth/youtube.readonly',
            'https://www.googleapis.com/auth/youtube'
        ]
        self.youtube_service = None
        
        # Bot state
        self.current_track = None
        
        # Command prefix
        self.PLAY_COMMAND = "!play"
        
        # Store main event loop for thread communication
        self._main_loop = None
        
        # Owner management system
        self.OWNERS_FILE = "owners.txt"
        self.TEMP_PERMISSIONS_FILE = "temp_permissions.txt"
        self.owners = set()
        self.temp_skip_permissions = set()  # المستخدمين الذين لديهم صلاحية skip مؤقتة
        
        # تحميل قائمة المالكين
        self.load_owners()
        
        logger.info("Highrise Music Bot initialized")
    
    def load_owners(self):
        """تحميل قائمة المالكين من الملف"""
        try:
            if os.path.exists(self.OWNERS_FILE):
                with open(self.OWNERS_FILE, 'r', encoding='utf-8') as f:
                    for line in f:
                        owner = line.strip()
                        if owner:
                            self.owners.add(owner)
                logger.info(f"تم تحميل {len(self.owners)} مالك من الملف")
            else:
                # إنشاء ملف المالكين مع المالك الافتراضي
                self.owners.add("1Sweetei1")  # المالك الافتراضي
                self.save_owners()
                logger.info("تم إنشاء ملف المالكين مع المالك الافتراضي")
        except Exception as e:
            logger.error(f"خطأ في تحميل المالكين: {e}")
    
    def save_owners(self):
        """حفظ قائمة المالكين في الملف"""
        try:
            with open(self.OWNERS_FILE, 'w', encoding='utf-8') as f:
                for owner in self.owners:
                    f.write(f"{owner}\n")
            logger.info(f"تم حفظ {len(self.owners)} مالك في الملف")
        except Exception as e:
            logger.error(f"خطأ في حفظ المالكين: {e}")
    
    def is_owner(self, username: str) -> bool:
        """التحقق من كون المستخدم مالك"""
        return username in self.owners
    
    def has_skip_permission(self, username: str) -> bool:
        """التحقق من وجود صلاحية skip للمستخدم"""
        return self.is_owner(username) or username in self.temp_skip_permissions
    
    def add_temp_skip_permission(self, username: str):
        """إعطاء صلاحية skip مؤقتة"""
        self.temp_skip_permissions.add(username)
        logger.info(f"تم إعطاء صلاحية skip مؤقتة لـ: {username}")
    
    def remove_temp_skip_permission(self, username: str):
        """إزالة صلاحية skip المؤقتة"""
        self.temp_skip_permissions.discard(username)
        logger.info(f"تم إزالة صلاحية skip المؤقتة من: {username}")
    
    async def on_start(self, session_metadata: SessionMetadata) -> None:
        """Called when the bot starts"""
        logger.info("🎵 Highrise Music Bot starting...")
        
        # Store the main event loop
        self._main_loop = asyncio.get_running_loop()
        
        # Setup YouTube API if credentials are available
        if os.path.exists('credentials.json'):
            await self.setup_youtube_api()
        
        # Start Zeno.fm metadata monitoring
        self.start_zeno_monitoring()
        
        # Start song notification monitoring
        self.start_song_notification_monitoring()
        
        # Send welcome message to room
        await self.highrise.chat("🎶 بوت الموسيقى متصل الآن!")
        await self.highrise.chat("🎧 استخدم !listen للحصول على روابط الاستماع")
        await self.highrise.chat("🎵 استخدم !play <اسم الأغنية> للبحث عن رابطها")
        
        logger.info("✅ Bot started successfully")
    
    async def on_chat(self, user: User, message: str) -> None:
        """Handle chat messages and commands"""
        try:
            logger.info(f"Chat from {user.username}: {message}")
            logger.info(f"Message lower: '{message.lower()}'")
            logger.info(f"Play command: '{self.PLAY_COMMAND}'")
            logger.info(f"Starts with play command? {message.lower().startswith(self.PLAY_COMMAND)}")
            
            # Handle play command
            if message.lower().startswith(self.PLAY_COMMAND):
                logger.info("Entering handle_play_command")
                await self.handle_play_command(user, message)
            
            # Handle owner management commands
            elif message.lower().startswith("addowner "):
                await self.handle_add_owner(user, message)
            
            elif message.lower().startswith("delowner "):
                await self.handle_del_owner(user, message)
            
            # Handle skip command - support !skip or !skip <number>
            elif message.lower().startswith("!skip"):
                await self.handle_skip_command(user, message)
            
            # Handle free permission command
            elif message.lower().startswith("free@") and message.lower().endswith(" skip"):
                await self.handle_free_skip_permission(user, message)
            
            # Handle other commands
            elif message.lower() == "!help":
                await self.show_help()
            
            elif message.lower() == "!listen":
                await self.show_listen_info()
            
            elif message.lower() == "!nowplaying":
                await self.show_current_track()
                
            elif message.lower() == "!queue":
                await self.show_queue()
                
        except Exception as e:
            logger.error(f"Error handling chat message: {e}")
            await self.highrise.chat(f"❌ Error processing command: {str(e)}")
    
    async def handle_skip_command(self, user: User, message: str = "!skip") -> None:
        """Handle skip command - simplified and direct"""
        try:
            # التحقق من صلاحية الـ skip
            if not self.has_skip_permission(user.username):
                await self.highrise.chat("❌ ما عندك صلاحية للتخطي")
                return

            # قراءة قائمة الانتظار الحالية
            queue = await self.get_current_queue()
            
            if not queue:
                await self.highrise.chat("📭 لا توجد أغاني في القائمة")
                return

            # احذف الأغنية الحالية من الطابور
            skipped_song = queue[0] if queue else "أغنية غير معروفة"
            
            # حذف الأغنية الأولى من queue.txt
            if len(queue) > 1:
                remaining_songs = queue[1:]  # كل الأغاني عدا الأولى
                with open("queue.txt", "w", encoding="utf-8") as f:
                    for song in remaining_songs:
                        f.write(f"{song}\n")
            else:
                # إذا لم تبقى أغاني، امسح الملف
                with open("queue.txt", "w", encoding="utf-8") as f:
                    f.write("")

            # أوقف التشغيل الحالي فوراً بإرسال أمر SKIP للبث
            with open("skip_command.txt", "w", encoding="utf-8") as f:
                f.write("SKIP\n")
            
            # إزالة الصلاحية المؤقتة إذا كانت موجودة
            if user.username in self.temp_skip_permissions:
                self.remove_temp_skip_permission(user.username)

            # إرسال رسالة النجاح
            updated_queue = await self.get_current_queue()
            if updated_queue:
                await self.highrise.chat(f"⏭️ تم تخطي: **{skipped_song}** → التشغيل التالي: **{updated_queue[0]}**")
            else:
                await self.highrise.chat(f"⏭️ تم تخطي: **{skipped_song}**، القائمة الآن فارغة")
                
            logger.info(f"تم تخطي '{skipped_song}' بواسطة {user.username}")
            
        except Exception as e:
            logger.error(f"خطأ في معالجة أمر skip: {e}")
            await self.highrise.chat("❌ خطأ في تنفيذ أمر skip")

    async def handle_play_command(self, user: User, message: str) -> None:
        """Handle music play requests by writing to queue.txt for streamer.py"""
        try:
            logger.info(f"Processing play command from {user.username}: {message}")
            
            # Extract song query from command
            query = message[len(self.PLAY_COMMAND):].strip()
            logger.info(f"Extracted query: '{query}'")
            
            if not query:
                logger.info("No query provided, sending error message")
                await self.highrise.chat("❌ الرجاء كتابة اسم الأغنية بعد !play")
                return
            
            # Write request to queue.txt for streamer.py to process
            try:
                with open("queue.txt", "a", encoding="utf-8") as f:
                    f.write(f"{query}\n")
                logger.info(f"Added to queue.txt: {query}")
            except Exception as file_error:
                logger.error(f"Error writing to queue.txt: {file_error}")
                await self.highrise.chat("❌ خطأ في إضافة الطلب للقائمة")
                return
            
            # Confirm request
            logger.info(f"Sending confirmation message for {user.username}")
            try:
                await self.highrise.chat(f"✅ تم بدء تشغيل: {query}")
                await self.highrise.chat(f"🎵 المدة المتوقعة: 3-4 دقائق")
                await self.highrise.chat(f"🎧 بواسطة: {user.username}")
                logger.info("Confirmation messages sent successfully")
            except Exception as chat_error:
                logger.error(f"Error sending chat messages: {chat_error}")
                
        except Exception as e:
            logger.error(f"Error handling play command: {e}")
            await self.highrise.chat(f"❌ خطأ في معالجة الطلب: {str(e)}")
    
    async def handle_add_owner(self, user: User, message: str) -> None:
        """إضافة مالك جديد للبوت"""
        try:
            # التحقق من أن المستخدم مالك
            if not self.is_owner(user.username):
                await self.highrise.chat("❌ ليس لديك صلاحية لإضافة مالكين")
                return
            
            # استخراج اسم المستخدم الجديد
            parts = message.split()
            if len(parts) != 2:
                await self.highrise.chat("❌ استخدام خاطئ. الصيغة: addowner username")
                return
            
            new_owner = parts[1].strip()
            
            if new_owner in self.owners:
                await self.highrise.chat(f"⚠️ {new_owner} مالك مسبقاً")
                return
            
            # إضافة المالك الجديد
            self.owners.add(new_owner)
            self.save_owners()
            
            await self.highrise.chat(f"✅ تم إضافة {new_owner} كمالك للبوت")
            logger.info(f"تم إضافة مالك جديد: {new_owner} بواسطة {user.username}")
            
        except Exception as e:
            logger.error(f"خطأ في إضافة مالك: {e}")
            await self.highrise.chat("❌ خطأ في إضافة المالك")
    
    async def handle_del_owner(self, user: User, message: str) -> None:
        """حذف مالك من البوت"""
        try:
            # التحقق من أن المستخدم مالك
            if not self.is_owner(user.username):
                await self.highrise.chat("❌ ليس لديك صلاحية لحذف مالكين")
                return
            
            # استخراج اسم المستخدم المراد حذفه
            parts = message.split()
            if len(parts) != 2:
                await self.highrise.chat("❌ استخدام خاطئ. الصيغة: delowner username")
                return
            
            target_owner = parts[1].strip()
            
            if target_owner not in self.owners:
                await self.highrise.chat(f"⚠️ {target_owner} ليس مالكاً")
                return
            
            # منع حذف نفسه
            if target_owner == user.username:
                await self.highrise.chat("❌ لا يمكنك حذف نفسك من قائمة المالكين")
                return
            
            # حذف المالك
            self.owners.remove(target_owner)
            self.save_owners()
            
            await self.highrise.chat(f"✅ تم حذف {target_owner} من قائمة المالكين")
            logger.info(f"تم حذف مالك: {target_owner} بواسطة {user.username}")
            
        except Exception as e:
            logger.error(f"خطأ في حذف مالك: {e}")
            await self.highrise.chat("❌ خطأ في حذف المالك")
    
    
    async def handle_free_skip_permission(self, user: User, message: str) -> None:
        """إعطاء صلاحية skip مؤقتة لمستخدم"""
        try:
            # التحقق من أن المستخدم مالك
            if not self.is_owner(user.username):
                await self.highrise.chat("❌ ليس لديك صلاحية لإعطاء صلاحيات")
                return
            
            # استخراج اسم المستخدم من الرسالة free@username skip
            import re
            match = re.match(r'free@(\w+)\s+skip', message.lower())
            
            if not match:
                await self.highrise.chat("❌ صيغة خاطئة. استخدم: free@username skip")
                return
            
            target_user = match.group(1)
            
            # إعطاء الصلاحية المؤقتة
            self.add_temp_skip_permission(target_user)
            
            await self.highrise.chat(f"🔓 تم إعطاء صلاحية skip مؤقتة لـ {target_user}")
            await self.highrise.chat(f"📝 ملاحظة: الصلاحية ستُزال تلقائياً بعد أول استخدام")
            
        except Exception as e:
            logger.error(f"خطأ في إعطاء صلاحية: {e}")
            await self.highrise.chat("❌ خطأ في إعطاء الصلاحية")
    
    async def check_queue_file(self) -> None:
        """Check queue.txt file and provide updates"""
        try:
            import os
            if os.path.exists("queue.txt"):
                with open("queue.txt", "r", encoding="utf-8") as f:
                    lines = f.readlines()
                    
                if lines:
                    queue_count = len([line.strip() for line in lines if line.strip()])
                    if queue_count > 0:
                        logger.info(f"Queue file has {queue_count} pending requests")
                        
        except Exception as e:
            logger.error(f"Error checking queue file: {e}")
    
    async def get_current_queue(self) -> list:
        """Get current queue as a list"""
        try:
            import os
            if not os.path.exists("queue.txt"):
                return []
            
            with open("queue.txt", "r", encoding="utf-8") as f:
                songs = [line.strip() for line in f if line.strip()]
            
            return songs
        except Exception as e:
            logger.error(f"Error reading queue: {e}")
            return []

    async def remove_songs_from_queue(self, skip_to: int) -> None:
        """Remove songs from queue up to skip_to index"""
        try:
            queue = await self.get_current_queue()
            if skip_to < len(queue):
                # Keep only songs from skip_to onwards
                remaining_songs = queue[skip_to:]
                
                with open("queue.txt", "w", encoding="utf-8") as f:
                    for song in remaining_songs:
                        f.write(f"{song}\n")
                        
        except Exception as e:
            logger.error(f"Error removing songs from queue: {e}")
    
    async def get_queue_status(self) -> str:
        """Get current queue status from queue.txt"""
        try:
            import os
            if not os.path.exists("queue.txt"):
                return "📭 قائمة الانتظار فارغة"
                
            with open("queue.txt", "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            active_lines = [line.strip() for line in lines if line.strip()]
            
            if not active_lines:
                return "📭 قائمة الانتظار فارغة"
            
            queue_text = f"🎶 قائمة الانتظار ({len(active_lines)} طلبات):\n"
            for i, song in enumerate(active_lines[:5]):
                queue_text += f"{i+1}. {song}\n"
            
            if len(active_lines) > 5:
                queue_text += f"... و {len(active_lines) - 5} طلبات أخرى"
            
            queue_text += f"\n💡 استخدم !skip <رقم> للانتقال لأغنية معينة"
            
            return queue_text.strip()
                
        except Exception as e:
            logger.error(f"Error getting queue status: {e}")
            return "❌ خطأ في قراءة قائمة الانتظار"
    
    
    async def show_help(self) -> None:
        """Show available commands"""
        # إرسال الأوامر على دفعات متعددة لتجنب مشكلة الرسائل الطويلة
        await self.highrise.chat("🎵 أوامر بوت الموسيقى:")
        await self.highrise.chat("• !play <أغنية> - طلب أغنية")
        await self.highrise.chat("• !listen - رابط الراديو")
        await self.highrise.chat("• !skip [رقم] - تخطي الأغنية (للمالكين)")
        await self.highrise.chat("• !queue - قائمة الطلبات")
        await self.highrise.chat("👑 أوامر المالكين:")
        await self.highrise.chat("• addowner <username>")
        await self.highrise.chat("• delowner <username>")
        await self.highrise.chat("• free@<username> skip")
    
    async def show_listen_info(self) -> None:
        """Show listening information"""
        await self.highrise.chat("🎧 روابط الاستماع المباشر:")
        await self.highrise.chat(f"📻 الراديو: {self.ZENO_STREAM_URL}")
        await self.highrise.chat("🎵 استخدم !play لطلب أغنية والحصول على رابطها")
        await self.highrise.chat("⚠️ البوت لا يشغل الصوت داخل Highrise")
    
    async def show_current_track(self) -> None:
        """Show currently playing track"""
        if self.current_track:
            await self.highrise.chat(f"📻 الراديو يشغل الآن: {self.current_track}")
        else:
            await self.highrise.chat("🔇 لا يوجد مقطع يتم تشغيله حالياً")
    
    async def show_queue(self) -> None:
        """Show current music queue from queue.txt"""
        queue_status = await self.get_queue_status()
        await self.highrise.chat(queue_status)
    
    def start_zeno_monitoring(self) -> None:
        """Start monitoring Zeno.fm metadata in background thread"""
        thread = threading.Thread(target=self.monitor_zeno_metadata, daemon=True)
        thread.start()
        logger.info("🎧 Started Zeno.fm metadata monitoring")
    
    def start_song_notification_monitoring(self) -> None:
        """Start monitoring song notifications from streamer"""
        thread = threading.Thread(target=self.monitor_song_notifications, daemon=True)
        thread.start()
        logger.info("📊 Started song notification monitoring")
    
    def monitor_song_notifications(self) -> None:
        """Monitor song notifications from streamer service"""
        import json
        import os
        from datetime import datetime, timedelta
        
        logger.info("📊 بدء مراقبة إشعارات الأغاني")
        
        last_notification_time = None
        
        while True:
            try:
                # التحقق من وجود ملف الإشعارات
                if os.path.exists("song_notifications.json"):
                    try:
                        with open("song_notifications.json", "r", encoding="utf-8") as f:
                            notification_data = json.load(f)
                        
                        # التحقق من أن هذا إشعار جديد
                        current_notification_time = notification_data.get("timestamp")
                        
                        if current_notification_time != last_notification_time:
                            # إشعار جديد!
                            song_title = notification_data.get("song_title", 
                                        notification_data.get("title", "أغنية غير معروفة"))
                            duration_formatted = notification_data.get("duration_formatted", "3:00")
                            
                            # إرسال إشعار منسق للدردشة
                            if self._main_loop and not self._main_loop.is_closed():
                                asyncio.run_coroutine_threadsafe(
                                    self.highrise.chat(f"🎵 يُبث الآن: {song_title}"),
                                    self._main_loop
                                )
                                asyncio.run_coroutine_threadsafe(
                                    self.highrise.chat(f"⏱️ المدة: {duration_formatted}"),
                                    self._main_loop
                                )
                            
                            logger.info(f"📢 تم إرسال إشعار الأغنية: {song_title} - المدة: {duration_formatted}")
                            last_notification_time = current_notification_time
                            
                    except (json.JSONDecodeError, KeyError) as e:
                        logger.warning(f"⚠️ خطأ في قراءة ملف الإشعارات: {e}")
                
                # انتظار 5 ثوان قبل الفحص التالي
                time.sleep(5)
                
            except Exception as e:
                logger.error(f"❌ خطأ في مراقبة إشعارات الأغاني: {e}")
                time.sleep(10)  # انتظار أطول عند الأخطاء
    
    def monitor_zeno_metadata(self) -> None:
        """Monitor Zeno.fm stream metadata"""
        while True:
            try:
                logger.info("Connecting to Zeno.fm metadata stream...")
                # Try to get metadata using direct HTTP requests as fallback
                try:
                    response = requests.get(self.ZENO_METADATA_URL, stream=True, timeout=30, 
                                          headers={'Accept': 'text/event-stream'})
                    # Use response.iter_lines() which returns bytes, as expected by SSEClient
                    client = SSEClient((line for line in response.iter_lines() if line))
                    
                    for event in client.events():
                        if event.data:
                            try:
                                metadata = json.loads(event.data)
                                self.process_zeno_metadata(metadata)
                            except json.JSONDecodeError:
                                logger.debug(f"Non-JSON metadata: {event.data}")
                                
                except Exception as sse_error:
                    logger.warning(f"SSE connection failed, using periodic polling: {sse_error}")
                    # Fallback to periodic metadata checking
                    time.sleep(30)
                    continue
                            
            except Exception as e:
                logger.error(f"Zeno metadata connection error: {e}")
                time.sleep(10)  # Wait before reconnecting
    
    def process_zeno_metadata(self, metadata: Dict[str, Any]) -> None:
        """Process incoming Zeno.fm metadata"""
        try:
            if 'streamTitle' in metadata:
                track_info = metadata['streamTitle']
                
                if track_info and track_info != self.current_track:
                    self.current_track = track_info
                    logger.info(f"Track changed: {track_info}")
                    
                    # Send track update to room (run in bot's event loop)
                    try:
                        # Try to get the main loop and schedule the coroutine
                        if hasattr(self, '_main_loop') and self._main_loop:
                            asyncio.run_coroutine_threadsafe(
                                self.announce_track_change(track_info),
                                self._main_loop
                            )
                        else:
                            logger.warning("No main loop available for track announcement")
                    except Exception as loop_error:
                        logger.error(f"Error scheduling track announcement: {loop_error}")
                    
        except Exception as e:
            logger.error(f"Error processing Zeno metadata: {e}")
    
    async def announce_track_change(self, track_info: str) -> None:
        """Announce track changes to the room"""
        try:
            await self.highrise.chat(f"📻 الراديو يشغل الآن: {track_info}")
        except Exception as e:
            logger.error(f"Error announcing track change: {e}")
    
    async def setup_youtube_api(self, credentials_path: str = "credentials.json") -> bool:
        """Setup YouTube API with OAuth credentials"""
        try:
            creds = None
            
            # Load existing token
            if os.path.exists('token.json'):
                creds = Credentials.from_authorized_user_file('token.json', self.YOUTUBE_SCOPES)
            
            # Refresh or get new credentials
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    if os.path.exists(credentials_path):
                        flow = InstalledAppFlow.from_client_secrets_file(
                            credentials_path, self.YOUTUBE_SCOPES)
                        creds = flow.run_local_server(port=0)
                    else:
                        logger.warning("No YouTube credentials file found")
                        return False
                
                # Save credentials
                with open('token.json', 'w') as token:
                    token.write(creds.to_json())
            
            self.youtube_service = build('youtube', 'v3', credentials=creds)
            logger.info("✅ YouTube API configured successfully")
            return True
            
        except Exception as e:
            logger.error(f"YouTube API setup failed: {e}")
            return False
    
    async def on_user_join(self, user: User, position: Position | AnchorPosition) -> None:
        """Welcome new users"""
        await self.highrise.chat(f"👋 مرحبا {user.username}! استخدم !help لرؤية الأوامر")
        await self.highrise.chat("🎧 استخدم !listen للاستماع للراديو المباشر")
    
    async def on_user_leave(self, user: User) -> None:
        """Handle user leaving"""
        logger.info(f"User {user.username} left the room")

def main():
    """Main function to run the bot"""
    # Load environment variables
    from dotenv import load_dotenv
    load_dotenv()
    
    room_id = os.getenv('HIGHRISE_ROOM_ID')
    bot_token = os.getenv('HIGHRISE_BOT_TOKEN')
    
    if not room_id or not bot_token:
        logger.error("❌ Missing required environment variables: HIGHRISE_ROOM_ID and HIGHRISE_BOT_TOKEN")
        logger.info("Please set up your environment variables or use the Replit secrets manager")
        return
    
    # Run the bot with environment variables
    logger.info("🚀 Starting Highrise Music Bot...")
    
    try:
        # Use the highrise command to run the bot
        import subprocess
        cmd = ["python", "-m", "highrise", "highrise_music_bot:HighriseMusicBot", room_id, bot_token]
        subprocess.run(cmd)
    except KeyboardInterrupt:
        logger.info("👋 Bot stopped by user")
    except Exception as e:
        logger.error(f"❌ Bot crashed: {e}")

if __name__ == "__main__":
    main()