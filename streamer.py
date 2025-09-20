#!/usr/bin/env python3
"""
بث موسيقي مستمر مع قائمة تشغيل لا تنقطع
يستخدم نظام إدارة قائمة التشغيل المستمرة
"""

import os
import time
import subprocess
import logging
import yt_dlp
from pathlib import Path
from continuous_playlist_manager import ContinuousPlaylistManager

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('continuous_streamer')

# إعدادات Zeno.fm
ZENO_PASSWORD = os.getenv("ZENO_PASSWORD")
ZENO_MOUNT = "wqnjrwbxbxttv"
ZENO_URL = f"icecast://source:{ZENO_PASSWORD}@link.zeno.fm:80/{ZENO_MOUNT}"

# إعدادات yt-dlp محسنة ومقاومة للأخطاء
YDL_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "ignoreerrors": True,
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "nocheckcertificate": True,
    "extract_flat": False,
    "ytsearch_limit": 5,
    "max_filesize": "50MB"
}

# مدير قائمة التشغيل المستمرة
playlist_manager = ContinuousPlaylistManager()

def get_next_song():
    """الحصول على الأغنية التالية من مدير قائمة التشغيل"""
    try:
        return playlist_manager.get_next_song()
    except Exception as e:
        logger.error(f"❌ خطأ في الحصول على الأغنية التالية: {e}")
        return None

def mark_song_finished(song: str):
    """تسجيل انتهاء الأغنية"""
    try:
        playlist_manager.mark_song_finished(song)
    except Exception as e:
        logger.error(f"❌ خطأ في تسجيل انتهاء الأغنية: {e}")

def mark_song_started_successfully(song: str):
    """تسجيل بدء تشغيل الأغنية بنجاح وحذف طلب المستخدم"""
    try:
        playlist_manager.mark_song_started_successfully(song)
    except Exception as e:
        logger.error(f"❌ خطأ في تسجيل بدء الأغنية: {e}")

def mark_request_failed(song: str):
    """تسجيل فشل طلب وزيادة عداد المحاولات"""
    try:
        playlist_manager.mark_request_failed(song)
    except Exception as e:
        logger.error(f"❌ خطأ في تسجيل فشل الطلب: {e}")

