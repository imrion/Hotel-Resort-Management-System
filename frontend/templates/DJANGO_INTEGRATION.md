# Django integration notes

`templates/` contains Django-renderable copies of the existing HTML demo pages. The standalone previews in `pages/` remain separate from Django templates; the profile preview is shared through `pages/profile.html`. Templates are organized by purpose under `base/`, `public/`, `accounts/`, `bookings/`, `guest/`, `admin/`, `payments/`, and `errors/`; reusable partials remain in `components/`. Template names passed to Django render calls must include these subdirectories.

## Project Structure & File Organization Rules

Treat the existing project tree and this document as the source of truth for all future phases. Before creating any file, follow this required sequence:

1. Inspect the complete existing directory structure.
2. Identify the destination from the file type and this documented architecture.
3. Check whether an existing file can be extended instead.
4. Search for duplicate files and reusable components.
5. Create the file only in the appropriate existing directory.
6. If a file location changes, update and verify every reference.
7. If the correct destination is unclear, stop and ask before creating the file.

Do not invent folders or duplicate files without a genuine architectural need.

- Django templates belong in `templates/`. Keep leaf templates in their matching purpose subdirectories. Public pages extend `base/public_base.html`, guest pages extend `base/guest_base.html`, admin pages extend `base/admin_base.html`, and all three layouts extend `base/base.html`. Keep reusable partials in `templates/components/.`
- CSS belongs in `static/css/`; extend an existing stylesheet when practical.
- JavaScript belongs in `static/js/`; extend an existing module when practical.
- Images, SVGs, icons, fonts, and other frontend assets belong under their appropriate existing `static/` asset directories.
- Keep project documentation in its established documentation location, currently `templates/DJANGO_INTEGRATION.md`. Do not add duplicate documentation files.
- Keep the project root for project-level configuration, dependency files, README, Git files, and other genuine root-level project files. Do not place HTML, CSS, JavaScript, or media assets there.
- Before moving or renaming anything, inspect all references and preserve template lookup names, `{% extends %}`, `{% include %}`, `{% static %}`, CSS/JS URLs, and navigation paths. Do not reorganize existing templates without an approved architectural reason.

### Current audited frontend tree

The current project root contains only these three directories; it has no Django backend, project configuration, package manifest, or local font directory:

```text
frontend/
├── pages/                         # 30 standalone HTML previews
├── static/
│   ├── css/                       # 9 stylesheets
│   ├── img/                       # 6 local SVG assets
│   └── js/                        # 12 vanilla JavaScript files
└── templates/
    ├── *.html                     # base.html plus 30 root-level leaf templates
    ├── base/public_base.html
    ├── base/guest_base.html
    ├── base/admin_base.html
    ├── components/                # 5 shared partials
    └── DJANGO_INTEGRATION.md
```

The Django template tree is organized as follows:

```text
templates/
├── base/(base.html, public_base.html, guest_base.html, admin_base.html)
├── components/ (5 reusable partials)
├── public/ (index.html, rooms.html, room-detail.html, food-menu.html)
├── accounts/ (login.html, register.html, profile.html)
├── bookings/ (booking.html, booking-details.html, my-bookings.html)
├── guest/ (guest-dashboard.html, guest-orders.html, guest-food-order.html, guest-services.html, bill.html, guest-profile.html)
├── admin/ (13 admin templates)
├── payments/ (payments.html, payment-checkout.html)
├── errors/ (403.html, 404.html)
└── DJANGO_INTEGRATION.md
```

Render names now include their category, for example `guest/guest-food-order.html` and `admin/admin-dashboard.html`. The standalone previews in `pages/` remain separate and unchanged.

The 30 standalone preview filenames in `pages/` are `403.html`, `404.html`, `admin-bills.html`, `admin-booking-detail.html`, `admin-bookings.html`, `admin-current-guests.html`, `admin-customer-form.html`, `admin-customers.html`, `admin-dashboard.html`, `admin-food-form.html`, `admin-foods.html`, `admin-guest-requests.html`, `admin-room-form.html`, `admin-rooms.html`, `admin-service-form.html`, `admin-services.html`, `bill.html`, `booking.html`, `food-menu.html`, `guest-dashboard.html`, `guest-food-order.html`, `guest-orders.html`, `guest-services.html`, `index.html`, `login.html`, `my-bookings.html`, `profile.html`, `register.html`, `room-detail.html`, and `rooms.html`.

The separate static preview directory also contains `admin-customer-form.html`. There is no corresponding leaf template in `templates/`; the customer-list form link instead targets the namespaced Django admin URL `admin:accounts_user_add_customer`. Do not infer or create a frontend template for it without changing that integration deliberately.

