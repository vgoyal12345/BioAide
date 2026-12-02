"""Report file storage: a local folder by default, S3 when S3_BUCKET is set."""
import uuid
from pathlib import Path

from .config import settings


def _s3():
    import boto3

    return boto3.client("s3", region_name=settings.aws_region)


def save(patient_id: int, filename: str, data: bytes, content_type: str) -> str:
    suffix = Path(filename).suffix.lower()[:10]
    key = f"reports/{patient_id}/{uuid.uuid4().hex}{suffix}"
    if settings.s3_bucket:
        _s3().put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type)
    else:
        path = Path(settings.upload_dir) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return key


def load(key: str) -> bytes:
    if settings.s3_bucket:
        return _s3().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()
    return (Path(settings.upload_dir) / key).read_bytes()


def delete(key: str) -> None:
    if settings.s3_bucket:
        _s3().delete_object(Bucket=settings.s3_bucket, Key=key)
    else:
        (Path(settings.upload_dir) / key).unlink(missing_ok=True)
