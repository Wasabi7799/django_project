from django.contrib import admin
from .models import (Category, District, Listing, UserProfile, Favorite, Message,
                     Notification, Report, BrowsingHistory, Feedback, PageFeedback,
                     UIEvent)

for model in (Category, District, Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory):
    admin.site.register(model)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('name', 'student_id', 'group_number', 'feedback_type', 'rating', 'status', 'created_at')
    list_filter = ('feedback_type', 'status', 'created_at')
    search_fields = ('name', 'student_id', 'content')
    readonly_fields = ('created_at',)


@admin.register(PageFeedback)
class PageFeedbackAdmin(admin.ModelAdmin):
    list_display = ('page_id', 'rating', 'name', 'group_number', 'user', 'created_at')
    list_filter = ('rating', 'page_id', 'created_at')
    search_fields = ('page_id', 'name', 'comment')
    readonly_fields = ('created_at',)


@admin.register(UIEvent)
class UIEventAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'page_id', 'target_id', 'session_id', 'seq', 'occurred_at')
    list_filter = ('event_type', 'page_id', 'created_at')
    search_fields = ('session_id', 'page_id', 'target_id', 'event_type')
    readonly_fields = ('event_id', 'user', 'session_id', 'seq', 'event_type', 'page_id',
                       'target_id', 'occurred_at', 'ui_version', 'test_phase', 'data',
                       'created_at')
    ordering = ('-occurred_at', '-id')
