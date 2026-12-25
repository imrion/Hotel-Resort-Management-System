from django.urls import path

from .views import AdminBookingDetailView, AdminBookingListView

urlpatterns = [
    path('admin/detail/', AdminBookingDetailView.as_view(), name='admin_booking_detail'),
    path('admin/', AdminBookingListView.as_view(), name='admin_booking_list'),
]
