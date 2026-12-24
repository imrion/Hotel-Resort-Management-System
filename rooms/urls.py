from django.urls import path

from .views import RoomDetailView, RoomFilterView, RoomListView

urlpatterns = [
    path('', RoomListView.as_view(), name='room_list'),
    path('filter/', RoomFilterView.as_view(), name='room_filter'),
    path('detail/', RoomDetailView.as_view(), name='room_detail'),
]
