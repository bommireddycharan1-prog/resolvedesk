"""Tests for Backblaze B2 object storage, local fallback, protected download,
anonymous UUID object keys, and TiDB Cloud TLS/SSL auto-configuration.
"""

import io
import os
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from config import _build_engine_options, _build_mysql_uri
from app.extensions import db
from app.models import Category, Complaint, Department, User


PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _seed_users():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cse = Department.query.filter_by(department_code="CSE").first()
    cat = Category.query.first()

    stu = User(
        full_name="Evidence Student",
        email="evidencestu@sasi.ac.in",
        role="USER",
        department_id=cse.department_id,
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    stu.set_password("EvidPass1")

    outsider = User(
        full_name="Outsider User",
        email="outsider2@sasi.ac.in",
        role="USER",
        is_active=True,
        email_verified=True,
        email_verified_at=now,
    )
    outsider.set_password("EvidPass1")

    fac = User(
        full_name="Dr. Evidence Faculty",
        email="evidencefac@sasi.ac.in",
        role="FACULTY",
        department_id=cse.department_id,
        is_active=True,
        is_faculty_approved=True,
        email_verified=True,
        email_verified_at=now,
    )
    fac.set_password("EvidPass1")

    db.session.add_all([stu, outsider, fac])
    db.session.commit()
    return stu, outsider, fac, cse, cat


def test_tidb_ssl_and_mysql_uri_normalization(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "mysql://u:p@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/resolvedesk")
    uri = _build_mysql_uri()
    assert uri.startswith("mysql+pymysql://")
    opts = _build_engine_options()
    assert "connect_args" in opts and "ssl" in opts["connect_args"]


def test_complaint_attachment_local_upload_idor_and_cleanup(app, client, tmp_path):
    app.config["LOCAL_UPLOAD_DIR"] = str(tmp_path)
    with app.app_context():
        stu, outsider, fac, cse, cat = _seed_users()
        dept_id, fac_id, cat_id = cse.department_id, fac.user_id, cat.category_id

    client.post("/login", data={"email": "evidencestu@sasi.ac.in", "password": "EvidPass1"})

    # Reject fake image
    bad = client.post(
        "/complaints/new",
        data={
            "title": "Bad Attachment Test",
            "category_id": str(cat_id),
            "priority": "Medium",
            "department_id": str(dept_id),
            "faculty_ids": [str(fac_id)],
            "description": "Trying to upload non-image bytes to complaint.",
            "attachment": (io.BytesIO(b"not an image"), "fake.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad.status_code == 200
    assert b"not a valid PNG" in bad.data

    # Valid anonymous upload
    ok = client.post(
        "/complaints/new",
        data={
            "title": "Broken Lab Switch",
            "category_id": str(cat_id),
            "priority": "High",
            "department_id": str(dept_id),
            "faculty_ids": [str(fac_id)],
            "description": "Power switch sparks in Lab 4 near terminal 12.",
            "is_anonymous": "1",
            "attachment": (io.BytesIO(PNG_BYTES), "Evidence_Student_Secret.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert ok.status_code == 200

    with app.app_context():
        comp = Complaint.query.filter_by(title="Broken Lab Switch").one()
        cid = comp.complaint_id
        assert comp.attachment_key is not None
        assert comp.attachment_key.startswith("complaints/")
        # Object key is UUID-based and contains zero student identity
        assert "Evidence" not in comp.attachment_key
        saved_file = tmp_path / comp.attachment_key
        assert saved_file.exists()

    # Owner can view attachment
    img_resp = client.get(f"/complaints/{cid}/attachment")
    assert img_resp.status_code == 200
    assert img_resp.data == PNG_BYTES
    client.post("/logout")

    # Outsider student gets 403
    client.post("/login", data={"email": "outsider2@sasi.ac.in", "password": "EvidPass1"})
    assert client.get(f"/complaints/{cid}/attachment").status_code == 403
    client.post("/logout")

    # Targeted faculty can view attachment
    client.post("/login", data={"email": "evidencefac@sasi.ac.in", "password": "EvidPass1"})
    assert client.get(f"/complaints/{cid}/attachment").status_code == 200
    client.post("/logout")

    # Owner withdraws Pending complaint -> deletes stored file
    client.post("/login", data={"email": "evidencestu@sasi.ac.in", "password": "EvidPass1"})
    client.post(f"/complaints/{cid}/delete")
    assert not saved_file.exists()


def test_backblaze_b2_s3_client_upload_and_fetch(app, client):
    app.config["B2_ENDPOINT"] = "https://s3.us-west-004.backblazeb2.com"
    app.config["B2_KEY_ID"] = "b2_test_key"
    app.config["B2_APPLICATION_KEY"] = "b2_test_secret"
    app.config["B2_BUCKET_NAME"] = "resolvedesk-bucket"

    with app.app_context():
        stu, _outsider, fac, cse, cat = _seed_users()
        dept_id, fac_id, cat_id = cse.department_id, fac.user_id, cat.category_id

    mock_s3 = MagicMock()
    mock_s3.get_object.return_value = {
        "Body": io.BytesIO(PNG_BYTES),
        "ContentType": "image/png",
    }

    client.post("/login", data={"email": "evidencestu@sasi.ac.in", "password": "EvidPass1"})
    with patch("app.services.storage_service._b2_client", return_value=mock_s3):
        resp = client.post(
            "/complaints/new",
            data={
                "title": "B2 Cloud Photo Test",
                "category_id": str(cat_id),
                "priority": "Medium",
                "department_id": str(dept_id),
                "faculty_ids": [str(fac_id)],
                "description": "Testing Backblaze B2 S3 upload and fetch flow.",
                "attachment": (io.BytesIO(PNG_BYTES), "b2_photo.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert resp.status_code == 200
        mock_s3.put_object.assert_called_once()
        put_kwargs = mock_s3.put_object.call_args.kwargs
        assert put_kwargs["Bucket"] == "resolvedesk-bucket"
        assert put_kwargs["Body"] == PNG_BYTES

        with app.app_context():
            cid = Complaint.query.filter_by(title="B2 Cloud Photo Test").one().complaint_id

        dl = client.get(f"/complaints/{cid}/attachment")
        assert dl.status_code == 200
        assert dl.data == PNG_BYTES
