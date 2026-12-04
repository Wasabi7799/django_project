from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, F
from django.utils import timezone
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
from .models import Listing, Favorite, Message, Notification, Report, BrowsingHistory, Feedback, UserProfile
from .serializers import CATALOG, FeedbackSerializer, ListingSerializer, user_data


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
                value = serializers.IntegerField(min_value=0, max_value=9999999).run_validation(value)
                qs = qs.filter(**{lookup: value})
        ordering = p.get('ordering', '-created_at')
        return qs.order_by(ordering if ordering in {'price', '-price', 'created_at', '-created_at', 'views', '-views'} else '-created_at', '-id')

    def own(self, obj):
        if obj.seller_id != self.request.user.pk: raise PermissionDenied('You can only change your own listings.')

    def perform_create(self, serializer): serializer.save(seller=self.request.user)
    def perform_update(self, serializer):
        self.own(serializer.instance)
        serializer.save()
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
