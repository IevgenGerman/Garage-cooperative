from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import generic

from cooperative.forms import DriverCreationForm
from cooperative.models import Car, Driver, Event, Garage


def index(request):
    """View function for the home page of the cooperative service."""
    num_drivers = Driver.objects.count()
    num_cars = Car.objects.count()
    num_garages = Garage.objects.count()

    upcoming_events = Event.objects.filter(
        date__gte=timezone.now().date()
    ).order_by('date', 'start_time')[:5]

    context = {
        'num_drivers': num_drivers,
        'num_cars': num_cars,
        'num_garages': num_garages,
        'upcoming_events': upcoming_events,
    }

    if request.user.is_authenticated:
        context['own_garages'] = Garage.objects.filter(
            Q(owner=request.user) | Q(tenant=request.user)
        ).distinct()

    return render(request, 'cooperative/index.html', context=context)


class DriverCreateView(generic.CreateView):
    model = Driver
    form_class = DriverCreationForm
    template_name = 'cooperative/driver_form.html'
    success_url = reverse_lazy('login')
