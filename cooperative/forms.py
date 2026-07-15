from django.contrib.auth.forms import UserCreationForm

from cooperative.models import Driver


class DriverCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = Driver
        fields = UserCreationForm.Meta.fields + (
            'first_name',
            'last_name',
            'mobile_1',
            'mobile_2',
            'driver_license',
        )