The current local image assets are `hero.svg`, `logo.svg`, and `room-1.svg` through `room-4.svg` in `static/img/`. The base template and page templates refer to local assets with Django `{% static '...' %}` paths. `home.css` uses the relative CSS URL `../img/hero.svg`; keep that relative path valid from `static/css/` if assets are changed.

### Existing CSS and JavaScript files

Extend these existing files before adding new ones where their responsibility fits:

| Location | Existing responsibility |
| --- | --- |
| `static/css/variables.css` | Color, typography, spacing, radius, shadow, glass, motion tokens; reduced-motion rule |
| `static/css/base.css` | Reset, page defaults, layout primitives, global accessibility/loading styles |
| `static/css/components.css` | Shared cards, buttons, badges, tables, dropdowns, alerts, and modal components |
| `static/css/forms.css` | Form fields, validation feedback, booking/auth form layout |
| `static/css/home.css` | Public resort pages and public dining/booking presentation |
| `static/css/dashboard.css` | Dashboard shell, sidebar, topbar, admin layout and widgets |
| `static/css/guest-portal.css` | Guest portal, ordering, service, and guest-specific surfaces |
| `static/css/profile.css` | Shared profile page and editor presentation |
| `static/css/responsive.css` | Responsive navigation, grids, sidebar, and layout overrides |
| `static/js/main.js` | Shared helpers, date/year updates, query-string form prefill, page transition loader |
| `static/js/navigation.js` | Mobile nav, admin/guest sidebar, dropdowns, active link state |
| `static/js/interactions.js` | Public/admin interactions: modals, table filters, room filters, dining pagination, print and alerts |
| `static/js/forms.js` | Client validation, booking estimate, `data-demo` preview interception |
| `static/js/charts.js` | Dashboard SVG charts |
| `static/js/guest-portal.js` | Guest food/service/order browser preview interactions |
| `static/js/profile.js` | Local profile preview editor |
| `static/js/auth-preview.js` | Isolated static-page mock authentication and navigation behavior |
| `static/js/animations.js` | Shared animation and page-entry behavior |
| `static/js/editorial-scroll.js` | Public editorial scroll interaction |
| `static/js/service-carousel.js` | Public services carousel |
| `static/js/admin-current-guests.js` | Checked-in guest management list; isolated preview rendering |

The shared base loads `variables.css`, `base.css`, `components.css`, and `forms.css`, then common scripts `main.js`, `auth-preview.js`, `navigation.js`, and `animations.js`. Layout bases add their own shared CSS and guest script. Leaf templates add page-specific files through blocks. Google Fonts are loaded from the external Google Fonts stylesheet in `base/base.html`; no local font files currently exist.

The shared token file defines the current navy, sea, gold, cyan, text, radius, spacing, shadow, and glass values. Headings use Cormorant Garamond and body text uses DM Sans. Public site styling comes from `home.css`; dashboard shell styling comes from `dashboard.css`; guest-specific portal styling comes from `guest-portal.css`. Reuse these tokens and layout styles when extending a matching area instead of introducing a parallel design system.

Templates use inheritance from `base/base.html`, named `{% url %}` links, `{% static %}` asset paths, and CSRF tokens on POST forms. Existing `data-demo` forms remain browser previews; they do not persist to a database. `forms.js` continues to intercept only forms marked with `data-demo`; remove that marker when a form is connected to a real Django POST view.

## Configure Django

Add this frontend template directory to `TEMPLATES[0]["DIRS"]` in backend settings:

```python
TEMPLATES = [
    {
        # Keep the backend's existing BACKEND, APP_DIRS and OPTIONS values.
        "DIRS": [BASE_DIR / "frontend" / "templates"],
    },
]
```

Set `STATICFILES_DIRS` to the frontend `static/` directory and keep `django.contrib.staticfiles` installed:

```python
STATICFILES_DIRS = [BASE_DIR / "frontend" / "static"]
```

The reusable sidebar partials use `request.resolver_match.url_name` for active navigation. Enable Django's request context processor in the template backend context processors. The visitor/user/active guest navigation in Django-rendered pages is server-rendered from `request.user.is_authenticated` and the `has_active_stay` boolean described below.

## Template layout

- `base/base.html`: document head, common fonts/CSS, loader, and common JavaScript.
- `base/public_base.html`: public navbar, content, footer.
- `base/guest_base.html`: guest sidebar, topbar, and content shell.
- `base/admin_base.html`: admin sidebar, topbar, and content shell.
- `components/`: shared navbar, footer, guest sidebar, admin sidebar, and shared profile content.
- Root level leaf templates extend the relevant layout; filenames are retained for compatibility.

