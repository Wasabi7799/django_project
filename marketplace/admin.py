from django.contrib import admin
from .models import Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory

for model in (Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory):
    admin.site.register(model)
