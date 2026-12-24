from django.urls import path

from .views import CustomerLoginView, CustomerLogoutView, CustomerProfileView, CustomerRegistrationView

app_name = 'accounts'

urlpatterns = [
    path('login/', CustomerLoginView.as_view(), name='login'),
    path('register/', CustomerRegistrationView.as_view(), name='register'),
    path('logout/', CustomerLogoutView.as_view(), name='logout'),
    path('profile/', CustomerProfileView.as_view(), name='profile'),
]
