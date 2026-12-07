import csv
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import token_hex
from typing import Annotated
from uuid import uuid4

import jwt
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Response,
    UploadFile,
)
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pydantic import BaseModel
from sqlmodel import Field, Session, SQLModel, create_engine, select

engine = create_engine(
    "sqlite:///productos.db",
    connect_args={"check_same_thread": False},
)

CARPETA_ARCHIVOS = Path("archivos")
LIMITE_ARCHIVO = 5 * 1024 * 1024
CLAVE_JWT = os.getenv("PRACTICA_JWT_SECRET") or token_hex(32)
ALGORITMO = "HS256"

# Cuenta ficticia para probar el inicio de sesión en Swagger UI.
USUARIO_DEMO = "demo"
password_hash = PasswordHash.recommended()
HASH_DEMO = password_hash.hash("demo-fastapi")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

procesamientos: dict[str, dict] = {}

class ProductoBase(SQLModel):
    nombre: str = Field(min_length=1)
    precio: float = Field(gt=0)

class Producto(ProductoBase, table=True):
    id: int | None = Field(default=None, primary_key=True)

class ProductoCrear(ProductoBase):
    pass

class ProductoPublico(ProductoBase):
    id: int

class ProductoActualizar(SQLModel):
    nombre: str | None = Field(default=None, min_length=1)
    precio: float | None = Field(default=None, gt=0)

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    SQLModel.metadata.create_all(engine)
    yield

app = FastAPI(
    title="Práctica Final de FastAPI",
    lifespan=lifespan,
    telemetry={"logs": False},
)

def obtener_sesion() -> Iterator[Session]:
    with Session(engine) as sesion:
        yield sesion

Sesion = Annotated[Session, Depends(obtener_sesion)]

def error_autenticacion() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Credenciales o token inválidos",
        headers={"WWW-Authenticate": "Bearer"},
    )

