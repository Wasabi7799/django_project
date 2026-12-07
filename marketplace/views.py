from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, F, Count
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from announcements.models import Announcement
from .models import (Listing, Favorite, Message, Notification, Report,
                     BrowsingHistory, Feedback, PageFeedback, UIEvent, UserProfile)
from .serializers import (CATALOG, FeedbackSerializer, ListingSerializer,
                          PageFeedbackSerializer, UIEventSerializer, user_data)

MAX_PRICE_FILTER = 20_000_000


def tokens(user):
    refresh = RefreshToken.for_user(user)
    return {'access': str(refresh.access_token), 'refresh': str(refresh), 'user': user_data(user)}


class AuthView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth'

    def post(self, request, operation):
        email = serializers.EmailField(max_length=254).run_validation(request.data.get('email')).lower()
        password = serializers.CharField(max_length=128, trim_whitespace=False).run_validation(request.data.get('password'))
        if operation == 'register':
            name = serializers.CharField(max_length=60).run_validation(request.data.get('display_name'))
            User = get_user_model()
            if User.objects.filter(username__iexact=email).exists():
                raise serializers.ValidationError('Unable to register this account.')
            try:
                validate_password(password, user=User(username=email, email=email))
            except ValidationError as exc:
                raise serializers.ValidationError({'password': exc.messages})
            if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
                raise serializers.ValidationError({'password': 'Include letters and numbers.'})
            with transaction.atomic():
                user = User.objects.create_user(username=email, email=email, password=password, first_name=name)
                UserProfile.objects.create(user=user, display_name=name)
            # TODO: [設定郵件服務並實作 Email 驗證與忘記密碼端點；目前註冊不寄送驗證信。]
            return Response(tokens(user), status=201)
        user = authenticate(request, username=email, password=password)
        if user is None:
            raise serializers.ValidationError('Email or password is incorrect.')
        return Response(tokens(user))


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(user_data(request.user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            token = RefreshToken(request.data.get('refresh', ''))
            if str(token['user_id']) != str(request.user.pk):
                raise ValueError()
            token.blacklist()
        except Exception:
            raise serializers.ValidationError('Invalid refresh token.')
        return Response(status=204)


class SettingsView(MeView):
    def patch(self, request):
        user_data(request.user)
        profile = request.user.profile
        if 'display_name' in request.data:
            profile.display_name = serializers.CharField(max_length=60).run_validation(request.data['display_name'])
        if 'email_notifications' in request.data:
            profile.email_notifications = serializers.BooleanField().run_validation(request.data['email_notifications'])
        profile.save()
        return Response(user_data(request.user))


class ListingPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class ListingViewSet(viewsets.ModelViewSet):
    serializer_class = ListingSerializer
    pagination_class = ListingPagination

    def get_permissions(self):
        return [AllowAny()] if self.action in {'list', 'retrieve'} else [IsAuthenticated()]

    def get_queryset(self):
        qs = Listing.objects.select_related('seller', 'category', 'subcategory', 'district')
        if self.action == 'mine':
            return qs.filter(seller=self.request.user)
        if self.action in {'update', 'partial_update', 'destroy', 'mark_sold'}:
            return qs
        if self.action in {'retrieve', 'favorite', 'report'}:
            return qs.filter(Q(status__in=['active', 'sold']) | Q(seller_id=self.request.user.pk))
        qs = qs.filter(status__in=['active', 'sold'])
        p = self.request.query_params
        for field, lookup in [('category', 'category__slug'), ('sub', 'subcategory__slug')]:
            if p.get(field): qs = qs.filter(**{lookup: p[field]})
        if p.get('q'): qs = qs.filter(Q(title__icontains=p['q'][:100]) | Q(description__icontains=p['q'][:100]))
        if p.get('district'): qs = qs.filter(district__name_zh__in=p['district'].split(','))
        for name, lookup in [('low', 'price__gte'), ('high', 'price__lte')]:
            value = p.get(name) or p.get('min_price' if name == 'low' else 'max_price')
            if value is not None:
                value = serializers.IntegerField(min_value=0, max_value=MAX_PRICE_FILTER).run_validation(value)
                qs = qs.filter(**{lookup: value})
        ordering = p.get('ordering', '-created_at')
        return qs.order_by(ordering if ordering in {'price', '-price', 'created_at', '-created_at', 'views', '-views'} else '-created_at', '-id')

    def own(self, obj):
        if obj.seller_id != self.request.user.pk: raise PermissionDenied('You can only change your own listings.')

    def perform_create(self, serializer): serializer.save(seller=self.request.user)
    def perform_update(self, serializer):
        self.own(serializer.instance)
        old_cover = serializer.instance.cover_image
        remove_cover = str(self.request.data.get('remove_cover_image', '')).casefold() in {'1', 'true', 'yes', 'on'}
        listing = serializer.save()
        if remove_cover:
            if listing.cover_image:
                listing.cover_image.delete(save=False)
            listing.cover_image = None
            listing.image_url = ''
            listing.save(update_fields=['cover_image', 'image_url', 'updated_at'])
        elif old_cover and old_cover.name != getattr(listing.cover_image, 'name', None):
            old_cover.delete(save=False)
    def perform_destroy(self, instance):
        self.own(instance)
        instance.delete()

    def retrieve(self, request, *args, **kwargs):
        obj = self.get_object()
        if request.user.is_authenticated:
            BrowsingHistory.objects.update_or_create(user=request.user, listing=obj)
        Listing.objects.filter(pk=obj.pk).update(views=F('views') + 1)
        obj.views += 1
        return Response(self.get_serializer(obj).data)

    @action(detail=False, methods=['get'])
    def mine(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=['post', 'delete'])
    def favorite(self, request, pk=None):
        obj = self.get_object()
        if request.method == 'POST': Favorite.objects.get_or_create(user=request.user, listing=obj)
        else: Favorite.objects.filter(user=request.user, listing=obj).delete()
        return Response({'listing_id': str(obj.pk), 'is_favorited': request.method == 'POST'})

    @action(detail=True, methods=['post'])
    def mark_sold(self, request, pk=None):
        obj = self.get_object(); self.own(obj)
        obj.status = 'sold'; obj.save()
        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=['post'])
    def report(self, request, pk=None):
        obj = self.get_object()
        reason = serializers.ChoiceField(['scam', 'spam', 'inappropriate', 'category', 'other']).run_validation(request.data.get('reason'))
        note = serializers.CharField(max_length=500, allow_blank=True).run_validation(request.data.get('note', ''))
        if Report.objects.filter(reporter=request.user, listing=obj, created_at__gte=timezone.now()-timedelta(hours=24)).exists():
            return Response({'detail': 'Already reported in the last 24 hours.'}, status=429)
        report = Report.objects.create(reporter=request.user, listing=obj, reason=reason, note=note)
        return Response({'id': report.pk, 'status': report.status}, status=201)


class FavoriteView(MeView):
    def get(self, request):
        qs = Listing.objects.filter(favorites__user=request.user, status__in=['active', 'sold']).order_by('-favorites__created_at')
        return Response(ListingSerializer(qs[:100], many=True, context={'request': request}).data)


class MessageView(MeView):
    def get(self, request):
        rows = Message.objects.filter(Q(sender=request.user) | Q(recipient=request.user)).select_related('sender', 'recipient')[:100]
        return Response([{'id': row.pk, 'body': row.body, 'listing_id': row.listing_id,
                          'sender': user_data(row.sender), 'recipient': user_data(row.recipient),
                          'created_at': row.created_at, 'read_at': row.read_at} for row in rows])

    def post(self, request):
        body = serializers.CharField(max_length=1000).run_validation(request.data.get('body'))
        listing_id = serializers.IntegerField(min_value=1).run_validation(request.data.get('listing_id'))
        listing = Listing.objects.filter(pk=listing_id, status__in=['active', 'sold']).first()
        if not listing: raise serializers.ValidationError('Listing unavailable.')
        recipient = listing.seller
        if request.data.get('recipient_id'):
            recipient_id = serializers.IntegerField(min_value=1).run_validation(request.data['recipient_id'])
            recipient = get_user_model().objects.filter(pk=recipient_id).first()
            if not recipient: raise serializers.ValidationError('Recipient unavailable.')
        if recipient.pk == request.user.pk: raise serializers.ValidationError('Cannot message yourself.')
        with transaction.atomic():
            row = Message.objects.create(sender=request.user, recipient=recipient, listing=listing, body=body)
            Notification.objects.create(user=recipient, title='New message', body=body[:200], kind='message', listing=listing)
        return Response({'id': row.pk, 'body': row.body}, status=201)


class NotificationView(MeView):
    def get(self, request):
        return Response(list(Notification.objects.filter(user=request.user).values('id','title','body','kind','listing_id','read_at','created_at')[:100]))

    def post(self, request, pk=None):
        rows = Notification.objects.filter(user=request.user)
        if pk is not None: rows = rows.filter(pk=pk)
        rows.filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({'ok': True})


class HistoryView(MeView):
    def get(self, request):
        rows = BrowsingHistory.objects.filter(user=request.user).select_related('listing')[:100]
        return Response([{'listing': ListingSerializer(row.listing, context={'request':request}).data, 'viewed_at':row.viewed_at} for row in rows])

    def delete(self, request):
        BrowsingHistory.objects.filter(user=request.user).delete()
        return Response(status=204)


class FeedbackView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'feedback'

    def get_permissions(self):
        return [AllowAny()] if self.request.method == 'POST' else [IsAuthenticated()]

    def post(self, request):
        serializer = FeedbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        feedback = serializer.save(user=request.user if request.user.is_authenticated else None)
        return Response(FeedbackSerializer(feedback).data, status=201)

    def get(self, request):
        rows = Feedback.objects.all()
        if not request.user.is_staff:
            rows = rows.filter(user=request.user)
        return Response(FeedbackSerializer(rows[:100], many=True).data)


class PageFeedbackView(APIView):
    """Week 11: like/dislike plus a comment for a page. Anonymous POST allowed."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'feedback'

    def get_permissions(self):
        return [AllowAny()] if self.request.method == 'POST' else [IsAuthenticated()]

    def post(self, request):
        serializer = PageFeedbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        feedback = serializer.save(
            user=request.user if request.user.is_authenticated else None
        )
        return Response(PageFeedbackSerializer(feedback).data, status=201)

    def get(self, request):
        rows = PageFeedback.objects.all()
        if not request.user.is_staff:
            rows = rows.filter(user=request.user)
        return Response(PageFeedbackSerializer(rows[:100], many=True).data)


class EventIngestView(APIView):
    """Week 11: accept single events or a batch, deduplicated by event_id."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'events'

    MAX_BATCH = 100

    def post(self, request):
        payload = request.data
        if isinstance(payload, dict) and 'events' in payload:
            items = payload['events']
        elif isinstance(payload, (list, tuple)):
            items = list(payload)
        elif isinstance(payload, dict):
            items = [payload]
        else:
            return Response(
                {'success': False, 'message': 'Expected an object or a list of events.'},
                status=400,
            )
        if not isinstance(items, list):
            return Response(
                {'success': False, 'message': 'events must be a list.'}, status=400
            )
        if not items:
            return Response({'success': True, 'created': 0, 'duplicates': 0, 'ids': []})
        if len(items) > self.MAX_BATCH:
            return Response(
                {'success': False, 'message': f'A batch can contain at most {self.MAX_BATCH} events.'},
                status=400,
            )

        user = request.user if request.user.is_authenticated else None
        created_ids = []
        duplicates = 0
        errors = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append({'index': index, 'detail': 'Event must be an object.'})
                continue
            serializer = UIEventSerializer(data=item)
            if not serializer.is_valid():
                errors.append({'index': index, 'errors': serializer.errors})
                continue
            values = dict(serializer.validated_data)
            event_id = values.pop('event_id')
            defaults = {**values, 'user': user}
            try:
                obj, was_created = UIEvent.objects.get_or_create(
                    event_id=event_id, defaults=defaults
                )
            except IntegrityError:
                duplicates += 1
                continue
            if was_created:
                created_ids.append(obj.pk)
            else:
                duplicates += 1

        if errors and not created_ids and not duplicates:
            return Response(
                {'success': False, 'created': 0, 'duplicates': 0, 'ids': [],
                 'errors': errors},
                status=400,
            )
        return Response({
            'success': True,
            'created': len(created_ids),
            'duplicates': duplicates,
            'ids': created_ids,
            'errors': errors,
        })


class AnalyticsSummaryView(APIView):
    """Aggregate event and feedback statistics for the Streamlit dashboard."""

    permission_classes = [IsAuthenticated]
    MAX_VISIBLE_MS = 30 * 60 * 1000

    def get(self, request):
        if (getattr(request.user, 'email', '') or '').strip().casefold() != 'test@gmail.com':
            raise PermissionDenied('Usage analytics is available only to the test@gmail.com account.')

        raw_from = request.query_params.get('from')
        raw_to = request.query_params.get('to')
        date_from = parse_date(raw_from) if raw_from else None
        date_to = parse_date(raw_to) if raw_to else None
        if (raw_from and date_from is None) or (raw_to and date_to is None):
            return Response({'detail': 'Use ISO dates (YYYY-MM-DD).'}, status=400)
        if date_from and date_to and date_from > date_to:
            return Response({'detail': 'from must be earlier than to.'}, status=400)

        events = UIEvent.objects.all()
        feedback = PageFeedback.objects.all()
        if date_from:
            events = events.filter(occurred_at__date__gte=date_from)
            feedback = feedback.filter(created_at__date__gte=date_from)
        if date_to:
            events = events.filter(occurred_at__date__lte=date_to)
            feedback = feedback.filter(created_at__date__lte=date_to)

        events_by_type = list(
            events.values('event_type')
            .annotate(count=Count('id'))
            .order_by('-count', 'event_type')
        )

        pages = {}
        total_duration_ms = 0
        total_duration_samples = 0
        for row in events.values('page_id', 'event_type', 'data'):
            page_id = row['page_id'] or '(unknown)'
            entry = pages.setdefault(page_id, {
                'events': 0, 'page_views': 0,
                'duration_total_ms': 0, 'duration_samples': 0,
            })
            if row['event_type'] != 'page_duration':
                entry['events'] += 1
            if row['event_type'] == 'page_view':
                entry['page_views'] += 1
            if row['event_type'] == 'page_duration':
                payload = row.get('data') or {}
                try:
                    visible_ms = int(payload.get('visible_ms'))
                except (TypeError, ValueError):
                    visible_ms = None
                if visible_ms is not None and 0 <= visible_ms <= self.MAX_VISIBLE_MS:
                    entry['duration_total_ms'] += visible_ms
                    entry['duration_samples'] += 1
                    total_duration_ms += visible_ms
                    total_duration_samples += 1

        page_rows = []
        for page_id, entry in pages.items():
            samples = entry['duration_samples']
            page_rows.append({
                'page_id': page_id,
                'events': entry['events'],
                'page_views': entry['page_views'],
                'avg_visible_seconds': (
                    round(entry['duration_total_ms'] / samples / 1000, 1)
                    if samples else 0
                ),
                'duration_samples': samples,
            })
        page_rows.sort(key=lambda item: (-item['events'], item['page_id']))

        feedback_rows = list(
            feedback.values('page_id')
            .annotate(
                like=Count('id', filter=Q(rating='like')),
                dislike=Count('id', filter=Q(rating='dislike')),
            )
            .order_by('-like', 'page_id')
        )
        feedback_rows = [
            {'page_id': row['page_id'], 'like': row['like'], 'dislike': row['dislike']}
            for row in feedback_rows
        ]

        likes = feedback.filter(rating='like').count()
        dislikes = feedback.filter(rating='dislike').count()
        return Response({
            'range': {'from': raw_from, 'to': raw_to},
            'generated_at': timezone.now().isoformat(),
            'totals': {
                'events': events.count(),
                'sessions': events.values('session_id').distinct().count(),
                'page_views': events.filter(event_type='page_view').count(),
                'feedback': feedback.count(),
                'likes': likes,
                'dislikes': dislikes,
                'avg_visible_seconds': (
                    round(total_duration_ms / total_duration_samples / 1000, 1)
                    if total_duration_samples else 0
                ),
            },
            'events_by_type': events_by_type,
            'pages': page_rows,
            'feedback_by_page': feedback_rows,
        })


class AnalyticsCommentsView(APIView):
    """Staff-only raw page feedback for report evidence."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_staff:
            raise PermissionDenied('Staff only.')
        rows = PageFeedback.objects.order_by('-created_at')[:100]
        return Response(PageFeedbackSerializer(rows, many=True).data)


class CatalogView(APIView):
    permission_classes = [AllowAny]
    def get(self, request, kind):
        if kind == 'announcements':
            return Response(list(Announcement.objects.order_by('-created_at').values('id','title','content','created_at')[:3]))
        if kind == 'districts':
            return Response([{'name':name, 'name_zh':name} for name in CATALOG['districts']])
        rows = [{'slug':row[0], 'name_en':row[1], 'name_zh':row[2], 'icon':row[3], 'parent_slug':None} for row in CATALOG['main']] + CATALOG['categories']
        if request.query_params.get('main'): rows = [row for row in rows if row['parent_slug'] is None]
        if request.query_params.get('parent'): rows = [row for row in rows if row['parent_slug'] == request.query_params['parent']]
        return Response(rows)
