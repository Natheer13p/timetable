# خدمة امتحانات "جدول الحصص" (Timetable)

خدمة مستقلة صغيرة جداً (Flask + gunicorn worker واحد + SQLite على Railway Volume).
لا علاقة لها بأي مشروع آخر، ولا تستعمل Redis أو PostgreSQL.

## المتغيرات على Railway
| المتغير | القيمة |
|---|---|
| `EXAMS_ADMIN_PIN` | لم يعد مستعملاً — رمز الإدارة صار ثابتاً في `app.py`: `612466` |
| `DB_PATH` | `/data/exams.db` |
| `PORT` | يعطيه Railway تلقائياً |

## خطوات النشر على Railway
1. ارفع مجلد `Timetable` (مع `server/`) إلى GitHub.
2. Railway → **New Project** → **Deploy from GitHub repo** → اختر ريبو `Timetable`.
3. من الخدمة: **Settings → Source → Root Directory = `server`**.
   - بديل CLI: من داخل `server/` شغّل `railway login` ثم `railway init` ثم `railway up`.
4. **Data / Volumes → Add Volume** → Mount path = `/data`.
5. **Variables**: أضف `EXAMS_ADMIN_PIN` و `DB_PATH=/data/exams.db`.
6. **Settings → Networking → Generate Domain** → انسخ دومين الخدمة الجديد.
7. بعد النشر افتح `https://<railway-domain>/healthz` وتأكد أنه يرجع `{"status":"ok"}`.
8. ضع الدومين الجديد في `app/src/main/assets/index.html` داخل:
   ```js
   var EXAMS_BASE_URL = "https://<railway-domain>";
   ```
   ثم ابنِ نسخة جديدة من التطبيق.

## نقاط النهاية
- `GET /healthz`
- `GET /api/exams?version=<آخر نسخة>` → `{version, exams:[...]}` أو `304` إذا ما تغير شي (يدعم `If-None-Match` أيضاً).
- `POST /api/exams` بهيدر `X-Admin-Pin` وجسم:
  ```json
  {"date":"2026-12-20","class_names":["الرابع العلمي أ"],"period":3,"subject":"رياضيات","overrides":{}}
  ```
- `DELETE /api/exams/<id>` بهيدر `X-Admin-Pin`.

## ملاحظات مهمة
- التطبيق يقرأ الرابط من `EXAMS_BASE_URL` داخل `app/src/main/assets/index.html`، وقيمته الحالية هي دومين الخدمة المنشورة: `https://timetable-production-a58ada7c.up.railway.app` (خدمة Railway مستقلة باسم `practical-adaptation`).
- رمز الإدارة PIN يُكتب في نافذة «امتحان ليوم معين» داخل التطبيق ويُحفظ على الجهاز، ولا يُخزَّن على الخادم كنص.
- `GET /api/exams` يُرجع فقط امتحانات اليوم وما بعده (بتوقيت العراق UTC+3).
- إذا كنت تستخدم نسخة PWA المنشورة في مجلد `publish/` فتذكّر تحديث نسخة `index.html` هناك أيضاً.

## تشغيل محلي / اختبارات
```bash
pip install -r requirements.txt
python -m unittest -v test_server.py
```
