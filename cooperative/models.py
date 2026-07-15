from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


# ==========================================
# 1. PEOPLE: DRIVERS AND STAFF
# ==========================================


class Driver(AbstractUser):
    """Custom user model representing a garage owner or tenant."""

    mobile_1 = models.CharField(max_length=20)
    mobile_2 = models.CharField(max_length=20, blank=True)
    driver_license = models.CharField(
        max_length=50,
        unique=True,
        blank=True,
        null=True,
        help_text="Driver's license series and number",
    )
    is_owner = models.BooleanField(
        default=True,
        help_text='Marks whether the person owns a garage, '
        'or is only a tenant/user',
    )
    slug = models.SlugField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'driver'
        verbose_name_plural = 'drivers'

    def __str__(self):
        return f'{self.username} ({self.first_name} {self.last_name})'

    def get_absolute_url(self):
        return reverse('cooperative:driver-detail', kwargs={'slug': self.slug})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.username)
        super().save(*args, **kwargs)


class Staff(models.Model):
    """Cooperative staff members (guards, electricians, etc.)."""

    class Role(models.TextChoices):
        GUARD = 'GUARD', 'Duty Guard / Watchman'
        ELECTRICIAN = 'ELECTRICIAN', 'Electrician'
        PLUMBER = 'PLUMBER', 'Plumber'
        OTHER = 'OTHER', 'Other'

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    role = models.CharField(
        max_length=30, choices=Role.choices, default=Role.GUARD
    )
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True, null=True)

    class Meta:
        verbose_name = 'staff member'
        verbose_name_plural = 'staff members'

    def __str__(self):
        return f'{self.get_role_display()}: {self.first_name} {self.last_name}'


# ==========================================
# 2. TARIFFS AND PROPERTY (GARAGES, CARS)
# ==========================================


class Tariff(models.Model):
    """Rates set by the cooperative board."""

    effective_from = models.DateField(
        default=timezone.now,
        help_text='Date from which this tariff takes effect',
    )
    electricity_rate_per_kwh = models.DecimalField(
        max_digits=6, decimal_places=2
    )
    annual_rent_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Annual garage rent amount',
    )

    class Meta:
        verbose_name = 'tariff'
        verbose_name_plural = 'tariffs'
        ordering = ['-effective_from']

    def __str__(self):
        return (
            f'Tariff from {self.effective_from} '
            f'(EE: {self.electricity_rate_per_kwh} UAH, '
            f'Rent: {self.annual_rent_rate} UAH)'
        )


class Garage(models.Model):
    """A single garage box within the cooperative."""

    number = models.CharField(max_length=50, unique=True)
    has_electricity = models.BooleanField(default=True)
    has_basement = models.BooleanField(default=False)
    slug = models.SlugField(max_length=255, blank=True)

    owner = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name='owned_garages'
    )
    tenant = models.ForeignKey(
        Driver,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='rented_garages',
    )

    class Meta:
        verbose_name = 'garage'
        verbose_name_plural = 'garages'
        ordering = ['number']

    def __str__(self):
        return f'Garage #{self.number}'

    def get_absolute_url(self):
        return reverse('cooperative:garage-detail', kwargs={'slug': self.slug})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.number)
        super().save(*args, **kwargs)

    # --- ELECTRICITY BILLING ---
    @property
    def electricity_balance(self):
        """Amount paid for electricity minus amount charged.

        A negative result means an active debt.
        """
        total_charged = self.meter_readings.aggregate(
            total=Sum('charged_amount')
        )['total'] or 0
        total_paid = self.payments.filter(
            payment_type=Payment.PaymentType.ELECTRICITY
        ).aggregate(total=Sum('amount'))['total'] or 0
        return total_paid - total_charged

    @property
    def electricity_debt(self):
        """Electricity debt amount (positive number) if balance is negative."""
        balance = self.electricity_balance
        return abs(balance) if balance < 0 else 0

    # --- RENT / GARAGE MAINTENANCE BILLING ---
    @property
    def rent_balance(self):
        """Amount paid for rent minus amount charged per year.

        A negative result means the garage is in debt.
        """
        total_charged = self.rent_charges.aggregate(
            total=Sum('amount')
        )['total'] or 0
        total_paid = self.payments.filter(
            payment_type=Payment.PaymentType.RENT
        ).aggregate(total=Sum('amount'))['total'] or 0
        return total_paid - total_charged

    @property
    def rent_debt(self):
        """Garage maintenance debt amount."""
        balance = self.rent_balance
        return abs(balance) if balance < 0 else 0


