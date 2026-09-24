from io import BytesIO
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from zhigou.api.app import create_app


def test_health_reports_usb_without_login_but_never_exposes_cart_or_frames(tmp_path):
    app = create_app(tmp_path / 'diagnostics.db')
    with TestClient(app) as client:
        app.extensions['serial_reader'] = SimpleNamespace(
            status=lambda: {'enabled': True, 'configured_port': 'COM5', 'active_port': 'COM5'},
            stop=lambda: None,
        )
        runtime = app.extensions['cart_runtime']
        runtime.update_device(connected=True, port='COM5', wifi_connected=False)
        picture = BytesIO()
        Image.new('RGB', (32, 24), 'white').save(picture, format='JPEG')
        app.extensions['camera_store'].update(picture.getvalue())
        data = client.get('/api/health').json()
        assert 'hardware' in data
        hardware = data['hardware']
        assert hardware['device']['connected'] is True
        assert hardware['serial_reader']['active_port'] == 'COM5'
        assert hardware['camera']['available'] is True
        assert hardware['camera']['width'] == 32
        assert hardware['device']['wifi_connected'] is False
        assert set(hardware['device']) <= {'connected', 'port', 'responsive', 'inference_ok', 'wifi_connected', 'wifi_ip', 'error'}
        assert not ({'cart', 'orders', 'user', 'last_snapshot'} & set(data))
        assert client.get('/api/state').status_code == 401
        assert client.get('/api/camera/frame').status_code == 401
