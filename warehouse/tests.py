from django.core.management import call_command
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from accounts.models import User
from warehouse.models import Pallet, Shuttle

PAYLOAD = {"number": "t-1", "barcode": "BC-1", "product_name": "Widget", "quantity": 5, "location": "B2"}


class Base(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("adm", password="AdminPass-12345", role="admin")
        self.aud = User.objects.create_user("aud", password="AuditPass-12345", role="auditor")
        self.tech = User.objects.create_user("tec", password="TechPass-12345", role="technician")

    def as_user(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=user)[0].key}")


class StockTests(Base):
    def test_requires_auth(self):
        self.assertEqual(self.client.get("/api/warehouse/").status_code, 401)

    def test_grid_shape(self):
        self.as_user(self.aud)
        data = self.client.get("/api/warehouse/").json()
        self.assertEqual(len(data["locations"]), 25)
        self.assertEqual(data["summary"], {"capacity": 24, "occupied": 0, "free": 24})
        self.assertEqual(data["locations"][0]["state"], "transfer")

    def test_load_unload_cycle(self):
        self.as_user(self.tech)
        r = self.client.post("/api/warehouse/load/", PAYLOAD, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["warehouse"]["summary"]["occupied"], 1)
        self.assertEqual(r.json()["pallet"]["number"], "T-1")  # normalised
        r = self.client.post("/api/locations/b2/unload/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Pallet.objects.get().status, "unloaded")
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 409)
        # number/barcode become reusable once unloaded
        self.assertEqual(self.client.post("/api/warehouse/load/", PAYLOAD, format="json").status_code, 201)

    def test_rejections(self):
        self.as_user(self.tech)
        self.client.post("/api/warehouse/load/", PAYLOAD, format="json")
        cases = [
            ({**PAYLOAD, "number": "t-2", "barcode": "BC-2"}, 409, "location_occupied"),
            ({**PAYLOAD, "location": "C3"}, 409, "duplicate_pallet"),
            ({**PAYLOAD, "location": "C3", "number": "t-2"}, 409, "duplicate_barcode"),
            ({**PAYLOAD, "location": "A1", "number": "t-2", "barcode": "x"}, 400, "invalid_destination"),
            ({**PAYLOAD, "location": "F9"}, 400, "validation_error"),
            ({**PAYLOAD, "quantity": 0}, 400, "validation_error"),
            ({**PAYLOAD, "quantity": "abc"}, 400, "validation_error"),
            ({**PAYLOAD, "quantity": True}, 400, "validation_error"),
            ({**PAYLOAD, "product_name": "   "}, 400, "validation_error"),
        ]
        for body, status, code in cases:
            r = self.client.post("/api/warehouse/load/", body, format="json")
            self.assertEqual((r.status_code, r.json()["code"]), (status, code), body)
        self.assertEqual(Pallet.objects.filter(status="in_stock").count(), 1)
        self.assertEqual(self.client.post("/api/locations/A1/unload/").status_code, 400)

    def test_shuttle_fault_blocks_operations(self):
        Shuttle.objects.filter().update(status="fault")
        self.as_user(self.tech)
        self.assertEqual(self.client.post("/api/warehouse/load/", PAYLOAD, format="json").status_code, 503)


class PermissionTests(Base):
    def test_matrix(self):
        expect = {  # (method, url): {user: status}
            ("post", "/api/warehouse/load/"): {"aud": 403, "tec": 201, "adm": 201},
            ("get", "/api/dashboard/"): {"aud": 200, "tec": 403, "adm": 200},
            ("get", "/api/users/"): {"aud": 403, "tec": 403, "adm": 200},
            ("get", "/api/shuttle/"): {"aud": 200, "tec": 200, "adm": 200},
            ("get", "/api/warehouse/"): {"aud": 200, "tec": 200, "adm": 200},
        }
        for (method, url), per in expect.items():
            for key, status in per.items():
                self.as_user(getattr(self, {"aud": "aud", "tec": "tech", "adm": "admin"}[key]))
                body = {**PAYLOAD, "number": f"n-{key}", "barcode": f"b-{key}", "location": {"tec": "B2", "adm": "C2"}.get(key, "D2")} if method == "post" else None
                r = getattr(self.client, method)(url, body, format="json") if body else getattr(self.client, method)(url)
                self.assertEqual(r.status_code, status, (method, url, key))

    def test_auditor_cannot_unload(self):
        self.as_user(self.aud)
        self.assertEqual(self.client.post("/api/locations/B2/unload/").status_code, 403)


class UserAdminTests(Base):
    def test_lifecycle(self):
        self.as_user(self.admin)
        r = self.client.post("/api/users/", {"username": "newtech", "password": "Sup3r-secret-pw", "role": "technician"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        uid = r.json()["id"]
        self.assertEqual(self.client.post("/api/users/", {"username": "NewTech", "password": "Sup3r-secret-pw", "role": "auditor"}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/users/", {"username": "x1x", "password": "Sup3r-secret-pw", "role": "admin"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"role": "auditor"}, format="json").json()["role"], "auditor")
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"password": "short"}, format="json").status_code, 400)
        self.client.credentials()
        ok = self.client.post("/api/auth/login/", {"username": "newtech", "password": "Sup3r-secret-pw"}, format="json")
        self.assertEqual(ok.status_code, 200)
        token = ok.json()["token"]
        self.as_user(self.admin)
        self.assertEqual(self.client.delete(f"/api/users/{uid}/").status_code, 204)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)  # token revoked
        self.client.credentials()
        self.assertEqual(self.client.post("/api/auth/login/", {"username": "newtech", "password": "Sup3r-secret-pw"}, format="json").status_code, 401)
        self.as_user(self.admin)
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"is_active": True}, format="json").status_code, 200)

    def test_guards(self):
        self.as_user(self.admin)
        self.assertEqual(self.client.delete(f"/api/users/{self.admin.id}/").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/users/{self.admin.id}/", {"role": "auditor"}, format="json").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/users/{self.admin.id}/", {"password": "Another-pass-123"}, format="json").status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)  # own password reset revokes token
        self.as_user(self.admin)
        other = User.objects.create_user("adm2", password="AdminPass-12345", role="admin")
        self.assertEqual(self.client.delete(f"/api/users/{other.id}/").status_code, 403)

    def test_bad_login(self):
        r = self.client.post("/api/auth/login/", {"username": "adm", "password": "nope"}, format="json")
        self.assertEqual(r.status_code, 401)


class DashboardTests(Base):
    def test_history_seven_days_and_seed_idempotent(self):
        import os
        os.environ.update(EVAL_ADMIN_PASSWORD="AdminPass-12345", EVAL_AUDITOR_PASSWORD="AuditPass-12345", EVAL_TECHNICIAN_PASSWORD="TechPass-12345")
        call_command("seed_demo", verbosity=0)
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Pallet.objects.count(), 14)
        self.assertEqual(User.objects.filter(username="demo_admin").count(), 1)
        self.as_user(self.aud)
        d = self.client.get("/api/dashboard/").json()
        self.assertEqual(len(d["history"]), 7)
        self.assertEqual([h["occupied"] for h in d["history"]], [7, 10, 9, 12, 13, 11, 14])
        self.assertEqual(d["history"][-1]["source"], "live")
        self.assertEqual(d["current"], {**d["current"], "occupied": 14, "free": 10, "capacity": 24})
        for h in d["history"]:
            self.assertEqual(h["occupied"] + h["free"], h["capacity"])
