"""
الهدف:
نقطة الدخول الرئيسية لتطبيق FastAPI — تجميع الإعدادات، الـ Middleware
(CORS)، ومعالجات الأخطاء العامة، وربط راوترات API.

المسؤولية:
- إنشاء تطبيق FastAPI واحد وتسجيل كل الراوترات عليه.
- تفعيل CORS للسماح للواجهة الأمامية (React) بالاتصال.
- توفير مسار /health بسيط للتحقق من أن الخدمة تعمل (Health Check).
"""

import logging
import time as _perf_time
from contextlib import asynccontextmanager

import socketio
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.gzip import GZipMiddleware

logger = logging.getLogger(__name__)

from app.api.v1.router import api_router
from app.core import perf_probe
from app.core.config import settings
from app.core.scheduler import start_scheduler
from app.db.session import DB_DRIVER, get_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    # المهمة المجدولة لتذكيرات المهام وتنبيهات التأخر (راجعي app/core/scheduler.py)
    scheduler_task = start_scheduler()
    yield
    scheduler_task.cancel()

from app.core.request_context import RequestContextMiddleware
from app.core.socketio_server import sio

app = FastAPI(
    title="نظام إدارة اللجان والاجتماعات - API",
    description="Committee & Meeting Management System — Backend API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS: مفتوح بالتطوير، ومقيَّد بالإنتاج لنطاقات settings.CORS_ORIGINS
# (تحديث 2026-09-12 — نشر المنصة على استضافة عامة: كانت القائمة هنا
# فارغة تمامًا بالإنتاج قبل هذا التحديث، أي كل الطلبات كانت تُرفض).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.ENVIRONMENT == "development" else settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # 2026-11-01: الواجهة على نطاق آخر لا تقرأ Content-Disposition إلا لو
    # كُشفت صراحة — بدونها التنزيل يأخذ اسمًا عامًا ("attachment") بدل اسم
    # الملف العربي الفعلي (مرفقات الاجتماعات، المحضر PDF، التسجيل).
    expose_headers=["Content-Disposition"],
    # تحسين أداء 2026-10-28: الواجهة والباك على نطاقين مختلفين، فالمتصفح
    # يرسل طلب فحص مسبق (OPTIONS) قبل أي رابط جديد — رحلة شبكة كاملة إضافية
    # للخادم. الافتراضي يحفظ نتيجة الفحص 10 دقائق فقط؛ ساعتان (أقصى ما
    # يقبله Chrome) تلغي تكرار الفحص لنفس الروابط طوال الاستخدام اليومي.
    max_age=7200,
)

# تحديث 2026-09-12: ضغط الاستجابات (gzip) لأي استجابة أكبر من 1KB —
# يقلل حجم البيانات المنقولة عبر الشبكة (خصوصًا قوائم JSON الطويلة)،
# تحسين بسيط وآمن تمامًا، لا يمس أي منطق عمل.
app.add_middleware(GZipMiddleware, minimum_size=1000)

# تعدد الأدوار (migration 0046): يصفّر سياق الفاعل (من + بأي صفة) لكل طلب —
# راجعي app/core/request_context.py. يُستخدم لتسجيل الصفة بسجل التدقيق فقط.
app.add_middleware(RequestContextMiddleware)

app.include_router(api_router)


