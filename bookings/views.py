from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import CharField, Q, Value
from django.db.models.functions import Concat
from django.db.models import Prefetch
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from urllib.parse import urlencode

from accounts.models import User
from core.permissions import SuperuserRequiredMixin
from foods.models import FoodOrder, FoodOrderItem
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from rooms.models import Room
from services.models import ServiceRequest

from .forms import (
    AdminBookingListFilterForm,
    AdminCheckoutInspectionForm,
    AdminStayCheckInForm,
    BookingRequestForm,
    CustomerBookingListFilterForm,
)
from .models import Booking, CheckoutRequest, Stay
from .workflows import (
    complete_checkout,
    confirm_booking,
    create_stay_episode,
    inspect_checkout_room,
    physically_check_in,
    reject_booking,
    review_checkout_bill,
    verify_checkout_payment,
    guest_checked_in_stays,
    create_checkout_request,
    initiate_staff_checkout,
)


class GuestBillView(LoginRequiredMixin, View):
    template_name = 'guest/bill.html'
    login_url = 'accounts:login'

    def get(self, request):
        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        stays = list(guest_checked_in_stays(request.user))
        if not stays:
            return redirect('my_bookings')
        requested_stay = request.GET.get('stay')
        stay = next((item for item in stays if str(item.pk) == requested_stay), None)
        if requested_stay and stay is None:
            raise Http404('Eligible Stay not found')
        stay = stay or stays[0]
        booking = stay.booking
        folio = calculate_booking_folio(booking)
        lines = [{
            'name': f'Room {booking.room.room_number} · nightly rate',
            'quantity': booking.reserved_nights,
            'unit_price': booking.nightly_rate_snapshot, 'amount': folio['room_charge'],
        }]
        selections = [
            (item.food.name + ' · booking food', item)
            for item in booking.food_selections.select_related('food')
        ]
        selections.extend(
            (item.service.name + ' · booking service', item)
            for item in booking.service_selections.select_related('service')
        )
        selections.extend(
            (f'{item.food.name} · delivered · Stay #{item.order.stay_id}', item)
            for item in FoodOrderItem.objects.filter(
                order__stay__booking=booking, order__status=FoodOrder.Status.DELIVERED,
            ).select_related('food', 'order')
        )
        selections.extend(
            (f'{item.service.name} · completed · Stay #{item.stay_id}', item)
            for item in ServiceRequest.objects.filter(
                stay__booking=booking, status=ServiceRequest.Status.COMPLETED,
            ).select_related('service')
        )
        lines.extend({
            'name': name, 'quantity': item.quantity, 'unit_price': item.unit_price_snapshot,
            'amount': item.unit_price_snapshot * item.quantity,
        } for name, item in selections)
        return render(request, self.template_name, {
            'active_stay': stay, 'active_stays': stays, 'booking': booking, 'folio': folio,
            'charge_lines': lines,
            'transactions': booking.payment_transactions.all(),
        })


class GuestDashboardView(LoginRequiredMixin, View):
    template_name = 'guest/guest-dashboard.html'
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        stays = list(guest_checked_in_stays(request.user))
        requested_stay_id = request.GET.get('stay')
        active_stay = next(
            (stay for stay in stays if str(stay.pk) == requested_stay_id),
            stays[0] if stays else None,
        )
        if not stays:
            raise PermissionDenied
        booking_folio = calculate_booking_folio(active_stay.booking)
        food_orders = FoodOrder.objects.filter(stay=active_stay)
        service_requests = ServiceRequest.objects.filter(stay=active_stay).select_related('service')
        checkout_requests = CheckoutRequest.objects.filter(stay=active_stay)
        active_checkout_request = checkout_requests.filter(
            status__in=CheckoutRequest.ACTIVE_STATUSES,
        ).first()
        recent_order = food_orders.order_by('-created_at').first()
        latest_service_request = service_requests.order_by('-created_at').first()
        recent_activities = [
            {
                'title': f'Food order #{order.pk}',
                'status': order.get_status_display(),
                'created_at': order.created_at,
            }
            for order in food_orders.order_by('-created_at')[:5]
        ]
        recent_activities.extend(
            {
                'title': f'Service request: {service_request.service.name}',
                'status': service_request.get_status_display(),
                'created_at': service_request.created_at,
            }
            for service_request in service_requests.order_by('-created_at')[:5]
        )
        recent_activities.extend(
            {
                'title': f'Checkout request #{checkout_request.pk}',
                'status': checkout_request.get_status_display(),
                'created_at': checkout_request.requested_at,
            }
            for checkout_request in checkout_requests.order_by('-requested_at')[:5]
        )
        recent_activities.sort(key=lambda activity: activity['created_at'], reverse=True)
        return render(request, self.template_name, {
            'active_stay': active_stay,
            'active_stays': stays,
            'booking_folio': booking_folio,
            'recent_order': recent_order,
            'pending_service_count': service_requests.filter(
                status=ServiceRequest.Status.REQUESTED,
            ).count(),
            'latest_service_request': latest_service_request,
            'recent_activities': recent_activities[:8],
            'active_checkout_request': active_checkout_request,
            'user': request.user,
        })


