from django.db import models
from accounts.models import Customer
from products.models import Product


class WishlistItem(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="wishlist_items",
        null=True,
        blank=True,
    )
    session_key = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="wishlisted_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "wishlist_items"
        managed = False
        ordering = ["-created_at"]

    def __str__(self):
        owner = self.customer.username if self.customer else self.session_key
        return f"{owner} - {self.product.name}"
