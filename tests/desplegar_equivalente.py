#!/usr/bin/env python3
"""
Prueba de integración SIN Terraform: despliega en MiniStack los mismos recursos que
declara terraform/ (mismos nombres, parámetros y PLANTILLAS de política .json.tftpl)
con boto3, y escribe la salida con la forma de `terraform output -json agrosense`.

Sirve para (a) comprobar que MiniStack soporta todo lo que usa el Terraform y
(b) plan B si en la demo `terraform apply` fallara por red.

Uso:  python tests/desplegar_equivalente.py > /tmp/salida.json
      python scripts/demo.py --config /tmp/salida.json
"""
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import os

import boto3

RAIZ = Path(__file__).resolve().parent.parent
TF = RAIZ / "terraform" / "modules"
EP = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566")
REG = "us-east-1"
KW = dict(endpoint_url=EP, region_name=REG, aws_access_key_id="test", aws_secret_access_key="test",
          verify=not EP.startswith("https://localhost"))
P = "agrosense"
TOKEN = "token-demo"
PROCESSOR_TIMEOUT, VISIBILIDAD = 10, 60


def c(s):
    return boto3.client(s, **KW)


def plantilla(ruta, **valores):
    """Emula templatefile(): ${var}, $${...} literal y %{ if x }...%{ endif }."""
    t = (TF / ruta).read_text(encoding="utf-8")
    t = re.sub(r"%\{\s*if\s+(\w+)\s*\}(.*?)%\{\s*endif\s*\}",
               lambda m: m.group(2) if valores[m.group(1)] else "", t, flags=re.S)
    t = t.replace("$${", "\x00")
    t = re.sub(r"\$\{(\w+)\}", lambda m: str(valores[m.group(1)]), t)
    return json.dumps(json.loads(t.replace("\x00", "${")))


def log(m):
    print(m, file=sys.stderr)


