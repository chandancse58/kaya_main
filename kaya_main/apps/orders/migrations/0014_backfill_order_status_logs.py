from django.db import migrations


def backfill_status_logs(apps, schema_editor):
    Order = apps.get_model("orders", "Order")
    OrderStatusLog = apps.get_model("orders", "OrderStatusLog")
    for order in Order.objects.exclude(
        order_status="PENDING", payment_status="UNPAID", billing_address=""
    ):
        if not OrderStatusLog.objects.filter(order=order).exists():
            OrderStatusLog.objects.create(
                order=order,
                status=order.order_status,
                note="Initial status recorded",
                created_at=order.updated_at or order.created_at,
            )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0013_orderstatuslog"),
    ]

    operations = [
        migrations.RunPython(backfill_status_logs, noop_reverse),
    ]