def stream_test_tone():
    """بث نغمة تجريبية للتأكد من عمل الاتصال"""
    try:
        logger.info("🎵 إرسال نغمة تجريبية للتأكد من عمل المحطة...")
        
        cmd = [
            "ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
            "-f", "mp3", "-content_type", "audio/mpeg", "-b:a", "128k", 
            ZENO_URL
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        
        if result.returncode == 0:
            logger.info("✅ نجح بث النغمة التجريبية - المحطة تعمل!")
            return True
        else:
            logger.error(f"❌ فشل بث النغمة: {result.stderr[:300]}")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error("⏰ انتهت مهلة بث النغمة")
        return False
    except Exception as e:
        logger.error(f"❌ خطأ في بث النغمة: {e}")
        return False

def try_soundcloud_search(query):
    """محاولة البحث في SoundCloud"""
    try:
        logger.info(f"🎵 بحث SoundCloud: {query}")
        
        # إعدادات SoundCloud محسنة
        cmd = [
            "yt-dlp", 
            "--format", "bestaudio/best",
            "--output", "-",
            "--no-check-certificate",
            "--no-warnings",
            "--ignore-errors",
            "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            f"scsearch1:{query}"
        ]
        
        ytdlp_process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        ffmpeg_cmd = [
            "ffmpeg", "-re", "-i", "pipe:0", "-vn", "-f", "mp3", 
            "-content_type", "audio/mpeg", "-b:a", "128k", ZENO_URL
        ]
        
        ffmpeg_process = subprocess.Popen(
            ffmpeg_cmd,
            stdin=ytdlp_process.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        
        if ytdlp_process.stdout:
            ytdlp_process.stdout.close()
        
        try:
            # فحص skip دوري أثناء البث
            while ytdlp_process.poll() is None or ffmpeg_process.poll() is None:
                # فحص أمر skip كل 3 ثوانِ
                if check_skip_command():
                    logger.info("⏭️ تم تلقي أمر skip - إيقاف البث الحالي")
                    ytdlp_process.terminate()
                    ffmpeg_process.terminate()
                    # انتظار قصير للإنهاء اللطيف ثم إجبار الإغلاق
                    time.sleep(1)
                    try:
                        ytdlp_process.wait(timeout=2)
                        ffmpeg_process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        ytdlp_process.kill()
                        ffmpeg_process.kill()
                        ytdlp_process.wait()
                        ffmpeg_process.wait()
                    return StreamResult.SKIPPED
                
                time.sleep(3)  # فحص كل 3 ثوانِ
            
            if ffmpeg_process.returncode == 0:
                logger.info(f"✅ نجح بث {query} من SoundCloud")
                return StreamResult.SUCCESS
            else:
                _, ffmpeg_err = ffmpeg_process.communicate(timeout=3)
                _, ytdlp_err = ytdlp_process.communicate(timeout=3)
                
                if ffmpeg_err:
                    logger.error(f"خطأ ffmpeg: {ffmpeg_err.decode()[:200]}")
                if ytdlp_err:
                    logger.error(f"خطأ yt-dlp: {ytdlp_err.decode()[:200]}")
                    
                return StreamResult.FAILED
                
        except subprocess.TimeoutExpired:
            logger.warning("⏰ انتهت مهلة البث")
            ffmpeg_process.kill()
            ytdlp_process.kill()
            return False
            
    except Exception as e:
        logger.error(f"❌ خطأ في SoundCloud: {e}")
        return False

def get_audio_url(url):
    """الحصول على رابط الصوت من YouTube باستخدام yt-dlp مع الكوكيز"""
    try:
        with yt_dlp.YoutubeDL(YDL_OPTIONS) as ydl:
            info = ydl.extract_info(url, download=False)
            if info:
                return info.get("url"), info.get("title", "Unknown Title"), info.get("duration", 180)
            else:
                return None, None, None
    except Exception as e:
        logger.error(f"❌ خطأ في استخراج الرابط: {e}")
        return None, None, None

def try_youtube_search(query):
    """محاولة البحث في YouTube مع إعدادات محسنة واستخدام الكوكيز"""
    try:
        logger.info(f"🎥 بحث YouTube: {query}")
        
        # البحث والحصول على معلومات الأغنية باستخدام yt-dlp
        search_url = f"ytsearch1:{query}"
        
        with yt_dlp.YoutubeDL(YDL_OPTIONS) as ydl:
            # الحصول على معلومات الأغنية
            try:
                info = ydl.extract_info(search_url, download=False)
                if info and 'entries' in info and len(info['entries']) > 0:
                    video_info = info['entries'][0]
                    
                    title = video_info.get('title', query)
                    duration = video_info.get('duration', 180)
                    audio_url = video_info.get('url')
                    
                    # تحويل المدة إلى تنسيق MM:SS
                    minutes = duration // 60
                    seconds = duration % 60
                    duration_str = f"{minutes}:{seconds:02d}"
                    
                    logger.info(f"📊 اسم الأغنية: {title}")
                    logger.info(f"📊 المدة الحقيقية: {duration_str}")
                    
                    # إشعار البوت بمدة الأغنية
                    notify_song_duration(title, duration, duration_str)
                    
                    if audio_url:
                        # البث المباشر للصوت
                        ffmpeg_cmd = [
                            "ffmpeg", "-re", "-i", audio_url, "-vn", "-f", "mp3",
                            "-content_type", "audio/mpeg", "-b:a", "128k", ZENO_URL
                        ]
                        
                        ffmpeg_process = subprocess.Popen(
                            ffmpeg_cmd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE
                        )
                        
                        # فحص skip دوري أثناء البث
                        while ffmpeg_process.poll() is None:
                            if check_skip_command():
                                logger.info("⏭️ تم تلقي أمر skip - إيقاف البث الحالي")
                                ffmpeg_process.terminate()
                                time.sleep(1)
                                try:
                                    ffmpeg_process.wait(timeout=2)
                                except subprocess.TimeoutExpired:
                                    ffmpeg_process.kill()
                                    ffmpeg_process.wait()
                                return StreamResult.SKIPPED
                            
                            time.sleep(3)
                        
                        if ffmpeg_process.returncode == 0:
                            logger.info(f"✅ نجح بث {query} من YouTube")
                            return StreamResult.SUCCESS
                        else:
                            _, ffmpeg_err = ffmpeg_process.communicate(timeout=3)
                            if ffmpeg_err:
                                logger.error(f"خطأ ffmpeg: {ffmpeg_err.decode()[:200]}")
                            return StreamResult.FAILED
                    
            except Exception as extract_error:
                logger.error(f"خطأ في استخراج معلومات YouTube: {extract_error}")
                return StreamResult.FAILED
                
    except Exception as e:
        logger.error(f"❌ خطأ في YouTube: {e}")
        return StreamResult.FAILED

def parse_duration_to_seconds(duration_str):
    """تحويل مدة من صيغة MM:SS أو HH:MM:SS إلى ثواني"""
    try:
        if not duration_str or duration_str.lower() == 'n/a':
            return 180
        parts = duration_str.split(':')
        if len(parts) == 2:  # MM:SS
            return int(parts[0]) * 60 + int(parts[1])
        elif len(parts) == 3:  # HH:MM:SS
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        else:
            return 180  # افتراضي 3 دقائق
    except:
        return 180  # افتراضي 3 دقائق

def try_alternative_sources(query):
    """جرب مصادر متعددة: YouTube أولاً ثم SoundCloud"""
    
    # جرب YouTube أولاً (أكثر شمولية للأغاني العربية)
    youtube_searches = [
        f"{query}",
        f"{query} official",
        f"{query} lyrics"
    ]
    
    # إضافات خاصة للأغاني العربية
    if any(char in query for char in 'ابتثجحخدذرزسشصضطظعغفقكلمنهويؤئء'):
        youtube_searches.extend([
            f"{query} أغنية",
            f"{query} كليب",
            f"{query} official video"
        ])
    
    # محاولة YouTube أولاً
    for search_query in youtube_searches:
        logger.info(f"🔄 محاولة YouTube: {search_query}")
        result = try_youtube_search(search_query)
        if result == StreamResult.SUCCESS:
            return StreamResult.SUCCESS
        elif result == StreamResult.SKIPPED:
            return StreamResult.SKIPPED
        time.sleep(1)  # انتظار قصير بين المحاولات
    
    # إذا فشل YouTube، جرب SoundCloud
    soundcloud_searches = [
        f"{query}",
        f"{query} official",
        f"{query} remix"
    ]
    
    if any(char in query for char in 'ابتثجحخدذرزسشصضطظعغفقكلمنهويؤئء'):
        soundcloud_searches.extend([
            f"{query} arabic",
            f"{query} عربي"
        ])
    
    for search_query in soundcloud_searches:
        logger.info(f"🔄 محاولة SoundCloud: {search_query}")
        result = try_soundcloud_search(search_query)
        if result == StreamResult.SUCCESS:
            return StreamResult.SUCCESS
        elif result == StreamResult.SKIPPED:
            return StreamResult.SKIPPED
        time.sleep(1)
    
    return StreamResult.FAILED

def send_notification_to_chat(message):
    """إرسال إشعار للدردشة (مبسط)"""
    try:
        # يمكن توسيعه لاحقاً لإرسال رسائل للبوت
        logger.info(f"📢 إشعار: {message}")
    except:
        pass

def notify_song_duration(title, duration_seconds, duration_str=None):
    """إشعار البوت بمدة الأغنية الحالية مع اسمها الكامل"""
    try:
        import json
        import os
        from datetime import datetime, timedelta
        
        # حساب وقت انتهاء الأغنية المتوقع
        start_time = datetime.now()
        end_time = start_time + timedelta(seconds=duration_seconds)
        
        # تنسيق المدة للعرض
        if duration_str:
            display_duration = duration_str
        else:
            minutes = duration_seconds // 60
            seconds = duration_seconds % 60
            display_duration = f"{minutes}:{seconds:02d}"
        
        notification_data = {
            "song_title": title,
            "duration_formatted": display_duration,
            "duration_seconds": duration_seconds,
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "timestamp": start_time.isoformat()
        }
        
        # كتابة البيانات في ملف الإشعارات
        with open("song_notifications.json", "w", encoding="utf-8") as f:
            json.dump(notification_data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"🎵 تم إشعار البوت بالأغنية: {title} - المدة: {display_duration} ({duration_seconds} ثانية)")
        
    except Exception as e:
        logger.error(f"❌ خطأ في إشعار البوت بمدة الأغنية: {e}")

def check_skip_command():
    """التحقق من وجود أمر skip"""
    try:
        import os
        if os.path.exists("skip_command.txt"):
            # قراءة الأمر
            with open("skip_command.txt", "r", encoding="utf-8") as f:
                command = f.read().strip()
            
            if command == "SKIP":
                logger.info("⏭️ تم استلام أمر skip - جاري التخطي")
                send_notification_to_chat("⏭️ تم تخطي الأغنية بناء على طلب المالك")
                
                # حذف الملف بعد المعالجة
                os.remove("skip_command.txt")
                return True
    except Exception as e:
        logger.error(f"خطأ في التحقق من أمر skip: {e}")
    
    return False

# متغير عام لتتبع تخطي الأغاني
skip_requested = False

# ثوابت لنتائج البث
class StreamResult:
    SUCCESS = "SUCCESS"
    FAILED = "FAILED" 
    SKIPPED = "SKIPPED"

def main():
    """الحلقة الرئيسية للبث المستمر"""
    logger.info("🚀 بدء خدمة البث المستمر مع قائمة التشغيل الذكية")
    
    if not ZENO_PASSWORD:
        logger.error("❌ يجب تعيين ZENO_PASSWORD")
        return
        
    # التأكد من وجود ملف الطلبات
    playlist_manager.ensure_queue_file()
    
    # اختبار الاتصال أولاً
    if stream_test_tone():
        logger.info("✅ الاتصال بالمحطة يعمل بنجاح")
        send_notification_to_chat("🎵 نظام البث المستمر جاهز ويعمل!")
    else:
        logger.error("❌ فشل الاتصال بالمحطة")
        send_notification_to_chat("⚠️ مشكلة في الاتصال بمحطة الراديو")
        return
    
    consecutive_failures = 0
    
    # عرض حالة قائمة التشغيل
    status = playlist_manager.get_queue_status()
    logger.info(f"📊 حالة قائمة التشغيل: {status}")
    
    while True:
        try:
            # التحقق من أمر skip قبل الانتقال للأغنية التالية
            if check_skip_command():
                logger.info("⏭️ تم تنفيذ أمر skip - الانتقال للأغنية التالية")
                continue  # التخطي للأغنية التالية
            
            # الحصول على الأغنية التالية (طلب مستخدم أو من القائمة الافتراضية)
            song = get_next_song()
            
            if song:
                # تحديد نوع الأغنية
                is_user_request = playlist_manager.is_playing_user_request
                song_type = "طلب مستخدم" if is_user_request else "أغنية افتراضية"
                
                logger.info(f"📥 {song_type}: {song}")
                send_notification_to_chat(f"🎵 جاري تحضير: {song}")
                
                # محاولة بث الأغنية (سيتم التحقق من skip أثناء العملية)
                result = try_alternative_sources(song)
                
                if result == StreamResult.SUCCESS:
                    logger.info(f"✅ نجح بث: {song}")
                    send_notification_to_chat(f"✅ يُبث الآن: {song}")
                    
                    # تسجيل بدء الأغنية بنجاح وحذف الطلب إذا كان من المستخدم
                    mark_song_started_successfully(song)
                    
                    # تسجيل انتهاء الأغنية
                    mark_song_finished(song)
                    consecutive_failures = 0
                    
                    # انتظار قصير بين الأغاني
                    time.sleep(2)
                elif result == StreamResult.SKIPPED:
                    logger.info(f"⏭️ تم تخطي: {song}")
                    send_notification_to_chat(f"⏭️ تم تخطي الأغنية: {song}")
                    
                    # تسجيل انتهاء الأغنية بدون معاملتها كفشل
                    mark_song_finished(song)
                    consecutive_failures = 0
                    
                    # الانتقال للأغنية التالية فوراً
                    continue
                else:
                    logger.warning(f"⚠️ فشل بث: {song}")
                    
                    # إذا كان طلب مستخدم ولم ينجح، تسجيل الفشل
                    if is_user_request:
                        mark_request_failed(song)
                        send_notification_to_chat(f"⚠️ لم يتم العثور على: {song} - سنعاود المحاولة")
                        logger.info(f"🔄 طلب المستخدم سيبقى في القائمة: {song}")
                    
                    consecutive_failures += 1
                
                # إذا فشلت عدة محاولات متتالية، أرسل نغمة تجريبية
                if consecutive_failures >= 3:
                    logger.info("🔄 إرسال نغمة تجريبية بعد عدة فشل")
                    if stream_test_tone():
                        consecutive_failures = 0
                        
            else:
                # لا توجد أغاني متاحة، بث نغمة تجريبية
                logger.warning("⚠️ لا توجد أغاني متاحة، بث نغمة تجريبية")
                stream_test_tone()
                time.sleep(10)
                
        except KeyboardInterrupt:
            logger.info("🛑 تم إيقاف الخدمة")
            # حفظ الحالة قبل الإغلاق
            playlist_manager.save_state()
            break
        except Exception as e:
            logger.error(f"❌ خطأ في الحلقة الرئيسية: {e}")
            time.sleep(10)

if __name__ == "__main__":
    main()