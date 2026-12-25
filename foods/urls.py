from django.urls import path

from .views import (
    AdminFoodCreateView,
    AdminFoodDeleteView,
    AdminFoodEditView,
    AdminFoodListView,
    FoodMenuView,
)

urlpatterns = [
    path('admin/add/', AdminFoodCreateView.as_view(), name='admin_food_form'),
    path('admin/delete/', AdminFoodDeleteView.as_view(), name='admin_food_delete'),
    path('admin/<int:pk>/edit/', AdminFoodEditView.as_view(), name='admin_food_edit'),
    path('admin/', AdminFoodListView.as_view(), name='admin_food_list'),
    path('menu/', FoodMenuView.as_view(), name='food_menu'),
]
