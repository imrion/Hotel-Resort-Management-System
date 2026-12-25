from django.urls import path

from .views import AdminFoodCreateView, AdminFoodListView, FoodMenuView

urlpatterns = [
    path('admin/add/', AdminFoodCreateView.as_view(), name='admin_food_form'),
    path('admin/', AdminFoodListView.as_view(), name='admin_food_list'),
    path('menu/', FoodMenuView.as_view(), name='food_menu'),
]
