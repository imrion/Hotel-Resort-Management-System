from django.urls import path

from .views import (
    BookingCreateView,
    CustomerBookingListView,
    AdminBookingCheckInView,
    AdminBookingCheckOutView,
    AdminBookingConfirmView,
    AdminBookingDetailView,
    AdminFinalBillView,
    AdminInitiateCheckoutView,
    AdminBookingListView,
    AdminBookingRejectView,
    AdminCheckoutInspectRoomView,
    AdminCheckoutReviewBillView,
    AdminCheckoutVerifyPaymentView,
    GuestDashboardView,
    GuestCheckoutRequestView,
    GuestBillView,
)

urlpatterns = [
    path('admin/<int:booking_id>/stays/<int:stay_id>/start-checkout/', AdminInitiateCheckoutView.as_view(), name='admin_start_checkout'),
    path('admin/<int:booking_id>/final-bill/', AdminFinalBillView.as_view(), name='admin_final_bill'),
    path('guest/bill/', GuestBillView.as_view(), name='bill_detail'),
    path('guest/dashboard/', GuestDashboardView.as_view(), name='guest_dashboard'),
    path(
        'guest/<int:stay_id>/checkout-request/',
        GuestCheckoutRequestView.as_view(),
        name='guest_checkout_request',
    ),
    path('request/', BookingCreateView.as_view(), name='booking_create'),
    path('my/', CustomerBookingListView.as_view(), name='my_bookings'),
    path('admin/<int:booking_id>/confirm/', AdminBookingConfirmView.as_view(), name='admin_booking_confirm'),
    path('admin/<int:booking_id>/reject/', AdminBookingRejectView.as_view(), name='admin_booking_reject'),
    path('admin/<int:booking_id>/check-in/', AdminBookingCheckInView.as_view(), name='admin_booking_check_in'),
    path(
        'admin/<int:booking_id>/stays/<int:stay_id>/checkout/<int:checkout_request_id>/complete/',
        AdminBookingCheckOutView.as_view(),
        name='admin_booking_check_out',
    ),
    path(
        'admin/<int:booking_id>/stays/<int:stay_id>/checkout/<int:checkout_request_id>/review-bill/',
        AdminCheckoutReviewBillView.as_view(),
        name='admin_checkout_review_bill',
    ),
    path(
        'admin/<int:booking_id>/stays/<int:stay_id>/checkout/<int:checkout_request_id>/verify-payment/',
        AdminCheckoutVerifyPaymentView.as_view(),
        name='admin_checkout_verify_payment',
    ),
    path(
        'admin/<int:booking_id>/stays/<int:stay_id>/checkout/<int:checkout_request_id>/inspect-room/',
        AdminCheckoutInspectRoomView.as_view(),
        name='admin_checkout_inspect_room',
    ),
    path('admin/detail/', AdminBookingDetailView.as_view(), name='admin_booking_detail'),
    path('admin/', AdminBookingListView.as_view(), name='admin_booking_list'),
]
