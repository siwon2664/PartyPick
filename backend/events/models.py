import uuid

from django.db import models


class UserEvent(models.Model):
    """README 3.3 계약 ① user-events. DB에 먼저 남기고 Kafka로 보낸다 (보내기에 실패해도 여기에는 남음)."""
    event_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_id = models.CharField(max_length=36, db_index=True)
    type = models.CharField(max_length=20)
    run_id = models.CharField(max_length=36)
    app_id = models.IntegerField()
    created_at = models.DateTimeField()
    sent = models.BooleanField(default=False)    # Kafka가 받았다고 답했는지

    def message(self):
        return {"event_id": str(self.event_id), "session_id": self.session_id, "type": self.type,
                "run_id": self.run_id, "app_id": self.app_id,
                "created_at": self.created_at.strftime("%Y-%m-%dT%H:%M:%SZ")}
