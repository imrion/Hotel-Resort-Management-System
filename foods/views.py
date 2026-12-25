from django.db.models import Q
from django.shortcuts import render
from django.views import View

from core.permissions import SuperuserRequiredMixin

from .forms import AdminFoodListFilterForm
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
