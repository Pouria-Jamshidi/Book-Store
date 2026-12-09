from django.contrib import admin
from sales.models import Order, OrderItems, Payment


admin.site.register(Order)
admin.site.register(OrderItems)
admin.site.register(Payment)