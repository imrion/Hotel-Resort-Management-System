from django.urls import path

from .views import (
    BookingCreateView,
    AdminBookingCheckInView,
    AdminBookingCheckOutView,
    AdminBookingConfirmView,
    AdminBookingDetailView,
    AdminBookingListView,
    AdminBookingRejectView,
    AdminCheckoutInspectRoomView,
    AdminCheckoutReviewBillView,
    AdminCheckoutVerifyPaymentView,
)

urlpatterns = [
    path('request/', BookingCreateView.as_view(), name='booking_create'),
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
