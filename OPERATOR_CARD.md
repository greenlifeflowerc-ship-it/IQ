# 🛫 بطاقة المشغّل · Operator Card
### مطار بغداد الدولي — نظام الإعلانات الصوتية / Baghdad Intl — PA Announcements

أرسل سطراً واحداً إلى البوت. الكلمات المفتاحية (`F`, `A`, `G`, `N`) غير حسّاسة لحالة الأحرف.
Send one line to the bot. Keywords (`F`, `A`, `G`, `N`) are case-insensitive.

| النوع / Type | الصيغة / Format | مثال / Example |
|---|---|---|
| **مغادرة / Departure** | `<AIRLINE> <flight> <dest> G <gate>` | `IA 215 IST G 24` |
| **نداء أخير / Final call** | `<AIRLINE> F <flight> <dest> G <gate>` | `IA F 215 IST G 24` |
| **وصول / Arrival** | `<AIRLINE> A <flight> <dest>` | `IA A 215 IST` |
| **نداء مسافر / Paging** | `N <name>` | `N محمد` |
| **صوت مباشر / Direct voice** | أرسل رسالة صوتية / send a voice message | يُبثّ كما هو / plays as-is |

**قواعد / Rules**
- البوابة تقبل `24` أو `G24`. الأرقام من 1 إلى 9999. / Gate accepts `24` or `G24`. Numbers 1–9999.
- الرمز غير المعروف أو الأمر الخاطئ **يُرفض ويُسجّل** ولا يُبثّ شيء ناقص.
  Unknown code or malformed command is **rejected and logged** — nothing partial airs.

**أوامر البوت / Bot commands**
- `/help` — الصيغ / usage
- `/whoami` — رقمك ودورك / your id + role  ← أرسله للمشرف لإضافتك / send to admin to be added
- `/status` — الحالة / status
- `/kill` · `/resume` — إيقاف/استئناف البث (للمشرف) / halt/resume (admin)

**رموز شائعة / Common codes** — IST إسطنبول · DXB دبي · AMM عمّان · CAI القاهرة ·
DOH الدوحة · BEY بيروت · NJF النجف · BSR البصرة · EBL أربيل  (القائمة الكاملة في لوحة الإدارة / full list in the dashboard).

> عند أي خطأ يرد البوت بالصيغة الصحيحة. / On any error the bot replies with the correct format.
