import json
import uuid
from unittest.mock import patch

from django.test import Client, TestCase

from .models import UserEvent

RUN = str(uuid.uuid4())


class EventTest(TestCase):
    def setUp(self):
        self.c = Client(enforce_csrf_checks=True)
        self.c.get("/api/v1/account")

    def post(self, body):
        return self.c.post("/api/v1/events", json.dumps(body), content_type="application/json",
                           HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value)

    @patch("events.kafka.send", return_value=True)
    def test_pick_then_cancel_same_session_and_run(self, send):
        self.assertEqual(self.post({"type": "final_pick", "run_id": RUN, "app_id": 730}).status_code, 201)
        self.assertEqual(self.post({"type": "final_pick_cancel", "run_id": RUN, "app_id": 730}).status_code, 201)
        a, b = [c.args[0] for c in send.call_args_list]
        self.assertEqual((a["type"], b["type"]), ("final_pick", "final_pick_cancel"))
        self.assertEqual(a["session_id"], b["session_id"])               # 같은 세션
        self.assertEqual((a["run_id"], a["app_id"]), (RUN, 730))
        self.assertRegex(a["created_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")   # UTC
        self.assertEqual(set(a), {"event_id", "session_id", "type", "run_id", "app_id", "created_at"})
        self.assertTrue(all(e.sent for e in UserEvent.objects.all()))

    @patch("events.kafka.send", return_value=False)
    def test_kafka_down_still_ok_and_kept(self, send):
        r = self.post({"type": "final_pick", "run_id": RUN, "app_id": 730})
        self.assertEqual((r.status_code, r.json()["sent"]), (201, False))
        self.assertEqual(UserEvent.objects.filter(sent=False).count(), 1)

    @patch("events.kafka.send", return_value=True)
    def test_bad_inputs(self, send):
        for body in [{"type": "click", "run_id": RUN, "app_id": 1}, {"type": "final_pick", "run_id": "x", "app_id": 1},
                     {"type": "final_pick", "run_id": RUN, "app_id": "a"}, {"type": "final_pick", "run_id": RUN}]:
            self.assertEqual(self.post(body).status_code, 400, body)
        send.assert_not_called()

    def test_needs_csrf(self):
        r = Client(enforce_csrf_checks=True).post("/api/v1/events", "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)
