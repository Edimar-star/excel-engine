from fastapi.testclient import TestClient
from api.app import app
from api.presets import PRESETS

client = TestClient(app)


def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_presets_and_run():
    res = client.get("/api/presets")
    assert res.status_code == 200
    assert len(res.json()["presets"]) >= 2

    yaml_cfg = PRESETS["ecommerce-sales"]["config_yaml"]
    run_res = client.post("/api/presets/ecommerce-sales/run", json={"config_yaml": yaml_cfg})
    assert run_res.status_code == 200
    body = run_res.json()
    assert len(body["rows"]) == 4
    assert body["rows"][0]["country"] == "Colombia"
    assert body["rows"][0]["customer_tier"] == "ENTERPRISE"


def test_api_blocks_rce_in_yaml():
    bad_yaml = PRESETS["ecommerce-sales"]["config_yaml"].replace("arg0 + arg1", "__import__('os').system('id')")
    res = client.post("/api/presets/ecommerce-sales/run", json={"config_yaml": bad_yaml})
    assert res.status_code == 422


def test_download_preset_excel():
    yaml_cfg = PRESETS["ecommerce-sales"]["config_yaml"]
    res = client.post("/api/presets/ecommerce-sales/download", json={"config_yaml": yaml_cfg})
    assert res.status_code == 200
    assert "spreadsheetml" in res.headers["content-type"]
    assert len(res.content) > 1000


def test_painting_inventory_preset_and_inspect():
    yaml_cfg = PRESETS["painting-inventory"]["config_yaml"]
    run_res = client.post("/api/presets/painting-inventory/run", json={"config_yaml": yaml_cfg})
    assert run_res.status_code == 200
    body = run_res.json()
    assert len(body["rows"]) == 8
    assert body["rows"][2]["batch_date_iso"] == "2025-10-18"
    assert body["rows"][4]["audit_class"] == "REVIEW_COST"

    csv_payload = b"SKU_ID,BATCH_DATE,UNIT_COST,QTY\nPNT-1,2025-10-14,42.5,10\n"
    insp = client.post("/api/inspect", files={"file": ("sample.csv", csv_payload, "text/csv")})
    assert insp.status_code == 200
    data = insp.json()
    assert data["total_rows"] == 1
    assert data["columns"] == ["SKU_ID", "BATCH_DATE", "UNIT_COST", "QTY"]
    assert "sources:" in data["starter_yaml"]