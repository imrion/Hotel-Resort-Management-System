from django.contrib import messages
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Cast
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views import View
from urllib.parse import urlencode

from bookings.availability import confirmed_overlaps
from core.permissions import SuperuserRequiredMixin
from .forms import AdminRoomForm, AdminRoomListFilterForm, RoomFilterForm
from .models import Room


def _admin_room_list_redirect(request):
    params = {}
    query = request.POST.get('q', '').strip()
    status = request.POST.get('status', '')
    valid_statuses = {value for value, _ in Room.OperationalStatus.choices}
    if query:
        params['q'] = query[:100]
    if status in valid_statuses:
        params['status'] = status
    url = reverse('admin_room_list')
    return redirect(f'{url}?{urlencode(params)}' if params else url)


def public_rooms():
    return Room.objects.filter(operational_status=Room.OperationalStatus.ACTIVE)


def filtered_rooms(filters):
    rooms = public_rooms()
    if filters.get('room_type'):
        rooms = rooms.filter(room_type__iexact=filters['room_type'])
    if filters.get('guests'):
        rooms = rooms.filter(capacity__gte=filters['guests'])
    if filters.get('check_in') and filters.get('check_out'):
        overlaps = confirmed_overlaps(filters['check_in'], filters['check_out']).filter(room_id=OuterRef('pk'))
        rooms = rooms.filter(~Exists(overlaps))
    ordering = {
        'price-low': ('nightly_rate', 'pk'),
        'price-high': ('-nightly_rate', 'pk'),
        'capacity': ('-capacity', 'pk'),
    }
    return rooms.order_by(*ordering.get(filters.get('room_sort'), ('pk',)))


class AdminRoomListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-rooms.html'

    def get(self, request):
        filter_form = AdminRoomListFilterForm(request.GET)
        rooms = Room.objects.all()
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            status = filter_form.cleaned_data['status']
            if query:
                rooms = rooms.annotate(
                    nightly_rate_text=Cast('nightly_rate', CharField()),
                    capacity_text=Cast('capacity', CharField()),
                ).filter(
                    Q(room_number__icontains=query)
                    | Q(room_type__icontains=query)
                    | Q(included_meals__icontains=query)
                    | Q(operational_status__icontains=query)
                    | Q(nightly_rate_text__icontains=query)
                    | Q(capacity_text__icontains=query)
                )
            if status:
                rooms = rooms.filter(operational_status=status)
        else:
            rooms = rooms.none()
        return render(request, self.template_name, {
            'rooms': rooms,
            'filter_form': filter_form,
        })


class AdminRoomCreateView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-room-form.html'

    def get(self, request):
        return render(request, self.template_name, {'form': AdminRoomForm()})

    def post(self, request):
        form = AdminRoomForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form}, status=400)

        form.save()
        messages.success(request, 'Room was created successfully.')
        return redirect('admin_room_list')


class AdminRoomEditView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-room-form.html'

    def get(self, request, pk):
        room = get_object_or_404(Room, pk=pk)
        form = AdminRoomForm(instance=room)
        return render(request, self.template_name, {'form': form, 'room': room, 'is_edit': True})

    def post(self, request, pk):
        room = get_object_or_404(Room, pk=pk)
        form = AdminRoomForm(request.POST, request.FILES, instance=room)
        if not form.is_valid():
            return render(request, self.template_name, {
                'form': form,
                'room': room,
                'is_edit': True,
            }, status=400)

        form.save()
        messages.success(request, f'Room {room.room_number} was updated successfully.')
        return redirect('admin_room_list')


class AdminRoomDeleteView(SuperuserRequiredMixin, View):
    def post(self, request):
        room_id = request.POST.get('record_id', '')
        if not room_id.isascii() or not room_id.isdecimal() or len(room_id) > 19:
            raise Http404('Room not found')
        room_pk = int(room_id)
        if not 0 < room_pk <= 2**63 - 1:
            raise Http404('Room not found')

        try:
            with transaction.atomic():
                room = get_object_or_404(Room.objects.select_for_update(), pk=room_pk)
                room_number = room.room_number
                if room.bookings.exists():
                    messages.error(
                        request,
                        f'Room {room_number} has booking history and cannot be deleted. '
                        'Its booking records have been preserved.',
                    )
                else:
                    room.delete()
                    messages.success(request, f'Room {room_number} was permanently deleted.')
        except ProtectedError:
            messages.error(
                request,
                f'Room {room_number} has booking history and cannot be deleted. '
                'Its booking records have been preserved.',
            )
        return _admin_room_list_redirect(request)


class AdminRoomDeactivateView(SuperuserRequiredMixin, View):
    def post(self, request, pk):
        room = get_object_or_404(Room, pk=pk)
        if room.operational_status != Room.OperationalStatus.INACTIVE:
            room.operational_status = Room.OperationalStatus.INACTIVE
            room.save(update_fields=('operational_status', 'updated_at'))
            messages.success(request, f'Room {room.room_number} was deactivated.')
        else:
            messages.info(request, f'Room {room.room_number} is already inactive.')
        return _admin_room_list_redirect(request)


class RoomListView(View):
    page_size = 6

    def get(self, request):
        form = RoomFilterForm(request.GET)
        valid = form.is_valid()
        paginator = Paginator(filtered_rooms(form.cleaned_data) if valid else Room.objects.none(), self.page_size)
        try:
            page = paginator.page(form.cleaned_data.get('page') or 1) if valid else paginator.page(1)
        except EmptyPage:
            raise Http404('Room page not found')
        next_query = request.GET.copy()
        next_query['page'] = page.next_page_number() if page.has_next() else 1
        return render(request, 'public/rooms.html', {
            'rooms': page.object_list,
            'room_types': [value for value, _ in form.fields['room_type'].choices if value],
            'filter_form': form,
            'page_obj': page,
            'next_query': next_query.urlencode(),
        })


class RoomFilterView(View):
    def get(self, request):
        form = RoomFilterForm(request.GET)
        if not form.is_valid():
            return JsonResponse({'errors': form.errors.get_json_data()}, status=400)
        paginator = Paginator(filtered_rooms(form.cleaned_data), RoomListView.page_size)
        try:
            page = paginator.page(form.cleaned_data.get('page') or 1)
        except EmptyPage:
            return JsonResponse({'errors': {'page': [{'message': 'Room page not found.'}]}}, status=400)
        return JsonResponse({
            'rooms': [
                {'id': room.pk, 'html': render_to_string('public/room-card.html', {'room': room}, request=request)}
                for room in page.object_list
            ],
            'has_more': page.has_next(),
            'next_page': page.next_page_number() if page.has_next() else None,
        })


class RoomDetailView(View):
    def get(self, request):
        room_id = request.GET.get('room', '')
        if (not room_id.isascii() or not room_id.isdecimal()
                or len(room_id) > 19 or not 0 < int(room_id) <= 2**63 - 1):
            raise Http404('Room not found')
        room = get_object_or_404(public_rooms(), pk=room_id)
        return render(request, 'public/room-detail.html', {'room': room})
