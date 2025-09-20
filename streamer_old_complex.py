#!/usr/bin/env python3
"""
Zeno.fm Real-time Music Streamer - Secure Version
يقرأ من queue.txt ويبث الموسيقى مباشرة على محطة Zeno.fm
"""

import os
import time
import subprocess
import logging
import re
import shlex
from pathlib import Path
from urllib.parse import urlparse

# إعداد نظام التسجيل
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('streamer')

# بيانات Zeno.fm من متغيرات البيئة (محدثة حسب الإعدادات الصحيحة)
ZENO_PASSWORD = os.getenv("ZENO_PASSWORD")
ZENO_MOUNT = "wqnjrwbxbxttv"  # mountpoint محطتك
ZENO_URL = f"icecast://source:{ZENO_PASSWORD}@link.zeno.fm:80/{ZENO_MOUNT}"

# ملف قائمة الانتظار
QUEUE_FILE = "queue.txt"

# مصادر بديلة للموسيقى
ALTERNATIVE_SOURCES = [
    "soundcloud.com",
    "archive.org", 
    "bandcamp.com"
]

def ensure_queue_file():
    """إنشاء ملف القائمة إذا لم يكن موجوداً"""
    if not Path(QUEUE_FILE).exists():
        Path(QUEUE_FILE).touch()
        logger.info(f"تم إنشاء ملف القائمة: {QUEUE_FILE}")

