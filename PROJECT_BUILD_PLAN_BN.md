# Saltwind Resort — তিনজন মিলে Full Project Build Plan

## উদ্দেশ্য ও কাজের ভাগ

এই project-এ database design ও Django models তৈরি আছে। পরের কাজ হলো HTML/Django templates, CSS এবং backend views/routes/services একসঙ্গে page-by-page সম্পূর্ণ করা; প্রত্যেক কাজ GitHub-এ reviewable ভাবে push/merge হবে।

| সদস্য | নির্দিষ্ট দায়িত্ব | যে ফাইলগুলো সাধারণত বদলাবে |
|---|---|---|
| তুমি — Backend | Django views, URL patterns, forms, permissions, workflow services, tests, migrations, data/context contract | `*/views.py`, `*/urls.py`, `*/forms.py`, workflow/service Python files, tests, প্রয়োজন হলে models/migrations |
| বন্ধু ১ — CSS | শুধু CSS, responsive styling, colour/type/spacing, component states | `static/css/*.css` বা নির্ধারিত page CSS files |
| বন্ধু ২ — HTML/Django templates | শুধু HTML templates, Django template tags, agreed route names ও context variables ব্যবহার | `*/templates/**/*.html` |

**সীমা:** Template contributor `{% url 'bookings:...' %}`-এর মতো route reference ব্যবহার করবে, কিন্তু route-এর আসল Python view ও URL pattern backend contributor তৈরি করবে। CSS contributor template/Python বদলাবে না। Backend contributor CSS/HTML বদলাবে না, শুধু template/API contract জানাবে। কোনো shared file বদলাতে হলে PR-এ আগে coordination করতে হবে।

## বর্তমান repository থেকে যা জানা গেছে

- Django project ও business apps আছে: `accounts`, `bookings`, `rooms`, `foods`, `services`, `payments`, `core`।
- App URL files আছে, কিন্তু বর্তমানে URL patterns ফাঁকা। `config/urls.py` app-গুলো include করেছে।
- এই workspace-এর বর্তমান `develop` branch-এ `.html`, `.css` বা `.js` frontend prototype file পাওয়া যায়নি। Prototype যদি অন্য folder/branch-এ থাকে, Phase 0-তে সেটি এই shared repository-তে আনতে হবে; কাজ শুরু করার আগে সবাই যেন একই files দেখে।
- Database design: [DATABASE_OVERVIEW_BN.md](DATABASE_OVERVIEW_BN.md)। Model বা migration-এর architecture বদলানোর আগে team review করতে হবে।

## Phase 0 — Prototype, Git ও integration contract প্রস্তুত করা

**কাজগুলো:**

1. Frontend prototype কোন folder/branch-এ আছে তা নিশ্চিত করে shared repo-তে আনো। Prototype-এর design/markup অক্ষত রেখে Django template-এ ভাঙার কাজ আলাদা PR-এ করো।
2. Page inventory বানাও: prototype-এ থাকা প্রতিটি page, page-এর URL, login প্রয়োজন কি না, কোন model/data লাগে, কোন action submit হয়। নিচের page list প্রাথমিক workflow; prototype-এ না থাকা page বাদ বা নাম সংশোধন করা যাবে।
3. Route naming স্থির করো, যেমন `core:home`, `accounts:login`, `rooms:list`, `rooms:detail`, `bookings:create`, `bookings:guest_portal`, `foods:order_create`, `services:request_create`, `bookings:checkout_request_create`।
4. প্রতিটি template-এর context ও form contract লিখে রাখো। উদাহরণ: room list template-এ `rooms`, search/filter form-এর field names; booking form-এ date/guest fields।
5. Template path convention ঠিক করো, যেমন `core/templates/core/home.html`, `rooms/templates/rooms/room_list.html`; shared base হলো `core/templates/core/base.html`। Static path convention ঠিক করো, যেমন `static/css/base.css` এবং `static/css/pages/home.css`।
6. CSS class naming ও responsive breakpoints ঠিক করো; inline CSS নিষিদ্ধ রাখো যাতে CSS contributor-এর ownership পরিষ্কার থাকে।
7. `develop`-কে integration branch ধরো। `main`-এ সরাসরি কাজ বা push নয়। প্রত্যেকে নিজের branch ও Pull Request ব্যবহার করবে।

