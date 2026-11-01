"""Read-only model/schema audit. Never read account data or print connection strings."""
import json
from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction


def audit(connection):
    result = {'issues': [], 'external_relations': [], 'models_checked': 0, 'compatible_type_differences': []}
    models = {m._meta.db_table: m for m in apps.get_models(include_auto_created=True)
              if m._meta.managed and not m._meta.proxy}
    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor))
        for table, model in models.items():
            result['models_checked'] += 1
            if table not in tables:
                result['issues'].append({'table': table, 'issue': 'missing_table'})
                continue
            columns = {c.name: c for c in connection.introspection.get_table_description(cursor, table)}
            fields = {f.column: f for f in model._meta.local_fields}
            for name in columns.keys() - fields.keys():
                col = columns[name]
                result['issues'].append({'table': table, 'column': name, 'issue': 'extra_column',
                                         'nullable': col.null_ok, 'default': str(col.default) if col.default is not None else None})
            for name, field in fields.items():
                if name not in columns:
                    result['issues'].append({'table': table, 'column': name, 'issue': 'missing_column'})
                    continue
                col = columns[name]
                if bool(col.null_ok) != bool(field.null):
                    result['issues'].append({'table': table, 'column': name, 'issue': 'nullability',
                                             'database': col.null_ok, 'model': field.null})
            constraints = connection.introspection.get_constraints(cursor, table)
            for field in fields.values():
                if field.is_relation and field.db_constraint:
                    target = (field.remote_field.model._meta.db_table, field.target_field.column)
                    if not any(c.get('foreign_key') == target and c['columns'] == [field.column] for c in constraints.values()):
                        result['issues'].append({'table': table, 'column': field.column, 'issue': 'missing_foreign_key'})
            required_unique = [(field.column,) for field in fields.values() if field.unique]
            for group in model._meta.unique_together:
                required_unique.append(tuple(model._meta.get_field(name).column for name in group))
            for constraint in model._meta.constraints:
                if constraint.__class__.__name__ == 'UniqueConstraint' and constraint.fields and not constraint.condition:
                    required_unique.append(tuple(model._meta.get_field(name).column for name in constraint.fields))
            for group in required_unique:
                if not any((c.get('unique') or c.get('primary_key')) and tuple(c['columns']) == group for c in constraints.values()):
                    result['issues'].append({'table': table, 'columns': group, 'issue': 'missing_unique_constraint'})
            for name, constraint in constraints.items():
                fk = constraint.get('foreign_key')
                if fk:
                    cols = constraint['columns']
                    field = fields.get(cols[0]) if len(cols) == 1 else None
                    expected = (field.remote_field.model._meta.db_table, field.target_field.column) if field is not None and field.is_relation else None
                    if tuple(fk) != expected:
                        result['issues'].append({'table': table, 'column': cols, 'issue': 'foreign_key',
                                                 'database': fk, 'model': expected})
        for table in tables - models.keys():
            for constraint in connection.introspection.get_constraints(cursor, table).values():
                fk = constraint.get('foreign_key')
                if fk and fk[0] in models:
                    result['external_relations'].append({'table': table, 'columns': constraint['columns'], 'references': fk})
        if connection.vendor == 'postgresql':
            cursor.execute('''SELECT c.relname, a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod)
                              FROM pg_catalog.pg_attribute a JOIN pg_catalog.pg_class c ON a.attrelid=c.oid
                              JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
                              WHERE n.nspname=current_schema() AND a.attnum>0 AND NOT a.attisdropped''')
            for table, name, actual in cursor.fetchall():
                model = models.get(table)
                field = next((f for f in model._meta.local_fields if f.column == name), None) if model else None
                if field:
                    expected = field.db_type(connection)
                    normalized = lambda v: v.replace('varchar', 'character varying').replace(' ', '').lower()
                    if expected and normalized(actual) != normalized(expected):
                        item = {'table': table, 'column': name, 'issue': 'type', 'database': actual, 'model': expected}
                        if field.primary_key and actual == 'bigint' and expected == 'integer':
                            result['compatible_type_differences'].append(item)
                        else:
                            result['issues'].append(item)
    return result


class Command(BaseCommand):
    help = 'Audit model/schema differences without reading application records or changing the database.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='default')

    def handle(self, *args, **options):
        connection = connections[options['database']]
        try:
            with transaction.atomic(using=options['database']):
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute('SET TRANSACTION READ ONLY')
                result = audit(connection)
        except Exception as exc:
            # Database connection errors may include credentials in exception messages.
            raise CommandError('Audit failed: ' + type(exc).__name__) from None
        self.stdout.write(json.dumps(result, ensure_ascii=True, indent=2))
