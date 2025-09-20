#!/usr/bin/env python3
"""
Zeno.fm Real-time Music Streamer
يقرأ من queue.txt ويبث الموسيقى مباشرة على محطة Zeno.fm
"""

import os
import time
import subprocess
import logging
from pathlib import Path

# إعداد نظام التسجيل
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('streamer')

# بيانات Zeno.fm من متغيرات البيئة
ZENO_PASSWORD = os.getenv("ZENO_PASSWORD")
ZENO_MOUNT = "wqnjrwbxbxttv"  # mountpoint محطتك
ZENO_URL = f"icecast://source:{ZENO_PASSWORD}@stream.zeno.fm:80/{ZENO_MOUNT}"

# ملف قائمة الانتظار
QUEUE_FILE = "queue.txt"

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

def stream_to_zeno(query):
    """بث الموسيقى إلى Zeno.fm"""
    try:
        logger.info(f"🎵 بدء البث: {query}")
        
        # تحقق من وجود yt-dlp و ffmpeg
        if not ZENO_PASSWORD:
            logger.error("❌ ZENO_PASSWORD غير محدد في متغيرات البيئة")
            return False
            
        # إذا كان الطلب رابط YouTube مباشر
        if "youtu" in query.lower():
            search_query = query
        else:
            # البحث في YouTube
            search_query = f"ytsearch1:{query}"
            
        # أمر البث المباشر باستخدام pipe
        cmd_str = f'yt-dlp --format bestaudio --output - "{search_query}" | ffmpeg -i pipe:0 -f mp3 -content_type audio/mpeg -b:a 128k "{ZENO_URL}"'
        
        logger.info(f"تنفيذ الأمر: {cmd_str}")
        
        result = subprocess.run(
            cmd_str, 
            shell=True, 
            capture_output=True, 
            text=True,
            timeout=300  # 5 دقائق حد أقصى لكل أغنية
        )
        
        if result.returncode == 0:
            logger.info(f"✅ تم بث {query} بنجاح")
            return True
        else:
            logger.error(f"❌ فشل البث: {result.stderr}")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error(f"⏰ انتهت مهلة البث لـ {query}")
        return False
    except Exception as e:
        logger.error(f"❌ خطأ في البث: {e}")
        return False

def main():
    """الحلقة الرئيسية للبث"""
    logger.info("🚀 بدء خدمة البث المباشر لـ Zeno.fm")
    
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
                success = stream_to_zeno(request)
                
                if not success:
                    logger.warning(f"⚠️ فشل في بث: {request}")
                    # يمكن إضافة الطلب مرة أخرى للمحاولة لاحقاً
                    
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