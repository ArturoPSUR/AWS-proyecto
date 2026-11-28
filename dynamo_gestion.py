"""
dynamo_gestion.py
-----------------
Gestión de la base de datos DynamoDB del instituto.

Tablas:
  1. departamentos -> SIN índices.
  2. material      -> con ÍNDICE LOCAL  (LSI) PrecioIndex.
  3. prestamos     -> con ÍNDICE GLOBAL (GSI) EstadoFechaIndex.

Este archivo SOLO define funciones, quien las ejecuta es main.py.

  - CLIENT   (get_dynamodb_client)   -> crear tablas y PartiQL.
  - RESOURCE (get_dynamodb_resource) -> put_item, get_item, query, scan...
"""
import time
from decimal import Decimal

from boto3.dynamodb.conditions import Key, Attr
from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

from conexion import get_dynamodb_client, get_dynamodb_resource

# ----------------------------------------------------------------------
# Nombres de tablas e índices
# ----------------------------------------------------------------------
TABLA_DEPARTAMENTOS = "departamentos"
TABLA_MATERIAL = "material"
TABLA_PRESTAMOS = "prestamos"

INDICE_LOCAL_PRECIO = "PrecioIndex"              # LSI de material
INDICE_GLOBAL_ESTADO = "EstadoFechaIndex"        # GSI de prestamos

client = get_dynamodb_client()
resource = get_dynamodb_resource()


# ======================================================================
# 1. CREAR TABLAS
# ======================================================================
def tabla_existe(nombre):
    """True si la tabla ya existe en la cuenta."""
    return nombre in client.list_tables()["TableNames"]


def _esperar_tabla(nombre):
    """Espera (waiter) a que la tabla esté ACTIVA antes de seguir."""
    client.get_waiter("table_exists").wait(TableName=nombre)


