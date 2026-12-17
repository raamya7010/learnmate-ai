import os
import tempfile
from pathlib import Path
import boto3
from botocore.client import Config

from app.config import get_settings


class PrivateStorageService:
    """Private PDF storage supporting Backblaze B2 private buckets (prod) and private local disk (dev)."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._s3_client = None

    @property
    def is_b2(self) -> bool:
        return (
            self.settings.STORAGE_BACKEND == "b2"
            and bool(self.settings.B2_ENDPOINT_URL)
            and bool(self.settings.B2_BUCKET_NAME)
            and bool(self.settings.B2_KEY_ID)
            and bool(self.settings.B2_APPLICATION_KEY)
        )

    @property
    def backend_name(self) -> str:
        return "b2" if self.is_b2 else "local_private"

    def _get_s3(self):
        if self._s3_client is None:
            self._s3_client = boto3.client(
                "s3",
                endpoint_url=self.settings.B2_ENDPOINT_URL,
                region_name=self.settings.B2_REGION,
                aws_access_key_id=self.settings.B2_KEY_ID,
                aws_secret_access_key=self.settings.B2_APPLICATION_KEY,
                config=Config(signature_version="s3v4"),
            )
        return self._s3_client

    def _local_path(self, storage_key: str) -> Path:
        base = Path(self.settings.LOCAL_PRIVATE_STORAGE_DIR).resolve()
        target = (base / storage_key).resolve()
        if not str(target).startswith(str(base)):
            raise ValueError("Invalid storage path")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def build_key(self, user_id: str, document_id: str) -> str:
        return f"users/{user_id}/{document_id}.pdf"

    def generate_presigned_put_url(self, storage_key: str, expires_in: int = 180) -> str | None:
        if not self.is_b2:
            return None
        return self._get_s3().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.settings.B2_BUCKET_NAME,
                "Key": storage_key,
                "ContentType": "application/pdf",
            },
            ExpiresIn=expires_in,
        )

    def generate_presigned_get_url(self, storage_key: str, expires_in: int = 60) -> str | None:
        if not self.is_b2:
            return None
        return self._get_s3().generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.settings.B2_BUCKET_NAME,
                "Key": storage_key,
            },
            ExpiresIn=expires_in,
        )

    def save_bytes(self, storage_key: str, data: bytes) -> None:
        if self.is_b2:
            self._get_s3().put_object(
                Bucket=self.settings.B2_BUCKET_NAME,
                Key=storage_key,
                Body=data,
                ContentType="application/pdf",
            )
        else:
            path = self._local_path(storage_key)
            path.write_bytes(data)

    def get_object_size(self, storage_key: str) -> int:
        if self.is_b2:
            head = self._get_s3().head_object(
                Bucket=self.settings.B2_BUCKET_NAME, Key=storage_key
            )
            return int(head["ContentLength"])
        path = self._local_path(storage_key)
        return path.stat().st_size

    def read_bytes(self, storage_key: str, start: int | None = None, end: int | None = None) -> bytes:
        if self.is_b2:
            kwargs: dict = {"Bucket": self.settings.B2_BUCKET_NAME, "Key": storage_key}
            if start is not None and end is not None:
                kwargs["Range"] = f"bytes={start}-{end}"
            resp = self._get_s3().get_object(**kwargs)
            return resp["Body"].read()
        path = self._local_path(storage_key)
        with path.open("rb") as f:
            if start is not None:
                f.seek(start)
                if end is not None:
                    return f.read(end - start + 1)
            return f.read()

    def download_to_temp_file(self, storage_key: str) -> str:
        """Download private PDF to a temporary local file for PyMuPDF streaming."""
        fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        if self.is_b2:
            self._get_s3().download_file(self.settings.B2_BUCKET_NAME, storage_key, tmp_path)
        else:
            src = self._local_path(storage_key)
            Path(tmp_path).write_bytes(src.read_bytes())
        return tmp_path

    def delete_object(self, storage_key: str) -> None:
        if self.is_b2:
            try:
                self._get_s3().delete_object(
                    Bucket=self.settings.B2_BUCKET_NAME, Key=storage_key
                )
            except Exception:
                pass
        else:
            try:
                path = self._local_path(storage_key)
                if path.exists():
                    path.unlink()
            except Exception:
                pass


storage_service = PrivateStorageService()
