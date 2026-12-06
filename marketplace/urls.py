from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (AuthView, MeView, LogoutView, SettingsView, ListingViewSet,
                    FavoriteView, MessageView, NotificationView, HistoryView,
                    FeedbackView, PageFeedbackView, EventIngestView,
                    AnalyticsSummaryView, AnalyticsCommentsView, CatalogView)

router = DefaultRouter()
router.register('listings', ListingViewSet, basename='listing')
urlpatterns = [
    path('auth/register/', AuthView.as_view(), {'operation':'register'}),
    path('auth/login/', AuthView.as_view(), {'operation':'login'}),
    path('auth/refresh/', TokenRefreshView.as_view()),
    path('auth/me/', MeView.as_view()), path('auth/logout/', LogoutView.as_view()),
    path('settings/', SettingsView.as_view()), path('favorites/', FavoriteView.as_view()),
    path('my-listings/', ListingViewSet.as_view({'get':'mine'})),
    path('messages/', MessageView.as_view()), path('notifications/', NotificationView.as_view()),
    path('notifications/read-all/', NotificationView.as_view()),
    path('notifications/<int:pk>/read/', NotificationView.as_view()),
    path('history/', HistoryView.as_view()), path('history/clear/', HistoryView.as_view()),
    path('feedback/', FeedbackView.as_view()),
    path('page-feedback/', PageFeedbackView.as_view()),
    path('events/', EventIngestView.as_view()),
    path('analytics/summary/', AnalyticsSummaryView.as_view()),
    path('analytics/comments/', AnalyticsCommentsView.as_view()),
    path('categories/', CatalogView.as_view(), {'kind':'categories'}),
    path('districts/', CatalogView.as_view(), {'kind':'districts'}),
    path('announcements/', CatalogView.as_view(), {'kind':'announcements'}),
    path('', include(router.urls)),
]