def crear_departamentos():
    """Tabla SIN índices. Clave primaria simple: departamento_id."""
    if tabla_existe(TABLA_DEPARTAMENTOS):
        return "ya existe"
    client.create_table(
        TableName=TABLA_DEPARTAMENTOS,
        AttributeDefinitions=[
            {"AttributeName": "departamento_id", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "departamento_id", "KeyType": "HASH"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    _esperar_tabla(TABLA_DEPARTAMENTOS)
    return "creada"


def crear_material():
    """
    Tabla CON ÍNDICE LOCAL (LSI).
    Clave: departamento_id (HASH) + material_id (RANGE).
    LSI  : misma clave de partición (departamento_id) pero ordenando por precio.
    El LSI solo se puede crear junto con la tabla.
    """
    if tabla_existe(TABLA_MATERIAL):
        return "ya existe"
    client.create_table(
        TableName=TABLA_MATERIAL,
        # Solo los atributos que son clave (de la tabla o de un índice)
        AttributeDefinitions=[
            {"AttributeName": "departamento_id", "AttributeType": "S"},
            {"AttributeName": "material_id", "AttributeType": "S"},
            {"AttributeName": "precio", "AttributeType": "N"},
        ],
        KeySchema=[
            {"AttributeName": "departamento_id", "KeyType": "HASH"},
            {"AttributeName": "material_id", "KeyType": "RANGE"},
        ],
        LocalSecondaryIndexes=[
            {
                "IndexName": INDICE_LOCAL_PRECIO,
                "KeySchema": [
                    {"AttributeName": "departamento_id", "KeyType": "HASH"},
                    {"AttributeName": "precio", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    _esperar_tabla(TABLA_MATERIAL)
    return "creada"


def crear_prestamos():
    """
    Tabla CON ÍNDICE GLOBAL (GSI).
    Clave: material_id (HASH) + fecha_prestamo (RANGE).
    GSI  : permite buscar por 'estado' (otra clave de partición distinta).
    Con PAY_PER_REQUEST el GSI NO lleva ProvisionedThroughput.
    """
    if tabla_existe(TABLA_PRESTAMOS):
        return "ya existe"
    client.create_table(
        TableName=TABLA_PRESTAMOS,
        AttributeDefinitions=[
            {"AttributeName": "material_id", "AttributeType": "S"},
            {"AttributeName": "fecha_prestamo", "AttributeType": "S"},
            {"AttributeName": "estado", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "material_id", "KeyType": "HASH"},
            {"AttributeName": "fecha_prestamo", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": INDICE_GLOBAL_ESTADO,
                "KeySchema": [
                    {"AttributeName": "estado", "KeyType": "HASH"},
                    {"AttributeName": "fecha_prestamo", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    _esperar_tabla(TABLA_PRESTAMOS)
    return "creada"


def crear_todas_las_tablas():
    """Crea las 3 tablas. Se puede ejecutar varias veces sin error."""
    return {
        TABLA_DEPARTAMENTOS: crear_departamentos(),
        TABLA_MATERIAL: crear_material(),
        TABLA_PRESTAMOS: crear_prestamos(),
    }


def eliminar_tablas():
    """(Opcional) Borra las 3 tablas. Útil para empezar de cero."""
    borradas = []
    for nombre in (TABLA_DEPARTAMENTOS, TABLA_MATERIAL, TABLA_PRESTAMOS):
        if tabla_existe(nombre):
            client.delete_table(TableName=nombre)
            client.get_waiter("table_not_exists").wait(TableName=nombre)
            borradas.append(nombre)
    return borradas


# ======================================================================
# 2. INSERTAR REGISTROS (3 por tabla)
# ======================================================================
DATOS_DEPARTAMENTOS = [
    {"departamento_id": "D01", "nombre": "Informática", "planta": 1, "presupuesto": 12000},
    {"departamento_id": "D02", "nombre": "Matemáticas", "planta": 2, "presupuesto": 3000},
    {"departamento_id": "D03", "nombre": "Lengua", "planta": 2, "presupuesto": 4500},
]

DATOS_MATERIAL = [
    {"departamento_id": "D01", "material_id": "M001", "nombre": "Portátil",
     "precio": 650, "cantidad": 10},
    {"departamento_id": "D01", "material_id": "M002", "nombre": "Proyector",
     "precio": 420, "cantidad": 3},
    {"departamento_id": "D02", "material_id": "M003", "nombre": "Calculadora científica",
     "precio": Decimal("15.50"), "cantidad": 40},
]

DATOS_PRESTAMOS = [
    {"material_id": "M001", "fecha_prestamo": "2025-01-10",
     "estado": "pendiente", "alumno": "Alumno 1"},
    {"material_id": "M002", "fecha_prestamo": "2025-01-15",
     "estado": "devuelto", "alumno": "Alumno 2"},
    {"material_id": "M003", "fecha_prestamo": "2025-02-03",
     "estado": "pendiente", "alumno": "Alumno 3"},
]


def insertar_registros(nombre_tabla, registros):
    """put_item de cada registro. Si la clave ya existe, lo sobrescribe."""
    tabla = resource.Table(nombre_tabla)
    for registro in registros:
        tabla.put_item(Item=registro)
    return len(registros)


def insertar_datos_iniciales():
    """Inserta los 3 registros de cada tabla."""
    resultado = {
        TABLA_DEPARTAMENTOS: insertar_registros(TABLA_DEPARTAMENTOS, DATOS_DEPARTAMENTOS),
        TABLA_MATERIAL: insertar_registros(TABLA_MATERIAL, DATOS_MATERIAL),
        TABLA_PRESTAMOS: insertar_registros(TABLA_PRESTAMOS, DATOS_PRESTAMOS),
    }

    time.sleep(3)
    return resultado


# ======================================================================
# 3. OBTENER UN REGISTRO (get_item: necesita la clave primaria COMPLETA)
# ======================================================================
def obtener_registro(nombre_tabla, clave):
    """Devuelve el registro (dict) o None si no existe."""
    respuesta = resource.Table(nombre_tabla).get_item(Key=clave)
    return respuesta.get("Item")


# ======================================================================
# 4. ACTUALIZAR UN REGISTRO (update_item)
# ======================================================================
def actualizar_registro(nombre_tabla, clave, expresion, valores):
    """
    expresion : p. ej. "SET precio = :p"
    valores   : p. ej. {":p": 600}
    Devuelve el registro completo ya actualizado.
    """
    respuesta = resource.Table(nombre_tabla).update_item(
        Key=clave,
        UpdateExpression=expresion,
        ExpressionAttributeValues=valores,
        ReturnValues="ALL_NEW",
    )
    return respuesta["Attributes"]


# ======================================================================
# 5. ELIMINAR UN REGISTRO (delete_item)
# ======================================================================
def eliminar_registro(nombre_tabla, clave):
    """Borra un registro por su clave primaria."""
    resource.Table(nombre_tabla).delete_item(Key=clave)
    return True


# ======================================================================
# 6. OBTENER TODOS LOS REGISTROS (scan completo con paginación)
# ======================================================================
def _scan_completo(tabla, **kwargs):
    """scan devuelve como mucho 1 MB por llamada: seguimos hasta el final."""
    items = []
    respuesta = tabla.scan(**kwargs)
    items.extend(respuesta["Items"])
    while "LastEvaluatedKey" in respuesta:
        respuesta = tabla.scan(ExclusiveStartKey=respuesta["LastEvaluatedKey"], **kwargs)
        items.extend(respuesta["Items"])
    return items


def obtener_todos(nombre_tabla):
    return _scan_completo(resource.Table(nombre_tabla))


# ======================================================================
# 7. SCAN CON FILTRO (y 9. VARIOS FILTROS: se combinan con & y |)
# ======================================================================
def scan_filtrado(nombre_tabla, filtro, indice=None):
    """
    filtro : expresión de Attr, p. ej. Attr("precio").gt(100)
             Varios filtros: Attr("a").eq(1) & Attr("b").gt(2)
    indice : nombre de un índice (para usar el GSI en prestamos).
    """
    kwargs = {"FilterExpression": filtro}
    if indice:
        kwargs["IndexName"] = indice
    return _scan_completo(resource.Table(nombre_tabla), **kwargs)


# ======================================================================
# 7b. CONSULTA POR ÍNDICE (query: eficiente, usa la clave del índice)
# ======================================================================
def consultar_indice(nombre_tabla, indice, condicion_clave, ascendente=True):
    """
    condicion_clave: p. ej. Key("departamento_id").eq("D01")
    Para un LSI/GSI devuelve los resultados ordenados por la clave de
    ordenación del índice.
    """
    respuesta = resource.Table(nombre_tabla).query(
        IndexName=indice,
        KeyConditionExpression=condicion_clave,
        ScanIndexForward=ascendente,
    )
    return respuesta["Items"]


# ======================================================================
# 8. ELIMINACIÓN CONDICIONAL
# ======================================================================
def eliminar_condicional(nombre_tabla, clave, condicion):
    """
    Borra solo si se cumple la condición (ConditionExpression).
    Devuelve True si borró, False si la condición no se cumplía.
    Un fallo de condición no es un error del programa: lo controlamos.
    """
    try:
        resource.Table(nombre_tabla).delete_item(
            Key=clave,
            ConditionExpression=condicion,
        )
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


# ======================================================================
# 10. PartiQL (SQL sobre DynamoDB). Usa el CLIENT.
# ======================================================================
_deserializador = TypeDeserializer()


def ejecutar_partiql(sentencia):
    """
    Ejecuta una sentencia PartiQL y devuelve una lista de dicts normales
    (el client devuelve el formato {"S": "..."} y aquí lo convertimos).
    Para un índice: FROM "tabla"."NombreIndice"
    """
    items = []
    respuesta = client.execute_statement(Statement=sentencia)
    items.extend(respuesta.get("Items", []))
    while "NextToken" in respuesta:
        respuesta = client.execute_statement(Statement=sentencia,
                                             NextToken=respuesta["NextToken"])
        items.extend(respuesta.get("Items", []))
    return [{k: _deserializador.deserialize(v) for k, v in item.items()}
            for item in items]


# ======================================================================
# UTILIDAD: convertir Decimal -> int/float (para imprimir/guardar en JSON)
# ======================================================================
def convertir_decimales(obj):
    """json.dumps no sabe serializar Decimal. Esta función lo arregla."""
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    if isinstance(obj, list):
        return [convertir_decimales(x) for x in obj]
    if isinstance(obj, dict):
        return {k: convertir_decimales(v) for k, v in obj.items()}
    if isinstance(obj, set):
        return sorted(convertir_decimales(x) for x in obj)
    return obj