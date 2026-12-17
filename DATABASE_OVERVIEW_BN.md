# Saltwind Resort — Database ও Table সম্পর্কের পরিচিতি

এই নথিটি project-এর বর্তমান Django models ধরে লেখা। Manager বা project stakeholder-কে database-এর table, তাদের দায়িত্ব এবং একে অপরের সঙ্গে সংযোগ ব্যাখ্যা করতে এটি ব্যবহার করা যাবে। এখানে “table” বলতে Django model থেকে তৈরি database table বোঝানো হয়েছে।

## সংক্ষেপে কীভাবে database-টি সাজানো

- Guest আগে একটি **Booking** করে। Booking একটি **Room** ও একটি **User**-এর সঙ্গে যুক্ত থাকে।
- একটি Booking-এর মধ্যে এক বা একাধিক **Stay episode** থাকতে পারে। Booking হলো সংরক্ষিত তারিখ ও আর্থিক হিসাবের ভিত্তি; Stay হলো বাস্তব check-in/check-out episode।
- Booking করার সময়ের খাবার/সার্ভিস এবং Stay চলাকালীন নতুন request আলাদা table-এ থাকে।
- প্রতিটি guest request কোন guest-এর, তা Stay → Booking → User সম্পর্ক ধরে জানা যায়।
- Payment ও refund আলাদা transaction record হিসেবে থাকে। Booking-এর operational status এবং financial status আলাদা রাখা হয়েছে।

## ER diagram

```mermaid
erDiagram
    USER ||--o{ BOOKING : customer
    ROOM ||--o{ BOOKING : reserved_room
    BOOKING ||--o{ STAY : has_episodes

    BOOKING ||--o{ BOOKING_FOOD : initial_selection
    FOOD ||--o{ BOOKING_FOOD : selected_food
    BOOKING ||--o{ BOOKING_SERVICE : initial_selection
    SERVICE ||--o{ BOOKING_SERVICE : selected_service

    STAY ||--o{ CHECKOUT_REQUEST : checkout_history
    STAY ||--o{ FOOD_ORDER : in_stay_order
    FOOD_ORDER ||--o{ FOOD_ORDER_ITEM : contains
    FOOD ||--o{ FOOD_ORDER_ITEM : ordered_food
    STAY ||--o{ SERVICE_REQUEST : in_stay_request
    SERVICE ||--o{ SERVICE_REQUEST : requested_service

    BOOKING ||--o{ PAYMENT_TRANSACTION : financial_ledger
    STAY o|--o{ PAYMENT_TRANSACTION : optional_allocation
    PAYMENT_TRANSACTION o|--o{ PAYMENT_TRANSACTION : refund_of

    USER o|--o{ STAY : staff_audit
    USER o|--o{ CHECKOUT_REQUEST : staff_audit
    USER o|--o{ FOOD_ORDER : processed_by
    USER o|--o{ SERVICE_REQUEST : processed_by
    USER o|--o{ PAYMENT_TRANSACTION : verified_by
```

`||--o{` মানে এক parent record-এর একাধিক child record থাকতে পারে। উদাহরণ: একটি Booking-এর একাধিক Stay থাকতে পারে। `o|--o{` মানে child record-এ ওই সম্পর্কটি ঐচ্ছিক; PaymentTransaction-এ Stay না-ও থাকতে পারে।

## Table-গুলোর দায়িত্ব ও fields

### 1. `accounts_user` — User ও login account

**কাজ:** Resort-এর customer ও admin/staff user identity রাখা। Django-র `AbstractUser`-ভিত্তিক custom model; login username-এর বদলে email দিয়ে হয়।

**নিজস্ব fields:**

- `email` — login email; unique, case-insensitive uniqueness constraint-ও আছে।
- `phone` — ঐচ্ছিক phone number।
- `role` — `CUSTOMER` বা `ADMIN` business role।
- Django থেকে inherited: `first_name`, `last_name`, `password`, `is_active`, `is_staff`, `is_superuser`, `last_login`, `date_joined` ইত্যাদি। Password plaintext হিসেবে রাখা হয় না; Django hash করে রাখে।

**গুরুত্বপূর্ণ পার্থক্য:** `role=ADMIN` এবং Django `is_staff`/permissions একই জিনিস নয়। Admin panel ও sensitive staff action-এর জন্য Django permission ব্যবহৃত হয়।

### 2. `rooms_room` — Room catalog

**কাজ:** Resort-এর physical room এবং তার operational তথ্য রাখা।

**Fields:**

- `room_number` — unique room identifier।
- `room_type`, `nightly_rate`, `capacity`।
- `operational_status` — `ACTIVE`, `MAINTENANCE`, `INACTIVE`।
- `included_meals`, `description`, `image_url`।
- `created_at`, `updated_at`।

