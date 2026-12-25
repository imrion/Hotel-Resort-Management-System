from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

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
