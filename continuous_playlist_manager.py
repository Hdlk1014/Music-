#!/usr/bin/env python3
"""
نظام إدارة قائمة التشغيل المستمرة
يحافظ على استمرارية البث بدون انقطاع ويشغل الطلبات فوراً
"""

import os
import time
import json
import logging
import threading
from pathlib import Path
from typing import List, Optional, Dict
from datetime import datetime

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('continuous_playlist')

class ContinuousPlaylistManager:
    """مدير قائمة التشغيل المستمرة"""
    
    def __init__(self):
        # ملفات النظام
        self.QUEUE_FILE = "queue.txt"  # طلبات المستخدمين الفورية
        self.DEFAULT_PLAYLIST_FILE = "default_playlist.txt"  # الأغاني الافتراضية
        self.CURRENT_STATE_FILE = "playlist_state.json"  # حالة التشغيل الحالية
        self.HISTORY_FILE = "played_history.txt"  # تاريخ الأغاني المشغلة
        self.FAILED_REQUESTS_FILE = "failed_requests.json"  # الطلبات الفاشلة مع عدد المحاولات
        
        # حالة النظام
        self.current_song = None
        self.is_playing_user_request = False
        self.default_playlist = []
        self.current_default_index = 0
        self.last_played_time = None
        
        # إعدادات
        self.min_song_duration = 30  # أقل مدة لتشغيل الأغنية (ثانية)
        self.shuffle_default_playlist = True
        self.max_retry_attempts = 3  # أقصى عدد محاولات للطلب الواحد
        
        # تتبع المحاولات الفاشلة
        self.failed_requests = {}  # {song: attempts_count}
        
        # تحميل البيانات المحفوظة
        self.load_default_playlist()
        self.load_state()
        
        logger.info("🎵 تم تشغيل مدير قائمة التشغيل المستمرة")
    
    def load_default_playlist(self):
        """تحميل قائمة الأغاني الافتراضية"""
        try:
            if Path(self.DEFAULT_PLAYLIST_FILE).exists():
                with open(self.DEFAULT_PLAYLIST_FILE, 'r', encoding='utf-8') as f:
                    self.default_playlist = [line.strip() for line in f.readlines() if line.strip()]
                logger.info(f"✅ تم تحميل {len(self.default_playlist)} أغنية افتراضية")
            else:
                # إنشاء قائمة افتراضية أساسية
                self.create_default_playlist()
        except Exception as e:
            logger.error(f"❌ خطأ في تحميل القائمة الافتراضية: {e}")
            self.create_default_playlist()
    
    def create_default_playlist(self):
        """إنشاء قائمة أغاني افتراضية"""
        default_songs = [
            "محمد عبده - أبعد من الشوق",
            "فيروز - لي فيه أمل", 
            "أم كلثوم - الأطلال",
            "عبد الحليم حافظ - قارئة الفنجان",
            "فيروز - نسم علينا الهوا",
            "محمد عبده - فوق هام السحب",
            "أم كلثوم - ألف ليلة وليلة",
            "عبد الحليم حافظ - زي الهوا",
            "ماجدة الرومي - كلمات",
            "نانسي عجرم - عينك عليا"
        ]
        
        try:
            with open(self.DEFAULT_PLAYLIST_FILE, 'w', encoding='utf-8') as f:
                for song in default_songs:
                    f.write(f"{song}\n")
            self.default_playlist = default_songs
            logger.info(f"✅ تم إنشاء قائمة افتراضية بـ {len(default_songs)} أغنية")
        except Exception as e:
            logger.error(f"❌ خطأ في إنشاء القائمة الافتراضية: {e}")
    
    def load_state(self):
        """تحميل حالة التشغيل المحفوظة"""
        try:
            if Path(self.CURRENT_STATE_FILE).exists():
                with open(self.CURRENT_STATE_FILE, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                    self.current_default_index = state.get('current_default_index', 0)
                    self.current_song = state.get('current_song')
                    self.is_playing_user_request = state.get('is_playing_user_request', False)
                    
                # التأكد من أن الفهرس صحيح
                if self.current_default_index >= len(self.default_playlist):
                    self.current_default_index = 0
                    
                logger.info("✅ تم تحميل حالة التشغيل المحفوظة")
        except Exception as e:
            logger.error(f"❌ خطأ في تحميل الحالة: {e}")
    
    def save_state(self):
        """حفظ حالة التشغيل الحالية"""
        try:
            state = {
                'current_default_index': self.current_default_index,
                'current_song': self.current_song,
                'is_playing_user_request': self.is_playing_user_request,
                'last_saved': datetime.now().isoformat()
            }
            
            with open(self.CURRENT_STATE_FILE, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            logger.error(f"❌ خطأ في حفظ الحالة: {e}")
    
    def get_next_song(self) -> Optional[str]:
        """الحصول على الأغنية التالية للتشغيل مع نظام المحاولات الذكي"""
        # أولاً: معاينة طلبات المستخدمين بدون حذفها
        user_request = self.peek_user_request()
        if user_request:
            # التحقق من عدد المحاولات الفاشلة
            attempts = self.failed_requests.get(user_request, 0)
            
            if attempts >= self.max_retry_attempts:
                logger.warning(f"⚠️ تم تجاوز الحد الأقصى من المحاولات لـ: {user_request}")
                # نقل الطلب للنهاية وتشغيل أغنية افتراضية
                self.move_failed_request_to_end()
                return self.get_default_song()
            
            self.is_playing_user_request = True
            self.current_song = user_request
            logger.info(f"🎵 طلب مستخدم (معاينة، محاولة {attempts + 1}): {user_request}")
            return user_request
        
        # ثانياً: إذا لم توجد طلبات، تشغيل من القائمة الافتراضية
        return self.get_default_song()
    
    def get_default_song(self) -> Optional[str]:
        """الحصول على أغنية افتراضية"""
        if self.default_playlist:
            self.is_playing_user_request = False
            next_song = self.default_playlist[self.current_default_index]
            self.current_song = next_song
            
            logger.info(f"🎶 أغنية افتراضية: {next_song}")
            return next_song
        
        logger.warning("⚠️ لا توجد أغاني متاحة")
        return None
    
    def mark_song_started_successfully(self, song: str):
        """تسجيل بدء تشغيل الأغنية بنجاح وحذف الطلب إذا كان من المستخدمين"""
        if self.is_playing_user_request and song == self.current_song:
            # إزالة الطلب من قائمة الفشل إذا نجح
            if song in self.failed_requests:
                del self.failed_requests[song]
                logger.info(f"🔄 تم إزالة {song} من قائمة الطلبات الفاشلة")
            
            # حذف الطلب من القائمة بعد النجاح في تشغيله
            if self.consume_user_request():
                logger.info(f"✅ تم بدء تشغيل طلب المستخدم بنجاح: {song}")
                # تقدم للأغنية الافتراضية التالية بعد النجاح
                self.advance_default_index()
            else:
                logger.warning(f"⚠️ تعذر حذف الطلب من القائمة: {song}")
        else:
            logger.info(f"✅ تم بدء تشغيل الأغنية الافتراضية: {song}")
            # تقدم للأغنية الافتراضية التالية بعد النجاح
            self.advance_default_index()
    
    def peek_user_request(self) -> Optional[str]:
        """معاينة طلب المستخدم بدون حذفه من queue.txt"""
        try:
            if not Path(self.QUEUE_FILE).exists():
                return None
                
            with open(self.QUEUE_FILE, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            if not lines:
                return None
                
            # معاينة أول طلب بدون حذف
            next_request = lines[0].strip()
            return next_request if next_request else None
            
        except Exception as e:
            logger.error(f"❌ خطأ في معاينة طلبات المستخدمين: {e}")
            return None
    
    def consume_user_request(self) -> bool:
        """حذف أول طلب من queue.txt بعد النجاح في تشغيله"""
        try:
            if not Path(self.QUEUE_FILE).exists():
                return False
                
            with open(self.QUEUE_FILE, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            
            if not lines:
                return False
                
            # حذف أول طلب فقط
            remaining_lines = lines[1:]
            
            with open(self.QUEUE_FILE, 'w', encoding='utf-8') as f:
                f.writelines(remaining_lines)
                
            logger.info("✅ تم حذف الطلب بعد النجاح في تشغيله")
            return True
            
        except Exception as e:
            logger.error(f"❌ خطأ في حذف الطلب: {e}")
            return False
    
    def get_user_request(self) -> Optional[str]:
        """قراءة طلب المستخدم من queue.txt - استخدم peek بدلاً منها"""
        return self.peek_user_request()
    
    def add_to_history(self, song: str):
        """إضافة الأغنية لتاريخ التشغيل"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(self.HISTORY_FILE, 'a', encoding='utf-8') as f:
                f.write(f"{timestamp} - {song}\n")
        except Exception as e:
            logger.error(f"❌ خطأ في إضافة التاريخ: {e}")
    
    def mark_song_finished(self, song: str):
        """تسجيل انتهاء الأغنية"""
        self.add_to_history(song)
        self.last_played_time = datetime.now()
        self.save_state()
        logger.info(f"✅ انتهت الأغنية: {song}")
    
    def get_queue_status(self) -> Dict[str, any]:
        """الحصول على حالة القائمة"""
        try:
            # عد طلبات المستخدمين
            user_requests_count = 0
            if Path(self.QUEUE_FILE).exists():
                with open(self.QUEUE_FILE, 'r', encoding='utf-8') as f:
                    user_requests_count = len([line for line in f.readlines() if line.strip()])
            
            return {
                'current_song': self.current_song,
                'is_user_request': self.is_playing_user_request,
                'user_requests_pending': user_requests_count,
                'default_playlist_size': len(self.default_playlist),
                'current_default_position': self.current_default_index,
                'next_default_song': self.default_playlist[self.current_default_index] if self.default_playlist else None
            }
            
        except Exception as e:
            logger.error(f"❌ خطأ في الحصول على حالة القائمة: {e}")
            return {}
    
    def mark_request_failed(self, song: str):
        """تسجيل فشل طلب وزيادة عداد المحاولات"""
        if song in self.failed_requests:
            self.failed_requests[song] += 1
        else:
            self.failed_requests[song] = 1
        
        attempts = self.failed_requests[song]
        logger.info(f"❌ فشل طلب {song} - المحاولة {attempts}/{self.max_retry_attempts}")
        
        if attempts >= self.max_retry_attempts:
            logger.warning(f"⚠️ تم تجاوز الحد الأقصى من المحاولات لـ: {song}")
    
    def move_failed_request_to_end(self):
        """نقل الطلب الفاشل إلى نهاية القائمة"""
        try:
            failed_request = self.peek_user_request()
            if failed_request and self.consume_user_request():
                # إضافة الطلب لنهاية القائمة
                with open(self.QUEUE_FILE, 'a', encoding='utf-8') as f:
                    f.write(f"{failed_request}\n")
                logger.info(f"🔄 تم نقل الطلب الفاشل لنهاية القائمة: {failed_request}")
                
                # إزالة من قائمة الفشل لإعطائه فرصة أخرى لاحقاً
                if failed_request in self.failed_requests:
                    del self.failed_requests[failed_request]
                    
        except Exception as e:
            logger.error(f"❌ خطأ في نقل الطلب الفاشل: {e}")
    
    def advance_default_index(self):
        """الانتقال للأغنية الافتراضية التالية"""
        if self.default_playlist:
            self.current_default_index = (self.current_default_index + 1) % len(self.default_playlist)
    
    def add_song_to_default_playlist(self, song: str):
        """إضافة أغنية للقائمة الافتراضية"""
        try:
            if song not in self.default_playlist:
                self.default_playlist.append(song)
                
                # حفظ في الملف
                with open(self.DEFAULT_PLAYLIST_FILE, 'a', encoding='utf-8') as f:
                    f.write(f"{song}\n")
                
                logger.info(f"✅ تم إضافة أغنية للقائمة الافتراضية: {song}")
                return True
            else:
                logger.info(f"⚠️ الأغنية موجودة مسبقاً: {song}")
                return False
                
        except Exception as e:
            logger.error(f"❌ خطأ في إضافة الأغنية: {e}")
            return False
    
    def ensure_queue_file(self):
        """التأكد من وجود ملف الطلبات"""
        if not Path(self.QUEUE_FILE).exists():
            Path(self.QUEUE_FILE).touch()


def test_playlist_manager():
    """اختبار مدير قائمة التشغيل"""
    manager = ContinuousPlaylistManager()
    
    print("🧪 اختبار مدير قائمة التشغيل")
    print("="*50)
    
    # إضافة طلب تجريبي
    with open("queue.txt", "w", encoding="utf-8") as f:
        f.write("فيروز - حبيتك بالصيف\n")
    
    # اختبار الحصول على الأغنية التالية
    for i in range(5):
        song = manager.get_next_song()
        print(f"🎵 الأغنية {i+1}: {song}")
        if song:
            manager.mark_song_finished(song)
        print(f"📊 الحالة: {manager.get_queue_status()}")
        print("-" * 30)


if __name__ == "__main__":
    test_playlist_manager()