from rest_framework import serializers

from .models import Machine, Manual, Query


class MachineSerializer(serializers.ModelSerializer):
    manual_count = serializers.SerializerMethodField()

    class Meta:
        model = Machine
        fields = ["id", "machine_id", "model", "name", "manual_count"]

    def get_manual_count(self, obj):
        return obj.manuals.filter(is_current=True).count()


class ManualSerializer(serializers.ModelSerializer):
    machine_id = serializers.CharField(source="machine.machine_id")
    model = serializers.CharField(source="machine.model")
    url = serializers.SerializerMethodField()
    uploaded_by = serializers.CharField(source="uploaded_by.username", default="")

    class Meta:
        model = Manual
        fields = ["id", "machine_id", "model", "document_id", "revision", "title", "page_count",
                  "is_current", "uploaded_by", "uploaded_at", "url"]

    def get_url(self, obj):
        return f"/manuals/{obj.id}/pdf/"


class ManualUploadSerializer(serializers.Serializer):
    machine_id = serializers.CharField(max_length=40)
    document_id = serializers.CharField(max_length=60)
    revision = serializers.CharField(max_length=20)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    file = serializers.FileField()


class AskSerializer(serializers.Serializer):
    machine_id = serializers.CharField(max_length=40)
    question = serializers.CharField(min_length=3, max_length=1000)


class QuerySerializer(serializers.ModelSerializer):
    machine = MachineSerializer(read_only=True)
    user = serializers.CharField(source="user.username")

    class Meta:
        model = Query
        fields = ["id", "user", "machine", "question", "answer", "status", "sources", "considered",
                  "engine", "latency_ms", "created_at"]
