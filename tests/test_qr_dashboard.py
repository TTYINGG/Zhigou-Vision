from pathlib import Path

from tests.authenticated_app import create_app


def test_dashboard_hides_unavailable_qr_controls(tmp_path):
    app = create_app(tmp_path / "cart.db", start_serial=False)
    client = app.test_client()
    html = client.get("/").get_data(as_text=True)
    source = Path("static/app.js").read_text(encoding="utf-8")

    assert 'id="qr-status"' not in html
    assert 'id="qr-last"' not in html
    assert "remove-qr" not in source
    assert "qr_quantity" not in source
    assert "视觉识别" in source
    assert "二维码" not in source
