from django.urls import path

from .views import (
    AdminCustomerListView,
    CustomerLoginView,
    CustomerLogoutView,
    CustomerProfileView,
    CustomerRegistrationView,
)

app_name = 'accounts'

urlpatterns = [
    path('admin/', AdminCustomerListView.as_view(), name='admin_customer_list'),
    path('login/', CustomerLoginView.as_view(), name='login'),
    path('register/', CustomerRegistrationView.as_view(), name='register'),
    path('logout/', CustomerLogoutView.as_view(), name='logout'),
    path('profile/', CustomerProfileView.as_view(), name='profile'),
]
