"""
main.py
-------
Ejecuta TODAS las funcionalidades de DynamoDB y RDS, explicando antes de
cada una qué se va a hacer y mostrando después el resultado.

Uso:
    python main.py                 -> DynamoDB + RDS
    python main.py --solo-dynamo   -> solo DynamoDB
    python main.py --solo-rds      -> solo RDS
"""
import json
import sys

import dynamo_gestion as dy
import rds_gestion as rd
from dynamo_gestion import Attr, Key

contador = {"pasos": 0, "errores": 0}


# ----------------------------------------------------------------------
# Utilidades de presentación
# ----------------------------------------------------------------------
def seccion(texto):
    print("\n" + "#" * 70)
    print(f"#  {texto}")
    print("#" * 70)


def mostrar(datos):
    """Imprime el resultado como JSON legible (convierte Decimal)."""
    limpio = dy.convertir_decimales(datos)
    print(json.dumps(limpio, ensure_ascii=False, indent=2, default=str))


def paso(titulo, explicacion, funcion):
    """
    Cada funcionalidad se ejecuta con este formato:
      - título y explicación de lo que se va a hacer
      - resultado obtenido
    Si algo falla, se muestra el error y el programa continúa.
    """
    contador["pasos"] += 1
    print("\n" + "=" * 70)
    print(f"PASO {contador['pasos']}: {titulo}")
    print("=" * 70)
    print(f"Qué hace: {explicacion}")
    print("-" * 70)
    try:
        resultado = funcion()
        print("Resultado:")
        mostrar(resultado)
    except Exception as e:
        contador["errores"] += 1
        print(f"  [ERROR] {type(e).__name__}: {e}")


