from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Announcement(models.Model):
    title = models.CharField(max_length=200)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    # updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        title = (self.title or "").strip()
        content = (self.content or "").strip()
        if not title or not content:
            return
        recent_window = timezone.now() - timedelta(seconds=10)
        qs = Announcement.objects.filter(
            title=title,
            content=content,
            created_at__gte=recent_window,
        )
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        if qs.exists():
            raise ValidationError(
                "A duplicate announcement with the same title and content was submitted recently. Please do not submit again."
            )

    def save(self, *args, **kwargs):
        # Enforce duplicate guard for admin/scripts; avoids triple-post creating identical rows.
        if not kwargs.pop("skip_duplicate_check", False):
            self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.title