Page-specific styles load through the `page_css` block in each layout. Public and admin leaf scripts use `extra_js`; the guest base already loads `guest-portal.js` in its `extra_js` block and offers `guest_extra_js` for additional guest page scripts. `extra_css` is also available from the common base for document-wide additions. This avoids loading the same shared file again from a leaf. Public dining remains `food-menu.html` / `food_menu`; authenticated food ordering uses `guest-food-order.html` / `guest_food_order`.

## Authentication state and navigation

The frontend has no Django backend in this repository. `static/js/auth-preview.js` exposes a browser-only mock data API; customer login, redirect, profile, and navigation behavior runs only on standalone pages marked `data-auth-preview`. The mock session is tab-scoped in `sessionStorage`; account-scoped booking examples are in `localStorage` under `saltwind.auth-preview.stays.v1`. Each preview booking keeps `bookingRecord` (booking ID and booking status) separate from `stayRecord` (stay status, eligibility, and check-in/out timestamps), with flattened compatibility values returned to existing guest UI readers. Admin preview transitions update only the currently selected mock account; with no customer preview account selected, row changes are temporary UI demonstrations. The Django templates keep the shared script through `base/base.html`. This is mock UI data, not authentication, authorization, or resort account data. Production Django views must authorize staff and customers and enforce all transitions server-side.

In Django-rendered pages, the public navbar expects `user.is_authenticated` and `has_active_stay`. The backend should compute `has_active_stay` from at least one eligible Stay whose stay status is `CHECKED_IN`. Do not infer it from a Booking with status `CONFIRMED`. The navbar then shows Login/Register for visitors, a profile menu for registered users, and the Guest Dashboard link only for an active guest. The guest base and its routes must be protected by backend authorization independently of template visibility.

The `guest_profile` route must accept any authenticated customer, including a registered user without an active stay. Its view can render `profile.html` for a registered user and `guest-profile.html` for an active guest so each uses the appropriate shared layout. Both pages include the same `components/profile_content.html`. The view should supply only the authenticated user's own profile context. `profile_phone` is an optional view context value; this frontend does not assume a user model field for phone.

## Admin physical check-in workflow

The admin bookings list supports searching its booking reference and guest phone columns. The booking detail/list Check In action opens an identity and booking verification step; the static mock requires the arriving guest name and phone to match the selected stay, plus explicit confirmation that the guest identity and reservation details were checked. A production Django implementation must repeat these checks server-side and must only accept staff-authorized transitions for a `CONFIRMED` Booking with the selected `NOT_ARRIVED` Stay.

The static preview calls the existing `RMSAuthPreview.applyAdminBookingTransition(bookingId, "check-in", stayId)` transition API. Its optional Stay identifier scopes the existing transition to one Stay when a Booking has multiple stays. It records `checkInAt`, sets that Stay to `CHECKED_IN`, and preserves account-scoped storage and Active Guest eligibility. These browser checks and mock writes are not Django persistence or an authorization boundary; backend views must validate booking/stay association, status, staff permission, and identity verification before saving.

## Admin checked-in guests

The `admin_current_guests` route renders `admin-current-guests.html` and must be staff-protected. The view must pass `checked_in_stays` containing one entry per Stay record, filtered by `stay_status == "CHECKED_IN"`; never collapse records by guest or include a merely `CONFIRMED` booking. Each entry supplies `guest_name`, `booking_id`, `stay_id`, `room_type`, `room_number`, `check_in_at`, `check_out`, and `guest_count`. Details links carry both `booking` and `stay` identifiers to `admin_booking_detail`, and the detail view must validate that association. An empty filtered result displays the checked-in guest empty state. Static preview reads only the currently selected authenticated preview account's eligible checked-in stays; it does not persist Django data or aggregate other accounts.

## Login redirects and profile updates

For Django login, honor a safe same-site `next` parameter. If none is supplied, send the user to the public homepage after login. A visitor sent to login from a booking action should return to the original booking URL, including its selected `room` query parameter. Booking views must require authentication and redirect to login with that return URL when needed.

The static preview accepts any non-empty login credentials and offers separate Registered User and Active Guest scenarios. Its Active Guest example has a `CHECKED_IN` stay alongside a future confirmed booking to keep booking status and stay status distinct. The profile Edit, Save preview, Cancel, and Logout controls operate only in that mock preview. They do not update a Django user. A production profile update requires a CSRF-protected backend form/view and server-side validation; no update endpoint is assumed here.

## Guest access and authorization requirements

