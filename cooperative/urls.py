from django.urls import path

from cooperative.views import DriverCreateView, index

urlpatterns = [
    path('', index, name='index'),
    path(
        'drivers/register/',
        DriverCreateView.as_view(),
        name='driver-register',
    ),
]

app_name = 'cooperative'
