"""
exportar_json.py
----------------
Obtiene información de DynamoDB (con filtros) y de RDS (con filtros) y
crea UN SOLO archivo JSON que une la información de las dos bases de datos.

El nexo entre ambas es el identificador del material (material_id):
  - RDS aporta los datos "maestros" del material y su departamento.
  - DynamoDB aporta los préstamos pendientes de cada material.
"""
import json
from datetime import datetime

import dynamo_gestion as dy
import rds_gestion as rd
from dynamo_gestion import Attr, Key

ARCHIVO_SALIDA = "exportacion_instituto.json"
PRECIO_MINIMO = 100
ESTADO_PRESTAMO = "pendiente"



def asegurar_datos():
    """
    Deja las dos bases de datos listas (sin repetir trabajo si ya lo están).
    Es idempotente: si todo existe, no cambia nada.
    """
    print("Preparando DynamoDB...")
    dy.crear_todas_las_tablas()
    if not dy.obtener_todos(dy.TABLA_MATERIAL):
        dy.insertar_datos_iniciales()

    print("Preparando RDS...")
    rd.preparar_rds()



def leer_dynamodb():
    """Datos de DynamoDB con filtros."""
    print(f"Leyendo DynamoDB (material con precio > {PRECIO_MINIMO} "
          f"y préstamos '{ESTADO_PRESTAMO}')...")

    # Filtro 1: scan de material con precio mayor que el mínimo
    material = dy.scan_filtrado(
        dy.TABLA_MATERIAL, Attr("precio").gt(PRECIO_MINIMO))

    # Filtro 2: préstamos por estado, usando el índice GLOBAL (query)
    prestamos = dy.consultar_indice(
        dy.TABLA_PRESTAMOS, dy.INDICE_GLOBAL_ESTADO,
        Key("estado").eq(ESTADO_PRESTAMO))

    return {
        "material": dy.convertir_decimales(material),
        "prestamos": dy.convertir_decimales(prestamos),
    }



def leer_rds():
    """Datos de RDS con filtros."""
    print(f"Leyendo RDS (material con precio >= {PRECIO_MINIMO} "
          f"y préstamos '{ESTADO_PRESTAMO}')...")
    return {
        "material": rd.consulta_material(precio_minimo=PRECIO_MINIMO),
        "prestamos": rd.consulta_prestamos(ESTADO_PRESTAMO),
        "resumen_departamentos": rd.consulta_resumen_departamentos(),
    }



def unir(datos_dynamo, datos_rds):
    """
    Une por material_id: cada material de RDS (con su departamento) lleva
    dentro los préstamos pendientes que hay en DynamoDB.
    """
    prestamos_por_material = {}
    for p in datos_dynamo["prestamos"]:
        prestamos_por_material.setdefault(p["material_id"], []).append({
            "fecha_prestamo": p["fecha_prestamo"],
            "alumno": p.get("alumno"),
            "estado": p.get("estado"),
        })

    unificado = []
    for m in datos_rds["material"]:
        unificado.append({
            "material_id": m["material_id"],
            "material": m["material"],
            "precio": m["precio"],
            "cantidad": m["cantidad"],
            "departamento": {
                "id": m["departamento_id"],
                "nombre": m["departamento"],
            },
            # Información que viene de DynamoDB:
            "prestamos_pendientes_dynamodb": prestamos_por_material.get(
                m["material_id"], []),
        })
    return unificado



def main():
    asegurar_datos()

    datos_dynamo = leer_dynamodb()
    datos_rds = leer_rds()
    unificado = unir(datos_dynamo, datos_rds)

    resultado = {
        "metadatos": {
            "fecha_exportacion": datetime.now().isoformat(timespec="seconds"),
            "fuentes": ["DynamoDB", "RDS (MariaDB)"],
            "filtros": {
                "precio_minimo": PRECIO_MINIMO,
                "estado_prestamo": ESTADO_PRESTAMO,
            },
        },
        "dynamodb": datos_dynamo,
        "rds": datos_rds,
        "unificado": unificado,
    }

    with open(ARCHIVO_SALIDA, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"\nArchivo creado: {ARCHIVO_SALIDA}")
    print(f"  - Materiales de DynamoDB : {len(datos_dynamo['material'])}")
    print(f"  - Préstamos de DynamoDB  : {len(datos_dynamo['prestamos'])}")
    print(f"  - Materiales de RDS      : {len(datos_rds['material'])}")
    print(f"  - Préstamos de RDS       : {len(datos_rds['prestamos'])}")
    print(f"  - Registros unificados   : {len(unificado)}")



if __name__ == "__main__":
    main()