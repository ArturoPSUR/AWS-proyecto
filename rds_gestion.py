"""
rds_gestion.py
--------------
Gestión de la base de datos relacional (RDS MariaDB) del instituto.

Misma "empresa" que en DynamoDB, pero en modelo relacional.

Este archivo solo define funciones: main.py las ejecuta.
"""
import json
import os
import time
from datetime import date, datetime
from decimal import Decimal

import mysql.connector
from botocore.exceptions import ClientError
from dotenv import load_dotenv

from conexion import get_session

load_dotenv(override=True)

INSTANCIA_ID = os.getenv("RDS_INSTANCE_ID", "instituto-db")
DB_NAME = os.getenv("DB_NAME", "instituto")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")

rds = get_session().client("rds")
ec2 = get_session().client("ec2")


# ======================================================================
# 1. INSTANCIA RDS (boto3)
# ======================================================================
def instancia_existe():
    """True si la instancia RDS ya existe en la cuenta."""
    try:
        rds.describe_db_instances(DBInstanceIdentifier=INSTANCIA_ID)
        return True
    except rds.exceptions.DBInstanceNotFoundFault:
        return False


def crear_instancia():
    """
    Crea la instancia MariaDB si no existe y espera a que esté disponible
    (tarda unos 5-10 minutos la primera vez). Devuelve el endpoint.
    """
    if instancia_existe():
        estado = "ya existía"
    else:
        rds.create_db_instance(
            DBInstanceIdentifier=INSTANCIA_ID,
            AllocatedStorage=20,
            DBInstanceClass="db.t4g.micro",
            Engine="mariadb",
            MasterUsername=DB_USER,
            MasterUserPassword=DB_PASSWORD,
            PubliclyAccessible=True,
        )
        estado = "creada"

    # El waiter vuelve a comprobar cada 30 s, hasta 40 veces (20 minutos)
    rds.get_waiter("db_instance_available").wait(
        DBInstanceIdentifier=INSTANCIA_ID,
        WaiterConfig={"Delay": 30, "MaxAttempts": 40},
    )
    return {"estado": estado, "endpoint": obtener_endpoint()}


def obtener_endpoint():
    """Dirección a la que nos conectamos (se obtiene por código)."""
    info = rds.describe_db_instances(DBInstanceIdentifier=INSTANCIA_ID)
    return info["DBInstances"][0]["Endpoint"]["Address"]


def abrir_puerto_3306():
    """
    Añade al grupo de seguridad de la instancia una regla de entrada
    TCP 3306 desde cualquier IP (lo que hace tu profesor a mano en la consola).
    OJO: 0.0.0.0/0 solo es aceptable para practicar en el laboratorio.
    """
    info = rds.describe_db_instances(DBInstanceIdentifier=INSTANCIA_ID)
    grupo = info["DBInstances"][0]["VpcSecurityGroups"][0]["VpcSecurityGroupId"]
    try:
        ec2.authorize_security_group_ingress(
            GroupId=grupo,
            IpPermissions=[{
                "IpProtocol": "tcp",
                "FromPort": 3306,
                "ToPort": 3306,
                "IpRanges": [{"CidrIp": "0.0.0.0/0",
                              "Description": "Practica instituto"}],
            }],
        )
        return {"grupo_seguridad": grupo, "regla": "añadida"}
    except ClientError as e:
        if e.response["Error"]["Code"] == "InvalidPermission.Duplicate":
            return {"grupo_seguridad": grupo, "regla": "ya existía"}
        raise


def eliminar_instancia():
    """Borra la instancia al terminar para no gastar crédito."""
    if not instancia_existe():
        return "no existe"
    rds.delete_db_instance(DBInstanceIdentifier=INSTANCIA_ID,
                           SkipFinalSnapshot=True)
    return "eliminación iniciada"


# ======================================================================
# 2. CONEXIÓN MySQL/MariaDB
# ======================================================================
def conectar(con_base_datos=True, intentos=6):
    """
    Abre una conexión. Justo tras abrir el puerto puede tardar unos
    segundos en responder, por eso reintentamos.
    """
    config = {
        "user": DB_USER,
        "password": DB_PASSWORD,
        "host": obtener_endpoint(),
        "connection_timeout": 10,
    }
    if con_base_datos:
        config["database"] = DB_NAME

    ultimo_error = None
    for _ in range(intentos):
        try:
            return mysql.connector.connect(**config)
        except mysql.connector.Error as e:
            ultimo_error = e
            time.sleep(5)
    raise ultimo_error


# ======================================================================
# 3. CREAR BASE DE DATOS Y TABLAS
# ======================================================================
def crear_base_datos():
    cnx = conectar(con_base_datos=False)
    cursor = cnx.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME} "
                   "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    cursor.close()
    cnx.close()
    return DB_NAME


TABLAS_SQL = {
    "departamentos": """
        CREATE TABLE IF NOT EXISTS departamentos (
            id           VARCHAR(10)  PRIMARY KEY,
            nombre       VARCHAR(100) NOT NULL,
            planta       INT          NOT NULL,
            presupuesto  DECIMAL(10,2) NOT NULL
        )""",
    "material": """
        CREATE TABLE IF NOT EXISTS material (
            id               VARCHAR(10)  PRIMARY KEY,
            departamento_id  VARCHAR(10)  NOT NULL,
            nombre           VARCHAR(100) NOT NULL,
            precio           DECIMAL(8,2) NOT NULL,
            cantidad         INT          NOT NULL,
            FOREIGN KEY (departamento_id) REFERENCES departamentos(id)
        )""",
    "prestamos": """
        CREATE TABLE IF NOT EXISTS prestamos (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            material_id     VARCHAR(10) NOT NULL,
            alumno          VARCHAR(100) NOT NULL,
            fecha_prestamo  DATE        NOT NULL,
            estado          VARCHAR(20) NOT NULL,
            UNIQUE KEY uq_prestamo (material_id, fecha_prestamo),
            FOREIGN KEY (material_id) REFERENCES material(id)
        )""",
}


