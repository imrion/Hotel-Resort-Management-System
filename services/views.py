from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from core.permissions import SuperuserRequiredMixin

from .forms import AdminServiceForm, AdminServiceListFilterForm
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
