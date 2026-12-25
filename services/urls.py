from django.urls import path

from .views import AdminServiceCreateView, AdminServiceListView

urlpatterns = [
    path('admin/add/', AdminServiceCreateView.as_view(), name='admin_service_form'),
    path('admin/', AdminServiceListView.as_view(), name='admin_service_list'),
]