def crear_tablas():
    cnx = conectar()
    cursor = cnx.cursor()
    for sql in TABLAS_SQL.values():
        cursor.execute(sql)
    cnx.commit()
    cursor.close()
    cnx.close()
    return list(TABLAS_SQL.keys())


def insertar_datos():
    """INSERT IGNORE: se puede ejecutar varias veces sin duplicar ni fallar."""
    cnx = conectar()
    cursor = cnx.cursor()
    cursor.executemany(
        "INSERT IGNORE INTO departamentos (id, nombre, planta, presupuesto) "
        "VALUES (%s, %s, %s, %s)",
        [("D01", "Informática", 1, 12000),
         ("D02", "Matemáticas", 2, 3000),
         ("D03", "Lengua", 2, 4500)],
    )
    cursor.executemany(
        "INSERT IGNORE INTO material (id, departamento_id, nombre, precio, cantidad) "
        "VALUES (%s, %s, %s, %s, %s)",
        [("M001", "D01", "Portátil", 650, 10),
         ("M002", "D01", "Proyector", 420, 3),
         ("M003", "D02", "Calculadora científica", 15.50, 40),
         ("M004", "D03", "Diccionario", 22, 15)],
    )
    cursor.executemany(
        "INSERT IGNORE INTO prestamos (material_id, alumno, fecha_prestamo, estado) "
        "VALUES (%s, %s, %s, %s)",
        [("M001", "Alumno 1", "2025-01-10", "pendiente"),
         ("M002", "Alumno 2", "2025-01-15", "devuelto"),
         ("M003", "Alumno 3", "2025-02-03", "pendiente"),
         ("M004", "Alumno 4", "2025-02-10", "devuelto")],
    )
    cnx.commit()
    cursor.close()
    cnx.close()
    return {"departamentos": 3, "material": 4, "prestamos": 4}


def preparar_rds():
    """Todo el montaje de una vez (para el script final)."""
    crear_instancia()
    abrir_puerto_3306()
    crear_base_datos()
    crear_tablas()
    insertar_datos()


# ======================================================================
# 4. CONSULTAS (devuelven listas de diccionarios listas para JSON)
# ======================================================================
def _serializable(obj):
    """Decimal -> float y fechas -> texto, para poder hacer json.dumps."""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_serializable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _serializable(v) for k, v in obj.items()}
    return obj


def ejecutar_consulta(sql, parametros=None):
    """Ejecuta un SELECT (con parámetros %s) y devuelve lista de dicts."""
    cnx = conectar()
    cursor = cnx.cursor(dictionary=True)
    cursor.execute(sql, parametros or ())
    filas = cursor.fetchall()
    cursor.close()
    cnx.close()
    return _serializable(filas)


def consulta_material(departamento_id=None, precio_minimo=None):
    """
    CONSULTA 1: material con su departamento (JOIN), con filtros opcionales.
    Ordenado de más caro a más barato.
    """
    sql = """
        SELECT m.id AS material_id, m.nombre AS material, m.precio, m.cantidad,
               d.id AS departamento_id, d.nombre AS departamento
        FROM material m
        JOIN departamentos d ON d.id = m.departamento_id
        WHERE (%s IS NULL OR d.id = %s)
          AND (%s IS NULL OR m.precio >= %s)
        ORDER BY m.precio DESC"""
    return ejecutar_consulta(
        sql, (departamento_id, departamento_id, precio_minimo, precio_minimo))


def consulta_prestamos(estado=None):
    """
    CONSULTA 2: préstamos con el material prestado (JOIN), filtrando por estado.
    """
    sql = """
        SELECT p.id AS prestamo_id, p.material_id, m.nombre AS material,
               p.alumno, p.fecha_prestamo, p.estado
        FROM prestamos p
        JOIN material m ON m.id = p.material_id
        WHERE (%s IS NULL OR p.estado = %s)
        ORDER BY p.fecha_prestamo"""
    return ejecutar_consulta(sql, (estado, estado))


def consulta_resumen_departamentos():
    """
    CONSULTA 3: resumen por departamento (GROUP BY): nº de materiales,
    unidades y valor total del inventario.
    """
    sql = """
        SELECT d.id AS departamento_id, d.nombre AS departamento,
               COUNT(m.id) AS num_materiales,
               COALESCE(SUM(m.cantidad), 0) AS unidades,
               COALESCE(SUM(m.precio * m.cantidad), 0) AS valor_inventario
        FROM departamentos d
        LEFT JOIN material m ON m.departamento_id = d.id
        GROUP BY d.id, d.nombre
        ORDER BY valor_inventario DESC"""
    return ejecutar_consulta(sql)


def a_json(datos):
    """Convierte el resultado a texto JSON legible (con tildes)."""
    return json.dumps(datos, ensure_ascii=False, indent=2)