**Phase 0 exit:** Prototype shared repo-তে আছে; page inventory, route names, template paths, context/form contract এবং Git PR flow সবাই মেনে নিয়েছে।

## প্রতিটি page-এর জন্য একই parallel cycle

প্রতিটি page-এ তিনজন আলাদা feature branch-এ একই সময়ে কাজ করবে। Page-এর নাম `rooms` হলে branch হতে পারে:

- `feature/rooms-backend` — backend owner
- `feature/rooms-templates` — template owner
- `feature/rooms-css` — CSS owner

### একই cycle-এ কে কী করবে

1. **Backend:** URL name, view behaviour, context keys, form fields, permission ও error/success behaviour লিখে team-কে জানাবে; view/URL/form/service/test implement করবে।
2. **HTML template:** agreed route names ও context keys দিয়ে template তৈরি করবে; link/form-এ hardcoded URL না দিয়ে `{% url %}` ব্যবহার করবে; form-এ `{% csrf_token %}` থাকবে।
3. **CSS:** ওই page-এর agreed class names ধরে styling করবে; desktop/mobile/responsive state ও hover/focus/error/loading state যতটা প্রযোজ্য দেখবে।
4. প্রত্যেকে নিজের branch-এ ছোট, অর্থবহ commit করে GitHub-এ push করবে; branch-এ সরাসরি একে অন্যের কাজ cherry-pick না করে PR ব্যবহার করবে।
5. Backend/template/CSS PR তিনটি `develop`-এ merge করার আগে page owner integration environment-এ একসঙ্গে চালাবে। Template syntax, route resolution, form submit, data output, responsive layout যাচাই হবে।
6. Integration issue পাওয়া গেলে সংশ্লিষ্ট owner নিজের branch-এ fix push করে একই PR update করবে। Page Definition of Done পূরণ হলে পরের page cycle শুরু হবে।

### GitHub-এর দৈনিক নিয়ম

প্রতিটি নতুন task শুরুতে:

```bash
git switch develop
git pull --ff-only origin develop
git switch -c feature/<page>-<owner>
```

কাজ শেষে:

```bash
git status
git add <নিজের-কাজের-ফাইল>
git commit -m "feat(<page>): <ছোট বর্ণনা>"
git push -u origin feature/<page>-<owner>
```

তারপর GitHub-এ PR খুলে target `develop` দাও। PR-এ লিখবে: কী বদলেছে, কোন route/template-এর সঙ্গে যুক্ত, কীভাবে যাচাই হয়েছে, screenshot (UI হলে), এবং migration আছে কি না। `develop`-এ merge করার আগে conflicts সমাধান ও CI/লোকাল checks সম্পন্ন করবে। কেউ অন্যের uncommitted/shared working tree-তে কাজ করবে না।

## Page-by-page পূর্ণ build sequence

প্রতিটি ধাপের backend, template, CSS কাজ parallel হবে; নিচের ক্রম dependency ও user journey ধরে সাজানো। Prototype-এ page-এর নাম আলাদা হলে একই ক্রমে prototype-এর নাম ব্যবহার করো।

### Phase 1 — Home / public landing page

- **Backend:** `core:home` view; featured/available rooms বা static sections-এর প্রয়োজনীয় context; URL pattern; empty state।
- **Template:** prototype অনুসারে hero, navigation, room preview, facilities, calls-to-action ও footer।
- **CSS:** global typography/colour tokens, header/footer, hero, mobile layout, button/card styles।
- **Done:** `/` route render হয়; room links named URL ব্যবহার করে কাজ করবে; CSS mobile/desktop-এ ঠিকভাবে দেখা যায়; missing data থাকলেও page crash করবে না।

### Phase 2 — Sign up, Login, Logout

