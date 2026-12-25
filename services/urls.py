from django.urls import path

from .views import AdminServiceCreateView, AdminServiceEditView, AdminServiceListView

urlpatterns = [
    path('admin/add/', AdminServiceCreateView.as_view(), name='admin_service_form'),
    path('admin/<int:pk>/edit/', AdminServiceEditView.as_view(), name='admin_service_edit'),
    path('admin/', AdminServiceListView.as_view(), name='admin_service_list'),
]