# ======================================================================
# PARTE 1: DynamoDB
# ======================================================================
def parte_dynamodb():
    seccion("PARTE 1: DynamoDB (NoSQL clave-valor)")

    # Claves de los registros con los que vamos a trabajar
    k_dep = {"departamento_id": "D01"}
    k_mat = {"departamento_id": "D01", "material_id": "M001"}
    k_pre = {"material_id": "M001", "fecha_prestamo": "2025-01-10"}

    # ---------------- 1. Crear tablas ----------------
    paso("Crear las tablas con sus índices",
         "Crea 3 tablas: 'departamentos' (sin índices), 'material' (con índice "
         "LOCAL PrecioIndex) y 'prestamos' (con índice GLOBAL EstadoFechaIndex). "
         "Si ya existen, no vuelve a crearlas.",
         dy.crear_todas_las_tablas)

    # ---------------- 2. Insertar ----------------
    paso("Insertar 3 registros en cada tabla",
         "Usa put_item para guardar 3 departamentos, 3 materiales y 3 préstamos. "
         "Si el registro ya existe lo sobrescribe, así el script se puede repetir.",
         dy.insertar_datos_iniciales)

    # ---------------- 3. Obtener un registro ----------------
    paso("Obtener UN registro de cada tabla (get_item)",
         "get_item busca por la clave primaria COMPLETA (partición + ordenación "
         "si la hay). Es la forma más rápida de leer un registro.",
         lambda: {
             dy.TABLA_DEPARTAMENTOS: dy.obtener_registro(dy.TABLA_DEPARTAMENTOS, k_dep),
             dy.TABLA_MATERIAL: dy.obtener_registro(dy.TABLA_MATERIAL, k_mat),
             dy.TABLA_PRESTAMOS: dy.obtener_registro(dy.TABLA_PRESTAMOS, k_pre),
         })

    # ---------------- 4. Actualizar ----------------
    paso("Actualizar UN registro de cada tabla (update_item)",
         "Departamento D01: sube su presupuesto a 15000. Material M001: baja el "
         "precio a 600. Préstamo de M001: añade un atributo nuevo 'observaciones' "
         "(DynamoDB no tiene esquema fijo, se pueden añadir atributos libremente).",
         lambda: {
             dy.TABLA_DEPARTAMENTOS: dy.actualizar_registro(
                 dy.TABLA_DEPARTAMENTOS, k_dep,
                 "SET presupuesto = :p", {":p": 15000}),
             dy.TABLA_MATERIAL: dy.actualizar_registro(
                 dy.TABLA_MATERIAL, k_mat,
                 "SET precio = :p", {":p": 600}),
             dy.TABLA_PRESTAMOS: dy.actualizar_registro(
                 dy.TABLA_PRESTAMOS, k_pre,
                 "SET observaciones = :o", {":o": "Entregado en buen estado"}),
         })

    # ---------------- 5. Obtener todos ----------------
    paso("Obtener TODOS los registros de cada tabla (scan)",
         "scan recorre la tabla entera. Es útil con pocos datos; con tablas "
         "grandes es caro y se prefiere query.",
         lambda: {
             dy.TABLA_DEPARTAMENTOS: dy.obtener_todos(dy.TABLA_DEPARTAMENTOS),
             dy.TABLA_MATERIAL: dy.obtener_todos(dy.TABLA_MATERIAL),
             dy.TABLA_PRESTAMOS: dy.obtener_todos(dy.TABLA_PRESTAMOS),
         })

    # ---------------- 6. Scan con filtro ----------------
    paso("Scan con UN filtro en cada tabla",
         "departamentos: planta = 2. material: precio > 100. prestamos: usa el "
         "ÍNDICE GLOBAL EstadoFechaIndex y filtra estado = 'pendiente'.",
         lambda: {
             "departamentos (planta = 2)": dy.scan_filtrado(
                 dy.TABLA_DEPARTAMENTOS, Attr("planta").eq(2)),
             "material (precio > 100)": dy.scan_filtrado(
                 dy.TABLA_MATERIAL, Attr("precio").gt(100)),
             "prestamos (índice global, estado = pendiente)": dy.scan_filtrado(
                 dy.TABLA_PRESTAMOS, Attr("estado").eq("pendiente"),
                 indice=dy.INDICE_GLOBAL_ESTADO),
         })

    # ---------------- 6b. Query por índice local ----------------
    paso("Consulta ordenada con el ÍNDICE LOCAL (query)",
         "Pide los materiales del departamento D01 usando PrecioIndex: salen "
         "ordenados por precio de menor a mayor sin ordenar nosotros nada.",
         lambda: dy.consultar_indice(
             dy.TABLA_MATERIAL, dy.INDICE_LOCAL_PRECIO,
             Key("departamento_id").eq("D01")))

    # ---------------- 7. Varios filtros ----------------
    paso("Scan con VARIOS filtros combinados en cada tabla",
         "Los filtros se unen con & (AND). departamentos: planta = 2 Y "
         "presupuesto > 3500. material: precio entre 100 y 700 Y cantidad < 5. "
         "prestamos: estado = pendiente Y fecha que empieza por 2025-02.",
         lambda: {
             "departamentos": dy.scan_filtrado(
                 dy.TABLA_DEPARTAMENTOS,
                 Attr("planta").eq(2) & Attr("presupuesto").gt(3500)),
             "material": dy.scan_filtrado(
                 dy.TABLA_MATERIAL,
                 Attr("precio").between(100, 700) & Attr("cantidad").lt(5)),
             "prestamos": dy.scan_filtrado(
                 dy.TABLA_PRESTAMOS,
                 Attr("estado").eq("pendiente")
                 & Attr("fecha_prestamo").begins_with("2025-02")),
         })

    # ---------------- 8. PartiQL ----------------
    paso("PartiQL: consultas con sintaxis SQL",
         "PartiQL permite usar SELECT sobre DynamoDB. En el índice local y en el "
         "global se indica 'tabla'.'indice'.",
         lambda: {
             "departamentos": dy.ejecutar_partiql(
                 'SELECT departamento_id, nombre, presupuesto '
                 'FROM "departamentos" WHERE presupuesto > 4000'),
             "material (índice local)": dy.ejecutar_partiql(
                 'SELECT * FROM "material"."PrecioIndex" '
                 "WHERE departamento_id = 'D01' AND precio > 100"),
             "prestamos (índice global)": dy.ejecutar_partiql(
                 'SELECT * FROM "prestamos"."EstadoFechaIndex" '
                 "WHERE estado = 'pendiente'"),
         })

    # ---------------- 9. Eliminar ----------------
    paso("Eliminar UN registro de cada tabla (delete_item)",
         "Borra el departamento D03, el material M003 (D02) y el préstamo de "
         "M003 del 2025-02-03. Después comprobamos con get_item que ya no existen.",
         lambda: {
             "borrados": [
                 dy.eliminar_registro(dy.TABLA_DEPARTAMENTOS,
                                      {"departamento_id": "D03"}),
                 dy.eliminar_registro(dy.TABLA_MATERIAL,
                                      {"departamento_id": "D02", "material_id": "M003"}),
                 dy.eliminar_registro(dy.TABLA_PRESTAMOS,
                                      {"material_id": "M003",
                                       "fecha_prestamo": "2025-02-03"}),
             ],
             "comprobación (debe ser null)": [
                 dy.obtener_registro(dy.TABLA_DEPARTAMENTOS, {"departamento_id": "D03"}),
                 dy.obtener_registro(dy.TABLA_MATERIAL,
                                     {"departamento_id": "D02", "material_id": "M003"}),
                 dy.obtener_registro(dy.TABLA_PRESTAMOS,
                                     {"material_id": "M003",
                                      "fecha_prestamo": "2025-02-03"}),
             ],
         })

    # ---------------- 10. Eliminación condicional ----------------
    def _condicional_departamentos():
        cond = Attr("presupuesto").lt(5000)
        return {
            "D01 (presupuesto 15000, NO cumple < 5000)": dy.eliminar_condicional(
                dy.TABLA_DEPARTAMENTOS, {"departamento_id": "D01"}, cond),
            "D02 (presupuesto 3000, SÍ cumple < 5000)": dy.eliminar_condicional(
                dy.TABLA_DEPARTAMENTOS, {"departamento_id": "D02"}, cond),
        }

    def _condicional_material():
        return {
            "D01/M002 (precio 420 > 400, SÍ cumple)": dy.eliminar_condicional(
                dy.TABLA_MATERIAL,
                {"departamento_id": "D01", "material_id": "M002"},
                Attr("precio").gt(400)),
        }

    def _condicional_prestamos():
        # 1) con el ÍNDICE GLOBAL localizamos los préstamos 'devuelto'
        devueltos = dy.consultar_indice(
            dy.TABLA_PRESTAMOS, dy.INDICE_GLOBAL_ESTADO,
            Key("estado").eq("devuelto"))
        # 2) los borramos solo si siguen estando 'devuelto'
        resultado = {}
        for p in devueltos:
            clave = {"material_id": p["material_id"],
                     "fecha_prestamo": p["fecha_prestamo"]}
            borrado = dy.eliminar_condicional(
                dy.TABLA_PRESTAMOS, clave, Attr("estado").eq("devuelto"))
            resultado[f"{p['material_id']} / {p['fecha_prestamo']}"] = borrado
        return resultado

    paso("Eliminación CONDICIONAL: departamentos",
         "delete_item con ConditionExpression: solo borra si el presupuesto es "
         "menor que 5000. True = borrado; False = la condición no se cumplía "
         "(no es un error, DynamoDB simplemente no borra).",
         _condicional_departamentos)

    paso("Eliminación CONDICIONAL: material",
         "Borra el material D01/M002 solo si su precio es mayor que 400.",
         _condicional_material)

    paso("Eliminación CONDICIONAL: prestamos (con índice global)",
         "Primero usa el índice global EstadoFechaIndex para encontrar los "
         "préstamos con estado 'devuelto' y después borra cada uno solo si "
         "sigue con ese estado.",
         _condicional_prestamos)

    paso("Estado final de las tablas tras los borrados",
         "Muestra qué ha quedado en cada tabla después de eliminar registros.",
         lambda: {
             dy.TABLA_DEPARTAMENTOS: dy.obtener_todos(dy.TABLA_DEPARTAMENTOS),
             dy.TABLA_MATERIAL: dy.obtener_todos(dy.TABLA_MATERIAL),
             dy.TABLA_PRESTAMOS: dy.obtener_todos(dy.TABLA_PRESTAMOS),
         })

    # ---------------- 11. Restaurar ----------------
    paso("Restaurar los datos iniciales",
         "Volvemos a insertar los 3 registros de cada tabla para dejar la base "
         "de datos con contenido (lo necesitará el script final que une "
         "DynamoDB y RDS).",
         dy.insertar_datos_iniciales)