# إصلاح 2026-09-13 (بلاغ لاما — صفحة المحضر تعطّلت بخطأ "CORS policy" رغم
# إعداد CORS نفسه سليم)، تصحيح 2026-09-14 (بلاغ لاما — نفس الخطأ استمر
# رغم هذا الإصلاح، تأكَّد فعليًا بإنشاء اجتماع جديد: POST /meetings رجع
# 500 حقيقي لكن بلا أي CORS headers، بالضبط زي قبل الإصلاح):
#
# فهمي الأصلي بالأمس كان خاطئًا. قرأت فعليًا Starlette.build_middleware_
# stack (starlette/applications.py) للتأكد هذي المرة بدل الافتراض:
#
#     for key, value in self.exception_handlers.items():
#         if key in (500, Exception):
#             error_handler = value       # <-- يُنزَع من القائمة العادية
#         else:
#             exception_handlers[key] = value
#     middleware = (
#         [Middleware(ServerErrorMiddleware, handler=error_handler, ...)]
#         + self.user_middleware            # (CORS/Gzip/perf_trace هنا)
#         + [Middleware(ExceptionMiddleware, handlers=exception_handlers, ...)]
#     )
#
# أي @app.exception_handler(Exception) تحديدًا (خلاف أي استثناء آخر
# محدَّد بالاسم) يُستثنى عمدًا من ExceptionMiddleware الداخلية (الطبقة
# جوّا CORS) ويُثبَّت بدله كمعالج لـServerErrorMiddleware نفسها — وهي
# الطبقة الخارجية فعليًا، خارج CORSMiddleware تمامًا. يعني تسجيل هذا
# المعالج كان يشتغل فعلًا (الاستثناء يُسجَّل بالـLogs)، لكن استجابته
# نفسها ما كانت تمر على CORSMiddleware إطلاقًا — فتبقى بلا أي CORS
# headers بالضبط كما لو ما فيه معالج أصلًا. الإصلاح الحقيقي: إضافة
# CORS headers يدويًا هنا (نفس منطق CORSMiddleware نفسه: انعكاس الأصل
# (Origin) المسموح به + Allow-Credentials)، بدل الاعتماد على مرور
# الاستجابة عبر CORSMiddleware — لأنها لا تمر عليها بهذا الموقع تحديدًا.
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    response = JSONResponse(
        status_code=500,
        content={"detail": "حدث خطأ غير متوقع في الخادم، يُرجى المحاولة مرة أخرى"},
    )
    allowed_origins = ["*"] if settings.ENVIRONMENT == "development" else settings.cors_origins_list
    origin = request.headers.get("origin")
    if origin and (origin in allowed_origins or "*" in allowed_origins):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """فحص بسيط للتأكد من أن الخدمة تعمل — لا يتحقق من الاتصال بقاعدة البيانات.

    db_driver (2026-10-28): مشغّل قاعدة البيانات الفعلي (psycopg أو asyncpg)
    — للتأكد بعد التشغيل المحلي أو النشر أي مسار يعمل (راجعي app/db/session.py)."""
    return {"status": "ok", "environment": settings.ENVIRONMENT, "db_driver": DB_DRIVER}


# ============================================================
# تحقيق أداء لاما 2026-09-12 — Middleware + نقطتان مؤقتتان معزولتان
# ============================================================
# الهدف الوحيد: قياس فعلي (لا افتراض) لمكان الـ20-30 ثانية الملحوظة
# بالمتصفح. كل شيء بهذا القسم مؤقت ويُحذف فور تحديد السبب الجذري.


