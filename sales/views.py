
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.db import transaction
from django.db.models import Value, F, Sum, ExpressionWrapper, DecimalField
from django.db.models.functions import Greatest
from django.urls import reverse
from core.models import Book, Wishlist
from sales.models import Order,OrderItems,StatusChoices, Payment, PaymentStatus
from sales.services import update_cart_cache
from sales.forms import Increase_user_credit, PaymentForm
from utility.zarinpal import send_request, verify

User = get_user_model()
class Add_to_cart_View(LoginRequiredMixin, View):
    """
    CBV: Adds books to the shopping cart\n
    - user has to be logged in
    - Checks to see if we already have it in shopping cart or have bought it before
    - Recalculate total of the order after each addition
    - updates the number of items in shopping cart (session value) after each addition
    """
    @transaction.atomic
    def post(self, request,book_id):
        book = get_object_or_404(Book,pk=book_id)
        next_url = request.GET.get('next') or 'book_detail' # So we can go back to the previous page

        # ================================== Checking to see if we already ordered this book before ====================================
        already_purchased = OrderItems.objects.filter(
            order__user=request.user,
            order__status=StatusChoices.PAID,
            book=book
        ).exists()

        if already_purchased:
            messages.info(request, 'شما قبلاً این کتاب را خریداری کرده‌اید.')
            return redirect(next_url,pk=book_id)
        # ==============================================================================================================================

        order, orderCreated = Order.objects.get_or_create(
            user=request.user,
            status= StatusChoices.PENDING,
            defaults={'total':0}
        )

        item,itemCreated = OrderItems.objects.get_or_create(
            order = order,
            book = book,
            defaults={'price':book.price ,'quantity':1}
        )

        if not itemCreated:
            messages.warning(request, 'این کتاب قبلا به سبد خرید شما اضافه شده')

        # ================================================= re-calculating the total =================================================
        # order.total = sum(item.price*item.quantity for item in order.items.all())
        order.total = OrderItems.objects.filter(order=order).aggregate(total=Sum(ExpressionWrapper(F('price') * F('quantity'), output_field=DecimalField(max_digits=10, decimal_places=0))))['total'] or 0
        order.save()
        # ============================================================================================================================
        # ========================================== updating the number of items in cart ============================================
        update_cart_cache(request)
        # ============================================================================================================================

        return redirect(next_url,pk=book_id)

class Remove_from_cart_View(LoginRequiredMixin, View):
    """
    CBV: Removes a book from the shopping cart\n
    - user has to be logged in
    - Checks to see if we have a shopping cart, and if we do, does it exist in it?
    - Recalculate total of the order after each removing
    - updates the number of items in shopping cart (session value) after each removing
    """

    @transaction.atomic
    def post(self, request, book_id):
        book = get_object_or_404(Book, pk=book_id)
        next_url = request.GET.get('next') or 'book_detail'

        # ============================== Check existing validation before deleting =================================================
        order = Order.objects.filter(
            user=request.user,
            status=StatusChoices.PENDING
        ).first()

        if not order:
            messages.warning(request, 'سبد خرید شما خالی است.')
            return redirect(next_url, pk=book_id)

        item = OrderItems.objects.filter(
            order=order,
            book=book
        ).first()

        if not item:
            messages.warning(request, 'این کتاب در سبد خرید شما وجود ندارد.')
            return redirect(next_url, pk=book_id)
        # ===========================================================================================================================

        item.delete()

        # ================================================= re-calculating the total =================================================
        # order.total = sum(item.price * item.quantity for item in order.items.all())
        order.total = OrderItems.objects.filter(order=order).aggregate(total = Sum(ExpressionWrapper(F('price')*F('quantity'),output_field=DecimalField(max_digits=10, decimal_places=0))))['total'] or 0
        # ===========================================================================================================================

        # ======================= delete order if deleting it from cart empties the order else save it ===============================
        if order.total == 0:
            order.delete()
        else:
            order.save()
        messages.success(request, 'کتاب از سبد خرید حذف شد.')

        # ========================================== updating the number of items in cart ============================================
        update_cart_cache(request)
        # ============================================================================================================================
        return redirect(next_url, pk=book_id)


class Cart_View(LoginRequiredMixin, View):
    """
    CBV: Renders a page that shows our shopping cart\n
    - user has to be logged in
    """

    def get(self,request):
        order = Order.objects.filter(user=request.user,status=StatusChoices.PENDING).first()
        items = OrderItems.objects.filter(order=order).all()

        context = {'order':order,'items':items}

        return render(request,'sales/cart_view.html', context)

class Increase_credit(LoginRequiredMixin, UserPassesTestMixin, View):
    """
    CBV: Adds credit to the desired user\n
    - user performing the task has to be a superuser
    """
    def test_func(self):
        return self.request.user.is_superuser

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.warning(self.request, 'شما اجازه ورود به این صفحه را ندارید')
            # Redirect back to previous page safely
            return redirect(self.request.META.get('HTTP_REFERER', '/'))

        messages.warning(self.request, 'ابتدا وارد شوید')
        return redirect_to_login(
            self.request.get_full_path(),
            self.get_login_url(),
            self.get_redirect_field_name(),
        )

    def get(self,request):
        form = Increase_user_credit()
        return render(request,'sales/credit_increase.html',{'form':form})

    @transaction.atomic
    def post(self, request):
        form = Increase_user_credit(request.POST)

        if form.is_valid():

            user = form.cleaned_data.get('username')
            credit_to_add = form.cleaned_data.get('credit')


            User.objects.filter(pk=user.pk).update(credit=F('credit') + credit_to_add) # F reads from data base at the moment so no mistake will happen if 2 admin try to increase at the same time.(only works on querysets.)

            messages.success(request,'مبلغ {} به کیف پول کاربر {} اضافه شد'.format(credit_to_add, user.username))
            return redirect('credit_increase')

        return render(request, 'sales/credit_increase.html', {'form': form})

