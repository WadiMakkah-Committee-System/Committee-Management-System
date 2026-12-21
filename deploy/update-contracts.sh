#!/usr/bin/env bash
# =====================================================================
# deploy/update-contracts.sh
# الهدف: تحديث واجهة العقود على السيرفر بدون لمس بقية النظام.
#
# المسؤولية: يسحب آخر صورة نشرها مستودع منصة العقود، ويشغّل حاوية
# contracts-web منها. إذا لم تتغير الصورة لا يحدث شيء، وإذا فشل السحب تبقى
# النسخة الحالية شغالة.
#
# الإعداد لأول مرة (على السيرفر):
#   1. docker login ghcr.io   (مفتاح GitHub بصلاحية read:packages فقط)
#   2. ./deploy/update-contracts.sh
#   3. سطر cron كل 10 دقائق (crontab -e):
#      */10 * * * * <مسار المشروع>/deploy/update-contracts.sh >>/tmp/update-contracts.log 2>&1
# =====================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose -f "$APP_DIR/docker-compose.prod.yml" --profile contracts)

# نفس قفل deploy.sh: لا يعمل أثناء نشر المنصة، ويحاول في المرة القادمة.
exec 9>"$APP_DIR/.deploy.lock"
flock -n 9 || exit 0

"${COMPOSE[@]}" pull --quiet contracts-web
"${COMPOSE[@]}" up -d --no-deps contracts-web