@app.middleware("http")
async def perf_trace_middleware(request: Request, call_next):
    """يلف كل طلب HTTP: يبدأ تتبّع المراحل (perf_probe.start_trace)،
    ويقيس الزمن الكلي من استلام الطلب حتى جهوز الاستجابة (قبل أي
    buffering/تشفير إضافي من Render/الشبكة نفسها — هذا الفرق تحديدًا هو
    ما يحدد هل العائق داخل تطبيقنا أو خارجه بالطبقات الأدنى: proxy/
    keep-alive/cold start). يطبع سطر PERF واحد بـstdout (يظهر بـRender
    Logs مباشرة) + يرجع X-Perf-Trace/X-Perf-Total-Ms كـheaders.

    تحديث 2026-09-14 (إيقاف الأداة بالإنتاج): التحقيق الأصلي خلص، وإبقاء
    هذا الـmiddleware شغّالًا على كل طلب بالإنتاج يسبب تكلفة أداء حقيقية
    (قياس + طباعة stdout بكل طلب) ويسرّب نص استعلامات SQL الفعلي عبر
    X-Perf-Trace header لأي عميل يفحص الـheaders. من الآن يعمل فقط
    بالتطوير — بأي بيئة ثانية يمر الطلب مباشرة بدون أي قياس."""
    if settings.ENVIRONMENT != "development":
        return await call_next(request)
    perf_probe.start_trace()
    t0 = _perf_time.perf_counter()
    # تشخيص 2026-09-13: caller افتراضي على مستوى الطلب كامل — أي استعلام
    # يُطلَق خارج أي كتلة perf_probe.caller(...) أدق بكود الخدمة (مثلًا
    # أثناء تسلسل/تجهيز الاستجابة Pydantic بعد رجوع دالة الخدمة، أو من
    # مسار لم نضع فيه caller محدد بعد) يظهر بهذا الاسم بدل "?" المبهم —
    # دليل مباشر إن كان السبب فعلًا تسلسل الاستجابة أو مكانًا لم نغطّه.
    with perf_probe.caller(f"http_request_default[{request.method} {request.url.path}]"):
        response = await call_next(request)
    total_ms = round((_perf_time.perf_counter() - t0) * 1000, 1)
    trace_str = perf_probe.trace_summary()
    response.headers["X-Perf-Total-Ms"] = str(total_ms)
    if trace_str:
        # إصلاح 2026-09-13 (اكتُشف أثناء تحقيق N+1 الثاني): القص كان على
        # 4000 حرف فقط، بينما print() بالأسفل يسجّل الـtrace كاملًا بدون
        # قص بالـLogs — لطلب فيه ~40 استعلام، الـmarker واستعلامات الإصلاح
        # كانت تقع بعد نقطة القص، فتظهر نتيجة NEW_CODE_CONFIRMED: False
        # خاطئة بفحص لاما رغم أن الكود الصحيح فعليًا كان يشتغل (تأكَّد هذا
        # من Render Logs الخام وقتها). رفع الحد هنا يخلي X-Perf-Trace
        # نفسه مطابقًا لما يُسجَّل بالـLogs لأي تتبّع معقول الحجم.
        # رفع إضافي 2026-09-13: نص كل استعلام بالتتبّع صار أطول الآن
        # (200 حرف بدل 70 + معلومات caller/params لكل استعلام، راجعي
        # app/db/session.py) — 15000 حرف صارت تقصّ تتبّع 65 استعلام
        # قبل نهايته. 30000 كافية له مع هامش، ولا تزال أقل من حدود
        # الـheader المعتادة عند أغلب البنى التحتية.
        response.headers["X-Perf-Trace"] = trace_str[:30000].encode("ascii", "ignore").decode("ascii")
    print(
        f"[PERF] {request.method} {request.url.path} total={total_ms}ms | {trace_str}",
        flush=True,
    )
    return response


@app.get("/performance-test", tags=["Perf-Debug"])
async def performance_test() -> dict[str, str]:
    """بدون DB/Redis/Auth إطلاقًا — يعزل HTTP overhead المحض + سلوك
    Render/proxy/cold-start عن أي طبقة أخرى بالتطبيق. إن كان هذا وحده
    بطيئًا، فالسبب خارج منطق تطبيقنا كليًا (شبكة/proxy/worker/cold start)."""
    return {"status": "ok"}


@app.get("/performance-db-test", tags=["Perf-Debug"])
async def performance_db_test(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """بدون Auth/Redis — استعلام SELECT 1 وحيد فقط. يعزل وقت الحصول على
    اتصال قاعدة بيانات + تنفيذ أبسط استعلام ممكن عن أي منطق عمل فعلي."""
    with perf_probe.timed("db_test.select_1"):
        await db.execute(text("SELECT 1"))
    return {"status": "ok"}


# تحديث 2026-09-10 (قرار لاما — استبدال قناة الاجتماع/المحضر اللحظية
# بـSocket.IO بدل WebSocket الخام): راجعي app/core/socketio_server.py
# لمعالجات الأحداث. جرّبت أولًا app.mount("/socket.io", ...) العادي —
# تبيّن إنه غير موثوق مع Socket.IO تحديدًا (مشكلة معروفة موثّقة بمستودع
# FastAPI نفسه: قص المسار عبر mount يتعارض مع فحص socketio_path الداخلي
# لمكتبة python-socketio، يسبب أخطاء CORS/اتصال غريبة). الطريقة الموثّقة
# رسميًا بديلًا: تغليف تطبيق FastAPI بالكامل داخل socketio.ASGIApp (بدل
# تركيبه تحته) عبر other_asgi_app — والنتيجة socket_app هي الهدف الفعلي
# لتشغيل uvicorn الآن، بدل app مباشرة (راجعي رسالتي لاما — لازم أمر
# التشغيل يتغيّر لـ"uvicorn app.main:socket_app --reload").
socket_app = socketio.ASGIApp(sio, other_asgi_app=app, socketio_path="socket.io")
