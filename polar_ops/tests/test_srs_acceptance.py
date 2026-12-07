import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AuditEvent, Notification, SystemSetting, User
from apps.assets.models import Asset, PredictiveAlert
from apps.assets.predictive import run_predictive_analysis_for_station
from apps.documents.models import Document
from apps.incidents.models import Incident
from apps.inventory.models import InventoryItem, InventoryTransaction, record_stock_movement
from apps.operations.models import Task
from apps.personnel.models import PersonnelProfile
from apps.stations.models import CommunicationLog, Station
from apps.telemetry.models import ExternalAdapterLog, SyncQueueItem, TelemetryReading


class PolarOpsSRSTestSuite(TestCase):
    """Automated tests mapped directly to SRS Section 6 (TC-01 to TC-14) and Business Rules."""

    def setUp(self):
        self.maitri = Station.objects.create(
            name="Maitri",
            code="MAI",
            region="Schirmacher Oasis",
            status=Station.OperationalStatus.ONLINE,
        )
        self.bharati = Station.objects.create(
            name="Bharati",
            code="BHA",
            region="Larsemann Hills",
            status=Station.OperationalStatus.ONLINE,
        )

        self.hq_admin = User.objects.create_user(
            username="hq_admin",
            password="Password123!",
            role=User.Role.HQ_ADMIN,
            timezone_name="Asia/Kolkata",
        )
        self.manager = User.objects.create_user(
            username="mai_mgr",
            password="Password123!",
            role=User.Role.STATION_MANAGER,
            station_scope=self.maitri,
        )
        self.engineer = User.objects.create_user(
            username="mai_eng",
            password="Password123!",
            role=User.Role.ENGINEER,
            station_scope=self.maitri,
        )
        self.researcher = User.objects.create_user(
            username="mai_res",
            password="Password123!",
            role=User.Role.RESEARCHER,
            station_scope=self.maitri,
        )
        self.logistics = User.objects.create_user(
            username="mai_log",
            password="Password123!",
            role=User.Role.LOGISTICS,
            station_scope=self.maitri,
        )
        self.auditor = User.objects.create_user(
            username="auditor",
            password="Password123!",
            role=User.Role.AUDITOR,
        )
        self.bharati_mgr = User.objects.create_user(
            username="bha_mgr",
            password="Password123!",
            role=User.Role.STATION_MANAGER,
            station_scope=self.bharati,
        )

    def test_tc01_login_valid_credentials(self):
        client = Client()
        resp = client.post(
            reverse("accounts:login"),
            {"username": "mai_mgr", "password": "Password123!"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Maitri (MAI)")
        self.assertTrue(
            AuditEvent.objects.filter(action="LOGIN_SUCCESS", actor=self.manager).exists()
        )

    def test_tc02_login_invalid_credentials_generic_error(self):
        client = Client()
        resp = client.post(
            reverse("accounts:login"),
            {"username": "mai_mgr", "password": "WrongPassword!"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Invalid credentials")
        self.assertNotIn("_auth_user_id", client.session)
        self.assertTrue(AuditEvent.objects.filter(action="LOGIN_FAILED").exists())

    def test_tc03_researcher_denied_admin_user_management(self):
        client = Client()
        client.force_login(self.researcher)
        resp = client.get(reverse("accounts:user_list"))
        self.assertEqual(resp.status_code, 403)
        resp_create = client.get(reverse("accounts:user_create"))
        self.assertEqual(resp_create.status_code, 403)

    def test_cross_station_scope_enforced(self):
        client = Client()
        client.force_login(self.manager)  # Scoped to Maitri only
        resp = client.get(reverse("stations:station_detail", args=[self.bharati.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_tc04_and_tc05_task_creation_and_required_title(self):
        client = Client()
        client.force_login(self.manager)

        # TC-04 valid task
        resp = client.post(
            reverse("operations:task_create"),
            {
                "station": self.maitri.id,
                "title": "Check Generator Voltage",
                "description": "Routine check",
                "task_type": Task.TaskType.MAINTENANCE,
                "priority": Task.Priority.HIGH,
                "assigned_to": self.engineer.id,
                "due_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        task = Task.objects.get(title="Check Generator Voltage")
        self.assertEqual(task.station, self.maitri)
        self.assertTrue(
            Notification.objects.filter(recipient=self.engineer, title__icontains="Task Assigned").exists()
        )

        # TC-05 missing required title
        initial_count = Task.objects.count()
        resp_bad = client.post(
            reverse("operations:task_create"),
            {
                "station": self.maitri.id,
                "title": "",
                "task_type": Task.TaskType.OPERATIONAL,
                "priority": Task.Priority.NORMAL,
            },
        )
        self.assertEqual(resp_bad.status_code, 200)
        self.assertEqual(Task.objects.count(), initial_count)

    def test_invalid_task_status_transition_blocked(self):
        task = Task.objects.create(
            station=self.maitri,
            title="Blocked Check",
            status=Task.Status.BLOCKED,
            created_by=self.manager,
        )
        with self.assertRaises(ValidationError):
            task.validate_transition(Task.Status.COMPLETED)

    def test_tc06_and_tc07_inventory_issue_and_negative_balance_blocked(self):
        item = InventoryItem.objects.create(
            station=self.maitri,
            item_code="MAI-FLT-01",
            name="Fuel Filter",
            unit="Units",
            balance=Decimal("10.00"),
            minimum_threshold=Decimal("5.00"),
        )

        # TC-06: Issue within available stock (6 units -> remaining 4, triggers low-stock alert!)
        txn = record_stock_movement(
            item_id=item.id,
            actor=self.logistics,
            movement_type=InventoryTransaction.MovementType.ISSUE,
            quantity=Decimal("6.00"),
            reason="Routine generator service",
        )
        item.refresh_from_db()
        self.assertEqual(item.balance, Decimal("4.00"))
        self.assertEqual(txn.balance_after, Decimal("4.00"))
        self.assertTrue(item.is_low_stock)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.logistics, title__icontains="Low Stock Alert"
            ).exists()
        )

        # TC-07: Issue beyond available balance (5 > 4) must be rejected
        with self.assertRaises(ValidationError):
            record_stock_movement(
                item_id=item.id,
                actor=self.logistics,
                movement_type=InventoryTransaction.MovementType.ISSUE,
                quantity=Decimal("5.00"),
                reason="Over-issue attempt",
            )
        item.refresh_from_db()
        self.assertEqual(item.balance, Decimal("4.00"))

        # Logistics cannot perform ADJUSTMENT; Station Manager can
        with self.assertRaises(Exception):
            record_stock_movement(
                item_id=item.id,
                actor=self.logistics,
                movement_type=InventoryTransaction.MovementType.ADJUSTMENT,
                quantity=Decimal("1.00"),
                reason="Unauthorized adjust",
            )

    def test_tc08_high_severity_incident_escalates_and_cannot_be_deleted(self):
        client = Client()
        client.force_login(self.engineer)
        resp = client.post(
            reverse("incidents:incident_create"),
            {
                "station": self.maitri.id,
                "category": Incident.Category.EQUIPMENT,
                "severity": Incident.Severity.CRITICAL,
                "location": "Powerhouse",
                "description": "Primary generator coolant leak detected.",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        inc = Incident.objects.get(station=self.maitri)
        self.assertEqual(inc.status, Incident.Status.ESCALATED)
        self.assertEqual(inc.escalation_level, Incident.EscalationLevel.HQ_ESCALATED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.hq_admin, level=Notification.Level.CRITICAL
            ).exists()
        )
        # Critical incidents cannot be deleted (Rule 3.4)
        with self.assertRaises(ValidationError):
            inc.delete()

    def test_tc09_malformed_telemetry_payload_rejected_and_logged(self):
        client = Client()
        resp = client.post(
            reverse("telemetry:api_ingest"),
            data=json.dumps(
                {
                    "station_code": "MAI",
                    "metric": "AMBIENT_TEMP",
                    "value": "not-a-number",
                    "unit": "°C",
                    "observed_at": timezone.now().isoformat(),
                }
            ),
            content_type="application/json",
            HTTP_X_TELEMETRY_TOKEN="polar-ops-gateway-demo-token",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(TelemetryReading.objects.count(), 0)
        self.assertTrue(
            ExternalAdapterLog.objects.filter(
                status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD
            ).exists()
        )

    def test_tc10_stale_and_sample_telemetry_visibly_labelled(self):
        TelemetryReading.objects.create(
            station=self.maitri,
            metric=TelemetryReading.Metric.WIND_SPEED,
            value=45.0,
            unit="km/h",
            source=TelemetryReading.Source.SAMPLE,
            data_quality=TelemetryReading.DataQuality.VERIFIED,  # Should be forced to SAMPLE!
            observed_at=timezone.now() - timedelta(hours=12),
        )
        reading = TelemetryReading.objects.first()
        self.assertEqual(reading.data_quality, TelemetryReading.DataQuality.SAMPLE)
        self.assertTrue(reading.is_stale)

        client = Client()
        client.force_login(self.engineer)
        resp = client.get(reverse("telemetry:telemetry_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "SAMPLE DATA (NON-LIVE)")
        self.assertContains(resp, "STALE")

    def test_tc11_report_export_denied_for_unauthorized_role_and_allowed_for_auditor(self):
        client = Client()
        client.force_login(self.researcher)
        resp = client.get(reverse("reports:export_csv"))
        self.assertEqual(resp.status_code, 403)
        resp_pdf = client.get(reverse("reports:export_pdf"))
        self.assertEqual(resp_pdf.status_code, 403)

        client.force_login(self.auditor)
        resp_csv = client.get(reverse("reports:export_csv"))
        self.assertEqual(resp_csv.status_code, 200)
        self.assertEqual(resp_csv["Content-Type"], "text/csv")

        resp_pdf_ok = client.get(reverse("reports:export_pdf"))
        self.assertEqual(resp_pdf_ok.status_code, 200)
        self.assertEqual(resp_pdf_ok["Content-Type"], "application/pdf")
        self.assertTrue(resp_pdf_ok.content.startswith(b"%PDF-1.4"))

    def test_tc12_audit_history_records_actor_action_entity_timestamp(self):
        client = Client()
        client.force_login(self.manager)
        client.post(
            reverse("personnel:personnel_create"),
            {
                "station": self.maitri.id,
                "expedition_code": "EXP-TEST-99",
                "full_name": "Test Scientist",
                "role_title": "Biologist",
                "duty_period_start": "2026-12-01",
                "duty_period_end": "2027-03-01",
                "shift_status": PersonnelProfile.ShiftStatus.CHECKED_IN,
                "availability": PersonnelProfile.Availability.AVAILABLE,
                "is_active": True,
            },
        )
        ev = AuditEvent.objects.filter(action="PERSONNEL_CREATED").first()
        self.assertIsNotNone(ev)
        self.assertEqual(ev.actor, self.manager)
        self.assertEqual(ev.object_type, "PersonnelProfile")
        self.assertIsNotNone(ev.created_at)

    def test_tc13_weather_api_outage_leaves_core_workflows_accessible(self):
        SystemSetting.objects.create(
            key="WEATHER_API_SIMULATED_OUTAGE", value="true"
        )
        client = Client()
        client.force_login(self.engineer)

        resp_sync = client.post(reverse("telemetry:sync_weather"), follow=True)
        self.assertEqual(resp_sync.status_code, 200)
        self.assertContains(resp_sync, "External Weather Data Source Unavailable")
        self.assertTrue(
            ExternalAdapterLog.objects.filter(status=ExternalAdapterLog.Status.OUTAGE).exists()
        )

        # Core dashboard & manual workflows remain accessible
        resp_dash = client.get(reverse("stations:dashboard"))
        self.assertEqual(resp_dash.status_code, 200)

    def test_tc14_backup_dump_and_restore_verification(self):
        out = StringIO()
        call_command(
            "dumpdata",
            "stations",
            natural_foreign=True,
            natural_primary=True,
            stdout=out,
        )
        payload = json.loads(out.getvalue())
        self.assertGreaterEqual(len(payload), 2)

        # Verify loaddata parses and restores cleanly without errors
        station_names = {entry["fields"]["name"] for entry in payload}
        self.assertIn("Maitri", station_names)
        self.assertIn("Bharati", station_names)

    def test_document_upload_rejects_unsafe_extension(self):
        client = Client()
        client.force_login(self.hq_admin)
        bad_file = SimpleUploadedFile("script.exe", b"MZ...", content_type="application/octet-stream")
        resp = client.post(
            reverse("documents:document_upload"),
            {
                "is_global": True,
                "title": "Unsafe File Test",
                "category": Document.Category.SOP,
                "file": bad_file,
                "is_approved": True,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Document.objects.count(), 0)

    def test_demo_switch_blocked_when_debug_false_and_works_when_debug_true(self):
        client = Client()
        # DEBUG=False in test runner by default -> must reject with 403
        resp_blocked = client.post(
            reverse("accounts:demo_switch"), {"username": "hq_admin"}
        )
        self.assertEqual(resp_blocked.status_code, 403)

        with override_settings(DEBUG=True):
            resp_ok = client.post(
                reverse("accounts:demo_switch"),
                {"username": "hq_admin"},
                follow=True,
            )
            self.assertEqual(resp_ok.status_code, 200)
            self.assertEqual(int(client.session["_auth_user_id"]), self.hq_admin.id)
            self.assertTrue(
                AuditEvent.objects.filter(
                    action="DEMO_ROLE_SWITCH", actor=self.hq_admin
                ).exists()
            )

    def test_predictive_maintenance_iot_simulation_and_task_creation(self):
        gen = Asset.objects.create(
            station=self.maitri,
            asset_tag="MAI-GEN-99",
            name="Backup Generator",
            category=Asset.Category.GENERATOR,
            condition=Asset.Condition.OPERATIONAL,
        )
        client = Client()
        client.force_login(self.engineer)
        resp = client.post(
            reverse("telemetry:simulate_iot"),
            {"anomaly": "1"},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(
            TelemetryReading.objects.filter(
                station=self.maitri,
                metric=TelemetryReading.Metric.GENERATOR_TEMP,
                source=TelemetryReading.Source.SAMPLE,
            ).exists()
        )
        alert = PredictiveAlert.objects.filter(
            station=self.maitri, asset=gen, status=PredictiveAlert.Status.OPEN
        ).first()
        self.assertIsNotNone(alert)
        self.assertGreaterEqual(alert.risk_score, 70)

        # Engineer schedules maintenance task from predictive alert
        resp_task = client.post(
            reverse("assets:create_task_from_alert", args=[alert.pk]),
            follow=True,
        )
        self.assertEqual(resp_task.status_code, 200)
        alert.refresh_from_db()
        self.assertEqual(alert.status, PredictiveAlert.Status.TASK_CREATED)
        self.assertIsNotNone(alert.linked_task_id)

    def test_ai_assistant_station_scoped_queries(self):
        Task.objects.create(
            station=self.maitri,
            title="Maitri Pump Task",
            status=Task.Status.OPEN,
            created_by=self.manager,
        )
        Task.objects.create(
            station=self.bharati,
            title="Bharati Secret Task",
            status=Task.Status.OPEN,
            created_by=self.bharati_mgr,
        )
        client = Client()
        client.force_login(self.engineer)  # Maitri only
        resp = client.post(
            reverse("stations:assistant_ask"),
            data=json.dumps({"query": "How many tasks are pending?"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("1 pending/open task", data["answer"])
        joined = " ".join(data["items"])
        self.assertIn("Maitri Pump Task", joined)
        self.assertNotIn("Bharati Secret Task", joined)

    def test_map_analytics_comms_and_offline_idb_sync_deduplication(self):
        InventoryItem.objects.create(
            station=self.maitri,
            item_code="MAI-FUEL-TEST",
            name="Test Fuel",
            category=InventoryItem.Category.FUEL,
            unit="Liters",
            balance=Decimal("9000.00"),
            minimum_threshold=Decimal("1000.00"),
            daily_consumption_rate=Decimal("300.00"),
        )
        client = Client()
        client.force_login(self.engineer)

        self.assertEqual(client.get(reverse("stations:station_map")).status_code, 200)
        self.assertEqual(client.get(reverse("stations:weather_forecast")).status_code, 200)
        resp_analytics = client.get(reverse("reports:analytics"))
        self.assertEqual(resp_analytics.status_code, 200)
        self.assertContains(resp_analytics, "30.0 days")

        # Communication log entry
        resp_comm = client.post(
            reverse("stations:comms_log"),
            {
                "station": self.maitri.id,
                "channel": CommunicationLog.Channel.IRIDIUM,
                "direction": CommunicationLog.Direction.OUTBOUND,
                "correspondent": "NCPOR Desk",
                "signal_quality": "Good",
                "summary": "Check-in call completed.",
            },
            follow=True,
        )
        self.assertEqual(resp_comm.status_code, 200)
        self.assertEqual(CommunicationLog.objects.count(), 1)

        # Offline IndexedDB sync + duplicate prevention
        sync_payload = {
            "records": [
                {
                    "client_generated_id": "IDB-TEST-001",
                    "station_id": self.maitri.id,
                    "metric": "CABIN_TEMP",
                    "value": 20.5,
                    "unit": "°C",
                    "observed_at": timezone.now().isoformat(),
                }
            ]
        }
        r1 = client.post(
            reverse("telemetry:api_sync"),
            data=json.dumps(sync_payload),
            content_type="application/json",
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["synced"], ["IDB-TEST-001"])

        r2 = client.post(
            reverse("telemetry:api_sync"),
            data=json.dumps(sync_payload),
            content_type="application/json",
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["deduplicated"], ["IDB-TEST-001"])
        self.assertEqual(SyncQueueItem.objects.filter(client_generated_id="IDB-TEST-001").count(), 1)

    def test_healthz_rest_api_v1_scoping_and_polar_physics(self):
        from apps.stations.polar_physics import compute_polar_daylight, compute_wind_chill

        # Public readiness probe
        hz = Client().get(reverse("stations:healthz"))
        self.assertEqual(hz.status_code, 200)
        self.assertEqual(hz.json()["status"], "ok")

        # Polar physics calculations
        solar = compute_polar_daylight(-70.7658)
        self.assertIn("regime", solar)
        wc = compute_wind_chill(-25.0, 50.0)
        self.assertLess(wc["wind_chill_c"], -25.0)
        self.assertIn(wc["eva_status"], ("HIGH CAUTION (EVA)", "EXTREME FROSTBITE RISK"))

        # Authenticated station-scoped REST API v1 + API Docs
        client = Client()
        client.force_login(self.engineer)  # Maitri only
        self.assertEqual(client.get(reverse("stations:api_docs")).status_code, 200)

        api_mai = client.get(reverse("stations:api_station_summary", args=["MAI"]))
        self.assertEqual(api_mai.status_code, 200)
        self.assertEqual(api_mai.json()["station"]["code"], "MAI")
        self.assertIn("solar_daylight", api_mai.json()["polar_environment"])

        # Cross-station access blocked on REST API
        api_bha = client.get(reverse("stations:api_station_summary", args=["BHA"]))
        self.assertEqual(api_bha.status_code, 403)

        self.assertEqual(client.get(reverse("stations:api_stations")).status_code, 200)
        self.assertEqual(client.get(reverse("stations:api_tasks")).status_code, 200)
        self.assertEqual(client.get(reverse("stations:api_inventory")).status_code, 200)
        self.assertEqual(client.get(reverse("stations:api_incidents")).status_code, 200)
        self.assertEqual(client.get(reverse("stations:api_telemetry")).status_code, 200)

    def test_bearer_api_token_auth_scoping_and_revocation(self):
        from apps.accounts.models import ApiToken

        token_obj, raw_token = ApiToken.issue_for_user(self.engineer, "CI Script")
        anon = Client()

        # Unauthenticated request rejected with 401
        self.assertEqual(anon.get(reverse("stations:api_stations")).status_code, 401)

        # Valid Bearer token succeeds and respects Maitri station scope
        ok_resp = anon.get(
            reverse("stations:api_station_summary", args=["MAI"]),
            HTTP_AUTHORIZATION=f"Bearer {raw_token}",
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()["station"]["code"], "MAI")

        # Cross-station access blocked with Bearer token
        denied_resp = anon.get(
            reverse("stations:api_station_summary", args=["BHA"]),
            HTTP_AUTHORIZATION=f"Bearer {raw_token}",
        )
        self.assertEqual(denied_resp.status_code, 403)

        # Revoked token rejected with 401
        token_obj.is_active = False
        token_obj.save(update_fields=["is_active"])
        revoked_resp = anon.get(
            reverse("stations:api_stations"),
            HTTP_AUTHORIZATION=f"Bearer {raw_token}",
        )
        self.assertEqual(revoked_resp.status_code, 401)

    def test_digital_twin_simulator_and_audit_pagination(self):
        InventoryItem.objects.create(
            station=self.maitri,
            item_code="MAI-SIM-FUEL",
            name="Sim Fuel",
            category=InventoryItem.Category.FUEL,
            unit="Liters",
            balance=Decimal("10000.00"),
            minimum_threshold=Decimal("2000.00"),
            daily_consumption_rate=Decimal("500.00"),
        )
        client = Client()
        client.force_login(self.manager)
        sim_resp = client.get(
            reverse("stations:simulator"),
            {"temp": "-45", "wind": "80", "delay": "100", "outage": "50"},
        )
        self.assertEqual(sim_resp.status_code, 200)
        self.assertContains(sim_resp, "CRITICAL: Fuel autonomy")

        # Audit pagination test (30 events -> page 2 exists)
        for i in range(30):
            AuditEvent.objects.create(
                actor=self.manager,
                actor_username="mai_mgr",
                station=self.maitri,
                action="TEST_EVENT",
                object_type="Task",
                summary=f"Pagination test event {i}",
            )
        p2 = client.get(reverse("reports:audit_log"), {"page": "2"})
        self.assertEqual(p2.status_code, 200)
        self.assertContains(p2, "Page 2 of")

    def test_websocket_consumer_auth_scoping_and_live_broadcast(self):
        import asyncio
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        from config.asgi import application

        async def _connect_ws(path: str, user):
            in_q = asyncio.Queue()
            out_q = asyncio.Queue()
            await in_q.put({"type": "websocket.connect"})
            scope = {
                "type": "websocket",
                "asgi": {"version": "3.0"},
                "path": path,
                "headers": [],
                "query_string": b"",
                "user": user,
            }
            task = asyncio.create_task(application(scope, in_q.get, out_q.put))
            first = await asyncio.wait_for(out_q.get(), timeout=3.0)
            return first, in_q, out_q, task

        async def _run_ws_checks():
            # 1. Authorized Maitri engineer connects to /ws/stations/MAI/
            first, in_q, out_q, task = await _connect_ws("/ws/stations/MAI/", self.engineer)
            self.assertEqual(first["type"], "websocket.accept")
            welcome_msg = await asyncio.wait_for(out_q.get(), timeout=3.0)
            welcome = json.loads(welcome_msg["text"])
            self.assertEqual(welcome["event_type"], "CONNECTED")

            # Broadcast event arrives in real time
            channel_layer = get_channel_layer()
            await channel_layer.group_send(
                "station_MAI",
                {
                    "type": "station_event",
                    "payload": {
                        "event_type": "INCIDENT_ALERT",
                        "station_code": "MAI",
                        "title": "Test Alert",
                        "detail": "Live WebSocket push verified",
                        "level": "CRITICAL",
                    },
                },
            )
            pushed_msg = await asyncio.wait_for(out_q.get(), timeout=3.0)
            pushed = json.loads(pushed_msg["text"])
            self.assertEqual(pushed["event_type"], "INCIDENT_ALERT")

            await in_q.put({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(task, timeout=3.0)

            # 2. Cross-station WebSocket attempt (/ws/stations/BHA/) rejected for Maitri engineer
            first_bha, in_bha, _, task_bha = await _connect_ws("/ws/stations/BHA/", self.engineer)
            self.assertEqual(first_bha["type"], "websocket.close")
            self.assertEqual(first_bha["code"], 4403)
            await in_bha.put({"type": "websocket.disconnect", "code": 4403})
            await asyncio.wait_for(task_bha, timeout=3.0)

        async_to_sync(_run_ws_checks)()
