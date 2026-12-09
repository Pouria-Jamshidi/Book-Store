from django.db import models



# ==================================================== CHOICE FIELDS ====================================================
class StatusChoices(models.TextChoices):
    PENDING = ("pending", "در حال انجام")
    PAID = ("paid", "پرداخت شده")
    REFUNDED = ("refunded", "بازگشت وجه")
    CANCELED = ("canceled", "لغو شده")


# ======================================================== Models ========================================================

class Order(models.Model):
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='orders', verbose_name= 'کاربر')
    status = models.CharField(max_length=8, choices=StatusChoices.choices, default=StatusChoices.PENDING, verbose_name= 'وضعیت فاکتور')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name= 'تاریخ ساخته شدن')
    updated_at = models.DateTimeField(auto_now=True, verbose_name= 'تاریخ تغییر داده شدن')
    total = models.DecimalField(max_digits=10, decimal_places=0, verbose_name= 'کل مبلغ فاکتور')

    class Meta:
        verbose_name = 'فاکتور'
        verbose_name_plural = 'فاکتور'

    def __str__(self):
        return f'{self.id} - {self.user} - {self.total} - {self.status}'

class OrderItems(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name= 'items', verbose_name= 'فاکتور')
    book = models.ForeignKey('core.Book', on_delete=models.CASCADE, verbose_name= 'کتاب')
    price = models.DecimalField(max_digits=10, decimal_places=0, verbose_name= 'مبلغ')
    quantity = models.PositiveIntegerField(default=1, verbose_name= "تعداد")

    class Meta:
        verbose_name = 'ایتم های فاکتور'
        verbose_name_plural = 'ایتم های فاکتور'
        unique_together = ('order', 'book')

    def __str__(self):
        return f'Order id: {self.order.id} - User: {self.order.user} - {self.book.title} - Price: {self.price}'



# ================================================= Zarinpal Payment =================================================
class PaymentStatus(models.TextChoices):
    PENDING = ("pending", "در حال انجام")
    PAID = ("paid", "پرداخت شده")
    FAILED = ("failed", "ناموفق")


class Payment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payments', verbose_name='فاکتور')
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='payments', verbose_name='کاربر')
    authority = models.CharField(max_length=64, db_index=True, verbose_name='کد پیگیری زرین‌پال')
    # Matches Order.total's precision exactly — this is the exact amount sent to the gateway for THIS attempt,
    # not necessarily order.total (it may be order.total minus wallet credit used).
    gateway_amount = models.DecimalField(max_digits=10, decimal_places=0, verbose_name='مبلغ ارسالی به درگاه')
    use_credit = models.BooleanField(default=False, verbose_name='استفاده از کیف پول')
    status = models.CharField(max_length=8, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, verbose_name='وضعیت پرداخت')
    ref_id = models.CharField(max_length=64, blank=True, null=True, verbose_name='کد رهگیری')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='تاریخ ساخته شدن')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='تاریخ تغییر داده شدن')

    class Meta:
        verbose_name = 'پرداخت'
        verbose_name_plural = 'پرداخت‌ها'

    def __str__(self):
        return f'{self.order_id} - {self.user} - {self.gateway_amount} - {self.status}'