"""
conexion.py
-----------
Sesión de boto3 reutilizable para todo el proyecto que lee las credenciales del .env.
"""
import os
import boto3
from dotenv import load_dotenv

load_dotenv(override=True)

def get_session():
    """Devuelve una sesión de boto3 con las credenciales del laboratorio."""
    return boto3.session.Session(
        aws_access_key_id=os.getenv("ACCESS_KEY"),
        aws_secret_access_key=os.getenv("SECRET_KEY"),
        aws_session_token=os.getenv("SESSION_TOKEN"),
        region_name=os.getenv("REGION"),
    )


# ------ DynamoDB ------
def get_dynamodb_client():
    """Cliente de bajo nivel: create_table, update_table, execute_statement (PartiQL)..."""
    return get_session().client("dynamodb")


def get_dynamodb_resource():
    """Resource de alto nivel: Table(...).put_item, get_item, query, scan..."""
    return get_session().resource("dynamodb")


# ------ Rds ------
def get_rds_client():
    """Cliente RDS: create_db_instance, describe_db_instances..."""
    return get_session().client("rds")


# ------ MAIN ------
if __name__ == "__main__":
    print("Probando conexión con DynamoDB...")
    print(get_dynamodb_client().list_tables()["TableNames"])