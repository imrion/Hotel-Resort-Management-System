from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from urllib.parse import urlencode

from accounts.models import User
from bookings.models import BookingService
from bookings.workflows import guest_checked_in_stays
from core.permissions import SuperuserRequiredMixin

from .forms import AdminServiceForm, AdminServiceListFilterForm
from .models import Service, ServiceRequest
from .workflows import submit_service_request


class GuestServicesView(LoginRequiredMixin, View):
    template_name = 'guest/guest-services.html'
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def select_stay(self, stay_id=None):
        stays = list(guest_checked_in_stays(self.request.user))
        if not stays:
            raise PermissionDenied
        if stay_id is None:
            return stays[0], stays
        active_stay = next((stay for stay in stays if str(stay.pk) == str(stay_id)), None)
        if active_stay is None:
            raise PermissionDenied
        return active_stay, stays

    def get_context(self, active_stay, active_stays, **extra):
        service_requests = list(
            ServiceRequest.objects.filter(stay=active_stay).select_related('service'),
        )
        for service_request in service_requests:
            service_request.total = service_request.unit_price_snapshot * service_request.quantity
        return {
            'active_stay': active_stay,
            'active_stays': active_stays,
            'services': Service.objects.filter(is_available=True),
            'service_requests': service_requests,
            **extra,
        }

    def get(self, request):
        active_stay, active_stays = self.select_stay(request.GET.get('stay'))
        return render(request, self.template_name, self.get_context(active_stay, active_stays))

    def post(self, request):
        active_stay, active_stays = self.select_stay(request.POST.get('stay'))
        try:
            service_id = self._positive_integer(request.POST.get('service_id'), 'Select an available service.')
            quantity = self._positive_integer(request.POST.get('quantity'), 'Quantity must be a positive whole number.')
            submit_service_request(
                stay_id=active_stay.pk,
                guest_user=request.user,
                service_id=service_id,
                quantity=quantity,
                guest_note=request.POST.get('guest_note', '').strip(),
            )
        except PermissionDenied:
            raise
        except ValidationError as exc:
            return render(
                request, self.template_name,
                self.get_context(
                    active_stay, active_stays,
                    request_error=exc.messages[0], selected_service_id=request.POST.get('service_id', ''),
                ),
                status=400,
            )
        except Service.DoesNotExist:
            return render(
                request, self.template_name,
                self.get_context(
                    active_stay, active_stays,
                    request_error='That service is unavailable. Choose an available service.',
                    selected_service_id=request.POST.get('service_id', ''),
                ),
                status=400,
            )

        messages.success(request, 'Your service request was sent to resort staff.')
        return redirect(f'{reverse("guest_services")}?stay={active_stay.pk}')

    @staticmethod
    def _positive_integer(value, error_message):
        if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 19:
            raise ValidationError(error_message)
        number = int(value)
        if not 0 < number <= 2**31 - 1:
            raise ValidationError(error_message)
        return number


class AdminServiceListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-services.html'

    def get(self, request):
        filter_form = AdminServiceListFilterForm(request.GET)
        services = Service.objects.all()
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            availability = filter_form.cleaned_data['availability']
            if query:
                services = services.filter(
                    Q(name__icontains=query)
                    | Q(category__icontains=query)
                    | Q(description__icontains=query)
                )
            if availability:
                services = services.filter(is_available=(availability == 'available'))
        else:
            services = services.none()

        return render(request, self.template_name, {
            'services': services,
            'filter_form': filter_form,
        })


class AdminServiceCreateView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-service-form.html'

    def get(self, request):
        return render(request, self.template_name, {'form': AdminServiceForm()})

    def post(self, request):
        form = AdminServiceForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form}, status=400)

        service = form.save()
        messages.success(request, f'Service {service.name} was created successfully.')
        return redirect('admin_service_list')


class AdminServiceEditView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-service-form.html'

    def get(self, request, pk):
        service = get_object_or_404(Service, pk=pk)
        form = AdminServiceForm(instance=service)
        return render(request, self.template_name, {
            'form': form,
            'service': service,
            'is_edit': True,
        })

    def post(self, request, pk):
        service = get_object_or_404(Service, pk=pk)
        form = AdminServiceForm(request.POST, request.FILES, instance=service)
        if not form.is_valid():
            return render(request, self.template_name, {
                'form': form,
                'service': service,
                'is_edit': True,
            }, status=400)

        service = form.save()
        messages.success(request, f'Service {service.name} was updated successfully.')
        return redirect('admin_service_list')


def _admin_service_list_redirect(request):
    params = {}
    query = request.POST.get('q', '').strip()
    availability = request.POST.get('availability', '')
    if query:
        params['q'] = query[:100]
    if availability in {'available', 'unavailable'}:
        params['availability'] = availability
    url = reverse('admin_service_list')
    return redirect(f'{url}?{urlencode(params)}' if params else url)


class AdminServiceDeleteView(SuperuserRequiredMixin, View):
    def post(self, request):
        service_id = request.POST.get('record_id', '')
        if not service_id.isascii() or not service_id.isdecimal() or len(service_id) > 19:
            raise Http404('Service not found')
        service_pk = int(service_id)
        if not 0 < service_pk <= 2**63 - 1:
            raise Http404('Service not found')

        service_name = None
        try:
            with transaction.atomic():
                service = get_object_or_404(Service.objects.select_for_update(), pk=service_pk)
                service_name = service.name
                has_service_requests = ServiceRequest.objects.filter(service_id=service_pk).exists()
                has_booking_selections = BookingService.objects.filter(service_id=service_pk).exists()
                if has_service_requests or has_booking_selections:
                    messages.error(
                        request,
                        f'Service {service_name} has request or booking history and cannot be deleted. '
                        'Its historical records and price snapshots have been preserved.',
                    )
                else:
                    service.delete()
                    messages.success(request, f'Service {service_name} was permanently deleted.')
        except ProtectedError:
            messages.error(
                request,
                f'Service {service_name} has request or booking history and cannot be deleted. '
                'Its historical records and price snapshots have been preserved.',
            )
        return _admin_service_list_redirect(request)