class GuestCheckoutRequestView(LoginRequiredMixin, View):
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, stay_id):
        active_stay = guest_checked_in_stays(request.user).filter(pk=stay_id).first()
        if active_stay is None:
            raise PermissionDenied
        existing_request = CheckoutRequest.objects.filter(
            stay=active_stay,
            status__in=CheckoutRequest.ACTIVE_STATUSES,
        ).first()
        if existing_request is None:
            create_checkout_request(stay_id=active_stay.pk, guest_user=request.user)
        return redirect(f'{reverse("guest_dashboard")}?stay={active_stay.pk}')


class BookingCreateView(LoginRequiredMixin, View):
    template_name = 'bookings/booking.html'
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def _render_form(self, request, form, status=200):
        selected_room = None
        room_id = form['room'].value()
        if room_id:
            selected_room = Room.objects.filter(
                pk=room_id,
                operational_status=Room.OperationalStatus.ACTIVE,
            ).first()
        return render(request, self.template_name, {
            'form': form,
            'selected_room': selected_room,
        }, status=status)

    def get(self, request):
        form = BookingRequestForm(initial={
            'room': request.GET.get('room') or None,
            'check_in': request.GET.get('check_in') or None,
            'check_out': request.GET.get('check_out') or None,
            'guest_count': request.GET.get('guests') or None,
        })
        return self._render_form(request, form)

    def post(self, request):
        form = BookingRequestForm(request.POST)
        if not form.is_valid():
            return self._render_form(request, form, status=400)

        booking = form.save(commit=False)
        booking.customer = request.user
        booking.nightly_rate_snapshot = booking.room.nightly_rate
        booking.status = Booking.Status.PENDING
        booking.save()
        messages.success(
            request,
            'Your booking request was sent and is waiting for Admin review.',
        )
        return redirect('home')


class CustomerBookingListView(LoginRequiredMixin, View):
    template_name = 'bookings/my-bookings.html'
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        filter_form = CustomerBookingListFilterForm(request.GET)
        bookings = Booking.objects.filter(customer=request.user).select_related('room').prefetch_related('stays')
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q']
            status = filter_form.cleaned_data['status']
            if query:
                search = Q(room__room_number__icontains=query) | Q(room__room_type__icontains=query)
                booking_reference = query.removeprefix('#')
                if booking_reference.isascii() and booking_reference.isdecimal() and len(booking_reference) <= 19:
                    parsed_reference = int(booking_reference)
                    if 0 < parsed_reference <= 2**63 - 1:
                        search |= Q(pk=parsed_reference)
                bookings = bookings.filter(search)
            if status:
                bookings = bookings.filter(status=status)
        else:
            bookings = bookings.none()

        for booking in bookings:
            booking.folio = calculate_booking_folio(booking)

        return render(request, self.template_name, {
            'bookings': bookings,
            'filter_form': filter_form,
            'search_query': request.GET.get('q', ''),
            'booking_base': 'base/guest_base.html' if request.GET.get('portal') == '1' else 'base/public_base.html',
        })


class AdminBookingListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-bookings.html'

    def get(self, request):
        filter_form = AdminBookingListFilterForm(request.GET)
        bookings = Booking.objects.select_related('customer', 'room').prefetch_related('stays')

        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            status = filter_form.cleaned_data['status']
            stay_status = filter_form.cleaned_data['stay_status']

            if query:
                search_filter = (
                    Q(customer_full_name__icontains=query)
                    | Q(customer__email__icontains=query)
                    | Q(customer__phone__icontains=query)
                    | Q(room__room_number__icontains=query)
                    | Q(room__room_type__icontains=query)
                )
                if query.isascii() and query.isdecimal() and len(query) <= 19:
                    booking_id = int(query)
                    if booking_id <= 2**63 - 1:
                        search_filter |= Q(pk=booking_id)
                bookings = bookings.annotate(
                    customer_full_name=Concat(
                        'customer__first_name', Value(' '), 'customer__last_name',
                        output_field=CharField(),
                    ),
                ).filter(search_filter)
            if status:
                bookings = bookings.filter(status=status)
            if stay_status:
                bookings = bookings.filter(stays__status=stay_status).distinct()
        else:
            bookings = bookings.none()

        for booking in bookings:
            booking.total_amount = calculate_booking_folio(booking)['gross_total']

        return render(request, self.template_name, {
            'bookings': bookings,
            'filter_form': filter_form,
        })