class Car(models.Model):
    """A vehicle assigned to a driver."""

    model = models.CharField(max_length=100)
    color = models.CharField(max_length=50)
    license_plate = models.CharField(max_length=20, unique=True)
    manufacturer = models.CharField(max_length=100)
    year_of_built = models.PositiveIntegerField()
    slug = models.SlugField(max_length=255, blank=True)

    owner = models.ForeignKey(
        Driver, on_delete=models.CASCADE, related_name='cars'
    )

    class Meta:
        verbose_name = 'car'
        verbose_name_plural = 'cars'

    def __str__(self):
        return f'{self.manufacturer} {self.model} ({self.license_plate})'

    def get_absolute_url(self):
        return reverse('cooperative:car-detail', kwargs={'slug': self.slug})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.license_plate)
        super().save(*args, **kwargs)


# ==========================================
# 3. FINANCES (READINGS, CHARGES, PAYMENTS)
# ==========================================


class ElectricityMeterReading(models.Model):
    """Meter reading with an automatically calculated charge."""

    garage = models.ForeignKey(
        Garage, on_delete=models.CASCADE, related_name='meter_readings'
    )
    reading_date = models.DateField()
    value = models.PositiveIntegerField(help_text='Meter value, kWh')

    # The tariff is picked automatically at the moment of saving.
    tariff = models.ForeignKey(
        Tariff, on_delete=models.PROTECT, editable=False
    )
    charged_amount = models.DecimalField(
        max_digits=10, decimal_places=2, editable=False, default=0
    )

    class Meta:
        verbose_name = 'electricity meter reading'
        verbose_name_plural = 'electricity meter readings'
        ordering = ['-reading_date']

    def __str__(self):
        return f'{self.garage} - {self.reading_date}: {self.value} kWh'

    def _get_active_tariff(self):
        return Tariff.objects.filter(
            effective_from__lte=self.reading_date
        ).order_by('-effective_from').first()

    def _get_previous_reading(self):
        return ElectricityMeterReading.objects.filter(
            garage=self.garage, reading_date__lt=self.reading_date
        ).order_by('-reading_date').first()

    def clean(self):
        super().clean()

        active_tariff = self._get_active_tariff()
        if not active_tariff:
            raise ValidationError(
                'No active tariff found for the given date. '
                'Please create a tariff first.'
            )
        self.tariff = active_tariff

        previous_reading = self._get_previous_reading()
        if previous_reading and self.value < previous_reading.value:
            raise ValidationError(
                'The new meter reading cannot be lower '
                'than the previous one.'
            )

    def save(self, *args, **kwargs):
        self.full_clean()

        previous_reading = self._get_previous_reading()
        consumed_kwh = (
            self.value - previous_reading.value if previous_reading else 0
        )
        rate = self.tariff.electricity_rate_per_kwh
        self.charged_amount = consumed_kwh * rate
        super().save(*args, **kwargs)


class RentCharge(models.Model):
    """Yearly garage maintenance charge, applied on 1 January."""

    garage = models.ForeignKey(
        Garage, on_delete=models.CASCADE, related_name='rent_charges'
    )
    year = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'rent charge'
        verbose_name_plural = 'rent charges'
        # Guards against charging the same garage twice for one year.
        unique_together = ('garage', 'year')

    def __str__(self):
        return (
            f'{self.garage} - Charge for {self.year} year: '
            f'{self.amount} UAH'
        )


