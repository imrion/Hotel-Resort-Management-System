from django.urls import path

from .views import AdminServiceListView

urlpatterns = [
    path('admin/', AdminServiceListView.as_view(), name='admin_service_list'),
]
