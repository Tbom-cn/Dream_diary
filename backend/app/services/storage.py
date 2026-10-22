"""对象存储适配器（文档「四、2」：dev 本地 /static，生产 S3/MinIO + CDN）。

统一出口（分享卡片等静态对象共用）：
- save_object：写入对象，返回存储 key（S3）或文件名（本地）；
- object_exists：对象是否已存在（幂等复用判断）；
- public_url_for：拼公开访问 URL。

S3 模式判定：settings.s3_bucket 非空。S3 客户端懒加载（仅真正使用时才
import boto3），本地开发无需配置即可跑本地模式；endpoint_url 兼容
MinIO / Cloudflare R2 等 S3 兼容端点。公开 URL 优先取 s3_public_base_url
（CDN/桶域名），未配置时兜底 endpoint/bucket 路径式 URL。
"""

import logging
from functools import lru_cache
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


def is_s3_enabled() -> bool:
    """是否启用 S3 存储（s3_bucket 非空即启用）。"""
    return bool(settings.s3_bucket)


@lru_cache(maxsize=1)
def _get_s3_client():
    """懒加载 boto3 S3 客户端（依赖在 requirements.txt，仅 S3 模式运行时导入）。"""
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url or None,
        aws_access_key_id=settings.s3_access_key_id or None,
        aws_secret_access_key=settings.s3_secret_access_key or None,
        region_name=settings.s3_region or None,
    )


def save_object(data: bytes, key: str, content_type: str = "application/octet-stream") -> str:
    """写入对象：S3 模式 PUT 到 s3_bucket；本地模式落盘 share_static_dir。

    返回存储 key（S3）或文件名（本地，取 key 末段）。
    """
    filename = key.rsplit("/", 1)[-1]
    if is_s3_enabled():
        _get_s3_client().put_object(
            Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type
        )
        return key
    out_dir = Path(settings.share_static_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / filename).write_bytes(data)
    return filename


def object_exists(key: str) -> bool:
    """对象是否已存在：S3 用 head_object（404 → False），本地查文件。"""
    filename = key.rsplit("/", 1)[-1]
    if is_s3_enabled():
        from botocore.exceptions import ClientError

        try:
            _get_s3_client().head_object(Bucket=settings.s3_bucket, Key=key)
            return True
        except ClientError:
            return False
    return (Path(settings.share_static_dir) / filename).exists()


def public_url_for(key: str) -> str:
    """公开访问 URL：S3 用 s3_public_base_url（CDN 基址，未配置时兜底
    endpoint/bucket 路径式 URL）；本地用 {app_base_url}/static/share/。"""
    filename = key.rsplit("/", 1)[-1]
    if is_s3_enabled():
        base = (settings.s3_public_base_url or "").rstrip("/")
        if not base:
            endpoint = (
                settings.s3_endpoint_url
                or f"https://s3.{settings.s3_region or 'us-east-1'}.amazonaws.com"
            ).rstrip("/")
            base = f"{endpoint}/{settings.s3_bucket}"
        return f"{base}/{key}"
    return f"{settings.app_base_url}/static/share/{filename}"
