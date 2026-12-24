from django.urls import path

from .views import CustomerLogoutView, CustomerRegistrationView

app_name = 'accounts'

urlpatterns = [
    path('register/', CustomerRegistrationView.as_view(), name='register'),
    path('logout/', CustomerLogoutView.as_view(), name='logout'),
]
