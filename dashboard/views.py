"""Views Dashboard Overview, API tren sentimen, dan pencarian global KataWarga."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from accounts.decorators import _get_acting_role
from dashboard.services.metrics import (
    DEFAULT_CHART_RANGE,
    VALID_CHART_RANGES,
    build_sentiment_chart_data,
    data_tren_periode,
    ringkasan_dashboard,
)
from dashboard.services.search import cari_global


@login_required
def overview_view(request):
    """Dashboard Overview untuk semua pengguna yang sudah login."""
    return render(
        request,
        'dashboard/overview.html',
        {'metrics': ringkasan_dashboard()},
    )


@login_required
@require_GET
def sentiment_trend_api_view(request):
    """Kembalikan data grafik tren sentimen dan User Story sesuai rentang periode."""
    raw_range = request.GET.get("range")
    if raw_range is None or raw_range.strip() == "":
        range_key = DEFAULT_CHART_RANGE
    else:
        range_key = raw_range.strip().upper()

    if range_key not in VALID_CHART_RANGES:
        response = JsonResponse(
            {
                "error": (
                    "Parameter range tidak valid. "
                    "Gunakan salah satu dari: 7D, 1M, 6M, 1Y."
                )
            },
            status=400,
        )
        response["Cache-Control"] = "private, no-store"
        return response

    response = JsonResponse(
        build_sentiment_chart_data(data_tren_periode(range_key))
    )
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def search_view(request):
    """Pencarian global dengan cakupan hasil sesuai peran efektif."""
    query = request.GET.get('q', '').strip()
    role = _get_acting_role(request)
    groups, total = cari_global(query, role)

    return render(
        request,
        'dashboard/search.html',
        {
            'query': query,
            'groups': groups,
            'total': total,
            'searched': len(query) >= 2,
        },
    )
