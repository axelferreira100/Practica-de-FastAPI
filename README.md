# API de Productos con FastAPI

Práctico de backend para aplicar lo estudiado con Python y FastAPI. La API permite gestionar productos, proteger las operaciones de escritura y recibir un CSV para procesarlo en segundo plano.

## Qué Incluye

- **Productos:** alta, consulta, modificación y eliminación con persistencia en SQLite mediante SQLModel.
- **Autenticación:** inicio de sesión con OAuth2 y JWT. La contraseña de demostración se verifica con Argon2.
- **Carga de CSV:** la API recibe un archivo, responde con `202 Accepted` y permite consultar el estado y la cantidad de filas procesadas.
- **Pruebas automatizadas:** tres pruebas con `pytest` que cubren el CRUD, la autenticación y validación de datos, y el procesamiento de un CSV.

## Cómo Ejecutarlo

Con Python y [uv](https://docs.astral.sh/uv/getting-started/installation/) instalados, ejecutá estos comandos desde la raíz del proyecto:

```bash
uv sync
uv run fastapi dev main.py
```

Abrí [Swagger UI](http://127.0.0.1:8000/docs) para consultar y probar las rutas.

## Inicio de Sesión

En Swagger UI, hacé clic en **Authorize** y usá estas credenciales de demostración:

- **Usuario:** `demo`
- **Contraseña:** `demo-fastapi`

Las consultas de productos son públicas. Para crear, modificar o eliminar productos, subir archivos y consultar su procesamiento, se requiere un token.

## Probar la Carga de un CSV

1. Iniciá sesión con **Authorize**.
2. Subí `productos.csv` desde `POST /archivos`.
3. La API devuelve `202 Accepted` y la URL de consulta en la cabecera `Location`.
4. Consultá `GET /procesamientos/{proceso_id}` con el ID devuelto. Al terminar, el archivo de ejemplo muestra:

```json
{
  "estado": "completado",
  "filas": 5
}
```

La tarea cuenta las filas del CSV después de enviar la respuesta. El archivo de ejemplo contiene datos ficticios.

## Ejecutar las Pruebas

```bash
uv run pytest
```

Las pruebas usan una base SQLite temporal y se pueden ejecutar sin iniciar Uvicorn.

## Archivos Principales

| Archivo | Contenido |
| --- | --- |
| `main.py` | Aplicación, rutas y procesamiento del CSV. |
| `test_main.py` | Pruebas automatizadas. |
| `productos.csv` | Archivo ficticio para probar la carga. |
| `pyproject.toml` y `uv.lock` | Dependencias del proyecto y sus versiones. |

Los productos se conservan en SQLite. El estado de las tareas se guarda en memoria y se pierde cuando se reinicia la aplicación.