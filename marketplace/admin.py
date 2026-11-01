from django.contrib import admin
from .models import Category, District, Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory

for model in (Category, District, Listing, UserProfile, Favorite, Message, Notification, Report, BrowsingHistory):
    admin.site.register(model)
