<div dir="rtl">

# 🕌 Salah Widget: مواقيت الصلاة والأذكار والأدعية

ويدجت مجاني وخفيف لسطح المكتب على **Windows 10/11** و **Linux**، من غير إعلانات ومن غير حساب.

**[الموقع](https://salah-widget.vercel.app/)** · **[تحميل نسخة Windows](https://github.com/Abdosamy255/salah-widget/releases/latest/download/SalahWidget-Windows.exe)** · **[تحميل نسخة Linux](https://github.com/Abdosamy255/salah-widget/releases/latest/download/SalahWidget-Linux.deb)**

</div>

<p align="center"><img src="https://img.shields.io/github/downloads/Abdosamy255/salah-widget/total?label=downloads&color=2ea043" alt="عدد مرات التحميل" /></p>
<p align="center"><img src="preview.png" width="300" alt="ويدجت مواقيت الصلاة" /></p>

<div dir="rtl">

## المميزات

- **مواقيت الصلاة** بحساب فلكي على الجهاز نفسه بطريقة الهيئة المصرية العامة للمساحة، مع حلقة عدّ تنازلي للصلاة القادمة.
- **تحديد الموقع تلقائيًا**، أو اختيار مدينة من 23 مدينة، مع ضبط الدقائق على أذان مسجدك.
- **أذكار الصباح والمساء** بعدّاد تفاعلي يحفظ تقدمك ويبدأ من جديد كل يوم مع الفجر.
- **أدعية مختارة** في 5 أقسام: الحزن، فك الكرب، الامتحان، الرزق، جوامع الدعاء. ضغطة واحدة تنسخ الدعاء.
- **الأذان بصوت المؤذن:** مشاري العفاسي أو منصور الزهراني أو أحمد النفيس أو مصطفى أوزجان، أو أي ملف صوت من جهازك، مع زرار إيقاف.
- **نداء صوتي** باسم الصلاة: "اقترب موعد صلاة المغرب" قبلها بعشر دقائق، و"حان الآن موعد أذان المغرب" في وقتها.
- **بطاقات أذكار** دورية صامتة.
- **المناسبات الإسلامية** القادمة وعدد الأيام الباقية عليها.
- **تحديث بضغطة واحدة:** لما ينزل إصدار جديد يظهر زرار "تحديث" على الويدجت.
- **3 ثيمات** ووضع مصغّر، وخطوط Cairo و Amiri مدمجة.

</div>

<p align="center"><img src="images/themes.png" width="720" alt="الثيمات الثلاثة" /></p>
<p align="center"><img src="images/adhkar-duas.png" width="720" alt="نافذة الأذكار ونافذة الأدعية" /></p>

<div dir="rtl">

## التحميل والتشغيل

### Windows 10 / 11

1. حمّل [SalahWidget-Windows.exe](https://github.com/Abdosamy255/salah-widget/releases/latest/download/SalahWidget-Windows.exe) (حوالي 6 ميجابايت).
2. حطّه في مكان ثابت، زي فولدر المستندات، واضغط عليه دبل كليك. مش محتاج تثبيت ولا Python.
3. لو ظهرت رسالة SmartScreen اضغط **More info** ثم **Run anyway**. الرسالة بتظهر لأن الملف غير موقّع بشهادة مدفوعة.

عشان يفتح مع الجهاز: من الإعدادات، افتح "المظهر والتشغيل" وفعّل "التشغيل مع ويندوز".

لإزالته: كليك يمين على الويدجت، اقفل "التشغيل مع ويندوز"، بعدها "إغلاق البرنامج"، وامسح الملف. الإعدادات محفوظة في الفولدر ده:

</div>

```
%LOCALAPPDATA%\SalahWidget
```

<div dir="rtl">

### Linux

**Ubuntu و Mint و Debian وأشباههم:**

1. حمّل [SalahWidget-Linux.deb](https://github.com/Abdosamy255/salah-widget/releases/latest/download/SalahWidget-Linux.deb).
2. اضغط عليه دبل كليك، بعدها **Install**، واكتب كلمة سر جهازك. لو مفتحش بالدبل كليك: كليك يمين، ثم Open With، واختار App Center أو Software Install.
3. افتح **Salah Widget** من قائمة البرامج. من أول مرة هيفتح لوحده مع بداية الجهاز، وتقدر تقفلها من الإعدادات.

لإزالته: من نفس برنامج التثبيت، أو كليك يمين على أيقونته في قائمة البرامج.

**باقي التوزيعات (Fedora و Arch و openSUSE):** حمّل [ملفات المشروع zip](https://github.com/Abdosamy255/salah-widget/archive/refs/heads/main.zip) وفك ضغطها، وبعدها افتح Terminal جوه فولدر `linux` ونفّذ:

</div>

```bash
chmod +x install.sh && ./install.sh
```

<div dir="rtl">

سكربت التثبيت بينزّل مكتبة الواجهة Qt 6 لو مش موجودة، ويضيف أيقونة في قائمة البرامج وعلى سطح المكتب، ويشغّل الويدجت مع بداية الجهاز. التفاصيل والإزالة في [linux/README.md](linux/README.md).

## الاستخدام

- **تحريك الويدجت:** اسحبه من أي مكان فاضي. تقدر تقفل مكانه من الإعدادات.
- **تكبيره وتصغيره:** Ctrl مع عجلة الماوس وإنت واقف عليه، أو من الإعدادات.
- **القائمة:** كليك يمين على الويدجت أو على أيقونة الهلال جنب الساعة.
- **إخفاء وإظهار:** ضغطة على أيقونة الهلال.
- **الأذكار:** كل ضغطة على الذكر بتعدّ مرة، ولما يكتمل بينتقل للي بعده.

## الخصوصية

البرنامج مش بيجمع أي بيانات. بيتصل بالإنترنت في 3 حالات بس، وكلها باختيارك من الإعدادات:

- **تحديد الموقع:** بيسأل خدمة ip-api.com (أو ipwho.is لو الأولى مردتش) عن المدينة حسب عنوان الشبكة.
- **صوت المؤذن:** لما تختار مؤذن، التسجيل بينزل مرة واحدة من [AlAdhan.com](https://aladhan.com/download-adhans) على جهازك. التسجيلات مش جزء من المشروع، وحقوقها لأصحابها.
- **التحديثات:** بيسأل GitHub مرتين في اليوم عن آخر إصدار. التنزيل بيبدأ لما تضغط على الزرار بس، والملف بيتراجع قبل ما يتثبّت.

## للمطورين

| الفولدر | المحتوى |
| --- | --- |
| [windows/](windows) | نسخة ويندوز: Python من غير أي مكتبات خارجية (Win32 و GDI+) |
| [linux/](linux) | نسخة لينكس: Python مع PyQt6 أو PySide6 |

الشاشات والحسابات ملفات مشتركة بين النسختين: `prayer_times.py` و `updates.py` و `adhan.py` واختباراتهم وملفات `views.py` و `ui.py` و `icons.py` و `theme.py`. لو عدّلت واحد منها انسخه للنسخة التانية، والاختبارات بتتأكد إنهم متطابقين.

</div>

```bash
# Windows: run, test, build dist\SalahWidget-Windows.exe
cd windows
run.bat
python -m unittest
build.bat

# Linux: run, test, build the .deb
cd linux
python3 salah_linux.py
python3 -m unittest
./packaging/build_deb.sh   # builds dist/SalahWidget-Linux.deb
```

<div dir="rtl">

### نشر إصدار جديد

1. غيّر `VERSION` في `updates.py` في الفولدرين، ومعاه الرقم في `windows/version_info.txt`.
2. ابني الملفين: `windows/build.bat` و `linux/packaging/build_deb.sh`.
3. اعمل Release على GitHub برقم أعلى (زي `v1.3`) وارفع عليه `SalahWidget-Windows.exe` و `SalahWidget-Linux.deb` بنفس الأسماء.

كل اللي عندهم البرنامج هيظهرلهم زرار التحديث لوحده.

جمل النداء الصوتي مولّدة بنموذج [Supertonic 3](https://github.com/supertone-inc/supertonic).

خطوط Cairo و Amiri مرفقة برخصة SIL Open Font License، ونصها جنب ملفات الخطوط.

</div>
