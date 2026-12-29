from django.contrib import admin
from django.urls import path, include


urlpatterns = [
    path('api/projects/', include('projects.urls')),
    path("admin/", admin.site.urls),

    path("api/auth/", include("accounts.urls")),

    path("api/tasks/", include("tasks.urls")),

    path("api/memory/", include("memory.urls")),

    path("api/ai/", include("ai_engine.urls")),

    path("api/tools/", include("toolkit.urls")),

    path("api/workflows/", include("workflows.urls")),
    path("api/gmail/", include("gmail_integration.urls")),
    path("api/sandbox/", include("sandbox.urls")),
]

