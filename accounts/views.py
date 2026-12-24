from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.views import View

from .forms import CustomerAuthenticationForm, CustomerRegistrationForm
from .models import User


class CustomerLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = CustomerAuthenticationForm
    next_page = 'home'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role == User.Role.CUSTOMER:
            return redirect('home')
        return super().dispatch(request, *args, **kwargs)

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
