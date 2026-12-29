import mimetypes

from django.http import FileResponse, Http404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from toolkit.models import CreativeMediaAsset, CreativeDocumentAsset
from toolkit.services.creative_image_editing import (
    CreativeImageEditError,
    edit_creative_image,
)


def _serialize_asset(asset, request):
    file_url = request.build_absolute_uri(
        f"/api/tools/creative-media/{asset.pk}/file/"
    )

    return {
        "id": str(asset.pk),
        "media_type": asset.media_type,
        "file_url": file_url,
        "prompt": asset.prompt,
        "provider": asset.provider,
        "model": asset.model,
        "mime_type": asset.mime_type,
        "file_size": asset.file_size,
        "width": asset.width,
        "height": asset.height,
        "duration": asset.duration,
        "created_at": asset.created_at.isoformat(),
    }


class CreativeMediaListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = CreativeMediaAsset.objects.filter(
            user=request.user,
        )

        media_type = request.query_params.get("type")
        if media_type:
            if media_type not in {
                CreativeMediaAsset.MediaType.IMAGE,
                CreativeMediaAsset.MediaType.VIDEO,
            }:
                return Response(
                    {"detail": "Invalid media type."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(media_type=media_type)

        try:
            limit = int(request.query_params.get("limit", 100))
        except (TypeError, ValueError):
            return Response(
                {"detail": "Invalid limit."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        limit = max(1, min(limit, 200))
        items = [
            _serialize_asset(asset, request)
            for asset in queryset[:limit]
        ]

        return Response({
            "count": len(items),
            "results": items,
        })


class CreativeMediaFileAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, asset_id):
        try:
            asset = CreativeMediaAsset.objects.get(
                pk=asset_id,
                user=request.user,
            )
        except (
            CreativeMediaAsset.DoesNotExist,
            ValueError,
            TypeError,
        ) as exc:
            raise Http404 from exc

        if not asset.file:
            raise Http404

        try:
            file_handle = asset.file.open("rb")
        except (OSError, ValueError) as exc:
            raise Http404 from exc

        response = FileResponse(
            file_handle,
            content_type=asset.mime_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        response["Content-Disposition"] = (
            f'inline; filename="{asset.pk}.jpg"'
            if asset.media_type == "image"
            else f'attachment; filename="{asset.pk}.mp4"'
        )
        return response


class CreativeMediaDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, asset_id):
        try:
            asset = CreativeMediaAsset.objects.get(
                pk=asset_id,
                user=request.user,
            )
        except (
            CreativeMediaAsset.DoesNotExist,
            ValueError,
            TypeError,
        ) as exc:
            raise Http404 from exc

        asset.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class CreativeMediaEditAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        try:
            result = edit_creative_image(
                user=request.user,
                upload=request.FILES.get("image"),
                prompt=request.data.get("prompt"),
            )
        except CreativeImageEditError as exc:
            return Response(
                {"detail": str(exc)},
                status=exc.status_code,
            )

        return Response({
            "status": "success",
            "original": _serialize_asset(result["original"], request),
            "edited": _serialize_asset(result["edited"], request),
            "usage": result["usage"],
        }, status=status.HTTP_200_OK)


class CreativeDocumentFileAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, asset_id):
        try:
            asset = CreativeDocumentAsset.objects.get(
                pk=asset_id,
                user=request.user,
            )
        except (
            CreativeDocumentAsset.DoesNotExist,
            ValueError,
            TypeError,
        ) as exc:
            raise Http404 from exc

        if not asset.file:
            raise Http404

        try:
            file_handle = asset.file.open("rb")
        except (OSError, ValueError) as exc:
            raise Http404 from exc

        extension = asset.document_type.lower()
        filename = f"{asset.title}.{extension}"

        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=filename,
            content_type=asset.mime_type or "application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
