import pytest
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import main

@pytest.fixture
def cliente(tmp_path, monkeypatch):
    base = tmp_path / "pruebas.db"
    engine = create_engine(
        f"sqlite:///{base.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "CARPETA_ARCHIVOS", tmp_path / "archivos")
    monkeypatch.setattr(main, "procesamientos", {})

    with TestClient(main.app) as client:
        yield client

    engine.dispose()

@pytest.fixture
def auth(cliente):
    respuesta = cliente.post(
        "/token",
        data={"username": "demo", "password": "demo-fastapi"},
    )
    assert respuesta.status_code == 200
    return {"Authorization": f"Bearer {respuesta.json()['access_token']}"}

def test_crud(cliente, auth):
    respuesta = cliente.post(
        "/productos",
        json={"nombre": "Cuaderno", "precio": 120},
        headers=auth,
    )
    assert respuesta.status_code == 201
    ruta = respuesta.headers["Location"]
    producto_id = respuesta.json()["id"]

    assert cliente.get("/productos").json() == [
        {"id": producto_id, "nombre": "Cuaderno", "precio": 120}
    ]

    respuesta = cliente.put(
        ruta, json={"nombre": "Cuaderno A4", "precio": 150}, headers=auth
    )
    assert respuesta.status_code == 200

    respuesta = cliente.patch(ruta, json={"precio": 170}, headers=auth)
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "id": producto_id,
        "nombre": "Cuaderno A4",
        "precio": 170,
    }

    consulta = cliente.get(ruta)
    cabeceras = cliente.head(ruta)
    assert cabeceras.status_code == 200
    assert cabeceras.content == b""
    assert cabeceras.headers["Content-Length"] == consulta.headers["Content-Length"]

    opciones = cliente.options(ruta)
    assert opciones.status_code == 204
    assert "PATCH" in opciones.headers["Allow"]

    borrado = cliente.delete(ruta, headers=auth)
    assert borrado.status_code == 204
    assert borrado.content == b""
    assert cliente.get(ruta).status_code == 404

def test_autenticacion_y_validacion(cliente, auth):
    producto = {"nombre": "Lápiz", "precio": 30}

    assert cliente.post("/productos", json=producto).status_code == 401
    respuesta = cliente.post(
        "/productos",
        json={"nombre": "Lápiz", "precio": -5},
        headers=auth,
    )
    assert respuesta.status_code == 422

def test_subir_y_procesar_csv(cliente, auth):
    respuesta = cliente.post(
        "/archivos",
        files={"archivo": ("datos.csv", b"nombre,precio\nLapiz,30\n", "text/csv")},
        headers=auth,
    )

    assert respuesta.status_code == 202
    assert respuesta.json()["estado"] == "pendiente"

    resultado = cliente.get(respuesta.headers["Location"], headers=auth)
    assert resultado.status_code == 200
    assert resultado.json() == {"estado": "completado", "filas": 1}