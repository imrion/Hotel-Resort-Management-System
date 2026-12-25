from django.urls import path

from .views import (
    AdminRoomCreateView,
    AdminRoomDeactivateView,
    AdminRoomDeleteView,
    AdminRoomEditView,
    AdminRoomListView,
    RoomDetailView,
    RoomFilterView,
    RoomListView,
)

urlpatterns = [
    path('admin/add/', AdminRoomCreateView.as_view(), name='admin_room_form'),
    path('admin/<int:pk>/edit/', AdminRoomEditView.as_view(), name='admin_room_edit'),
    path('admin/<int:pk>/deactivate/', AdminRoomDeactivateView.as_view(), name='admin_room_deactivate'),
    path('admin/delete/', AdminRoomDeleteView.as_view(), name='admin_room_delete'),
    path('admin/', AdminRoomListView.as_view(), name='admin_room_list'),
    path('', RoomListView.as_view(), name='room_list'),
    path('filter/', RoomFilterView.as_view(), name='room_filter'),
    path('detail/', RoomDetailView.as_view(), name='room_detail'),
]