Backend views must require login for My Bookings and My Profile, and require both login and an eligible checked-in stay for Guest Dashboard, guest food ordering, guest services, guest orders, and the active guest bill. A user with only confirmed future bookings remains a registered user. For users with multiple stays, keep Guest Portal access while at least one eligible stay remains checked in. Do not trust the mock preview, client storage, hidden navigation, or template conditions as an authorization control.

### Phase 8 guest portal data and actions

Resolve the guest's eligible checked-in Stay once per request using the existing Active Guest query/helper, then use that exact Stay for every guest portal read and write. If `?stay=<id>` is supported for selecting among concurrent active stays, validate that the Stay belongs to the authenticated user and is still `CHECKED_IN`; otherwise use the helper's selected active Stay. Never accept a booking or stay identifier from form data without rechecking its ownership and active status. The static preview mirrors this rule through `RMSAuthPreview.getActiveStay()` and stores order/request rows with both `stayId` and `bookingId` beneath the account-scoped preview key.

For `guest_dashboard`, provide `active_stay` (booking/stay references, room and dates), `service_catalog`, `recent_activity`, and a bill summary derived from that Stay. For `guest_food_order`, `guest_services`, and `guest_orders`, render catalog/history only for the resolved Stay. Food and service POST handlers must require authentication, CSRF protection, an eligible `CHECKED_IN` Stay belonging to the user, and server-side price/catalog validation; create each record against that Stay and return its current status to the guest. The guest order list should include current statuses and prior orders for that Stay. Do not add cancellation or staff fulfillment actions to guest views.

For `bill_detail`, derive booking charges and any applicable food/service charges from the same active Stay and expose the Stay reference with the folio. Keep unprocessed requests as estimates until resort processing makes them billable. The local preview adds only approved, confirmed, completed, delivered, or processed requests to the selected Stay's booking charge; pending requests remain in the estimate section. Preview data is not Django persistence. Production templates and views must use backend data and must not depend on the browser preview script for authorization or charge totals.

### Phase 9 check-out workflow

The Guest Dashboard may create one check-out request for an authenticated guest's selected eligible `CHECKED_IN` Stay. The production dashboard should submit a CSRF-protected `POST` to `guest_checkout_request`; validate ownership and active status server-side, enforce one request per Stay, and record its account/guest, Booking ID, Stay ID, requested timestamp, and status. Leave the Stay checked in while the request is pending. Guest views must show request status but must not expose a check-out transition. The current button and browser storage are preview behavior only; replace them with the authenticated POST form when wiring the backend.

Reuse the existing `admin_guest_requests` operations page or the backend's equivalent staff-protected view to list pending requests with guest, room, booking, and Stay references. Resolve the selected Stay and its folio server-side. Show room charges, processed food/service charges, pending estimates, final payable amount, and payment status. Pending estimates are not included in the payable total. Do not infer payment from a checkout request or payment gateway callback; require a staff-authorized, audited explicit verification action. Room inspection must be recorded as a separate staff action. The production controls should submit separate CSRF-protected POSTs to `admin_checkout_review_bill`, `admin_checkout_verify_payment`, and `admin_checkout_mark_inspected`; each view must recheck staff permission, Booking/Stay association, and current status. Payment verification is a recorded staff decision, not a gateway transaction.

The `admin_checkout_confirm` endpoint must perform checkout as a single atomic server-side operation scoped to the selected Booking and Stay. It succeeds only when the Stay still belongs to that guest and is `CHECKED_IN`, its checkout request is pending, the final bill has been reviewed for the current folio total, payment is explicitly verified as paid, and room inspection is complete. In that operation set the Stay to `CHECKED_OUT`, store `check_out_at`, and complete the related request. Reject repeat or stale actions. Recalculate the folio before confirmation so new processed charges invalidate an earlier bill review and payment verification. Do not change any other Stay belonging to the same account. If another eligible Stay remains checked in, retain Guest Portal access for that Stay.

The static preview stores the single checkout request on its account-scoped Stay record under the existing preview stay storage key. `RMSAuthPreview.applyAdminBookingTransition(..., "check-out", stayId)` refuses checkout unless all three gates and the current reviewed amount pass. Admin payment verification in the preview only records a mock staff decision; it does not process money. No Django persistence or payment gateway is implemented by this frontend.

## URL name contract used by templates

Create these named URL patterns, or adapt the template tags to the backend's existing names:

| Page | URL name |
| --- | --- |
| Home | `home` |
| Room listing | `room_list` |
| Room details | `room_detail` (reads `?room=<room id>`) |
| Public food menu | `food_menu` |
| Guest food ordering | `guest_food_order` **(new proposed contract; backend route/view still required)** |
| Booking form / POST | `booking_create` |
| My bookings | `my_bookings` |
| Bill details | `bill_detail` |
| Login / register / logout | `login`, `register`, `logout` |
| Password reset link | `password_reset` |
| Admin dashboard | `admin_dashboard` |
| Admin room list / form | `admin_room_list`, `admin_room_form` |
| Admin food list / form | `admin_food_list`, `admin_food_form` |
| Admin service list / form | `admin_service_list`, `admin_service_form` |
| Admin booking list / details | `admin_booking_list`, `admin_booking_detail` |
| Admin checked-in guests | `admin_current_guests` |
| Admin bills / customers | `admin_bill_list`, `admin_customer_list` |
| Add customer (Django admin) | `admin:accounts_user_add_customer` (namespaced Django admin route) |
| Guest dashboard | `guest_dashboard` |
| Guest services / orders / profile | `guest_services`, `guest_orders`, `guest_profile` |
| Customer booking details | `customer_booking_detail` **(new proposed contract; authenticated owner-scoped backend view required)** |
| Customer payment history | `payment_history` **(new proposed contract; authenticated owner-scoped backend view required)** |
| Payment initiation preview | `payment_checkout` **(new preview route; no gateway endpoint is implemented)** |
| Admin guest requests | `admin_guest_requests` |
| Guest check-out request POST | `guest_checkout_request` **(proposed; backend route/view required)** |
| Admin checkout review/payment/inspection/confirm POSTs | `admin_checkout_review_bill`, `admin_checkout_verify_payment`, `admin_checkout_mark_inspected`, `admin_checkout_confirm` **(proposed; staff-protected backend routes/views required)** |

No Django `urls.py`, views, authentication logic, or backend project are present in this frontend repository. The `guest_food_order` name is a documented integration contract, not a working backend route until added server-side. `guest_profile` is an existing route contract; its view must support both registered users and active guests and select the appropriate profile layout.

## Backend integration requirements

The templates remain demo screens: sample menu/table values are HTML, not model loops. Connect forms to views that validate and persist requests; replace samples with scoped backend context before live use. Admin row actions need object IDs and action-specific endpoints. Protect admin routes and scope guest bookings, orders, services, and billing data to the authenticated guest.

Configure login to honor a safe `next` destination and otherwise return the user to the public homepage. A user must not be sent to the Guest Dashboard just because they authenticated; active stay eligibility is a separate backend check. Retain the backend's role-aware admin routing. The guest food order basket currently stores a browser-only preview. Add an authenticated guest-scoped POST view that validates availability and ownership, enforces the non-cancellation rule server-side, records order history, and exposes it to role-protected admin request management. Approval and department fulfillment must remain distinct. Do not infer payment or refund behavior from the frontend.

Service requests require equivalent authenticated POST and guest-scoped history views. Populate the guest bill from the current stay's folio, including line-item dates and amounts, payment history, paid amount, and remaining balance. This frontend does not create or alter charges.

## Customer payments and checkout preview

`payments.html` extends `base/guest_base.html` and uses the `payment_history` URL contract. The authenticated view should supply only the current user's payment transactions, with transaction ID, Booking and optional Stay references, date, method, amount, type (`ADVANCE` or `FINAL_BILL`), and status (`PAID`, `PENDING`, `FAILED`, or `REFUNDED`). Calculate paid totals from unique transactions with `PAID` status only; pending, failed, and refunded amounts must not increase paid totals. The frontend's deterministic mock fixtures are generated from the current account's preview stays by `RMSAuthPreview.getPaymentPreview()` and are not persisted or sent to Django.

`booking-details.html` is the customer-facing booking detail preview (the existing `admin-booking-detail.html` remains staff-only). Its `customer_booking_detail` view must validate ownership of both booking and optional Stay query parameters and provide the booking total and payment summary from server data. `payment-checkout.html` uses the `payment_checkout` route contract to show a UI-only initiation, confirmation, and not-processed result preview. It must not create a payment, mark a booking confirmed, or grant Guest Dashboard access. A future live checkout requires a separate CSRF-protected backend initiation flow, provider callback/webhook verification, idempotent transaction persistence, and server-side owner/status/amount validation; no SSLCOMMERZ endpoint, payment credentials, or gateway integration is present here.

Keep advance booking payments linked to their Booking and final folio payments linked to the relevant Stay. Do not merge or double count the same transaction in booking summaries and stay folios. The existing My Bill remains the Stay folio; Payments is transaction history and status, not a replacement for that bill. The preview never turns a Pay Now click into a successful payment.

Phase 2 made no backend URL, view, model, authentication, or approval changes.