`nightly_rate` ঋণাত্মক হতে পারে না; `capacity` শূন্যের বেশি হতে হবে। Availability আলাদা date range অনুযায়ী Booking-এ যাচাই হয়; room operational status শুধু room-এর সাধারণ অবস্থা বোঝায়।

### 3. `bookings_booking` — Reservation ও Booking-level হিসাবের মূল record

**কাজ:** কোন guest কোন room কোন date range-এর জন্য reserve করেছে তা রাখা। Room charge এবং booking-time selections এই Booking-এর ভিত্তিতে হিসাব হয়।

**Fields:**

- `customer_id` → `accounts_user.id`।
- `room_id` → `rooms_room.id`।
- `check_in`, `check_out` — reserved date range।
- `guest_count`।
- `status` — `PENDING`, `CONFIRMED`, `REJECTED`, `CANCELLED`, `COMPLETED`।
- `financial_status` — `UNPAID`, `PARTIALLY_PAID`, `SETTLED`, `OUTSTANDING`।
- `nightly_rate_snapshot` — Booking-এর সময়ের nightly rate copy; পরে room price বদলালেও পুরোনো Booking-এর দাম বদলায় না।
- `created_at`, `updated_at`।

Booking date convention **start-inclusive, end-exclusive**। যেমন 20 তারিখ check-in ও 23 তারিখ check-out হলে 20, 21, 22—মোট 3 রাত। পুরো reserved range একবার room charge হয়; Stay episode-এর মাঝের gap-ও সেই range-এর অন্তর্ভুক্ত।

Checkout-এর আগে একটি Booking-এর সব Stay শেষ হয়েছে কি না, balance due শূন্য কি না—এসব workflow service যাচাই করে। Financial status refund-এর কারণে বদলাতে পারে, কিন্তু historical operational `COMPLETED` status পাল্টায় না।

### 4. `bookings_stay` — বাস্তব check-in/check-out episode

**কাজ:** Booking-এর মধ্যে guest-এর physical stay episode track করা। একটি Booking-এর একাধিক Stay হতে পারে—যেমন guest মাঝখানে resort ছেড়ে আবার ফিরে এলে।

**Fields:**

- `booking_id` → `bookings_booking.id`।
- `segment_start_date`, `segment_end_date` — episode-এর planned half-open date range।
- `status` — `NOT_ARRIVED`, `CHECKED_IN`, `CHECKED_OUT`।
- `actual_check_in_at`, `actual_check_out_at`।
- `checked_in_by_id`, `checked_out_by_id` → `accounts_user.id` staff audit।
- `identity_verified_at`, `identity_verified_by_id`, `identity_verification_method`।
- `created_at`, `updated_at`।

একই Booking-এ একই সময়ে সর্বোচ্চ একটি Stay `CHECKED_IN` হতে পারে। Stay episode Booking date range-এর মধ্যে হতে হবে এবং একই Booking-এর Stay date range overlap করতে পারে না। Physical check-in কেবল প্রয়োজনীয় Django staff permission-সহ workflow দিয়ে হয়; শুধু Booking confirm হলেই Guest Portal access মেলে না।

### 5. `bookings_bookingfood` — Booking-এর সময়ের food selection

**কাজ:** Guest বুকিং করার সময় যে খাবারগুলো বেছে নেয় সেগুলো রাখা; এটি in-stay order নয়।

**Fields/সম্পর্ক:**

- `booking_id` → `bookings_booking.id`।
- `food_id` → `foods_food.id`।
- `quantity`, `unit_price_snapshot`, `created_at`।

একই Booking-এ একই Food একবারের বেশি selection করা যায় না। Quantity positive হতে হবে; snapshot price catalog-এর পরের price change-এ বদলায় না।

### 6. `bookings_bookingservice` — Booking-এর সময়ের service selection

**কাজ:** Booking-এর সময় আগাম নেওয়া service selection রাখা; Stay চলাকালীন request নয়।

**Fields/সম্পর্ক:**

- `booking_id` → `bookings_booking.id`।
- `service_id` → `services_service.id`।
- `quantity`, `unit_price_snapshot`, `created_at`।

একই Booking-এ একই Service একবার; positive quantity ও nonnegative price snapshot constraint আছে।

### 7. `foods_food` — Food catalog

**কাজ:** Resort-এ অর্ডার করা যায় এমন food item-এর catalog।

**Fields:** `name`, `description`, `category`, `price`, `is_available`, `created_at`, `updated_at`। Price negative হতে পারে না।

### 8. `foods_foodorder` — Stay চলাকালীন food order header

**কাজ:** একটি in-stay guest food request-এর header/status রাখা। Guest ownership `stay_id → booking_id → customer_id` দিয়ে নির্ণীত হয়; user বা booking-এর redundant FK রাখা হয়নি।

