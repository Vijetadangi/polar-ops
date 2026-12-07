from datetime import date, time, timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import AuditEvent, Notification, SystemSetting, User
from apps.assets.models import Asset, AssetInspection
from apps.assets.predictive import run_predictive_analysis_for_station
from apps.documents.models import Document
from apps.incidents.models import Incident, IncidentUpdate
from apps.inventory.models import (
    InventoryItem,
    InventoryTransaction,
    ReplenishmentRequest,
)
from apps.operations.models import ShiftLog, Task
from apps.personnel.models import DutyAssignment, PersonnelProfile
from apps.stations.models import CommunicationLog, Station
from apps.telemetry.models import SyncQueueItem, TelemetryReading


class Command(BaseCommand):
    help = "Seed fictional academic demonstration data for POLAR OPS (Maitri & Bharati)."

    def handle(self, *args, **options):
        now = timezone.now()
        today = timezone.localdate()

        # 1. Stations
        maitri, _ = Station.objects.get_or_create(
            code="MAI",
            defaults={
                "name": "Maitri",
                "region": "Schirmacher Oasis, East Antarctica",
                "coordinates": "70°45'57\"S 11°43'56\"E",
                "status": Station.OperationalStatus.ONLINE,
                "comms_status": "Dedicated Satellite Link (Nominal)",
                "power_status": "Main Diesel Generators A & B Online",
                "summary_notes": "Academic demo station profile based on public NCPOR Maitri context.",
            },
        )
        bharati, _ = Station.objects.get_or_create(
            code="BHA",
            defaults={
                "name": "Bharati",
                "region": "Larsemann Hills, East Antarctica",
                "coordinates": "69°24'28\"S 76°11'14\"E",
                "latitude": -69.4078,
                "longitude": 76.1872,
                "status": Station.OperationalStatus.ONLINE,
                "comms_status": "Dedicated Satellite Link (Nominal)",
                "power_status": "Primary Utility Grid & Heat Recovery Nominal",
                "summary_notes": "Academic demo station profile based on public NCPOR Bharati context.",
            },
        )
        # Ensure coordinates are populated on re-seed
        if bharati.latitude != -69.4078:
            bharati.latitude = -69.4078
            bharati.longitude = 76.1872
            bharati.save(update_fields=["latitude", "longitude"])

        # 2. System Settings
        SystemSetting.objects.get_or_create(
            key="WEATHER_API_SIMULATED_OUTAGE",
            defaults={
                "value": "false",
                "description": "Simulate external weather API outage for reliability testing (TC-13).",
            },
        )
        SystemSetting.objects.get_or_create(
            key="TELEMETRY_STALE_HOURS",
            defaults={
                "value": "6",
                "description": "Hours after observation timestamp when telemetry is marked STALE.",
            },
        )

        # 3. Demo Users across all 6 roles (fictional accounts)
        demo_users = [
            ("hq_admin", "PolarOps@123", User.Role.HQ_ADMIN, None, "Asia/Kolkata", "Ananya", "Verma", "HQ Operations Coordinator"),
            ("maitri_manager", "PolarOps@123", User.Role.STATION_MANAGER, maitri, "Antarctica/Troll", "Vikram", "Nair", "Maitri Station Leader"),
            ("bharati_manager", "PolarOps@123", User.Role.STATION_MANAGER, bharati, "Antarctica/Mawson", "Meera", "Kulkarni", "Bharati Station Leader"),
            ("maitri_engineer", "PolarOps@123", User.Role.ENGINEER, maitri, "Antarctica/Troll", "Rohan", "Deshmukh", "Power & Utility Engineer"),
            ("maitri_researcher", "PolarOps@123", User.Role.RESEARCHER, maitri, "UTC", "Dr. Kavita", "Sen", "Glaciology Researcher"),
            ("maitri_logistics", "PolarOps@123", User.Role.LOGISTICS, maitri, "Antarctica/Troll", "Suresh", "Pillai", "Station Logistics Officer"),
            ("auditor", "PolarOps@123", User.Role.AUDITOR, None, "Asia/Kolkata", "Rajesh", "Menon", "Compliance Auditor"),
        ]
        users = {}
        for username, pwd, role, station, tz, first, last, desig in demo_users:
            u, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "role": role,
                    "station_scope": station,
                    "timezone_name": tz,
                    "first_name": first,
                    "last_name": last,
                    "email": f"{username}@example.edu",
                    "designation": desig,
                    "is_staff": role == User.Role.HQ_ADMIN,
                    "is_superuser": role == User.Role.HQ_ADMIN,
                },
            )
            if created:
                u.set_password(pwd)
                u.save()
            users[username] = u

        # 4. Fictional Personnel Roster
        roster_specs = [
            ("EXP-MAI-001", maitri, users["maitri_manager"], "Vikram Nair", "Station Leader", "ON_DUTY", "AVAILABLE"),
            ("EXP-MAI-002", maitri, users["maitri_engineer"], "Rohan Deshmukh", "Senior Utility Engineer", "ON_DUTY", "AVAILABLE"),
            ("EXP-MAI-003", maitri, users["maitri_researcher"], "Dr. Kavita Sen", "Glaciology Lead", "CHECKED_IN", "FIELD_WORK"),
            ("EXP-MAI-004", maitri, users["maitri_logistics"], "Suresh Pillai", "Logistics & Fuel Officer", "ON_DUTY", "AVAILABLE"),
            ("EXP-BHA-001", bharati, users["bharati_manager"], "Meera Kulkarni", "Station Leader", "ON_DUTY", "AVAILABLE"),
            ("EXP-BHA-002", bharati, None, "Arjun Bhatia", "Communications Technician", "CHECKED_IN", "AVAILABLE"),
        ]
        profiles = {}
        for code, st, usr, name, title, shift, avail in roster_specs:
            p, _ = PersonnelProfile.objects.get_or_create(
                expedition_code=code,
                defaults={
                    "station": st,
                    "user": usr,
                    "full_name": name,
                    "role_title": title,
                    "email": f"{code.lower()}@example.edu",
                    "contact_info": "VHF Ch-16 / Ext 104",
                    "duty_period_start": today - timedelta(days=30),
                    "duty_period_end": today + timedelta(days=150),
                    "shift_status": shift,
                    "availability": avail,
                    "is_active": True,
                },
            )
            profiles[code] = p

        if not DutyAssignment.objects.exists():
            DutyAssignment.objects.create(
                personnel=profiles["EXP-MAI-002"],
                station=maitri,
                shift_name="Powerhouse Morning Watch",
                shift_date=today,
                start_time=time(6, 0),
                end_time=time(14, 0),
                notes="Routine generator load & coolant check.",
                created_by=users["maitri_manager"],
            )

        # 5. Assets & Inspections
        gen1, _ = Asset.objects.get_or_create(
            asset_tag="MAI-GEN-01",
            defaults={
                "station": maitri,
                "name": "Primary Diesel Generator Unit A",
                "category": Asset.Category.GENERATOR,
                "condition": Asset.Condition.OPERATIONAL,
                "location": "Maitri Powerhouse Bay 1",
                "serial_number": "DEMO-CAT-8841",
                "last_inspected_at": now - timedelta(days=2),
                "next_inspection_due": today + timedelta(days=5),
            },
        )
        vsat1, _ = Asset.objects.get_or_create(
            asset_tag="MAI-COM-01",
            defaults={
                "station": maitri,
                "name": "Ku-Band Satellite Earth Terminal",
                "category": Asset.Category.COMMUNICATIONS,
                "condition": Asset.Condition.DEGRADED,
                "location": "Maitri Comms Dome",
                "serial_number": "DEMO-SAT-2109",
                "last_inspected_at": now - timedelta(days=1),
                "next_inspection_due": today + timedelta(days=1),
                "notes": "Minor azimuth drift observed during katabatic gusts.",
            },
        )
        Asset.objects.get_or_create(
            asset_tag="BHA-HTG-01",
            defaults={
                "station": bharati,
                "name": "Combined Heat & Power Loop B",
                "category": Asset.Category.HEATING_WATER,
                "condition": Asset.Condition.OPERATIONAL,
                "location": "Bharati Main Building Level 1",
                "serial_number": "DEMO-CHP-4402",
                "last_inspected_at": now - timedelta(days=3),
                "next_inspection_due": today + timedelta(days=10),
            },
        )
        if not AssetInspection.objects.exists():
            AssetInspection.objects.create(
                asset=gen1,
                inspector=users["maitri_engineer"],
                inspected_at=now - timedelta(days=2),
                condition_observed=Asset.Condition.OPERATIONAL,
                findings="Oil pressure, coolant level, and voltage steady at 415V.",
                action_taken="Logged meter reading and wiped intake grille.",
                next_due_date=today + timedelta(days=5),
            )

        # 6. Tasks (including overdue & research request)
        if not Task.objects.exists():
            Task.objects.create(
                station=maitri,
                title="Inspect Primary Diesel Generator Coolant Loop",
                description="Verify glycol mix and thermal sensor harness before wind storm.",
                task_type=Task.TaskType.MAINTENANCE,
                priority=Task.Priority.HIGH,
                status=Task.Status.OPEN,
                assigned_to=users["maitri_engineer"],
                created_by=users["maitri_manager"],
                asset=gen1,
                due_date=today + timedelta(days=2),
            )
            Task.objects.create(
                station=maitri,
                title="Re-align Ku-Band Satellite Feed Horn",
                description="Correct azimuth drift noted after blizzard.",
                task_type=Task.TaskType.MAINTENANCE,
                priority=Task.Priority.CRITICAL,
                status=Task.Status.IN_PROGRESS,
                assigned_to=users["maitri_engineer"],
                created_by=users["maitri_manager"],
                asset=vsat1,
                due_date=today - timedelta(days=2),  # Overdue task
            )
            Task.objects.create(
                station=maitri,
                title="Ice-Core Cold Storage Freezer Calibration",
                description="Request temperature logging check for glaciology samples.",
                task_type=Task.TaskType.RESEARCH_REQUEST,
                priority=Task.Priority.NORMAL,
                status=Task.Status.OPEN,
                created_by=users["maitri_researcher"],
                due_date=today + timedelta(days=4),
            )
            Task.objects.create(
                station=bharati,
                title="Monthly Desalination Membrane Flush",
                description="Routine preventive flush per Bharati utility schedule.",
                task_type=Task.TaskType.MAINTENANCE,
                priority=Task.Priority.NORMAL,
                status=Task.Status.OPEN,
                assigned_to=users["bharati_manager"],
                created_by=users["hq_admin"],
                due_date=today + timedelta(days=6),
            )

            ShiftLog.objects.create(
                station=maitri,
                author=users["maitri_engineer"],
                shift_label="Night Watch 22:00 - 06:00",
                summary="Power load stable at 142 kW. Heating loop normal.",
                handover_notes="Monitor wind speed around Comms Dome.",
            )

        # 7. Inventory Items & Transactions (including low-stock warnings)
        atf, _ = InventoryItem.objects.get_or_create(
            station=maitri,
            item_code="MAI-FUEL-ATF",
            defaults={
                "name": "Arctic Aviation Turbine Fuel (ATF)",
                "category": InventoryItem.Category.FUEL,
                "unit": "Liters",
                "balance": Decimal("42000.00"),
                "minimum_threshold": Decimal("15000.00"),
                "daily_consumption_rate": Decimal("450.00"),
                "location": "Maitri Tank Farm",
            },
        )
        if not atf.daily_consumption_rate:
            atf.daily_consumption_rate = Decimal("450.00")
            atf.save(update_fields=["daily_consumption_rate"])

        InventoryItem.objects.get_or_create(
            station=bharati,
            item_code="BHA-FUEL-ATF",
            defaults={
                "name": "Bharati Bulk Diesel / ATF Reserve",
                "category": InventoryItem.Category.FUEL,
                "unit": "Liters",
                "balance": Decimal("51000.00"),
                "minimum_threshold": Decimal("18000.00"),
                "daily_consumption_rate": Decimal("410.00"),
                "location": "Bharati Fuel Depot",
            },
        )
        InventoryItem.objects.get_or_create(
            station=maitri,
            item_code="MAI-MED-KIT",
            defaults={
                "name": "Polar Trauma & Cold-Injury Medical Kit",
                "category": InventoryItem.Category.MEDICAL,
                "unit": "Kits",
                "balance": Decimal("8.00"),
                "minimum_threshold": Decimal("4.00"),
                "expiry_date": today + timedelta(days=20),  # Expiring within 30 days
                "location": "Maitri Medical Bay",
            },
        )
        InventoryItem.objects.get_or_create(
            station=maitri,
            item_code="MAI-FOOD-DRY",
            defaults={
                "name": "Dehydrated Expedition Ration Crates",
                "category": InventoryItem.Category.FOOD,
                "unit": "Crates",
                "balance": Decimal("48.00"),
                "minimum_threshold": Decimal("20.00"),
                "daily_consumption_rate": Decimal("0.50"),
                "expiry_date": today + timedelta(days=180),
                "location": "Maitri Cold Provision Store",
            },
        )
        filters, _ = InventoryItem.objects.get_or_create(
            station=maitri,
            item_code="MAI-SPR-FLT",
            defaults={
                "name": "Generator Primary Fuel Filter Kit",
                "category": InventoryItem.Category.SPARE_PART,
                "unit": "Units",
                "balance": Decimal("4.00"),
                "minimum_threshold": Decimal("6.00"),  # Low stock!
                "location": "Powerhouse Store Rack B",
            },
        )
        rations, _ = InventoryItem.objects.get_or_create(
            station=bharati,
            item_code="BHA-EMG-RAT",
            defaults={
                "name": "Emergency Polar Field Ration Packs",
                "category": InventoryItem.Category.EMERGENCY_SUPPLY,
                "unit": "Boxes",
                "balance": Decimal("28.00"),
                "minimum_threshold": Decimal("15.00"),
                "location": "Bharati Emergency Bunker",
            },
        )
        if not InventoryTransaction.objects.exists():
            InventoryTransaction.objects.create(
                item=atf,
                actor=users["maitri_logistics"],
                movement_type=InventoryTransaction.MovementType.RECEIPT,
                quantity=Decimal("42000.00"),
                balance_after=Decimal("42000.00"),
                reason="Initial expedition season bulk fuel inventory baseline",
            )
            InventoryTransaction.objects.create(
                item=filters,
                actor=users["maitri_logistics"],
                movement_type=InventoryTransaction.MovementType.ISSUE,
                quantity=Decimal("2.00"),
                balance_after=Decimal("4.00"),
                reason="Issued for Generator Unit A preventive servicing",
            )
            ReplenishmentRequest.objects.create(
                station=maitri,
                item=filters,
                requested_by=users["maitri_logistics"],
                quantity_requested=Decimal("12.00"),
                urgency=ReplenishmentRequest.Urgency.PRIORITY,
                status=ReplenishmentRequest.Status.PENDING,
                notes="Below minimum threshold of 6 units.",
            )

        # 8. Incidents
        if not Incident.objects.exists():
            inc = Incident.objects.create(
                station=maitri,
                reported_by=users["maitri_engineer"],
                assigned_owner=users["maitri_manager"],
                category=Incident.Category.COMMS,
                severity=Incident.Severity.HIGH,
                location="Maitri Comms Dome",
                description="Intermittent Ku-band packet loss during 65 km/h katabatic winds.",
                status=Incident.Status.ESCALATED,
                escalation_level=Incident.EscalationLevel.STATION_LEAD,
            )
            IncidentUpdate.objects.create(
                incident=inc,
                author=users["maitri_engineer"],
                status_after=Incident.Status.ESCALATED,
                note="Initial incident report submitted. Backup HF/Iridium channel confirmed active.",
            )

        # 9. Telemetry Readings (fresh manual, sample-labelled, and stale demo records)
        if not TelemetryReading.objects.exists():
            TelemetryReading.objects.create(
                station=maitri,
                metric=TelemetryReading.Metric.AMBIENT_TEMP,
                value=-22.4,
                unit="°C",
                source=TelemetryReading.Source.SAMPLE,
                data_quality=TelemetryReading.DataQuality.SAMPLE,
                observed_at=now - timedelta(minutes=25),
                recorded_by=users["maitri_engineer"],
                notes="Illustrative sample observation.",
            )
            TelemetryReading.objects.create(
                station=maitri,
                metric=TelemetryReading.Metric.AMBIENT_TEMP,
                value=-24.1,
                unit="°C",
                source=TelemetryReading.Source.SAMPLE,
                data_quality=TelemetryReading.DataQuality.SAMPLE,
                observed_at=now - timedelta(hours=2),
                recorded_by=users["maitri_engineer"],
                notes="Illustrative sample observation.",
            )
            TelemetryReading.objects.create(
                station=maitri,
                metric=TelemetryReading.Metric.WIND_SPEED,
                value=54.0,
                unit="km/h",
                source=TelemetryReading.Source.MANUAL,
                data_quality=TelemetryReading.DataQuality.VERIFIED,
                observed_at=now - timedelta(hours=10),  # Stale (>6h)
                recorded_by=users["maitri_engineer"],
                notes="Manual anemometer reading (aged >6h to demonstrate stale indicator).",
            )
            TelemetryReading.objects.create(
                station=bharati,
                metric=TelemetryReading.Metric.POWER_LOAD,
                value=118.5,
                unit="kW",
                source=TelemetryReading.Source.SAMPLE,
                data_quality=TelemetryReading.DataQuality.SAMPLE,
                observed_at=now - timedelta(minutes=40),
                recorded_by=users["bharati_manager"],
                notes="Illustrative sample power load.",
            )

        # 10. Offline Sync Queue Item
        SyncQueueItem.objects.get_or_create(
            client_generated_id="OFFLINE-MAI-DEMO01",
            defaults={
                "station": maitri,
                "entity_type": "TelemetryReading",
                "payload_summary": "Staged offline Cabin Temp 19.8 °C during satellite maintenance window",
                "payload_json": {
                    "metric": TelemetryReading.Metric.CABIN_TEMP,
                    "value": 19.8,
                    "unit": "°C",
                    "source": TelemetryReading.Source.MANUAL,
                    "observed_at": (now - timedelta(hours=1)).isoformat(),
                },
                "status": SyncQueueItem.Status.PENDING,
                "created_by": users["maitri_engineer"],
            },
        )

        # 11. Sample Document
        if not Document.objects.exists():
            doc = Document(
                station=None,
                is_global=True,
                title="Antarctic Environmental Stewardship & Waste Handling Checklist (Academic Demo)",
                category=Document.Category.ENVIRONMENTAL,
                description="Reference checklist aligned with Antarctic Treaty Environmental Protocol principles.",
                uploaded_by=users["hq_admin"],
                is_approved=True,
            )
            sample_text = (
                "POLAR OPS - ACADEMIC DEMO DOCUMENT\n"
                "Environmental & Waste Handling Checklist\n"
                "1. Segregate hazardous battery/fuel waste in sealed drums.\n"
                "2. Log all fuel transfers in Inventory Movements.\n"
                "3. Follow official NCPOR station protocols for emergencies.\n"
            )
            doc.file.save("environmental_checklist_demo.txt", ContentFile(sample_text.encode("utf-8")), save=False)
            doc.file_size = len(sample_text)
            doc.save()

        # 12. Initial Notification & Audit Event
        if not Notification.objects.exists():
            Notification.objects.create(
                recipient=users["maitri_manager"],
                station=maitri,
                title="Low Stock Alert: Generator Primary Fuel Filter Kit",
                message="MAI-SPR-FLT is at 4.00 Units (threshold: 6.00 Units).",
                level=Notification.Level.WARNING,
                link_url="/inventory/",
            )
            Notification.objects.create(
                recipient=users["hq_admin"],
                station=maitri,
                title="[HIGH] Incident INC-MAI-0001 — Maitri",
                message="Intermittent Ku-band packet loss during katabatic winds.",
                level=Notification.Level.CRITICAL,
                link_url="/incidents/",
            )

        if not AuditEvent.objects.exists():
            AuditEvent.objects.create(
                actor=users["hq_admin"],
                actor_username="hq_admin",
                station=maitri,
                action="SYSTEM_SEEDED",
                object_type="Station",
                object_id=str(maitri.id),
                summary="Initialized POLAR OPS academic demonstration dataset for Maitri and Bharati.",
            )

        # 13. Enrich telemetry trends, IoT generator temp & predictive maintenance alerts + Comms Log
        if not TelemetryReading.objects.filter(station=maitri, metric=TelemetryReading.Metric.POWER_LOAD).exists():
            for idx, (temp_v, pwr_v, gen_t) in enumerate([
                (-24.8, 128.0, 72.0),
                (-23.6, 134.5, 75.5),
                (-21.9, 141.0, 80.2),
                (-20.4, 149.2, 86.4),
            ]):
                ts = now - timedelta(hours=(4 - idx))
                TelemetryReading.objects.create(
                    station=maitri,
                    metric=TelemetryReading.Metric.AMBIENT_TEMP,
                    value=temp_v,
                    unit="°C",
                    source=TelemetryReading.Source.SAMPLE,
                    data_quality=TelemetryReading.DataQuality.SAMPLE,
                    observed_at=ts,
                    recorded_by=users["maitri_engineer"],
                    notes="Sample environmental series for Command Center chart.",
                )
                TelemetryReading.objects.create(
                    station=maitri,
                    asset=gen1,
                    metric=TelemetryReading.Metric.POWER_LOAD,
                    value=pwr_v,
                    unit="kW",
                    source=TelemetryReading.Source.SAMPLE,
                    data_quality=TelemetryReading.DataQuality.SAMPLE,
                    observed_at=ts,
                    recorded_by=users["maitri_engineer"],
                    notes="Sample power consumption series.",
                )
                TelemetryReading.objects.create(
                    station=maitri,
                    asset=gen1,
                    metric=TelemetryReading.Metric.GENERATOR_TEMP,
                    value=gen_t,
                    unit="°C",
                    source=TelemetryReading.Source.SAMPLE,
                    data_quality=TelemetryReading.DataQuality.SAMPLE,
                    observed_at=ts,
                    recorded_by=users["maitri_engineer"],
                    notes="Simulated ESP32 generator core temperature trend.",
                )
            TelemetryReading.objects.create(
                station=maitri,
                asset=gen1,
                metric=TelemetryReading.Metric.BATTERY_LEVEL,
                value=84.0,
                unit="%",
                source=TelemetryReading.Source.SAMPLE,
                data_quality=TelemetryReading.DataQuality.SAMPLE,
                observed_at=now - timedelta(minutes=15),
                recorded_by=users["maitri_engineer"],
                notes="Simulated battery bank level.",
            )
            TelemetryReading.objects.create(
                station=maitri,
                metric=TelemetryReading.Metric.HUMIDITY,
                value=41.5,
                unit="%",
                source=TelemetryReading.Source.SAMPLE,
                data_quality=TelemetryReading.DataQuality.SAMPLE,
                observed_at=now - timedelta(minutes=15),
                recorded_by=users["maitri_engineer"],
                notes="Simulated humidity sensor.",
            )

        run_predictive_analysis_for_station(maitri)
        run_predictive_analysis_for_station(bharati)

        if not CommunicationLog.objects.exists():
            CommunicationLog.objects.create(
                station=maitri,
                channel=CommunicationLog.Channel.VSAT,
                direction=CommunicationLog.Direction.OUTBOUND,
                correspondent="NCPOR Goa Operations Desk",
                signal_quality="Nominal (-62 dBm)",
                summary="Submitted weekly station logistics and fuel autonomy report.",
                logged_by=users["maitri_manager"],
            )
            CommunicationLog.objects.create(
                station=bharati,
                channel=CommunicationLog.Channel.VHF_LOCAL,
                direction=CommunicationLog.Direction.INTERNAL,
                correspondent="Field Glaciology Team B",
                signal_quality="Clear",
                summary="Confirmed safe return to Bharati living module before wind pickup.",
                logged_by=users["bharati_manager"],
            )

        self.stdout.write(self.style.SUCCESS("POLAR OPS fictional demo data seeded successfully."))