# ======================================================================
# PARTE 2: RDS
# ======================================================================
def parte_rds():
    seccion("PARTE 2: RDS (MariaDB, relacional)")

    paso("Crear la instancia RDS",
         "Crea la instancia MariaDB con boto3 y espera a que esté disponible "
         "(la primera vez tarda 5-10 minutos; si ya existe, continúa al instante). "
         "El endpoint se obtiene por código.",
         rd.crear_instancia)

    paso("Permitir el acceso por el puerto 3306",
         "Añade la regla de entrada TCP 3306 al grupo de seguridad para poder "
         "conectarnos desde nuestro equipo.",
         rd.abrir_puerto_3306)

    paso("Crear la base de datos",
         "Ejecuta CREATE DATABASE IF NOT EXISTS dentro de la instancia.",
         rd.crear_base_datos)

    paso("Crear las tablas",
         "Crea departamentos, material y prestamos con sus claves primarias "
         "y claves foráneas (CREATE TABLE IF NOT EXISTS).",
         rd.crear_tablas)

    paso("Insertar datos de ejemplo",
         "INSERT IGNORE de departamentos, material y préstamos. No duplica "
         "datos si el script se ejecuta más de una vez.",
         rd.insertar_datos)

    paso("CONSULTA 1: material con su departamento (JOIN)",
         "Une material y departamentos y los ordena del más caro al más barato. "
         "Resultado en JSON.",
         rd.consulta_material)

    paso("CONSULTA 2: préstamos pendientes (JOIN + filtro)",
         "Une préstamos y material, filtrando solo los préstamos con estado "
         "'pendiente'. Resultado en JSON.",
         lambda: rd.consulta_prestamos("pendiente"))

    paso("CONSULTA 3: resumen por departamento (GROUP BY)",
         "Cuenta materiales, suma unidades y calcula el valor del inventario "
         "de cada departamento. Resultado en JSON.",
         rd.consulta_resumen_departamentos)


# ======================================================================
def main():
    args = sys.argv[1:]
    hacer_dynamo = "--solo-rds" not in args
    hacer_rds = "--solo-dynamo" not in args

    if hacer_dynamo:
        parte_dynamodb()
    if hacer_rds:
        parte_rds()

    seccion("FIN")
    print(f"Pasos ejecutados: {contador['pasos']} | Errores: {contador['errores']}")


if __name__ == "__main__":
    main()