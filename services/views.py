from django.db.models import Q
from django.shortcuts import render
from django.views import View

from core.permissions import SuperuserRequiredMixin

from .forms import AdminServiceListFilterForm
from .models import Service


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
