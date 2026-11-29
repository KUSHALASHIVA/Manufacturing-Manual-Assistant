from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status as http
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Machine, Manual, Query
from .permissions import role_required
from .serializers import (AskSerializer, MachineSerializer, ManualSerializer, ManualUploadSerializer,
                          QuerySerializer)

Admin = role_required("admin")
Engineer = role_required("engineer")
Supervisor = role_required("supervisor")


@login_required
@ensure_csrf_cookie
def index(request):
    return render(request, "assistant/app.html", {"role": request.user.role})


@login_required
def manual_pdf(request, pk):
    manual = get_object_or_404(Manual, pk=pk)
    try:
        resp = FileResponse(manual.file.open("rb"), content_type="application/pdf")
    except FileNotFoundError:
        raise Http404
    resp["Content-Disposition"] = f'inline; filename="{manual.document_id}_rev{manual.revision}.pdf"'
    return resp


class MeView(APIView):
    def get(self, request):
        u = request.user
        return Response({"username": u.username, "role": u.role})


class MachineListCreate(APIView):
    def get_permissions(self):
        return [Admin()] if self.request.method == "POST" else super().get_permissions()

    def get(self, request):
        return Response(MachineSerializer(Machine.objects.all(), many=True).data)

    def post(self, request):
        s = MachineSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=http.HTTP_201_CREATED)


class ManualListCreate(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        return [Admin()] if self.request.method == "POST" else super().get_permissions()

    def get(self, request):
        qs = Manual.objects.select_related("machine", "uploaded_by")
        return Response(ManualSerializer(qs, many=True).data)

    def post(self, request):
        s = ManualUploadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        machine = Machine.objects.filter(machine_id=d["machine_id"]).first()
        if not machine:
            return Response({"detail": "Unknown machine. Register it first."}, status=http.HTTP_400_BAD_REQUEST)
        try:
            manual = services.ingest_manual(machine, d["document_id"].strip(), d["revision"].strip(),
                                            d.get("title", ""), d["file"], request.user)
        except services.UploadError as e:
            return Response({"detail": str(e)}, status=http.HTTP_400_BAD_REQUEST)
        return Response(ManualSerializer(manual).data, status=http.HTTP_201_CREATED)


class AskView(APIView):
    permission_classes = [Engineer]

    def post(self, request):
        s = AskSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        machine = Machine.objects.filter(machine_id=s.validated_data["machine_id"]).first()
        if not machine:
            return Response({"detail": "Unknown machine."}, status=http.HTTP_400_BAD_REQUEST)
        q = services.answer_question(request.user, machine, s.validated_data["question"].strip())
        return Response(QuerySerializer(q).data, status=http.HTTP_201_CREATED)


class HistoryView(APIView):
    permission_classes = [Engineer]

    def get(self, request):
        qs = Query.objects.filter(user=request.user).select_related("machine", "user")  # own history only
        if request.GET.get("machine"):
            qs = qs.filter(machine__machine_id=request.GET["machine"])
        return Response(QuerySerializer(qs[:200], many=True).data)


class LogView(APIView):
    """Read-only supervisor view of every question, with unanswered ones easy to isolate."""
    permission_classes = [Supervisor]

    def get(self, request):
        base = Query.objects.select_related("machine", "user")
        qs = base
        if request.GET.get("status") in (Query.ANSWERED, Query.INSUFFICIENT):
            qs = qs.filter(status=request.GET["status"])
        if request.GET.get("machine"):
            qs = qs.filter(machine__machine_id=request.GET["machine"])
        if request.GET.get("q"):
            qs = qs.filter(Q(question__icontains=request.GET["q"]) | Q(user__username__icontains=request.GET["q"]))
        by_machine = base.values("machine__model").annotate(
            total=Count("id"), unanswered=Count("id", filter=Q(status=Query.INSUFFICIENT)))
        stats = {"total": base.count(), "answered": base.filter(status=Query.ANSWERED).count(),
                 "insufficient": base.filter(status=Query.INSUFFICIENT).count(), "by_machine": list(by_machine)}
        return Response({"stats": stats, "results": QuerySerializer(qs[:300], many=True).data})