def get_next_request():
    """قراءة الطلب التالي من القائمة"""
    try:
        if not Path(QUEUE_FILE).exists():
            return None
            
        with open(QUEUE_FILE, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        if not lines:
            return None
            
        # أخذ أول طلب وحذفه من القائمة
        next_request = lines[0].strip()
        remaining_lines = lines[1:]
        
        with open(QUEUE_FILE, 'w', encoding='utf-8') as f:
            f.writelines(remaining_lines)
            
        return next_request if next_request else None
        
    except Exception as e:
        logger.error(f"خطأ في قراءة القائمة: {e}")
        return None

def is_safe_query(query):
    """تحقق من أمان الطلب"""
    # حدود الطول والأحرف الخاصة
    if len(query) > 500:
        return False
    
    # منع أحرف خطيرة للأوامر (إلا للروابط)
    dangerous_chars = ['`', '$', '&&', '||', ';']
    for char in dangerous_chars:
        if char in query and not any(source in query.lower() for source in ['youtu', 'soundcloud', 'bandcamp', 'archive']):
            return False
    
    return True

def detect_source_type(query):
    """تحديد نوع المصدر"""
    query_lower = query.lower()
    
    if "youtu" in query_lower:
        return "youtube"
    elif "soundcloud" in query_lower:
        return "soundcloud"
    elif "bandcamp" in query_lower:
        return "bandcamp"
    elif "archive.org" in query_lower:
        return "archive"
    else:
        return "search"

def try_with_cookies():
    """محاولة استخدام cookies لـ YouTube"""
    cookie_options = []
    
    # تحقق من وجود ملف cookies
    if os.path.exists("cookies.txt"):
        cookie_options.extend(["--cookies", "cookies.txt"])
        logger.info("🍪 استخدام ملف cookies.txt")
    else:
        # محاولة استخدام cookies من المتصفح
        try:
            cookie_options.extend(["--cookies-from-browser", "chrome"])
            logger.info("🍪 محاولة استخدام cookies من Chrome")
        except:
            logger.info("🍪 لا توجد cookies متاحة")
    
    return cookie_options

def stream_to_zeno_safe(query):
    """بث آمن للموسيقى إلى Zeno.fm"""
    try:
        logger.info(f"🎵 بدء البث: {query[:50]}...")
        
        # تحقق من أمان الطلب
        if not is_safe_query(query):
            logger.error("❌ طلب غير آمن")
            return False
            
        if not ZENO_PASSWORD:
            logger.error("❌ ZENO_PASSWORD غير محدد")
            return False
        
        # تحديد نوع المصدر
        source_type = detect_source_type(query)
        logger.info(f"🔍 نوع المصدر: {source_type}")
        
        # إعداد أوامر yt-dlp مع خيارات مضادة للبوت
        ytdlp_cmd = [
            "yt-dlp", 
            "--format", "bestaudio",
            "--output", "-",
            "--no-check-certificate",
            "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--extractor-args", "youtube:player_client=web",
            "--ignore-config",
            "--retries", "3",
            "--retry-sleep", "2"
        ]
        
        if source_type == "youtube":
            # إضافة cookies لـ YouTube
            cookie_options = try_with_cookies()
            ytdlp_cmd.extend(cookie_options)
            ytdlp_cmd.append(query)
        elif source_type == "search":
            # بحث في YouTube
            search_query = f"ytsearch1:{query}"
            cookie_options = try_with_cookies()
            ytdlp_cmd.extend(cookie_options)
            ytdlp_cmd.append(search_query)
        else:
            # مصادر أخرى
            ytdlp_cmd.append(query)
        
        # إعداد أوامر ffmpeg - بدون عرض كلمة السر
        safe_zeno_url = f"icecast://source:***@link.zeno.fm:80/{ZENO_MOUNT}"
        ffmpeg_cmd = [
            "ffmpeg", "-i", "pipe:0", "-f", "mp3", 
            "-content_type", "audio/mpeg", "-b:a", "128k", ZENO_URL
        ]
        
        logger.info(f"تنفيذ: yt-dlp -> ffmpeg -> {safe_zeno_url}")
        
        # تنفيذ آمن باستخدام subprocess.Popen
        ytdlp_process = subprocess.Popen(
            ytdlp_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        
        ffmpeg_process = subprocess.Popen(
            ffmpeg_cmd,
            stdin=ytdlp_process.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        
        # إغلاق yt-dlp stdout لـ ffmpeg
        if ytdlp_process.stdout:
            ytdlp_process.stdout.close()
        
        # انتظار اكتمال العملية
        try:
            ffmpeg_process.wait(timeout=300)
            ytdlp_process.wait(timeout=10)
            
            if ffmpeg_process.returncode == 0:
                logger.info(f"✅ تم بث {query[:30]}... بنجاح")
                return True
            else:
                # جمع معلومات تفصيلية عن الأخطاء
                try:
                    _, ffmpeg_err = ffmpeg_process.communicate(timeout=5)
                    _, ytdlp_err = ytdlp_process.communicate(timeout=5)
                    
                    ffmpeg_error = ffmpeg_err.decode() if ffmpeg_err else "لا توجد رسالة خطأ"
                    ytdlp_error = ytdlp_err.decode() if ytdlp_err else "لا توجد رسالة خطأ"
                    
                    logger.error(f"❌ خطأ yt-dlp: {ytdlp_error[:300]}")
                    logger.error(f"❌ خطأ ffmpeg: {ffmpeg_error[:300]}")
                    
                    # تحقق من أخطاء محددة
                    if "Sign in to confirm you're not a bot" in ytdlp_error:
                        logger.warning("🤖 YouTube يطلب تسجيل دخول - جاري المحاولة مع مصادر أخرى")
                    elif "Video unavailable" in ytdlp_error:
                        logger.warning("📹 الفيديو غير متاح - جاري المحاولة مع مصادر أخرى")
                    elif "Private video" in ytdlp_error:
                        logger.warning("🔒 فيديو خاص - جاري المحاولة مع مصادر أخرى")
                        
                except subprocess.TimeoutExpired:
                    logger.error("⏰ انتهت مهلة جمع معلومات الخطأ")
                
                return False
                
        except subprocess.TimeoutExpired:
            logger.error(f"⏰ انتهت مهلة البث")
            ffmpeg_process.kill()
            ytdlp_process.kill()
            return False
            
    except Exception as e:
        logger.error(f"❌ خطأ في البث: {e}")
        return False

def try_alternative_sources(original_query):
    """محاولة استخدام مصادر بديلة متنوعة"""
    alternatives = [
        f"scsearch1:{original_query}",  # SoundCloud search
        f"ytsearch1:{original_query} audio",  # YouTube with "audio"
        f"ytsearch1:{original_query} song",   # YouTube with "song"
        f"ytsearch1:{original_query} music",  # YouTube with "music" 
    ]
    
    # إذا كان البحث بالعربية، أضف نسخة إنجليزية
    if any(char in original_query for char in 'ابتثجحخدذرزسشصضطظعغفقكلمنهويؤئء'):
        alternatives.extend([
            f"ytsearch1:{original_query} arabic song",
            f"scsearch1:{original_query} arabic"
        ])
    
    for alt_query in alternatives:
        logger.info(f"🔄 محاولة مصدر بديل: {alt_query}")
        if stream_to_zeno_safe(alt_query):
            return True
        time.sleep(1)  # انتظار قصير بين المحاولات
    
    return False

def main():
    """الحلقة الرئيسية للبث"""
    logger.info("🚀 بدء خدمة البث المباشر المحسنة لـ Zeno.fm")
    
    if not ZENO_PASSWORD:
        logger.error("❌ يجب تعيين ZENO_PASSWORD في متغيرات البيئة")
        return
        
    ensure_queue_file()
    
    while True:
        try:
            # البحث عن طلبات جديدة
            request = get_next_request()
            
            if request:
                logger.info(f"📥 طلب جديد: {request}")
                
                # محاولة البث العادي أولاً
                success = stream_to_zeno_safe(request)
                
                # إذا فشل، جرب مصادر بديلة
                if not success:
                    logger.info("🔄 جاري المحاولة مع مصادر بديلة...")
                    success = try_alternative_sources(request)
                
                if not success:
                    logger.warning(f"⚠️ فشل في بث جميع المحاولات: {request}")
                    
            else:
                # لا توجد طلبات، انتظار قبل المحاولة مرة أخرى
                time.sleep(5)
                
        except KeyboardInterrupt:
            logger.info("🛑 تم إيقاف الخدمة بواسطة المستخدم")
            break
        except Exception as e:
            logger.error(f"❌ خطأ في الحلقة الرئيسية: {e}")
            time.sleep(10)  # انتظار قبل المحاولة مرة أخرى

if __name__ == "__main__":
    main()