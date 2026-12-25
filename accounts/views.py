from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from core.permissions import SuperuserRequiredMixin

from .forms import (
    AdminCustomerListFilterForm,
    CustomerAuthenticationForm,
    CustomerProfileForm,
    CustomerRegistrationForm,
)
from .models import User


class CustomerLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = CustomerAuthenticationForm
    next_page = 'home'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_superuser:
            return redirect('admin_dashboard')
        if request.user.is_authenticated and request.user.role == User.Role.CUSTOMER:
            return redirect('home')
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        if self.request.user.is_authenticated and self.request.user.is_superuser:
            return reverse('admin_dashboard')
        return super().get_success_url()

    def form_valid(self, form):
        messages.success(self.request, 'You are now signed in.', extra_tags='account')
        return super().form_valid(form)


class CustomerRegistrationView(View):
    template_name = 'accounts/register.html'

    def get(self, request):
        if request.user.is_authenticated:
            return redirect('home')
        return render(request, self.template_name, {'form': CustomerRegistrationForm()})

    def post(self, request):
        if request.user.is_authenticated:
            return redirect('home')
        form = CustomerRegistrationForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form}, status=400)
        user = form.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Your Saltwind account is ready. Welcome!', extra_tags='account')
        return redirect('home')


class CustomerLogoutView(LogoutView):
    next_page = 'home'


class CustomerProfileView(LoginRequiredMixin, View):
    template_name = 'accounts/profile.html'
    login_url = 'accounts:login'

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return render(request, self.template_name, {'form': CustomerProfileForm(instance=request.user)})

    def post(self, request):
        form = CustomerProfileForm(request.POST, instance=request.user)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form}, status=400)
        form.save()
        messages.success(request, 'Your profile has been updated.', extra_tags='account')
        return redirect('accounts:profile')


class AdminCustomerListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-customers.html'

    def get(self, request):
        filter_form = AdminCustomerListFilterForm(request.GET)
        customers = User.objects.filter(role=User.Role.CUSTOMER).annotate(
            booking_count=Count('bookings', distinct=True),
        ).order_by('-date_joined', '-pk')
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q']
            if query:
                customers = customers.filter(
                    Q(first_name__icontains=query)
                    | Q(last_name__icontains=query)
                    | Q(email__icontains=query)
                    | Q(phone__icontains=query)
                )
        else:
            customers = customers.none()

        return render(request, self.template_name, {
            'customers': customers,
            'filter_form': filter_form,
            'search_query': request.GET.get('q', ''),
        })
