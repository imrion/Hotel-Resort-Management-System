from django.urls import path

from .views import RoomDetailView, RoomListView

urlpatterns = [
    path('', RoomListView.as_view(), name='room_list'),
    path('detail/', RoomDetailView.as_view(), name='room_detail'),
]
