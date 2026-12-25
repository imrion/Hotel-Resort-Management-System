from django.urls import path
from .views import AdminBillListView, AdminPaymentVerificationView

urlpatterns = [
    path('admin/', AdminBillListView.as_view(), name='admin_bill_list'),
    path('admin/transactions/<int:transaction_id>/verify/', AdminPaymentVerificationView.as_view(), name='admin_payment_verify'),
]
