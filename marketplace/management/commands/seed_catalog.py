"""Add missing reference options only; never overwrite existing rows or create listings."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from marketplace.models import Category, District
from marketplace.serializers import CATALOG


def missing_options():
    parents = set(Category.objects.filter(parent__isnull=True).values_list('slug', flat=True))
    children = set(Category.objects.filter(parent__isnull=False).values_list('parent__slug', 'slug'))
    districts = set(District.objects.values_list('name_zh', flat=True))
    return {
        'main': sum(row[0] not in parents for row in CATALOG['main']),
        'subcategories': sum((row['parent_slug'], row['slug']) not in children for row in CATALOG['categories']),
        'districts': sum(name not in districts for name in CATALOG['districts']),
    }


@transaction.atomic
def seed():
    parents = {}
    for i, (slug, en, zh, icon) in enumerate(CATALOG['main']):
        parents[slug], _ = Category.objects.get_or_create(parent=None, slug=slug,
            defaults={'name_en':en, 'name_zh':zh, 'icon':icon, 'sort_order':i})
    existing = set(Category.objects.filter(parent__isnull=False).values_list('parent_id', 'slug'))
    Category.objects.bulk_create([
        Category(parent=parents[row['parent_slug']], slug=row['slug'],
                 **{key:row[key] for key in ['name_en', 'name_zh', 'icon', 'sort_order']})
        for row in CATALOG['categories']
        if (parents[row['parent_slug']].pk, row['slug']) not in existing
    ], ignore_conflicts=True)
    existing_districts = set(District.objects.values_list('name_zh', flat=True))
    District.objects.bulk_create([
        District(name_zh=name, name_en=name, sort_order=i)
        for i, name in enumerate(CATALOG['districts']) if name not in existing_districts
    ], ignore_conflicts=True)


class Command(BaseCommand):
    help = 'Preview missing catalog options; use --apply to add missing reference data only.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        try:
            before = missing_options()
            if options['apply']:
                seed()
            after = missing_options() if options['apply'] else before
        except Category.MultipleObjectsReturned:
            raise CommandError('Duplicate main category slugs; manual review required.') from None
        self.stdout.write(json.dumps({'applied': options['apply'], 'missing_before': before, 'missing_after': after}))
