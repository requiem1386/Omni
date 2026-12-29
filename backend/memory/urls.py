
from django.urls import path

from .views import (
    MemoryListCreateView,
    MemoryDetailView,
)


app_name = "memory"

urlpatterns = [
    path(
        "",
        MemoryListCreateView.as_view(),
        name="memory-list-create",
    ),

    path(
        "<uuid:pk>/",
        MemoryDetailView.as_view(),
        name="memory-detail",
    ),
]
