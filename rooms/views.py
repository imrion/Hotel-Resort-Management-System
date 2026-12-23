from django.shortcuts import render
from django.views import View


class RoomListView(View):
    def get(self, request):
        return render(request, "public/rooms.html")
