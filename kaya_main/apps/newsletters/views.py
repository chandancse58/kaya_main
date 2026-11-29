from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .forms import NewsletterForm
from .models import Newsletter, NewsletterSubscriber


@staff_member_required
def newsletter_list(request):
    newsletters = Newsletter.objects.all()
    return render(request, 'newsletters/list.html', {'newsletters': newsletters})


def newsletter_detail(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    recent_newsletters = Newsletter.objects.filter(status='published').exclude(pk=pk).order_by('-datetime')[:3]
    return render(
        request,
        'newsletters/newsletter_detail.html',
        {'newsletter': newsletter, 'recent_newsletters': recent_newsletters},
    )


@staff_member_required
def newsletter_create(request):
    if request.method == 'POST':
        form = NewsletterForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, 'Newsletter created successfully!')
            return redirect('dashboard_newsletters')
    else:
        form = NewsletterForm()
    return render(request, 'newsletters/form.html', {'form': form, 'action': 'Create'})


@staff_member_required
def newsletter_update(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    if request.method == 'POST':
        form = NewsletterForm(request.POST, request.FILES, instance=newsletter)
        if form.is_valid():
            form.save()
            messages.success(request, 'Newsletter updated successfully!')
            return redirect('dashboard_newsletters')
    else:
        form = NewsletterForm(instance=newsletter)
    return render(request, 'newsletters/form.html', {'form': form, 'action': 'Update'})


@staff_member_required
def newsletter_delete(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    if request.method == 'POST':
        newsletter.delete()
        messages.success(request, 'Newsletter deleted successfully!')
        return redirect('dashboard_newsletters')
    return render(request, 'newsletters/confirm_delete.html', {'newsletter': newsletter})


@require_POST
def newsletter_subscribe(request):
    email = request.POST.get('email', '').strip().lower()
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    try:
        validate_email(email)
    except ValidationError:
        msg = 'Please enter a valid email address.'
        if is_ajax:
            return JsonResponse({'success': False, 'message': msg}, status=400)
        messages.error(request, msg)
        return redirect(request.META.get('HTTP_REFERER') or 'home')

    subscriber, created = NewsletterSubscriber.objects.get_or_create(
        email=email,
        defaults={'is_active': True},
    )
    if not created and not subscriber.is_active:
        subscriber.is_active = True
        subscriber.save(update_fields=['is_active'])
        created = True

    msg = (
        'Thank you for subscribing to Kaya Fashion!'
        if created
        else 'You are already subscribed to our newsletter.'
    )
    if is_ajax:
        return JsonResponse({'success': True, 'message': msg})
    messages.success(request, msg)
    return redirect(request.META.get('HTTP_REFERER') or 'home')
