from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect, render
from django.views import View

from .forms import CustomerRegistrationForm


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
        messages.success(request, 'Your Saltwind account is ready. Welcome!')
        return redirect('home')


class CustomerLogoutView(LogoutView):
    next_page = 'home'
