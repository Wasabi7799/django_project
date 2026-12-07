import io
import json
import re
import uuid
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from rest_framework import serializers

from .models import Category, District, Feedback, Listing, PageFeedback, UIEvent, UserProfile

CATALOG = json.loads(Path(__file__).with_name('catalog.json').read_text(encoding='utf-8'))
User = get_user_model()

UI_EVENT_TYPES = {
    'page_view', 'page_duration', 'nav_click', 'button_click', 'search',
    'filter_change', 'favorite', 'message', 'report', 'page_feedback',
    'login', 'register', 'post_listing', 'form_submit',
}


def user_data(user):
    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={'display_name': user.first_name or user.username})
    return {'id': user.pk, 'email': user.email, 'display_name': profile.display_name,
            'email_notifications': profile.email_notifications, 'member_since': user.date_joined.year}


class FeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = ['id', 'name', 'student_id', 'group_number', 'feedback_type',
                  'rating', 'content', 'status', 'created_at']
        read_only_fields = ['id', 'status', 'created_at']


class PageFeedbackSerializer(serializers.ModelSerializer):
    session_id = serializers.CharField(max_length=64, required=False, allow_blank=True, write_only=True)
    page_id = serializers.CharField(max_length=100, allow_blank=False)
    comment = serializers.CharField(max_length=2000, allow_blank=False, trim_whitespace=True)
    group_number = serializers.IntegerField(min_value=1, max_value=99, required=False, allow_null=True)

    class Meta:
        model = PageFeedback
        fields = ['id', 'page_id', 'rating', 'comment', 'name', 'group_number',
                  'session_id', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_page_id(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Page id is required.')
        return value[:100]

    def validate_comment(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Comment is required.')
        return value


class UIEventSerializer(serializers.ModelSerializer):
    event_id = serializers.UUIDField()
    session_id = serializers.CharField(max_length=64, allow_blank=False)
    event_type = serializers.CharField(max_length=32)
    page_id = serializers.CharField(max_length=64, allow_blank=False)
    data = serializers.JSONField(required=False)

    class Meta:
        model = UIEvent
        fields = ['event_id', 'session_id', 'seq', 'event_type', 'page_id',
                  'target_id', 'occurred_at', 'ui_version', 'test_phase', 'data']

    def validate_event_type(self, value):
        if value not in UI_EVENT_TYPES:
            raise serializers.ValidationError(f'Unknown event type: {value}')
        return value

    def validate_data(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('Data must be a JSON object.')
        return value


class ListingSerializer(serializers.ModelSerializer):
    category = serializers.CharField(max_length=100)
    sub = serializers.CharField(source='subcategory', max_length=100)
    district = serializers.CharField(max_length=60)
    id = serializers.CharField(read_only=True)
    seller = serializers.SerializerMethodField()
    created = serializers.DateTimeField(source='created_at', format='%Y-%m-%d', read_only=True)
    is_favorited = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = ['id', 'seller', 'category', 'sub', 'title', 'description', 'price', 'negotiable',
                  'district', 'status', 'contact_method', 'show_email', 'cover_image', 'views',
                  'created', 'updated_at', 'is_favorited']
        read_only_fields = ['seller', 'views', 'updated_at']

    def get_seller(self, obj):
        return {'id': obj.seller_id, 'display_name': user_data(obj.seller)['display_name']}

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data.update(category=instance.category.slug, sub=instance.subcategory.slug,
                    district=instance.district.name_zh, price=int(instance.price) if instance.price is not None else None)
        if instance.cover_image and not instance.cover_image.storage.exists(instance.cover_image.name):
            data['cover_image'] = instance.image_url or None
        elif not data.get('cover_image'):
            data['cover_image'] = instance.image_url or None
        return data

    def get_is_favorited(self, obj):
        user = self.context['request'].user
        return user.is_authenticated and obj.favorites.filter(user=user).exists()

    def validate_title(self, value):
        value = value.strip()
        if not 4 <= len(value) <= 80:
            raise serializers.ValidationError('Title must be 4–80 characters.')
        return value

    def validate_description(self, value):
        value = value.strip()
        if not 2 <= len(value) <= 400:
            raise serializers.ValidationError('Description must be 2–400 characters.')
        return value

    def validate_cover_image(self, value):
        if not value:
            return value
        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError('Image exceeds 5MB.')
        try:
            from PIL import Image, ImageOps
            with Image.open(value) as source:
                if source.format not in {'JPEG', 'PNG', 'WEBP'}:
                    raise ValueError('Unsupported format')
                image = ImageOps.exif_transpose(source).convert('RGB')
                image.thumbnail((1600, 1600))
                output = io.BytesIO()
                image.save(output, 'JPEG', quality=85)
                return ContentFile(output.getvalue(), name=f'{uuid.uuid4().hex}.jpg')
        except Exception:
            raise serializers.ValidationError('Invalid image.')

    def validate(self, attrs):
        def current(key, default=None):
            return attrs.get(key, getattr(self.instance, key, default))
        if current('status', 'active') not in {'active', 'draft'}:
            raise serializers.ValidationError({'status': 'Use the mark_sold action to mark sold.'})
        category = current('category')
        sub = current('subcategory')
        district = current('district')
        category_slug = category.slug if isinstance(category, Category) else category
        sub_slug = sub.slug if isinstance(sub, Category) else sub
        try:
            attrs['category'] = Category.objects.get(parent__isnull=True, slug=category_slug)
            attrs['subcategory'] = Category.objects.get(parent=attrs['category'], slug=sub_slug)
        except (Category.DoesNotExist, Category.MultipleObjectsReturned):
            raise serializers.ValidationError({'sub': 'Unknown category/subcategory pair.'})
        try:
            attrs['district'] = district if isinstance(district, District) else District.objects.get(name_zh=district)
        except District.DoesNotExist:
            raise serializers.ValidationError({'district': 'Unknown district.'})
        if current('contact_method', 'message') not in {'message', 'email'}:
            raise serializers.ValidationError({'contact_method': 'Unknown contact method.'})
        if current('price') is not None and current('price') > 9999999:
            raise serializers.ValidationError({'price': 'Price exceeds maximum.'})
        if current('negotiable', False):
            attrs['price'] = None
        return attrs
