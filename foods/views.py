from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from urllib.parse import urlencode

from core.permissions import SuperuserRequiredMixin
from accounts.models import User
from bookings.workflows import guest_checked_in_stays

from .forms import AdminFoodForm, AdminFoodListFilterForm
from .models import Food, FoodOrder
from .workflows import submit_food_order


class EligibleGuestStayMixin(LoginRequiredMixin):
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
        selected = next((stay for stay in stays if str(stay.pk) == str(stay_id)), None)
        if selected is None:
            raise PermissionDenied
        return selected, stays


class GuestFoodOrderView(EligibleGuestStayMixin, View):
    template_name = 'guest/guest-food-order.html'

    def get_context(self, active_stay, active_stays, **extra):
        foods = Food.objects.filter(is_available=True)
        category = self.request.GET.get('category', '')
        categories = foods.exclude(category='').order_by('category').values_list(
            'category', flat=True,
        ).distinct()
        if category:
            foods = foods.filter(category=category)
        return {
            'active_stay': active_stay,
            'active_stays': active_stays,
            'foods': foods,
            'categories': categories,
            **extra,
        }

    def get(self, request):
        active_stay, active_stays = self.select_stay(request.GET.get('stay'))
        return render(request, self.template_name, self.get_context(active_stay, active_stays))

    def post(self, request):
        try:
            active_stay, active_stays = self.select_stay(request.POST.get('stay'))
            submit_food_order(
                stay_id=active_stay.pk,
                guest_user=request.user,
                items=self.parse_items(request.POST),
                guest_note=request.POST.get('guest_note', '').strip(),
            )
        except PermissionDenied:
            raise
        except (ValidationError, Food.DoesNotExist) as exc:
            message = (
                exc.messages[0] if isinstance(exc, ValidationError)
                else 'One or more selected foods are unavailable.'
            )
            active_stay, active_stays = self.select_stay(request.POST.get('stay'))
            return render(
                request, self.template_name,
                self.get_context(active_stay, active_stays, order_error=message),
                status=400,
            )
        return redirect(f'{reverse("guest_orders")}?stay={active_stay.pk}')

    @staticmethod
    def parse_items(post_data):
        quantities = {}
        available_ids = set(Food.objects.filter(is_available=True).values_list('pk', flat=True))
        for key, values in post_data.lists():
            if key in {'csrfmiddlewaretoken', 'stay', 'guest_note'}:
                continue
            food_id_text = key.removeprefix('quantity_') if key.startswith('quantity_') else ''
            if not food_id_text.isascii() or not food_id_text.isdecimal() or len(food_id_text) > 19:
                raise ValidationError('Invalid food item ID.')
            food_id = int(food_id_text)
            if not 0 < food_id <= 2**63 - 1 or food_id not in available_ids:
                raise ValidationError('One or more selected foods are unavailable.')
            if len(values) != 1:
                raise ValidationError('Invalid quantity input.')
            quantity_text = values[0].strip()
            if quantity_text in {'', '0'}:
                continue
            if not quantity_text.isascii() or not quantity_text.isdecimal():
                raise ValidationError('Quantities must be positive whole numbers.')
            quantity = int(quantity_text)
            if not 0 < quantity <= 2**31 - 1:
                raise ValidationError('Quantities must be positive whole numbers.')
            quantities[food_id] = quantity
        return quantities


class GuestFoodOrderHistoryView(EligibleGuestStayMixin, View):
    template_name = 'guest/guest-orders.html'

    def get(self, request):
        active_stay, active_stays = self.select_stay(request.GET.get('stay'))
        orders = FoodOrder.objects.filter(stay=active_stay).prefetch_related('items__food')
        for order in orders:
            order.total = sum(
                (item.unit_price_snapshot * item.quantity for item in order.items.all()),
                start=0,
            )
        return render(request, self.template_name, {
            'active_stay': active_stay,
            'active_stays': active_stays,
            'orders': orders,
        })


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
