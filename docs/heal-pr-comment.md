## LipiGate heal report

> **Original store NOT modified** — heal worked on a copy; nothing below is applied until a human lands it as a reviewed diff.
> **2 UNKNOWN remain: human decision required, do not merge** — REVIEW is not PASS; UNKNOWN is a block, not a warning.

Gate before: **BLOCKED** — 19 PASS · 7 FAIL · 1 WAIVED · 2 UNKNOWN
Gate after: **REVIEW** — 27 PASS · 0 FAIL · 0 WAIVED · 2 UNKNOWN

### Blocked journeys (before)

- `j-ar-0-android` — ar · zero · `PLURAL_VARIANT_MISSING`
- `j-ar-11-android` — ar · many · `PLURAL_VARIANT_MISSING`
- `j-ar-2-android` — ar · two · `PLURAL_VARIANT_MISSING`
- `j-ar-3-kiosk` — ar · few · `GLYPH_CHAIN_GAP`
- `j-mr-0-android` — mr · other · `PLURAL_VARIANT_MISSING`
- `j-mr-notif-2-kiosk` — mr · other · `GLYPH_CHAIN_GAP`
- `j-pl-1_0-web` — pl · other · `PLURAL_VARIANT_MISSING`

### Verified fixes applied (each rehearsed, zero regressions)

1. `FIX-add-mr-other` (ADD_VARIANT) — restores j-mr-0-android, j-mr-2-android
2. `FIX-add-ar-many` (ADD_VARIANT) — restores j-ar-11-android
3. `FIX-add-ar-two` (ADD_VARIANT) — restores j-ar-2-android
4. `FIX-add-ar-zero` (ADD_VARIANT) — restores j-ar-0-android
5. `FIX-add-deva-fallback-kiosk` (ADD_FALLBACK_EDGE) — restores j-mr-notif-2-kiosk
6. `FIX-add-arabic-fallback-kiosk` (ADD_FALLBACK_EDGE) — restores j-ar-3-kiosk — requires FIX-add-deva-fallback-kiosk first (verified in sequence, not standalone)
7. `FIX-add-pl-other` (ADD_VARIANT) — restores j-pl-1_0-web

### Patch (variant diff; `TODO_TRANSLATE` = human must translate)

```diff
--- catalog variants (before)
+++ catalog variants (healed)
@@ -3,7 +3,7 @@
     "ar": "{count, plural, zero {لا رصيد متبقٍ} one {رصيد واحد متبقٍ} two {رصيدان متبقيان} few {# أرصدة متبقية} many {# رصيدًا متبقيًا} other {# رصيد متبقٍ}}",
     "en": "{count, plural, one {# credit left} other {# credits left}}",
     "mr": "{count, plural, one {# क्रेडिट शिल्लक} other {# क्रेडिट शिल्लक आहेत}}",
-    "pl": "{count, plural, one {# kredyt pozostał} few {# kredyty pozostały} many {# kredytów pozostało}}"
+    "pl": "{count, plural, one {# kredyt pozostał} few {# kredyty pozostały} many {# kredytów pozostało} other {# kredytu pozostało}}"
   },
   "billing.invoice_ready": {
     "ar": "{count, plural, zero {لا فواتير جاهزة} one {فاتورة واحدة جاهزة} two {فاتورتان جاهزتان} few {# فواتير جاهزة} many {# فاتورة جاهزة} other {# فاتورة جاهزة}}",
@@ -21,7 +21,7 @@
     "ar": "{count, plural, zero {لم يتم اختيار أي عنصر} one {تم اختيار عنصر واحد} two {تم اختيار عنصرين} few {تم اختيار # عناصر} many {تم اختيار # عنصرًا} other {تم اختيار # عنصر}}",
     "en": "{count, plural, one {# item selected} other {# items selected}}",
     "hi": "{count, plural, one {# वस्तु चुनी गई} other {# वस्तुएँ चुनी गईं}}",
-    "mr": "{count, plural, one {# वस्तू निवडली}}",
+    "mr": "{count, plural, one {# वस्तू निवडली} other {# वस्तू निवडल्या}}",
     "pl": "{count, plural, one {# produkt wybrany} few {# produkty wybrane} many {# produktów wybranych} other {# produktu wybranego}}"
   },
   "checkout.offer_banner": {
@@ -53,7 +53,7 @@
     "pl": "Śledź zamówienie"
   },
   "orders.units_shipped": {
-    "ar": "{count, plural, one {تم شحن وحدة واحدة} few {تم شحن # وحدات} other {تم شحن # وحدة}}",
+    "ar": "{count, plural, zero {لم يتم شحن أي وحدة} one {تم شحن وحدة واحدة} two {تم شحن وحدتين} few {تم شحن # وحدات} many {تم شحن # وحدةً} other {تم شحن # وحدة}}",
     "en": "{count, plural, one {# unit shipped} other {# units shipped}}",
     "mr": "{count, plural, one {# युनिट पाठवले} other {# युनिट पाठवली}}",
     "pl": "{count, plural, one {# jednostka wysłana} few {# jednostki wysłane} many {# jednostek wysłanych} other {# jednostki wysłanej}}"
```

### Still needs a human

- `j-mr-notif-2-desktop` — UNKNOWN · `UNPROFILED_FONT`
- `j-mr-offer-2-android` — UNKNOWN · `ICU_UNSUPPORTED`

_PASS = CLDR plural + target cmap chain; visual layout stays UNKNOWN. Rehearsals ran in Relate transactions with an independent oracle check; the original store was not modified._