class Payment(models.Model):
    """Payment log for cooperative members."""

    class PaymentType(models.TextChoices):
        ELECTRICITY = 'ELECTRICITY', 'Electricity'
        RENT = 'RENT', 'Garage Rent'

    payment_type = models.CharField(max_length=20, choices=PaymentType.choices)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_date = models.DateField()

    payer = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name='payments'
    )
    garage = models.ForeignKey(
        Garage, on_delete=models.PROTECT, related_name='payments'
    )

    class Meta:
        verbose_name = 'payment'
        verbose_name_plural = 'payments'
        ordering = ['-payment_date']

    def __str__(self):
        return (
            f'{self.get_payment_type_display()} - {self.amount} UAH '
            f'by {self.payer} ({self.payment_date})'
        )


# ==========================================
# 4. ADMINISTRATION, DUTY SHIFTS AND EVENTS
# ==========================================


class CooperativeInfo(models.Model):
    """Administrative info about the cooperative (singleton model)."""

    director_name = models.CharField(max_length=200)
    director_phone = models.CharField(max_length=20)
    director_email = models.EmailField(blank=True, null=True)
    office_hours = models.TextField(
        help_text="Schedule of the board's office hours for citizens"
    )

    class Meta:
        verbose_name = 'cooperative info'
        verbose_name_plural = 'cooperative info'

    def __str__(self):
        return f'Cooperative Board - Director: {self.director_name}'

    def save(self, *args, **kwargs):
        # Only a single record is allowed - always overwrite pk=1.
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # The singleton record cannot be deleted.
        pass

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class DutyShift(models.Model):
    """Staff duty schedule (e.g. one day on, three days off)."""

    staff_member = models.ForeignKey(
        Staff, on_delete=models.CASCADE, related_name='shifts'
    )
    shift_start = models.DateTimeField()
    shift_end = models.DateTimeField()

    class Meta:
        verbose_name = 'duty shift'
        verbose_name_plural = 'duty shifts'
        ordering = ['-shift_start']

    def __str__(self):
        start = self.shift_start.strftime('%d.%m.%Y %H:%M')
        end = self.shift_end.strftime('%d.%m.%Y %H:%M')
        return f'{self.staff_member.last_name} ({start} - {end})'


class Event(models.Model):
    """Cooperative events (meetings, snow removal, emergency works)."""

    title = models.CharField(
        max_length=200,
        help_text='E.g. General Meeting, Snow Removal, Transformer Repair',
    )
    description = models.TextField(
        blank=True,
        null=True,
        help_text='Detailed description and instructions for members',
    )
    date = models.DateField(help_text='Date the event takes place')
    start_time = models.TimeField(
        blank=True, null=True, help_text='Event start time (optional)'
    )
    end_time = models.TimeField(
        blank=True, null=True, help_text='Event end time (optional)'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'event'
        verbose_name_plural = 'events'
        ordering = ['-date', '-start_time']

    def clean(self):
        super().clean()
        if self.start_time and self.end_time:
            if self.start_time >= self.end_time:
                raise ValidationError(
                    {
                        'end_time': 'The end time must be later '
                        'than the start time.'
                    }
                )

    def __str__(self):
        return f"{self.title} ({self.date.strftime('%d.%m.%Y')})"


def event_document_upload_path(instance, filename):
    """Build the upload path: media/events/event_<id>/<filename>."""
    return f'events/event_{instance.event.id}/{filename}'


class EventDocument(models.Model):
    """Official files attached to an event by the board (PDF, Word, photo)."""

    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name='documents'
    )
    name = models.CharField(
        max_length=255,
        help_text='File name that will be shown to users on the site',
    )
    document_file = models.FileField(
        upload_to=event_document_upload_path,
        help_text='Upload a file (PDF, DOCX, photo, etc.)',
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'event document'
        verbose_name_plural = 'event documents'

    def __str__(self):
        return f'{self.name} ({self.event.title})'
