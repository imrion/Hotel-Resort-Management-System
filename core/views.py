from django.shortcuts import render
from django.views import View

from rooms.views import public_rooms
from services.models import Service


class HomeView(View):
    def get(self, request):
        services = Service.objects.filter(is_available=True)
        rooms = public_rooms()[:3]
        return render(request, "public/index.html", {"services": services, "rooms": rooms})


def custom_403(request, exception=None):
    return render(request, 'errors/403.html', status=403)


def custom_404(request, exception=None):
    return render(request, 'errors/404.html', status=404)
