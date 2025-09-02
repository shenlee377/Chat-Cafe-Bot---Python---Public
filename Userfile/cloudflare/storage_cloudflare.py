from __future__ import annotations
"""Cloudflare R2 helper utilities (presigned upload & access)."""
import os, time, mimetypes, uuid
from dataclasses import dataclass
from typing import Optional, Dict, Any, List
import boto3
from botocore.client import Config as BotoConfig

R2_REGION = os.getenv('R2_REGION', 'auto')
R2_ENDPOINT = os.getenv('R2_ENDPOINT')
R2_ACCESS_KEY_ID = os.getenv('R2_ACCESS_KEY_ID')
R2_SECRET_ACCESS_KEY = os.getenv('R2_SECRET_ACCESS_KEY')
R2_BUCKET = os.getenv('R2_BUCKET')
R2_PUBLIC_BASE = os.getenv('R2_PUBLIC_BASE')

_session_cache = None
_s3_client = None

class R2NotConfigured(RuntimeError):
    pass

def _ensure():
    if not (R2_ENDPOINT and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_BUCKET):
        raise R2NotConfigured('R2 not fully configured: need R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET')

def get_s3_client():
    global _s3_client, _session_cache
    if _s3_client is None:
        _ensure()
        _session_cache = boto3.session.Session()
        _s3_client = _session_cache.client(
            's3',
            region_name=R2_REGION,
            endpoint_url=R2_ENDPOINT,
            aws_access_key_id=R2_ACCESS_KEY_ID,
            aws_secret_access_key=R2_SECRET_ACCESS_KEY,
            config=BotoConfig(signature_version='s3v4')
        )
    return _s3_client

# ============== 基本操作封裝（S3 相容） ==============

def head_object(key: str) -> Optional[dict]:
    s3 = get_s3_client()
    try:
        return s3.head_object(Bucket=R2_BUCKET, Key=key)
    except Exception:
        return None

def list_prefix(prefix: str, max_keys: int = 100) -> list[dict]:
    s3 = get_s3_client()
    try:
        resp = s3.list_objects_v2(Bucket=R2_BUCKET, Prefix=prefix, MaxKeys=max_keys)
        return resp.get('Contents', [])
    except Exception:
        return []

def upload_bytes(key: str, data: bytes, content_type: str | None = None, acl: str = 'private') -> bool:
    s3 = get_s3_client()
    try:
        extra = {}
        if content_type:
            extra['ContentType'] = content_type
        if acl:
            extra['ACL'] = acl
        s3.put_object(Bucket=R2_BUCKET, Key=key, Body=data, **extra)
        return True
    except Exception:
        return False

# ============== Multipart Upload 封裝 ==============

def multipart_create(key: str, content_type: str | None = None) -> Optional[str]:
    s3 = get_s3_client()
    args = {'Bucket': R2_BUCKET, 'Key': key}
    if content_type:
        args['ContentType'] = content_type
    try:
        resp = s3.create_multipart_upload(**args)
        return resp.get('UploadId')
    except Exception:
        return None

def multipart_upload_part(key: str, upload_id: str, part_number: int, data: bytes) -> Optional[str]:
    s3 = get_s3_client()
    try:
        resp = s3.upload_part(Bucket=R2_BUCKET, Key=key, UploadId=upload_id, PartNumber=part_number, Body=data)
        return resp.get('ETag')
    except Exception:
        return None

def multipart_complete(key: str, upload_id: str, parts: List[dict]) -> bool:
    s3 = get_s3_client()
    try:
        s3.complete_multipart_upload(
            Bucket=R2_BUCKET,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={'Parts': parts}
        )
        return True
    except Exception:
        return False

def multipart_abort(key: str, upload_id: str) -> bool:
    s3 = get_s3_client()
    try:
        s3.abort_multipart_upload(Bucket=R2_BUCKET, Key=key, UploadId=upload_id)
        return True
    except Exception:
        return False

@dataclass
class PresignedUpload:
    key: str
    url: str
    fields: Dict[str, Any]
    public_url: Optional[str]
    expires_in: int

def guess_content_type(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or 'application/octet-stream'

def create_presigned_post(filename: str, content_type: str | None = None, max_size: int = 10_000_000, expires_in: int = 3600) -> PresignedUpload:
    s3 = get_s3_client()
    ext = ''
    if '.' in filename:
        ext = filename.rsplit('.', 1)[1].lower()
    key = f"uploads/{time.strftime('%Y/%m/%d')}/{uuid.uuid4().hex}{('.' + ext) if ext else ''}"
    ct = content_type or guess_content_type(filename)
    conditions = [["content-length-range", 0, max_size], {"acl": "private"}, {"Content-Type": ct}]
    fields = {"acl": "private", "Content-Type": ct}
    resp = s3.generate_presigned_post(
        Bucket=R2_BUCKET,
        Key=key,
        Fields=fields,
        Conditions=conditions,
        ExpiresIn=expires_in
    )
    public_url = f"{R2_PUBLIC_BASE.rstrip('/')}/{key}" if R2_PUBLIC_BASE else None
    return PresignedUpload(key=key, url=resp['url'], fields=resp['fields'], public_url=public_url, expires_in=expires_in)

def generate_presigned_get(key: str, expires_in: int = 600) -> str:
    s3 = get_s3_client()
    return s3.generate_presigned_url('get_object', Params={'Bucket': R2_BUCKET, 'Key': key}, ExpiresIn=expires_in)

def delete_object(key: str) -> bool:
    s3 = get_s3_client()
    try:
        s3.delete_object(Bucket=R2_BUCKET, Key=key)
        return True
    except Exception:
        return False