def _booking_query_id(value, label):
    if not value or not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise Http404(f'{label} not found')
    parsed = int(value)
    if not 0 < parsed <= 2**63 - 1:
        raise Http404(f'{label} not found')
    return parsed


class AdminBookingDetailView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-booking-detail.html'

    def get(self, request):
        booking_id = _booking_query_id(request.GET.get('booking', ''), 'Booking')
        booking = Booking.objects.select_related('customer', 'room').prefetch_related(
            Prefetch(
                'stays',
                queryset=Stay.objects.select_related(
                    'checked_in_by', 'checked_out_by', 'identity_verified_by',
                ),
            ),
            Prefetch(
                'payment_transactions',
                queryset=PaymentTransaction.objects.select_related('stay', 'verified_by', 'refund_of'),
            ),
            Prefetch('stays__checkout_requests', queryset=CheckoutRequest.objects.all()),
        ).filter(pk=booking_id).first()
        if booking is None:
            raise Http404('Booking not found')

        stay_id = request.GET.get('stay', '')
        if stay_id:
            requested_stay_id = _booking_query_id(stay_id, 'Stay')
            if not any(stay.pk == requested_stay_id for stay in booking.stays.all()):
                raise Http404('Stay not found for this Booking')

        for stay in booking.stays.all():
            stay.active_checkout_request = next((
                checkout for checkout in stay.checkout_requests.all()
                if checkout.status in CheckoutRequest.ACTIVE_STATUSES
            ), None)

        folio = calculate_booking_folio(booking)
        return render(request, self.template_name, {
            'booking': booking,
            'stays': booking.stays.all(),
            'folio': folio,
            'food_charges': folio['booking_food'] + folio['stay_food'],
            'service_charges': folio['booking_services'] + folio['stay_services'],
            'payment_transactions': booking.payment_transactions.all(),
        })


class AdminFinalBillView(SuperuserRequiredMixin, View):
    def get(self, request, booking_id):
        booking = get_object_or_404(Booking.objects.select_related('customer', 'room'), pk=booking_id,
                                    status=Booking.Status.COMPLETED)
        stays = booking.stays.filter(status=Stay.Status.CHECKED_OUT).order_by('segment_start_date')
        if not stays.exists() or booking.stays.exclude(status=Stay.Status.CHECKED_OUT).exists():
            raise Http404('Final bill is available after all Stays are checked out')
        payments = booking.payment_transactions.filter(
            Q(status=PaymentTransaction.Status.PAID, transaction_type__in=(
                PaymentTransaction.TransactionType.ADVANCE, PaymentTransaction.TransactionType.FINAL_BILL,
            )) | Q(status=PaymentTransaction.Status.REFUNDED, transaction_type=PaymentTransaction.TransactionType.REFUND)
        ).order_by('verified_at', 'pk')
        return render(request, 'admin/final-bill.html', {
            'booking': booking, 'stays': stays, 'folio': calculate_booking_folio(booking), 'payments': payments,
        })


class AdminBookingConfirmView(SuperuserRequiredMixin, View):
    def post(self, request, booking_id):
        try:
            booking = confirm_booking(booking_id=booking_id, staff_user=request.user)
        except Booking.DoesNotExist as exc:
            raise Http404('Booking not found') from exc
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, f'Booking #{booking.pk} was confirmed successfully.')

        detail_url = reverse('admin_booking_detail')
        return redirect(f'{detail_url}?{urlencode({"booking": booking_id})}')


class AdminBookingRejectView(SuperuserRequiredMixin, View):
    def post(self, request, booking_id):
        try:
            booking = reject_booking(booking_id=booking_id, staff_user=request.user)
        except Booking.DoesNotExist as exc:
            raise Http404('Booking not found') from exc
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, f'Booking #{booking.pk} was rejected.')

        detail_url = reverse('admin_booking_detail')
        return redirect(f'{detail_url}?{urlencode({"booking": booking_id})}')


def _normalized_name(value):
    return ' '.join(value.split()).casefold()


def _normalized_phone(value):
    return ''.join(character for character in value if character.isdigit())


