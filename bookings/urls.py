from django.urls import path

from .views import AdminBookingListView

urlpatterns = [
    path('admin/', AdminBookingListView.as_view(), name='admin_booking_list'),
]
