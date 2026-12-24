from django.urls import path

from .views import FoodMenuView

urlpatterns = [
    path('menu/', FoodMenuView.as_view(), name='food_menu'),
]