- **Backend:** custom `accounts.User`-এর email login; register/login forms; validation; password hashing; Django session login/logout; guest/admin redirect rules; auth tests। Password ভুল হলে safe error দেখাতে হবে।
- **Template:** signup/login forms, validation feedback, logout action, already-authenticated state।
- **CSS:** form layout, labels, input/focus/error states, password visibility affordance থাকলে styling।
- **Done:** user create/login/logout হয়; password কখনো plain text হিসেবে store হয় না; login ছাড়া guest-only page দেখা যায় না; permission শুধু `role` দেখে অনুমান করা হয় না। Password reset প্রয়োজন হলে email backend/config আলাদা task হিসেবে যোগ করো।

### Phase 3 — Room listing ও room detail

- **Backend:** `rooms:list`/`rooms:detail`; active room query, search/filter/sort ও detail context; untrusted query params validation; tests।
- **Template:** room cards, image/amenities/rate/capacity, detail view, availability search form।
- **CSS:** grid/card, images, filters, empty/no-results state, small screen layout।
- **Done:** inactive/maintenance room booking-এর জন্য available বলে দেখানো হয় না; details ও links ঠিক route-এ যায়; empty search result সুন্দরভাবে দেখা যায়।

### Phase 4 — Booking create / confirmation

- **Backend:** booking form; server-side date/capacity/rate snapshot; `confirm_booking()` দিয়ে availability recheck; half-open date range; overlap test; initial BookingFood/BookingService snapshot handling; customer ownership tests।
- **Template:** date/guest/room selection, optional booking-time food/service choices, review/confirmation/error pages।
- **CSS:** multi-step/progress (prototype-এ থাকলে), date controls, price summary, errors ও mobile layout।
- **Done:** browser-submitted price বিশ্বাস করা হয় না; room charge approved Booking date range থেকে আসে; overlapping confirmed Booking আটকে যায়; pending/confirmed status পরিষ্কার দেখা যায়।

### Phase 5 — Guest portal ও booking/stay view

- **Backend:** authenticated customer-এর নিজের Booking list/detail; portal access শুধু নিজের eligible `CHECKED_IN` Stay-এর জন্য; ownership leakage tests।
- **Template:** guest dashboard, upcoming/past bookings, active Stay panel, booking status/financial status পৃথকভাবে।
- **CSS:** dashboard navigation, status chips, tables/cards, empty states।
- **Done:** অন্য guest-এর ID/URL দিয়ে record দেখা যায় না; Booking confirmed হলেও physical check-in ছাড়া Stay portal open হয় না।

### Phase 6 — Food order ও service request

- **Backend:** guest-এর own checked-in Stay থেকে `FoodOrder`/`ServiceRequest` তৈরি; catalog availability ও price snapshot server-side; checkout active হলে নতুন request বন্ধ; staff-validated status transition; request ownership tests।
- **Template:** menu/service listing, request form, order/service status history, validation/errors।
- **CSS:** menu cards, quantity controls, request history/status, responsive forms।
- **Done:** BookingFood/BookingService-কে in-stay request হিসেবে ব্যবহার করা হয় না; pending request billable total-এ ঢোকে না; processed/eligible status-ই billing-এ যায়।

### Phase 7 — Checkout ও final bill

- **Backend:** guest checkout request; unresolved requests resolve হওয়ার validation; frozen bill review snapshot; payment transaction create/verify; room inspection; final checkout; Booking complete হবে শুধু আর কোনো NOT_ARRIVED/CHECKED_IN Stay না থাকলে এবং balance due শূন্য হলে। সব final update atomic transaction-এ থাকবে।
- **Template:** guest checkout request/status, staff bill review/payment/inspection screens বা agreed staff workflow page, final confirmation/error state।
- **CSS:** bill breakdown, totals/balance due, inspection/status timeline, staff tables/forms।
- **Done:** frontend `closes_booking` value trust করা হয় না; current CheckoutRequest active check থেকে বাদ পড়ে; final state ও Booking status একই transaction-এ save হয়; second Stay থাকলে প্রথম Stay checkout Booking complete করে না।

