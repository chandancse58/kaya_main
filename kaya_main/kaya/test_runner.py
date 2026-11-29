from django.apps import apps
from django.db import connections
from django.test.runner import DiscoverRunner


class ManagedModelsTestRunner(DiscoverRunner):
    """Create tables for unmanaged legacy models inside the isolated test DB."""

    def setup_databases(self, **kwargs):
        old_config = super().setup_databases(**kwargs)
        conn = connections["default"]
        existing_tables = set(conn.introspection.table_names())
        with conn.schema_editor() as editor:
            for model in apps.get_models():
                if model._meta.app_label == "products" and model.__name__ == "Customer":
                    continue
                if model._meta.db_table not in existing_tables:
                    editor.create_model(model)
                    existing_tables.add(model._meta.db_table)
        return old_config
