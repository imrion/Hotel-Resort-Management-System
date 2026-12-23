from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views import View

from bookings.models import Booking
from .models import Room


def public_rooms():
    return Room.objects.filter(operational_status=Room.OperationalStatus.ACTIVE)


class RoomListView(View):
    def get(self, request):
        rooms = public_rooms().prefetch_related(
            Prefetch(
                'bookings',
                queryset=Booking.objects.filter(status=Booking.Status.CONFIRMED).only(
                    'room_id', 'check_in', 'check_out',
                ),
                to_attr='confirmed_bookings',
            )
        )
        return render(request, "public/rooms.html", {
            'rooms': rooms,
            'room_types': sorted({room.room_type.lower() for room in rooms}),
        })


class RoomDetailView(View):
    def get(self, request):
        room_id = request.GET.get('room', '')
        if not room_id.isascii() or not room_id.isdecimal():
            raise Http404('Room not found')
        room = get_object_or_404(public_rooms(), pk=room_id)
        return render(request, 'public/room-detail.html', {'room': room})
