from django.urls import path
from .views import AdminBillListView, AdminCashReceiptView, AdminPaymentVerificationView, PaymentHistoryView

urlpatterns = [
    path('history/', PaymentHistoryView.as_view(), name='payment_history'),
    path('admin/', AdminBillListView.as_view(), name='admin_bill_list'),
    path('admin/cash-receipts/', AdminCashReceiptView.as_view(), name='admin_cash_receipt'),
    path('admin/transactions/<int:transaction_id>/verify/', AdminPaymentVerificationView.as_view(), name='admin_payment_verify'),
]