def main():
    cuenta = c("sts").get_caller_identity()["Account"]
    raw, cur = f"{P}-raw-{cuenta}", f"{P}-curated-{cuenta}"
    arn_b = lambda b: f"arn:aws:s3:::{b}"  # noqa: E731
    s3, sqs, ddb, iam, lam, apigw = c("s3"), c("sqs"), c("dynamodb"), c("iam"), c("lambda"), c("apigatewayv2")

    log("storage")
    for b in (raw, cur):
        s3.create_bucket(Bucket=b)
        s3.put_public_access_block(Bucket=b, PublicAccessBlockConfiguration={k: True for k in (
            "BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")})
        s3.put_bucket_encryption(Bucket=b, ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    s3.put_bucket_lifecycle_configuration(Bucket=raw, LifecycleConfiguration={"Rules": [
        {"ID": "expirar-lotes-crudos", "Status": "Enabled", "Filter": {"Prefix": "raw/"}, "Expiration": {"Days": 400}},
        {"ID": "abortar-subidas-incompletas", "Status": "Enabled", "Filter": {},
         "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}}]})
    s3.put_bucket_lifecycle_configuration(Bucket=cur, LifecycleConfiguration={"Rules": [
        {"ID": "borrar-resultados-athena", "Status": "Enabled", "Filter": {"Prefix": "athena-results/"},
         "Expiration": {"Days": 7}}]})
    s3.put_bucket_policy(Bucket=raw, Policy=plantilla("storage/policies/raw-bucket-policy.json.tftpl", bucket_arn=arn_b(raw)))
    s3.put_bucket_policy(Bucket=cur, Policy=plantilla("storage/policies/curated-bucket-policy.json.tftpl", bucket_arn=arn_b(cur)))

    log("queue")
    dlq = sqs.create_queue(QueueName=f"{P}-ingest-dlq", Attributes={
        "MessageRetentionPeriod": "1209600", "SqsManagedSseEnabled": "true"})["QueueUrl"]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    q = sqs.create_queue(QueueName=f"{P}-ingest", Attributes={
        "VisibilityTimeout": str(VISIBILIDAD), "ReceiveMessageWaitTimeSeconds": "20",
        "MessageRetentionPeriod": "345600", "SqsManagedSseEnabled": "true",
        "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": 3})})["QueueUrl"]
    q_arn = sqs.get_queue_attributes(QueueUrl=q, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    sqs.set_queue_attributes(QueueUrl=q, Attributes={"Policy": plantilla(
        "queue/policies/ingest-queue-policy.json.tftpl", queue_arn=q_arn, raw_bucket_arn=arn_b(raw), account_id=cuenta)})
    s3.put_bucket_notification_configuration(Bucket=raw, NotificationConfiguration={"QueueConfigurations": [{
        "QueueArn": q_arn, "Events": ["s3:ObjectCreated:*"],
        "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "raw/"}, {"Name": "suffix", "Value": ".csv"}]}}}]})

    log("database")
    tablas = {"catalogo": "zona_id", "lecturas": "zona_ts_sensor", "alertas": "zona_ts_tipo"}
    for t, sk in tablas.items():
        ddb.create_table(TableName=f"{P}-{t}", BillingMode="PAY_PER_REQUEST",
                         AttributeDefinitions=[{"AttributeName": "predio_id", "AttributeType": "S"},
                                               {"AttributeName": sk, "AttributeType": "S"}],
                         KeySchema=[{"AttributeName": "predio_id", "KeyType": "HASH"},
                                    {"AttributeName": sk, "KeyType": "RANGE"}])
    ddb.update_time_to_live(TableName=f"{P}-lecturas", TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"})
    for predio in ("PR-001", "PR-002"):
        ddb.put_item(TableName=f"{P}-catalogo", Item={"predio_id": {"S": predio}, "zona_id": {"S": "_gateway"},
                     "token_sha256": {"S": hashlib.sha256(TOKEN.encode()).hexdigest()}})
        for z in range(10):
            ddb.put_item(TableName=f"{P}-catalogo", Item={
                "predio_id": {"S": predio}, "zona_id": {"S": f"Z-{z + 1:02d}"}, "cultivo": {"S": "uva de mesa"},
                "superficie_ha": {"N": "2"},
                "sensores": {"L": [{"S": f"S-{z * 2 + s + 1:03d}"} for s in range(2)]},
                "umbrales": {"M": {"helada_c": {"N": "2"}, "calor_c": {"N": "35"}, "humedad_min_pct": {"N": "20"},
                                   "ph_min": {"N": "5.5"}, "ph_max": {"N": "7.5"}}}})
    t_arn = {t: ddb.describe_table(TableName=f"{P}-{t}")["Table"]["TableArn"] for t in tablas}

    log("compute")
    valores = dict(region=REG, account_id=cuenta, raw_bucket_arn=arn_b(raw), curated_bucket_arn=arn_b(cur),
                   ingest_queue_arn=q_arn, catalogo_arn=t_arn["catalogo"], lecturas_arn=t_arn["lecturas"],
                   alertas_arn=t_arn["alertas"], processor_name=f"{P}-processor", presign_name=f"{P}-presign")
    fn = {}
    for nombre, mem, to, env in [
        ("processor", 256, PROCESSOR_TIMEOUT, {"CURATED_BUCKET": cur, "TABLA_LECTURAS": f"{P}-lecturas",
                                              "TABLA_ALERTAS": f"{P}-alertas", "TABLA_CATALOGO": f"{P}-catalogo",
                                              "TTL_DIAS": "30"}),
        ("presign", 128, 5, {"RAW_BUCKET": raw, "TABLA_CATALOGO": f"{P}-catalogo", "URL_EXPIRA_S": "300"})]:
        rol = iam.create_role(RoleName=f"{P}-{nombre}-role", AssumeRolePolicyDocument=plantilla(
            "compute/policies/lambda-trust-policy.json.tftpl", account_id=cuenta))["Role"]["Arn"]
        iam.put_role_policy(RoleName=f"{P}-{nombre}-role", PolicyName=f"{P}-{nombre}",
                            PolicyDocument=plantilla(f"compute/policies/{nombre}-policy.json.tftpl", **valores))
        c("logs").create_log_group(logGroupName=f"/aws/lambda/{P}-{nombre}")
        c("logs").put_retention_policy(logGroupName=f"/aws/lambda/{P}-{nombre}", retentionInDays=14)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.write(RAIZ / "lambda" / nombre / "handler.py", "handler.py")
        fn[nombre] = lam.create_function(
            FunctionName=f"{P}-{nombre}", Runtime="python3.12", Role=rol, Handler="handler.lambda_handler",
            Code={"ZipFile": buf.getvalue()}, Architectures=["arm64"], MemorySize=mem, Timeout=to,
            Environment={"Variables": {**env, "AWS_ENDPOINT_URL": EP, **({"AWS_CA_BUNDLE": os.environ["AGROSENSE_CA_BUNDLE"]}
                                                                         if os.getenv("AGROSENSE_CA_BUNDLE") else {})}})["FunctionArn"]
    lam.put_function_concurrency(FunctionName=f"{P}-processor", ReservedConcurrentExecutions=10)
    lam.create_event_source_mapping(FunctionName=fn["processor"], EventSourceArn=q_arn, BatchSize=10,
                                    MaximumBatchingWindowInSeconds=5,
                                    FunctionResponseTypes=["ReportBatchItemFailures"],
                                    ScalingConfig={"MaximumConcurrency": 10})

    log("api")
    api = apigw.create_api(Name=f"{P}-ingesta", ProtocolType="HTTP")
    integ = apigw.create_integration(ApiId=api["ApiId"], IntegrationType="AWS_PROXY", IntegrationUri=fn["presign"],
                                     IntegrationMethod="POST", PayloadFormatVersion="2.0", TimeoutInMillis=5000)
    apigw.create_route(ApiId=api["ApiId"], RouteKey="POST /v1/lotes", Target=f"integrations/{integ['IntegrationId']}")
    apigw.create_stage(ApiId=api["ApiId"], StageName="$default", AutoDeploy=True,
                       DefaultRouteSettings={"ThrottlingRateLimit": 20, "ThrottlingBurstLimit": 50})
    lam.add_permission(FunctionName=f"{P}-presign", StatementId="PermitirAPIGatewayIngesta",
                       Action="lambda:InvokeFunction", Principal="apigateway.amazonaws.com",
                       SourceArn=f"arn:aws:execute-api:{REG}:{cuenta}:{api['ApiId']}/*/*/v1/lotes")

    log("analytics")
    glue, athena = c("glue"), c("athena")
    glue.create_database(DatabaseInput={"Name": P})
    cols = [{"Name": n, "Type": t} for n, t in [("sensor_id", "string"), ("zona_id", "string"), ("timestamp", "string"),
            ("humedad_suelo_pct", "double"), ("humedad_relativa_pct", "double"), ("temperatura_c", "double"), ("ph_suelo", "double")]]
    proy = {"projection.enabled": "true", "projection.fecha.type": "date", "projection.fecha.format": "yyyy-MM-dd",
            "projection.fecha.range": "2026-01-01,NOW", "projection.fecha.interval": "1",
            "projection.fecha.interval.unit": "DAYS", "projection.predio.type": "injected"}
    parts = [{"Name": "fecha", "Type": "string"}, {"Name": "predio", "Type": "string"}]
    glue.create_table(DatabaseName=P, TableInput={"Name": "lecturas_curated", "TableType": "EXTERNAL_TABLE",
        "PartitionKeys": parts, "Parameters": {**proy, "classification": "json", "compressionType": "gzip"},
        "StorageDescriptor": {"Columns": cols, "Location": f"s3://{cur}/curated/lecturas/",
            "InputFormat": "org.apache.hadoop.mapred.TextInputFormat",
            "OutputFormat": "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
            "SerdeInfo": {"SerializationLibrary": "org.openx.data.jsonserde.JsonSerDe"}}})
    glue.create_table(DatabaseName=P, TableInput={"Name": "lecturas_parquet", "TableType": "EXTERNAL_TABLE",
        "PartitionKeys": parts, "Parameters": {**proy, "classification": "parquet", "parquet.compression": "SNAPPY"},
        "StorageDescriptor": {"Columns": cols, "Location": f"s3://{cur}/curated/parquet/",
            "InputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
            "OutputFormat": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
            "SerdeInfo": {"SerializationLibrary": "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"}}})
    wg = {}
    for w in ("agronomos", "analistas"):
        athena.create_work_group(Name=f"{P}-{w}", Configuration={
            "EnforceWorkGroupConfiguration": True, "PublishCloudWatchMetricsEnabled": True,
            "BytesScannedCutoffPerQuery": 104857600,
            "ResultConfiguration": {"OutputLocation": f"s3://{cur}/athena-results/{w}/",
                                    "EncryptionConfiguration": {"EncryptionOption": "SSE_S3"}}})
        wg[w] = f"{P}-{w}"

    log("monitoring")
    topic = c("sns").create_topic(Name=f"{P}-alarmas")["TopicArn"]
    cw = c("cloudwatch")
    cw.put_metric_alarm(AlarmName=f"{P}-dlq-con-mensajes", Namespace="AWS/SQS",
                        MetricName="ApproximateNumberOfMessagesVisible",
                        Dimensions=[{"Name": "QueueName", "Value": f"{P}-ingest-dlq"}], Statistic="Maximum",
                        Period=60, EvaluationPeriods=1, Threshold=0, ComparisonOperator="GreaterThanThreshold",
                        TreatMissingData="notBreaching", AlarmActions=[topic])
    cw.put_metric_alarm(AlarmName=f"{P}-lotes-atrasados", Namespace="AWS/SQS",
                        MetricName="ApproximateAgeOfOldestMessage",
                        Dimensions=[{"Name": "QueueName", "Value": f"{P}-ingest"}], Statistic="Maximum",
                        Period=60, EvaluationPeriods=2, Threshold=300, ComparisonOperator="GreaterThanThreshold",
                        TreatMissingData="notBreaching", AlarmActions=[topic])
    cw.put_metric_alarm(AlarmName=f"{P}-processor-errores", Namespace="AWS/Lambda", MetricName="Errors",
                        Dimensions=[{"Name": "FunctionName", "Value": f"{P}-processor"}], Statistic="Sum",
                        Period=300, EvaluationPeriods=1, Threshold=0, ComparisonOperator="GreaterThanThreshold",
                        TreatMissingData="notBreaching", AlarmActions=[topic])

    log("access")
    roles = {}
    plant = dict(region=REG, account_id=cuenta, curated_bucket_arn=arn_b(cur), raw_bucket_arn=arn_b(raw),
                 catalogo_arn=t_arn["catalogo"], lecturas_arn=t_arn["lecturas"], alertas_arn=t_arn["alertas"],
                 glue_database=P, wg_agronomos_arn=f"arn:aws:athena:{REG}:{cuenta}:workgroup/{P}-agronomos",
                 wg_analistas_arn=f"arn:aws:athena:{REG}:{cuenta}:workgroup/{P}-analistas")
    for r, req in (("agronomo", True), ("encargado", True), ("analista", False)):
        roles[r] = iam.create_role(RoleName=f"{P}-{r}", MaxSessionDuration=3600,
            AssumeRolePolicyDocument=plantilla("access/policies/user-trust-policy.json.tftpl",
                                               principal=f"arn:aws:iam::{cuenta}:root", requiere_predio=req))["Role"]["Arn"]
        iam.put_role_policy(RoleName=f"{P}-{r}", PolicyName=f"{P}-{r}",
                            PolicyDocument=plantilla(f"access/policies/{r}-policy.json.tftpl", **plant))

    time.sleep(2)
    print(json.dumps({
        "account_id": cuenta, "lotes_url": f"{api['ApiEndpoint']}/v1/lotes", "api_id": api["ApiId"],
        "raw_bucket": raw, "curated_bucket": cur, "ingest_queue_url": q, "dlq_url": dlq,
        "tablas": {t: f"{P}-{t}" for t in tablas},
        "lambdas": {"processor": f"{P}-processor", "presign": f"{P}-presign"},
        "glue_database": P, "athena_workgroups": wg,
        "alarmas": [f"{P}-dlq-con-mensajes", f"{P}-lotes-atrasados", f"{P}-processor-errores"],
        "roles_usuario": roles}, indent=2))


if __name__ == "__main__":
    main()
