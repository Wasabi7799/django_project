from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class UserProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    display_name = models.CharField(max_length=60)
    email_notifications = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)


class Category(models.Model):
    slug = models.SlugField(max_length=100)
    name_en = models.CharField(max_length=120)
    name_zh = models.CharField(max_length=120)
    icon = models.CharField(max_length=16, blank=True)
    sort_order = models.IntegerField(default=0)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.CASCADE)

    class Meta:
        unique_together = [('parent', 'slug')]


class District(models.Model):
    name_zh = models.CharField(max_length=60, unique=True)
    name_en = models.CharField(max_length=60)
    sort_order = models.IntegerField(default=0)


class Listing(models.Model):
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='listings')
    subcategory = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='subcategory_listings')
    title = models.CharField(max_length=80)
    description = models.TextField(max_length=400)
    price = models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)
    negotiable = models.BooleanField(default=False)
    district = models.ForeignKey(District, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, default='active')
    contact_method = models.CharField(max_length=16, default='message')
    show_email = models.BooleanField(default=False)
    cover_image = models.FileField(upload_to='listings/', null=True, blank=True)
    image_url = models.URLField(max_length=500, blank=True, default='')
    views = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['category', 'subcategory', 'status'])]


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='favorites')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'listing'], name='unique_favorite')]


class Message(models.Model):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sent_messages')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='received_messages')
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True)
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at', '-id']


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=1000, blank=True)
    kind = models.CharField(max_length=16, default='system')
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at', '-id']


class Report(models.Model):
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE)
    reason = models.CharField(max_length=24)
    note = models.TextField(max_length=500, blank=True)
    status = models.CharField(max_length=16, default='open')
    created_at = models.DateTimeField(auto_now_add=True)


class BrowsingHistory(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE)
    viewed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-viewed_at']
        constraints = [models.UniqueConstraint(fields=['user', 'listing'], name='unique_history')]


class Feedback(models.Model):
    class FeedbackType(models.TextChoices):
        SUGGESTION = 'suggestion', 'Suggestion'
        BUG = 'bug', 'Bug report'
        EXPERIENCE = 'experience', 'User experience'
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        REVIEWED = 'reviewed', 'Reviewed'
        CLOSED = 'closed', 'Closed'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=60)
    student_id = models.CharField(max_length=20)
    group_number = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(99)]
    )
    feedback_type = models.CharField(max_length=16, choices=FeedbackType.choices)
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    content = models.TextField(max_length=1000)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['status', 'created_at']),
        ]


class UIEvent(models.Model):
    """A single recorded user interaction.

    The event_id is the idempotency key: replaying the same event must not
    create a second row. ``seq`` is ordered per ``session_id`` but is not
    globally unique because the browser timer and the Streamlit session can
    both emit events.
    """

    event_id = models.UUIDField(unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    session_id = models.CharField(max_length=64, db_index=True)
    seq = models.PositiveIntegerField()
    event_type = models.CharField(max_length=32, db_index=True)
    page_id = models.CharField(max_length=64, blank=True, db_index=True)
    target_id = models.CharField(max_length=64, blank=True)
    occurred_at = models.DateTimeField()
    ui_version = models.CharField(max_length=32, blank=True)
    test_phase = models.CharField(max_length=32, blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-occurred_at', '-id']
        indexes = [
            models.Index(fields=['event_type', 'occurred_at']),
            models.Index(fields=['page_id', 'occurred_at']),
            models.Index(fields=['session_id', 'seq']),
        ]

    def __str__(self):
        return f'{self.event_type} / {self.page_id} / {self.session_id}'


class PageFeedback(models.Model):
    """Like/dislike plus optional comment for a specific page."""

    class Rating(models.TextChoices):
        LIKE = 'like', 'Like'
        DISLIKE = 'dislike', 'Dislike'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    session_id = models.CharField(max_length=64, blank=True, db_index=True)
    page_id = models.CharField(max_length=100, db_index=True)
    rating = models.CharField(max_length=10, choices=Rating.choices)
    comment = models.TextField(max_length=2000)
    name = models.CharField(max_length=60, blank=True)
    group_number = models.PositiveSmallIntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(99)],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['page_id', 'created_at']),
            models.Index(fields=['rating', 'created_at']),
        ]

    def __str__(self):
        return f'{self.page_id} - {self.rating}'
