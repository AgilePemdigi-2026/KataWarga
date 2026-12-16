from django.urls import path

from . import views

app_name = 'dashboard'

urlpatterns = [
    # UI guideline menempatkan Dashboard Overview di root aplikasi.
    path('', views.overview_view, name='overview'),
    # Alias eksplisit agar /dashboard/ juga dapat dibuka.
    path('dashboard/', views.overview_view, name='dashboard'),
    path(
        'dashboard/api/sentiment-trend/',
        views.sentiment_trend_api_view,
        name='sentiment_trend_api',
    ),
    path('pencarian/', views.search_view, name='search'),
]
