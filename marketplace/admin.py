from django.contrib import admin
from .models import (Category, District, Listing, UserProfile, Favorite, Message,
                     Notification, Report, BrowsingHistory, Feedback)

for model in (Category, District, Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory):
    admin.site.register(model)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('name', 'student_id', 'group_number', 'feedback_type', 'rating', 'status', 'created_at')
    list_filter = ('feedback_type', 'status', 'created_at')
    search_fields = ('name', 'student_id', 'content')
    readonly_fields = ('created_at',)
