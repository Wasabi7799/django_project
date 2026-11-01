"""Adopt the verified normalized schema using metadata changes only.

This migration performs no table creation, alteration, data rewrite or deletion.
It refuses prototype databases instead of attempting an automatic conversion.
"""
from django.db import migrations, models


def verify_existing_schema(apps, editor):
    expected = {
        'marketplace_category': {'id', 'slug', 'name_en', 'name_zh', 'icon', 'sort_order', 'parent_id'},
        'marketplace_district': {'id', 'name_zh', 'name_en', 'sort_order'},
        'marketplace_listing': {'id', 'seller_id', 'category_id', 'subcategory_id', 'district_id',
                                'title', 'description', 'price', 'negotiable', 'status', 'contact_method',
                                'show_email', 'cover_image', 'image_url', 'views', 'created_at', 'updated_at'},
    }
    connection = editor.connection
    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor))
        for table, names in expected.items():
            if table not in tables:
                raise RuntimeError('Schema adoption stopped: missing table ' + table)
            columns = {c.name for c in connection.introspection.get_table_description(cursor, table)}
            if not names <= columns:
                raise RuntimeError('Schema adoption stopped: missing columns in ' + table + ': ' + ', '.join(sorted(names-columns)))
        constraints = connection.introspection.get_constraints(cursor, 'marketplace_listing')
        for column, target in [('category_id','marketplace_category'), ('subcategory_id','marketplace_category'), ('district_id','marketplace_district')]:
            if not any(c['columns'] == [column] and c.get('foreign_key') == (target, 'id') for c in constraints.values()):
                raise RuntimeError('Schema adoption stopped: unexpected foreign key ' + column)


STATE = [
    migrations.CreateModel(name='Category', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('slug', models.SlugField(max_length=100)), ('name_en', models.CharField(max_length=120)),
        ('name_zh', models.CharField(max_length=120)), ('icon', models.CharField(max_length=16, blank=True)),
        ('sort_order', models.IntegerField(default=0)),
        ('parent', models.ForeignKey('marketplace.category', null=True, blank=True, on_delete=models.CASCADE)),
    ], options={'unique_together': {('parent', 'slug')}}),
    migrations.CreateModel(name='District', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('name_zh', models.CharField(max_length=60, unique=True)),
        ('name_en', models.CharField(max_length=60)), ('sort_order', models.IntegerField(default=0)),
    ]),
    migrations.RemoveIndex('listing', 'marketplace_categor_954b8e_idx'),
    migrations.AddField('listing', 'image_url', models.URLField(max_length=500, default='', blank=True)),
    migrations.AlterField('listing', 'price', models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)),
    migrations.RemoveField('listing', 'sub'),
    migrations.AddField('listing', 'subcategory', models.ForeignKey('marketplace.category', on_delete=models.PROTECT, related_name='subcategory_listings')),
    migrations.AlterField('listing', 'category', models.ForeignKey('marketplace.category', on_delete=models.PROTECT, related_name='listings')),
    migrations.AlterField('listing', 'district', models.ForeignKey('marketplace.district', on_delete=models.PROTECT)),
    migrations.AddIndex('listing', models.Index(fields=['category', 'subcategory', 'status'], name='marketplace_categor_1dffc7_idx')),
]


class Migration(migrations.Migration):
    dependencies = [('marketplace', '0002_userprofile_created_at')]
    operations = [migrations.SeparateDatabaseAndState(
        database_operations=[migrations.RunPython(verify_existing_schema, migrations.RunPython.noop)],
        state_operations=STATE,
    )]
