# نظام إدارة اللجان والاجتماعات — Backend (FastAPI + Socket.IO)
# تحديث 2026-09-12: أول Dockerfile للمشروع — لنشر الباك-إند على Railway
# (أو أي استضافة تدعم Dockerfile قياسي). راجعي app/main.py للتأكد من إن
# نقطة التشغيل الفعلية هي socket_app (تغليف Socket.IO لتطبيق FastAPI)،
# وليس app مباشرة — تفصيل موثّق بتعليق app/main.py نفسه.

FROM python:3.11-slim

WORKDIR /app

# gcc: احتياطًا لبعض الحزم (مثل bcrypt) اللي أحيانًا تحتاج تُبنى من
# المصدر على معماريات/نسخ بايثون معينة لو ما توفر wheel جاهز.
# ffmpeg (2026-11-04): إصلاح مدة تسجيلات الاجتماعات بعد دمج قطعها (نسخ بدون
# إعادة ترميز — راجعي recording_sessions._remux_with_duration).
RUN apt-get update && apt-get install -y --no-install-recommends gcc ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# LibreOffice (2026-11-30): تحويل Word وPowerPoint إلى PDF لميزة "عرض للحضور" داخل
# غرفة الاجتماع (راجعي app/core/office_converter.py). نسخ nogui (بدون واجهة رسومية)
# للكاتب والعروض فقط. الخطوط: Noto وAmiri للعربي، وCarlito/Caladea/Liberation بنفس
# مقاسات خطوط Microsoft (Calibri/Cambria/Arial/Times) عشان ما يتغير ترتيب الصفحات.
# طبقة مستقلة عن السطر السابق حتى لا يُعاد تنزيلها مع كل تعديل على ما قبلها.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui libreoffice-impress-nogui \
        fonts-noto-core fonts-hosny-amiri fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Railway (وأغلب منصات PaaS) تمرر رقم البورت عبر متغير البيئة PORT —
# القيمة الافتراضية 8000 للتشغيل المحلي عبر docker run بدون PORT.
ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:socket_app --host 0.0.0.0 --port ${PORT}"]
