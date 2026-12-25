from django.contrib import messages
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from urllib.parse import urlencode

from core.permissions import SuperuserRequiredMixin

from .forms import AdminFoodForm, AdminFoodListFilterForm
from .models import Food


class AdminFoodListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-foods.html'

    def get(self, request):
        filter_form = AdminFoodListFilterForm(request.GET)
        foods = Food.objects.all()
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            availability = filter_form.cleaned_data['availability']
            if query:
                foods = foods.filter(
                    Q(name__icontains=query)
                    | Q(category__icontains=query)
                    | Q(description__icontains=query)
                )
            if availability:
                foods = foods.filter(is_available=(availability == 'available'))
        else:
            foods = foods.none()
        return render(request, self.template_name, {
            'foods': foods,
            'filter_form': filter_form,
        })


class AdminFoodCreateView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-food-form.html'

    def get(self, request):
        return render(request, self.template_name, {'form': AdminFoodForm()})

    def post(self, request):
        form = AdminFoodForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {'form': form}, status=400)

        form.save()
        messages.success(request, 'Food item was created successfully.')
        return redirect('admin_food_list')


class AdminFoodEditView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-food-form.html'

    def get(self, request, pk):
        food = get_object_or_404(Food, pk=pk)
        form = AdminFoodForm(instance=food)
        return render(request, self.template_name, {'form': form, 'food': food, 'is_edit': True})

    def post(self, request, pk):
        food = get_object_or_404(Food, pk=pk)
        form = AdminFoodForm(request.POST, request.FILES, instance=food)
        if not form.is_valid():
            return render(request, self.template_name, {
                'form': form,
                'food': food,
                'is_edit': True,
            }, status=400)

        form.save()
        messages.success(request, f'Food item {food.name} was updated successfully.')
        return redirect('admin_food_list')


def _admin_food_list_redirect(request):
    params = {}
    query = request.POST.get('q', '').strip()
    availability = request.POST.get('availability', '')
    if query:
        params['q'] = query[:100]
    if availability in {'available', 'unavailable'}:
        params['availability'] = availability
    url = reverse('admin_food_list')
    return redirect(f'{url}?{urlencode(params)}' if params else url)


class AdminFoodDeleteView(SuperuserRequiredMixin, View):
    def post(self, request):
        food_id = request.POST.get('record_id', '')
        if not food_id.isascii() or not food_id.isdecimal() or len(food_id) > 19:
            raise Http404('Food item not found')
        food_pk = int(food_id)
        if not 0 < food_pk <= 2**63 - 1:
            raise Http404('Food item not found')

        food_name = None
        try:
            with transaction.atomic():
                food = get_object_or_404(Food.objects.select_for_update(), pk=food_pk)
                food_name = food.name
                if food.order_items.exists():
                    messages.error(
                        request,
                        f'Food item {food_name} has order history and cannot be deleted. '
                        'Its order records and price snapshots have been preserved.',
                    )
                else:
                    food.delete()
                    messages.success(request, f'Food item {food_name} was permanently deleted.')
        except ProtectedError:
            messages.error(
                request,
                f'Food item {food_name} has order history and cannot be deleted. '
                'Its order records and price snapshots have been preserved.',
            )
        return _admin_food_list_redirect(request)


class FoodMenuView(View):
    def get(self, request):
        available_foods = Food.objects.filter(is_available=True)
        categories = available_foods.exclude(category='').order_by('category').values_list(
            'category', flat=True
        ).distinct()
        category = request.GET.get('category', '')
        foods = available_foods.filter(category=category) if category else available_foods
        return render(request, 'public/food-menu.html', {
            'foods': foods,
            'categories': categories,
            'selected_category': category,
        })