class AdminBookingCheckInView(SuperuserRequiredMixin, View):
    @transaction.atomic
    def post(self, request, booking_id):
        form = AdminStayCheckInForm(request.POST)
        booking = Booking.objects.select_related('customer').filter(pk=booking_id).first()
        if booking is None:
            raise Http404('Booking not found')
        if not form.is_valid():
            messages.error(request, 'Please complete the guest, identity, and Booking verification fields.')
            return redirect(f'{reverse("admin_booking_detail")}?{urlencode({"booking": booking_id})}')

        if (
            _normalized_name(form.cleaned_data['guest_name'])
            != _normalized_name(booking.customer.get_full_name())
            or not booking.customer.phone
            or _normalized_phone(form.cleaned_data['guest_phone']) != _normalized_phone(booking.customer.phone)
        ):
            messages.error(request, 'Guest name and phone must match the Booking customer before check-in.')
            stay_id = form.cleaned_data.get('stay_id')
            params = {'booking': booking_id}
            if stay_id:
                params['stay'] = stay_id
            return redirect(f'{reverse("admin_booking_detail")}?{urlencode(params)}')

        try:
            stay_id = form.cleaned_data.get('stay_id')
            if stay_id:
                if not Stay.objects.filter(pk=stay_id, booking_id=booking_id).exists():
                    raise Http404('Stay not found for this Booking')
            else:
                stay = create_stay_episode(
                    booking_id=booking_id,
                    segment_start_date=booking.check_in,
                    segment_end_date=booking.check_out,
                    staff_user=request.user,
                )
                stay_id = stay.pk
            physically_check_in(
                stay_id=stay_id,
                staff_user=request.user,
                identity_verification_method=form.cleaned_data['identity_verification_method'].strip(),
            )
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, f'Guest checked into Stay #{stay_id}.')

        params = {'booking': booking_id}
        if stay_id:
            params['stay'] = stay_id
        return redirect(f'{reverse("admin_booking_detail")}?{urlencode(params)}')


class AdminInitiateCheckoutView(SuperuserRequiredMixin, View):
    def post(self, request, booking_id, stay_id):
        get_object_or_404(Stay, pk=stay_id, booking_id=booking_id)
        try:
            initiate_staff_checkout(stay_id=stay_id, staff_user=request.user)
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, 'Checkout started by Admin. Review the bill to continue.')
        params = {'booking': booking_id, 'stay': stay_id}
        return redirect(f'{reverse("admin_booking_detail")}?{urlencode(params)}#stay-{stay_id}')


class AdminCheckoutWorkflowView(SuperuserRequiredMixin, View):
    workflow = None
    success_text = 'Checkout step completed.'
    form_class = None

    def workflow_kwargs(self, form):
        return {}

    def post(self, request, booking_id, stay_id, checkout_request_id):
        checkout = CheckoutRequest.objects.filter(
            pk=checkout_request_id,
            stay_id=stay_id,
            stay__booking_id=booking_id,
        ).first()
        if checkout is None:
            raise Http404('Checkout request not found for this Booking Stay')
        form = self.form_class(request.POST) if self.form_class else None
        if form is not None and not form.is_valid():
            messages.error(request, 'Please provide a valid checkout inspection result.')
            params = {'booking': booking_id, 'stay': stay_id}
            return redirect(f'{reverse("admin_booking_detail")}?{urlencode(params)}#stay-{stay_id}')
        try:
            self.workflow(
                checkout_request_id=checkout_request_id,
                staff_user=request.user,
                **(self.workflow_kwargs(form) if form else {}),
            )
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, self.success_text.format(stay_id=stay_id))
        params = {'booking': booking_id, 'stay': stay_id}
        return redirect(f'{reverse("admin_booking_detail")}?{urlencode(params)}#stay-{stay_id}')


class AdminCheckoutReviewBillView(AdminCheckoutWorkflowView):
    workflow = staticmethod(review_checkout_bill)
    success_text = 'Checkout bill review recorded for Stay #{stay_id}.'


class AdminCheckoutVerifyPaymentView(AdminCheckoutWorkflowView):
    workflow = staticmethod(verify_checkout_payment)
    success_text = 'Checkout payment verified for Stay #{stay_id}.'


class AdminCheckoutInspectRoomView(AdminCheckoutWorkflowView):
    workflow = staticmethod(inspect_checkout_room)
    success_text = 'Room inspection recorded for Stay #{stay_id}.'
    form_class = AdminCheckoutInspectionForm

    def workflow_kwargs(self, form):
        return {
            'passed': form.cleaned_data['result'] == CheckoutRequest.InspectionResult.PASSED,
            'notes': form.cleaned_data['notes'],
        }


class AdminBookingCheckOutView(AdminCheckoutWorkflowView):
    workflow = staticmethod(complete_checkout)
    success_text = 'Checkout completed for Stay #{stay_id}.'