**Fields/সম্পর্ক:**

- `stay_id` → `bookings_stay.id`।
- `status` — `PENDING`, `ACCEPTED`, `PREPARING`, `DELIVERED`, `REJECTED`, `CANCELLED`।
- `guest_note`, `staff_note`।
- `processed_by_id` → `accounts_user.id`, `processed_at`।
- `created_at`, `updated_at`।

Food item ও quantity আলাদা `foods_foodorderitem`-এ থাকে। Guest কেবল নিজের eligible `CHECKED_IN` Stay-র জন্য order করতে পারে; active CheckoutRequest চললে নতুন order বন্ধ থাকে।

### 9. `foods_foodorderitem` — Food order-এর line item

**কাজ:** FoodOrder-এর ভেতরে কোন food কত quantity-তে এবং কোন price-এ order হয়েছিল তা রাখা।

**Fields/সম্পর্ক:**

- `order_id` → `foods_foodorder.id`।
- `food_id` → `foods_food.id`।
- `quantity`, `unit_price_snapshot`, `created_at`।

এক order-এ একই Food একবার; quantity positive এবং snapshot price nonnegative। Admin panel-এ item-গুলো FoodOrder-এর inline অংশ হিসেবে দেখা যায়।

### 10. `services_service` — Service catalog

**কাজ:** Resort-এর bookable/requestable service-এর catalog।

**Fields:** `name`, `description`, `category`, `price`, `is_available`, `created_at`, `updated_at`। Price ঋণাত্মক হতে পারে না।

### 11. `services_servicerequest` — Stay চলাকালীন service request

**কাজ:** Guest Stay চলাকালীন কোনো service চাইলে তার request ও processing status রাখা।

**Fields/সম্পর্ক:**

- `stay_id` → `bookings_stay.id`।
- `service_id` → `services_service.id`।
- `quantity`, `unit_price_snapshot`।
- `status` — `REQUESTED`, `APPROVED`, `IN_PROGRESS`, `COMPLETED`, `REJECTED`, `CANCELLED`।
- `guest_note`, `staff_note`।
- `processed_by_id` → `accounts_user.id`, `processed_at`।
- `created_at`, `updated_at`।

Guest ownership Stay → Booking → User থেকে আসে। Guest শুধু নিজের eligible checked-in Stay-তে request করতে পারে।

### 12. `bookings_checkoutrequest` — Checkout workflow ও তার history

**কাজ:** Guest checkout request থেকে staff bill review, payment verification, room inspection এবং final checkout পর্যন্ত workflow record রাখা। Stay-এর সঙ্গে OneToOne নয়, ForeignKey—তাই rejected/cancelled পুরোনো request রেখে নতুন request করা যায়।

**Fields/সম্পর্ক:**

- `stay_id` → `bookings_stay.id`।
- `status` — `REQUESTED`, `BILL_REVIEWED`, `PAYMENT_VERIFIED`, `ROOM_INSPECTED`, `COMPLETED`, `REJECTED`, `CANCELLED`, `INSPECTION_FAILED`।
- `reviewed_gross_total_snapshot`, `reviewed_paid_total_snapshot`, `reviewed_balance_due_snapshot`।
- Bill reviewer/payment reviewer/inspector/closer-এর `*_by_id` → `accounts_user.id`।
- Review, payment review, inspection, completion ও closure timestamp; `inspection_result`, `inspection_notes`, `resolution_note`।
- `closes_booking` — workflow service-ээс server талд тооцдог; frontend boolean-оор шууд итгэхгүй.
- `created_at`, `updated_at`, `requested_at`।

Нэг Stay дээр нэгэн зэрэг зөвхөн нэг active CheckoutRequest байж болно. Active нь `REQUESTED`, `BILL_REVIEWED`, `PAYMENT_VERIFIED`, `ROOM_INSPECTED` төлөвүүд юм. Bill review эхлэхээс өмнө unresolved FoodOrder/ServiceRequest шийдэгдсэн байх ёстой. Booking бүрэн дуусахад current CheckoutRequest-ийг active workflow шалгалтаас хасч, бүх validation болон Booking update нэг database transaction-д хийгдэнэ.

### 13. `payments_paymenttransaction` — Payment/refund ledger

**কাজ:** Booking-এর জন্য প্রতিটি advance, final bill payment ও refund আলাদা ledger history record হিসেবে রাখা।

**Fields/সম্পর্ক:**

