from django.shortcuts import render
from django.views import View


class HomeView(View):
    def get(self, request):
        # Temporary display data for the existing service carousel.
        services = [
            {
                "service_name": "Swimming pool access",
                "category": "Recreation",
                "price": 300,
                "availability": True,
                "unit": "guest-day",
            },
            {
                "service_name": "Laundry",
                "category": "Convenience",
                "price": 200,
                "availability": True,
                "unit": "item",
            },
            {
                "service_name": "Airport pickup",
                "category": "Transport",
                "price": 1500,
                "availability": True,
                "unit": "trip",
            },
            {
                "service_name": "Spa session",
                "category": "Wellness",
                "price": 1800,
                "availability": True,
                "unit": "session",
            },
        ]
        return render(request, "public/index.html", {"services": services})


def custom_403(request, exception=None):
    return render(request, 'errors/403.html', status=403)


def custom_404(request, exception=None):
    return render(request, 'errors/404.html', status=404)
