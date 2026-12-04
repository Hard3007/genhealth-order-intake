from __future__ import annotations

FULL_ORDER = {
    "patient_first_name": "Ada",
    "patient_last_name": "Lovelace",
    "patient_dob": "1980-12-10",
    "provider_name": "Grace Hopper",
    "provider_npi": "1234567893",
}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_complete_order(client):
    r = client.post("/orders", json=FULL_ORDER)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "complete"
    assert body["issues"] == []
    assert body["patient_dob"] == "1980-12-10"
    assert body["provider_npi"] == "1234567893"


def test_create_with_missing_fields_needs_review(client):
    r = client.post("/orders", json={"patient_first_name": "Ada"})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "needs_review"
    missing = {(i["field"], i["code"], i["level"]) for i in body["issues"]}
    assert missing == {
        ("patient_last_name", "missing", "error"),
        ("patient_dob", "missing", "error"),
        ("provider_name", "missing", "error"),
        ("provider_npi", "missing", "error"),
    }


def test_blank_string_counts_as_missing(client):
    body = client.post("/orders", json={**FULL_ORDER, "provider_name": "   "}).json()
    assert body["provider_name"] is None
    assert body["status"] == "needs_review"


def test_unknown_field_rejected(client):
    r = client.post("/orders", json={**FULL_ORDER, "status": "complete"})
    assert r.status_code == 422


def test_get_list_patch_delete(client):
    created = client.post("/orders", json={"patient_first_name": "Ada"}).json()
    oid = created["id"]

    assert client.get(f"/orders/{oid}").json()["id"] == oid
    assert [o["id"] for o in client.get("/orders").json()] == [oid]

    patched = client.patch(f"/orders/{oid}", json={k: v for k, v in FULL_ORDER.items() if k != "patient_first_name"})
    assert patched.status_code == 200
    body = patched.json()
    assert body["status"] == "complete"
    assert body["issues"] == []
    assert body["patient_first_name"] == "Ada"  # untouched field kept

    assert client.delete(f"/orders/{oid}").status_code == 204
    assert client.get(f"/orders/{oid}").status_code == 404
    assert client.delete(f"/orders/{oid}").status_code == 404


def test_patch_only_revalidates_sent_fields(client):
    oid = client.post("/orders", json=FULL_ORDER).json()["id"]
    body = client.patch(f"/orders/{oid}", json={"provider_npi": None}).json()
    assert body["status"] == "needs_review"
    assert [(i["field"], i["code"]) for i in body["issues"]] == [("provider_npi", "missing")]


def test_list_pagination(client):
    ids = [client.post("/orders", json=FULL_ORDER).json()["id"] for _ in range(3)]
    page = client.get("/orders", params={"limit": 2}).json()
    assert [o["id"] for o in page] == ids[::-1][:2]
    page2 = client.get("/orders", params={"limit": 2, "offset": 2}).json()
    assert [o["id"] for o in page2] == [ids[0]]
    assert client.get("/orders", params={"limit": 0}).status_code == 422


def test_missing_order_is_404(client):
    assert client.get("/orders/999").status_code == 404
    assert client.patch("/orders/999", json={}).status_code == 404


# --- validators on create/PATCH ---------------------------------------------------


def test_create_normalizes_values(client):
    body = client.post(
        "/orders",
        json={
            "patient_first_name": "MARIE",
            "patient_last_name": "CURIE",
            "patient_dob": "12/05/1950",
            "provider_name": "Arjun Raj D.P.M",
            "provider_npi": "123-456-7893",
        },
    ).json()
    assert body["patient_first_name"] == "Marie"
    assert body["patient_last_name"] == "Curie"
    assert body["patient_dob"] == "1950-12-05"
    assert body["provider_name"] == "Arjun Raj"
    assert body["provider_npi"] == "1234567893"
    assert body["status"] == "complete"


def test_human_malformed_value_is_rejected_not_nulled(client):
    r = client.post("/orders", json={**FULL_ORDER, "provider_npi": "12345", "patient_dob": "2/30/1990"})
    assert r.status_code == 422
    issues = r.json()["detail"]["issues"]
    assert {(i["field"], i["code"]) for i in issues} == {("provider_npi", "malformed"), ("patient_dob", "invalid_date")}
    assert client.get("/orders").json() == []

    oid = client.post("/orders", json=FULL_ORDER).json()["id"]
    r = client.patch(f"/orders/{oid}", json={"patient_last_name": "L0velace"})
    assert r.status_code == 422
    assert client.get(f"/orders/{oid}").json()["patient_last_name"] == "Lovelace"  # unchanged


def test_warned_values_are_kept_and_can_be_confirmed(client):
    body = client.post("/orders", json={**FULL_ORDER, "provider_npi": "9182734556", "patient_dob": "12/05/1900"}).json()
    oid = body["id"]
    assert body["status"] == "needs_review"
    assert body["provider_npi"] == "9182734556"
    assert {(i["field"], i["code"], i["level"]) for i in body["issues"]} == {
        ("patient_dob", "age_over_120", "warning"),
        ("provider_npi", "checksum_failed", "warning"),
    }

    body = client.patch(f"/orders/{oid}", json={"confirm_warnings": ["provider_npi"]}).json()
    assert [(i["field"], i["code"]) for i in body["issues"]] == [("patient_dob", "age_over_120")]
    assert [(c["field"], c["code"]) for c in body["confirmed_warnings"]] == [("provider_npi", "checksum_failed")]
    assert body["status"] == "needs_review"

    body = client.patch(f"/orders/{oid}", json={"confirm_warnings": ["patient_dob"]}).json()
    assert body["issues"] == []
    assert body["status"] == "complete"
    assert body["provider_npi"] == "9182734556"


def test_changing_a_confirmed_field_discards_the_confirmation(client):
    oid = client.post("/orders", json={**FULL_ORDER, "provider_npi": "9182734556"}).json()["id"]
    client.patch(f"/orders/{oid}", json={"confirm_warnings": ["provider_npi"]})
    body = client.patch(f"/orders/{oid}", json={"provider_npi": "9182734557"}).json()
    assert body["confirmed_warnings"] == []
    assert [(i["field"], i["code"]) for i in body["issues"]] == [("provider_npi", "checksum_failed")]


def test_errors_cannot_be_confirmed(client):
    oid = client.post("/orders", json={**FULL_ORDER, "provider_npi": None}).json()["id"]
    body = client.patch(f"/orders/{oid}", json={"confirm_warnings": ["provider_npi"]}).json()
    assert [(i["field"], i["code"]) for i in body["issues"]] == [("provider_npi", "missing")]
    assert body["status"] == "needs_review"


def test_confirm_unknown_field_rejected(client):
    oid = client.post("/orders", json=FULL_ORDER).json()["id"]
    assert client.patch(f"/orders/{oid}", json={"confirm_warnings": ["ssn"]}).status_code == 422