@login_required
def send_to_payment(request):
    if request.method == 'POST':
        return redirect('payment_view')

    return redirect('cart_view')


class Purchase(LoginRequiredMixin, View):

    def get(self, request):
        order = Order.objects.filter(user=request.user, status=StatusChoices.PENDING).first()
        if not order:
            messages.warning(request, "سفارش پیدا نشد.")
            return redirect('cart_view')

        form = PaymentForm()
        remain = max(order.total - request.user.credit, 0)
        context = {'order': order, 'form': form, 'remain': remain}
        return render(request, 'sales/payment.html', context)

    def post(self, request):
        form = PaymentForm(request.POST)

        # --- Step 1: short, locked transaction just to decide what to do ---
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(
                user=request.user, status=StatusChoices.PENDING
            ).first()

            if not order:
                messages.warning(request, "سفارش پیدا نشد.")
                return redirect('cart_view')

            user = User.objects.select_for_update().get(pk=request.user.pk)
            remain = max(order.total - user.credit, 0)

            if not form.is_valid():
                context = {'order': order, 'form': form, 'remain': remain}
                return render(request, 'sales/payment.html', context)

            use_credit = form.cleaned_data.get('use_credit')

            # ============================ wallet fully covers the order ============================
            if use_credit and user.credit >= order.total:
                User.objects.filter(pk=user.pk).update(
                    credit=F('credit') - Value(order.total)
                )
                Order.objects.filter(pk=order.pk).update(status=StatusChoices.PAID)

                Wishlist.objects.filter(
                    user=request.user, book__in=order.items.values_list('book_id', flat=True)
                ).delete()
                update_cart_cache(request)
                messages.success(request, 'تراکنش شما با موفقیت انجام شد.')
                return redirect('home')

            # ============================ wallet covers part of the order or wallet is not used at all : need the gateway ============================
            gateway_amount = remain*10 if use_credit else order.total*10 # ZarinPal needs Rial and  we have Toman in our website.

            if gateway_amount <= 0:
                messages.error(request, "خطا در محاسبه مبلغ پرداخت.")
                context = {'order': order, 'form': form, 'remain': remain}
                return render(request, 'sales/payment.html', context)

            payment = Payment.objects.create(
                order=order,
                user=request.user,
                authority='',
                gateway_amount=gateway_amount,
                use_credit=bool(use_credit),
                status=PaymentStatus.PENDING,
            )

        # --- Step 2: talk to ZarinPal OUTSIDE the DB transaction/locks ---
        callback_url = request.build_absolute_uri(reverse('verify'))
        result = send_request(
            amount=gateway_amount,
            description=f"خرید سفارش #{order.pk}",
            callback_url=callback_url,
            phone=getattr(request.user, 'phone', '') or '',
        )

        if not result.get('status'):
            payment.status = PaymentStatus.FAILED
            payment.save(update_fields=['status', 'updated_at'])
            messages.error(request, "اتصال به درگاه پرداخت ناموفق بود. لطفاً دوباره تلاش کنید.")
            return redirect('payment_view')

        payment.authority = result['authority']
        payment.save(update_fields=['authority', 'updated_at'])

        return redirect(result['url'])


class VerifyPayment(LoginRequiredMixin, View):

    def get(self, request):
        authority = request.GET.get('Authority')
        zp_status = request.GET.get('Status')

        payment = Payment.objects.filter(authority=authority, user=request.user).first()
        if not payment:
            messages.error(request, "تراکنش نامعتبر است.")
            return redirect('home')

        if payment.status == PaymentStatus.PAID:
            messages.success(request, 'این تراکنش قبلاً با موفقیت ثبت شده است.')
            return redirect('home')

        if zp_status != 'OK':
            payment.status = PaymentStatus.FAILED
            payment.save(update_fields=['status', 'updated_at'])
            messages.warning(request, "پرداخت لغو شد.")
            return redirect('payment_view')

        result = verify(authority=payment.authority, amount=payment.gateway_amount)

        if not result.get('status'):
            payment.status = PaymentStatus.FAILED
            payment.save(update_fields=['status', 'updated_at'])
            messages.error(request, "تایید پرداخت ناموفق بود.")
            return redirect('payment_view')

        # --- Payment confirmed by ZarinPal: apply it atomically ---
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(pk=payment.order_id).first()
            user = User.objects.select_for_update().get(pk=payment.user_id)

            if order.status != StatusChoices.PENDING:
                messages.success(request, 'این تراکنش قبلاً با موفقیت ثبت شده است.')
                return redirect('home')

            if payment.use_credit:
                credit_used = order.total - payment.gateway_amount
                User.objects.filter(pk=user.pk).update(
                    credit=Greatest(F('credit') - Value(credit_used), Value(0))
                )

            Order.objects.filter(pk=order.pk).update(status=StatusChoices.PAID)
            payment.status = PaymentStatus.PAID
            payment.ref_id = result['ref_id']
            payment.save(update_fields=['status', 'ref_id', 'updated_at'])

            Wishlist.objects.filter(
                user=user, book__in=order.items.values_list('book_id', flat=True)
            ).delete()

        update_cart_cache(request)
        messages.success(request, 'تراکنش شما با موفقیت انجام شد.')
        return redirect('home')