def obtener_usuario(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> str:
    try:
        datos = jwt.decode(
            token,
            CLAVE_JWT,
            algorithms=[ALGORITMO],
            options={"require": ["sub", "exp"]},
        )
    except InvalidTokenError as error:
        raise error_autenticacion() from error

    if datos["sub"] != USUARIO_DEMO:
        raise error_autenticacion()

    return datos["sub"]

Usuario = Annotated[str, Depends(obtener_usuario)]

@app.post("/token", response_model=Token)
def iniciar_sesion(
    formulario: Annotated[OAuth2PasswordRequestForm, Depends()],
):
    password_valida = password_hash.verify(formulario.password, HASH_DEMO)
    if formulario.username != USUARIO_DEMO or not password_valida:
        raise error_autenticacion()

    vencimiento = datetime.now(timezone.utc) + timedelta(minutes=30)
    token = jwt.encode(
        {"sub": formulario.username, "exp": vencimiento},
        CLAVE_JWT,
        algorithm=ALGORITMO,
    )
    return Token(access_token=token)

def buscar_producto(producto_id: int, sesion: Session) -> Producto:
    producto = sesion.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto

@app.get("/")
def inicio():
    return {"mensaje": "API de productos funcionando"}

@app.get("/productos", response_model=list[ProductoPublico])
def listar_productos(sesion: Sesion):
    return sesion.exec(select(Producto).order_by(Producto.id)).all()

@app.get("/productos/{producto_id}", response_model=ProductoPublico)
def obtener_producto(producto_id: int, sesion: Sesion):
    return buscar_producto(producto_id, sesion)

@app.post("/productos", response_model=ProductoPublico, status_code=201)
def crear_producto(
    datos: ProductoCrear,
    respuesta: Response,
    sesion: Sesion,
    usuario: Usuario,
):
    producto = Producto.model_validate(datos)
    sesion.add(producto)
    sesion.commit()
    sesion.refresh(producto)
    respuesta.headers["Location"] = f"/productos/{producto.id}"
    return producto

@app.put("/productos/{producto_id}", response_model=ProductoPublico)
def reemplazar_producto(
    producto_id: int,
    datos: ProductoCrear,
    sesion: Sesion,
    usuario: Usuario,
):
    producto = buscar_producto(producto_id, sesion)
    producto.sqlmodel_update(datos.model_dump())
    sesion.commit()
    sesion.refresh(producto)
    return producto

@app.patch("/productos/{producto_id}", response_model=ProductoPublico)
def actualizar_producto(
    producto_id: int,
    datos: ProductoActualizar,
    sesion: Sesion,
    usuario: Usuario,
):
    producto = buscar_producto(producto_id, sesion)
    cambios = datos.model_dump(exclude_unset=True)

    if any(valor is None for valor in cambios.values()):
        raise HTTPException(
            status_code=422,
            detail="El nombre y el precio no pueden ser null",
        )

    producto.sqlmodel_update(cambios)
    sesion.commit()
    sesion.refresh(producto)
    return producto

@app.delete("/productos/{producto_id}", status_code=204)
def eliminar_producto(producto_id: int, sesion: Sesion, usuario: Usuario):
    producto = buscar_producto(producto_id, sesion)
    sesion.delete(producto)
    sesion.commit()
    return Response(status_code=204)

@app.head("/productos/{producto_id}")
def consultar_cabeceras(producto_id: int, sesion: Sesion):
    producto = buscar_producto(producto_id, sesion)
    datos = ProductoPublico.model_validate(producto).model_dump(mode="json")
    respuesta_get = JSONResponse(datos)
    return Response(status_code=200, headers=dict(respuesta_get.headers))

@app.options("/productos/{producto_id}", status_code=204)
def consultar_metodos():
    return Response(
        status_code=204,
        headers={"Allow": "GET, HEAD, PUT, PATCH, DELETE, OPTIONS"},
    )

def procesar_csv(proceso_id: str, ruta: Path) -> None:
    procesamientos[proceso_id] = {"estado": "procesando"}

    try:
        with ruta.open(encoding="utf-8-sig", newline="") as archivo:
            lector = csv.DictReader(archivo, strict=True)
            if lector.fieldnames is None:
                raise ValueError("CSV sin encabezado")

            filas = sum(1 for _ in lector)

        procesamientos[proceso_id] = {"estado": "completado", "filas": filas}
    except (OSError, UnicodeError, csv.Error, ValueError):
        procesamientos[proceso_id] = {
            "estado": "error",
            "detalle": "No se pudo leer el CSV",
        }

@app.post("/archivos", status_code=202)
def subir_csv(
    archivo: UploadFile,
    tareas: BackgroundTasks,
    respuesta: Response,
    usuario: Usuario,
):
    if not (archivo.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Se espera un archivo .csv")

    CARPETA_ARCHIVOS.mkdir(exist_ok=True)
    proceso_id = uuid4().hex
    ruta = CARPETA_ARCHIVOS / f"{proceso_id}.csv"

    try:
        total = 0
        with ruta.open("xb") as destino:
            while bloque := archivo.file.read(64 * 1024):
                total += len(bloque)
                if total > LIMITE_ARCHIVO:
                    raise HTTPException(status_code=413, detail="Máximo 5 MiB")
                destino.write(bloque)
    except HTTPException:
        ruta.unlink(missing_ok=True)
        raise
    except OSError as error:
        ruta.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail="No se pudo guardar el archivo",
        ) from error

    procesamientos[proceso_id] = {"estado": "pendiente"}
    tareas.add_task(procesar_csv, proceso_id, ruta)

    respuesta.headers["Location"] = f"/procesamientos/{proceso_id}"
    return {"id": proceso_id, "estado": "pendiente"}

@app.get("/procesamientos/{proceso_id}")
def consultar_procesamiento(proceso_id: str, usuario: Usuario):
    proceso = procesamientos.get(proceso_id)
    if proceso is None:
        raise HTTPException(status_code=404, detail="Procesamiento no encontrado")
    return proceso