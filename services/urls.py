from django.urls import path

from .views import (
    AdminServiceCreateView,
    AdminServiceDeleteView,
    AdminServiceEditView,
    AdminServiceListView,
    GuestServicesView,
)

urlpatterns = [
    path('guest/services/', GuestServicesView.as_view(), name='guest_services'),
    path('admin/add/', AdminServiceCreateView.as_view(), name='admin_service_form'),
    path('admin/delete/', AdminServiceDeleteView.as_view(), name='admin_service_delete'),
    path('admin/<int:pk>/edit/', AdminServiceEditView.as_view(), name='admin_service_edit'),
    path('admin/', AdminServiceListView.as_view(), name='admin_service_list'),
]