### Phase 8 — Payment/refund ও financial history

- **Backend:** advance/final payment record, unique idempotency key, staff verification, refund limit, centralized billing; financial status update operational Booking status না বদলে; billing/refund tests।
- **Template:** guest/staff payment status ও receipt/reference details (gateway নয়; approved scope-এর বাইরে gateway যোগ করা যাবে না)।
- **CSS:** payment rows, verification badges, totals/refund information।
- **Done:** pending/failed payment credit হয় না; verified payment/refund একবারই গণনা হয়; completed Booking-এ refund হলে operational status completed থাকে, outstanding financial status আলাদা দেখায়।

### Phase 9 — Staff operations / Django admin

- **Backend:** permission groups, staff views/filters/actions প্রয়োজন অনুসারে; admin actions যেন workflow service bypass না করে; audit references দেখা যায়।
- **Template:** prototype-এ staff dashboard থাকলে সেই templates; না থাকলে Django admin-ই initial staff operation interface হিসেবে নির্ধারণ করো।
- **CSS:** custom staff page থাকলেই CSS owner কাজ করবে; Django admin-এর জন্য project-wide styling দরকার হলে আলাদা scope অনুমোদন করো।
- **Done:** admin role ও Django staff permissions আলাদা; authorized staff-ই physical check-in, payment verification, inspection ও final checkout করতে পারে।

### Phase 10 — Site-wide polish, security ও release candidate

- সব pages-এ navigation, footer, responsive breakpoints, messages, 404/403/500 behavior, empty/loading/error states মিলিয়ে দেখো।
- Forms-এ CSRF, server-side validation, object ownership, permission checks, pagination/escaping যাচাই করো। Template-এ user input auto-escape বন্ধ কোরো না।
- Backend: `manage.py check`, `makemigrations --check --dry-run`, relevant tests, full test suite। Migration generate হলে SQL/migration review করে তারপর apply করবে; migration delete/reset/`flush` নয়।
- HTML/template owner: routes resolve, templates render, forms named field ও context contract-এ মেলে তা যাচাই করবে।
- CSS owner: agreed viewport-এ screenshots/visual review করবে; broken/overflowing mobile layout fix করবে।
- তিনজন মিলে end-to-end journey চালাবে: home → signup/login → room → booking → physical check-in → guest request → payment/checkout → final booking state।
- সব PR `develop`-এ merge হওয়ার পর release candidate tag/merge policy মেনে `main`-এ release করবে। Release-এর আগে migration backup/deployment পরিকল্পনা owner ঠিক করবে।

## প্রত্যেক page merge করার Definition of Done

- [ ] Backend view, named URL, permission/ownership validation, forms/service ও relevant tests আছে।
- [ ] Template agreed context/route names ব্যবহার করে; hardcoded internal URL নেই; CSRF আছে।
- [ ] CSS আলাদা static file-এ; desktop/mobile layout দেখা হয়েছে।
- [ ] Success, validation error, unauthorized access, empty data—যেখানে প্রযোজ্য—দেখা/পরীক্ষা করা হয়েছে।
- [ ] `python manage.py check` ও সংশ্লিষ্ট tests সফল। Migration থাকলে migration review হয়েছে এবং পুরোনো migration/data অক্ষত।
- [ ] PR review/merge হয়েছে; `develop` আবার run করে দেখা হয়েছে; কোনো uncommitted বা অন্যের কাজ বাদ পড়েনি।

## Team update format

প্রতি PR বা page completion-এ সবাই ছোট update দেবে:

```text
Page/phase:
আমার role:
কোন files বদলেছি:
Route/template/context contract:
কীভাবে যাচাই করেছি:
PR link/status:
অন্য teammate-এর কোনো dependency:
```

এভাবে প্রত্যেকে নিজের দিকের কাজ আলাদা করে push করলেও একই page-এর backend, Django template ও CSS এক contract-এ যুক্ত থাকবে; প্রতি phase merge করে পরের page-এ যাওয়া যাবে।