- `booking_id` → `bookings_booking.id` **আবশ্যক**।
- `stay_id` → `bookings_stay.id` **ঐচ্ছিক**; দেওয়া হলে Stay একই Booking-এর হতে হবে।
- `transaction_type` — `ADVANCE`, `FINAL_BILL`, `REFUND`।
- `status` — `PENDING`, `PAID`, `FAILED`, `REFUNDED`।
- `amount`, `method` (`CASH`, `CARD`, `BANK_TRANSFER`, `ONLINE`)।
- `idempotency_key` unique, `external_reference`, `submitted_at`।
- `refund_of_id` → একই table-এর original payment transaction, refund-এর ক্ষেত্রে।
- `verified_by_id` → `accounts_user.id`, `verified_at`, `verification_note`।

শুধু staff-verified `PAID` payment ও `REFUNDED` refund billing-এ গণনা হয়। Pending/failed transaction paid total-এ ঢোকে না। Refund total original payment amount ছাড়াতে পারে না—এটি transactional service validation।

## সম্পর্কগুলো কথায় বুঝিয়ে বলার উপায়

1. **এক User-এর অনেক Booking:** `Booking.customer_id` দিয়ে guest নির্ধারিত হয়।
2. **এক Room-এর অনেক Booking:** `Booking.room_id` দিয়ে room নির্বাচন হয়; তারিখে overlap থাকা CONFIRMED Booking confirmation workflow-এ আটকানো হয়।
3. **এক Booking-এর অনেক Stay:** Booking হলো reservation; প্রতিটি Stay বাস্তবে থাকা episode।
4. **Booking-time extras:** `BookingFood`/`BookingService` হলো আগাম selection, catalog price-এর snapshot-সহ।
5. **In-stay requests:** Food-এর জন্য `Stay → FoodOrder → FoodOrderItem`; service-এর জন্য `Stay → ServiceRequest`। Guest আলাদা FK না রেখেও Stay-এর parent chain থেকে চেনা যায়।
6. **Checkout:** `Stay → CheckoutRequest` এক-থেকে-অনেক, যাতে request-এর history হারায় না। Partial unique constraint একসঙ্গে একটি active request নিশ্চিত করে।
7. **Payments:** `Booking → PaymentTransaction` এক-থেকে-অনেক; প্রতিটি payment ঐচ্ছিকভাবে একটি Stay-কে reference করতে পারে। Refund নিজেই আরেকটি transaction এবং original payment-কে reference করে।

## Billing কীভাবে একবারই হিসাব হয়

`payments.billing.calculate_booking_folio()` হলো centralized হিসাবের জায়গা। এটি পুরো Booking date range-এর room nights একবার গোনে; gap-এর Stay episode আলাদা room charge যোগ করে না। Booking-time selections, delivered food order items এবং completed service requests তাদের saved price snapshot দিয়ে যোগ হয়। তারপর verified payments থেকে verified refunds বাদ দিয়ে balance due হিসাব হয়।

`FoodOrderItem`-এর charge order `DELIVERED` হলে, `ServiceRequest`-এর charge request `COMPLETED` হলে গণনা হয়। Pending/failed payment বা unresolved request payable total-এ যোগ হয় না।

## Deletion, database constraints ও caveat

- Booking, Stay, checkout history, payment history এবং catalog references-এর foreign key-গুলোতে `PROTECT` ব্যবহার করা হয়েছে—সম্পর্কিত পুরোনো record থাকলে parent delete আটকায়।
- Date ordering, positive quantity, nonnegative snapshot/price, unique room number, unique email, same Booking-এ একই booking-time item এবং একই Booking-এ এক checked-in Stay-এর মতো নিয়ম DB constraint-এ আছে।
- Date-range overlap-এর মতো cross-row rule SQLite constraint দিয়ে সম্পূর্ণ enforce করা হয়নি; `confirm_booking()` ও `create_stay_episode()` workflow service দিয়ে যাচাই করা হয়। ঐ নিয়ম বজায় রাখতে application code-এ এই operation-গুলো ব্যবহার করা জরুরি।
- `Room.included_meals` বর্তমানে free-text field; Food catalog item-এর সঙ্গে included meal-এর structured mapping নেই। Billing service booking-time food selection ও eligible in-stay food order-কে snapshot price অনুযায়ী যোগ করে, তাই কোন খাবার room price-এর মধ্যে অন্তর্ভুক্ত তা system নিজে থেকে এই field পড়ে শনাক্ত করে না।
- `core` app-এ বর্তমানে কোনো business model/table নেই। Django built-in authentication-এর Group/Permission ও admin/session tables business table-এর বাইরে।

## Django admin-এ কী দেখা যায়

প্রতিটি registered model admin sidebar-এ দেখা যায়। `FoodOrderItem` আলাদা menu row হিসেবে নয়, FoodOrder-এর inline item হিসেবে দেখানো হয়। কোনো model/table খালি দেখালে তার মানে table নেই এমন নয়—সেখানে এখনো record তৈরি হয়নি এমনও হতে পারে।
