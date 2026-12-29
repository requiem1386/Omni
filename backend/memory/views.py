
from django.db.models import Q
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import Memory
from .serializers import MemorySerializer


class MemoryListCreateView(generics.ListCreateAPIView):
    """
    List the authenticated user's memories or create a new memory.
    """

    serializer_class = MemorySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Memory.objects.filter(
            user=self.request.user
        ).order_by("-importance", "-created_at")

        query = self.request.query_params.get("q", "").strip()

        if query:
            words = query.split()
            search_filter = Q()

            for word in words:
                search_filter |= (
                    Q(title__icontains=word)
                    | Q(content__icontains=word)
                    | Q(category__icontains=word)
                )

            queryset = queryset.filter(search_filter)

        return queryset

    def perform_create(self, serializer):
        serializer.save(
            user=self.request.user,
            source=Memory.Source.USER,
        )


class MemoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update or delete one memory owned by the authenticated user.
    """

    serializer_class = MemorySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Memory.objects.filter(
            user=self.request.user
        )
