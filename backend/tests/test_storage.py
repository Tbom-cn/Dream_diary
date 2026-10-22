"""对象存储适配器测试（B8：dev 本地 / 生产 S3/MinIO 双模式）。

覆盖：本地模式落盘与存在性 / S3 模式 put/head（客户端桩，不真连）/
公开 URL 拼接（CDN 基址与 endpoint 兜底）/ 分享卡片出口走适配器。
"""

from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from app.core.config import settings
from app.services import storage
from app.services.share import card_object_key, image_url_for, save_card_png


class _FakeS3Client:
    """记录 put/head 调用的 S3 客户端桩。"""

    def __init__(self) -> None:
        self.objects: dict[str, dict[str, object]] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[Key] = {"bucket": Bucket, "body": Body, "content_type": ContentType}

    def head_object(self, Bucket: str, Key: str) -> dict[str, object]:
        if Key in self.objects:
            return {"ContentLength": 1}
        raise ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject")


@pytest.fixture
def fake_s3(monkeypatch: pytest.MonkeyPatch) -> _FakeS3Client:
    """启用 S3 模式（不真连）：bucket/CDN 配置 + 客户端替换为桩。"""
    fake = _FakeS3Client()
    monkeypatch.setattr(settings, "s3_bucket", "dream-diary-test")
    monkeypatch.setattr(settings, "s3_public_base_url", "https://cdn.example.com")
    monkeypatch.setattr(storage, "_get_s3_client", lambda: fake)
    return fake


async def test_save_object_local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """本地模式：落盘 share_static_dir，返回文件名，存在性查文件。"""
    monkeypatch.setattr(settings, "s3_bucket", "")
    monkeypatch.setattr(settings, "share_static_dir", str(tmp_path))

    filename = storage.save_object(b"\x89PNG", "share/abc.png", "image/png")

    assert filename == "abc.png"
    assert (tmp_path / "abc.png").read_bytes() == b"\x89PNG"
    assert storage.object_exists("share/abc.png") is True
    assert storage.object_exists("share/none.png") is False


async def test_save_object_s3(fake_s3: _FakeS3Client) -> None:
    """S3 模式：PUT 到配置 bucket（key/content_type 原样），返回 key。"""
    key = storage.save_object(b"\x89PNG", "share/abc.png", "image/png")

    assert key == "share/abc.png"
    assert fake_s3.objects["share/abc.png"] == {
        "bucket": "dream-diary-test",
        "body": b"\x89PNG",
        "content_type": "image/png",
    }
    assert storage.object_exists("share/abc.png") is True
    assert storage.object_exists("share/missing.png") is False


async def test_public_url_s3_uses_cdn_base(fake_s3: _FakeS3Client) -> None:
    """S3 模式公开 URL 优先用 s3_public_base_url（CDN 基址）。"""
    assert storage.public_url_for("share/abc.png") == "https://cdn.example.com/share/abc.png"


async def test_public_url_s3_falls_back_to_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未配 CDN 基址时兜底 endpoint/bucket 路径式 URL。"""
    monkeypatch.setattr(settings, "s3_bucket", "dream-diary-test")
    monkeypatch.setattr(settings, "s3_public_base_url", "")
    monkeypatch.setattr(settings, "s3_endpoint_url", "https://minio.internal:9000")
    assert (
        storage.public_url_for("share/abc.png")
        == "https://minio.internal:9000/dream-diary-test/share/abc.png"
    )


async def test_share_card_png_via_s3(fake_s3: _FakeS3Client) -> None:
    """分享卡片出口走适配器：save_card_png 返回 key，image_url_for 拼 CDN URL。"""
    key = save_card_png(b"\x89PNG", "tok123")

    assert key == card_object_key("tok123") == "share/tok123.png"
    assert image_url_for("tok123") == "https://cdn.example.com/share/tok123.png"
