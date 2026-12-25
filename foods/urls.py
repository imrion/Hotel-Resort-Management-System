from django.urls import path

from .views import (
    AdminFoodCreateView,
    AdminFoodDeleteView,
    AdminFoodEditView,
    AdminFoodListView,
    AdminGuestRequestsView,
    FoodMenuView,
    GuestFoodOrderHistoryView,
    GuestFoodOrderView,
)

urlpatterns = [
    path('admin/guest-requests/', AdminGuestRequestsView.as_view(), name='admin_guest_requests'),
    path('guest/order/', GuestFoodOrderView.as_view(), name='guest_food_order'),
    path('guest/orders/', GuestFoodOrderHistoryView.as_view(), name='guest_orders'),
    path('admin/add/', AdminFoodCreateView.as_view(), name='admin_food_form'),
    path('admin/delete/', AdminFoodDeleteView.as_view(), name='admin_food_delete'),
    path('admin/<int:pk>/edit/', AdminFoodEditView.as_view(), name='admin_food_edit'),
    path('admin/', AdminFoodListView.as_view(), name='admin_food_list'),
    path('menu/', FoodMenuView.as_view(), name='food_menu'),
]
