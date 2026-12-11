import json
import os

from pps.core.job_info import resolve_targets


def test_no_job_info_file_uses_fixed_fallback(tmp_path):
    ply_path = tmp_path / "sample.ply"
    ply_path.write_bytes(b"")
    assert resolve_targets(str(ply_path)) == (40.0, 60.0)


def test_job_info_file_overrides_targets(tmp_path):
    ply_path = tmp_path / "sample.ply"
    ply_path.write_bytes(b"")
    job_info = {
        "name": "JOB20260528",
        "parameters": {"target_thickness": 60, "tolerance": 10},
    }
    (tmp_path / "job_info.json").write_text(json.dumps(job_info), encoding="utf-8")

    assert resolve_targets(str(ply_path)) == (50, 70)


def test_job_info_file_missing_parameters_uses_defaults(tmp_path):
    ply_path = tmp_path / "sample.ply"
    ply_path.write_bytes(b"")
    (tmp_path / "job_info.json").write_text(json.dumps({}), encoding="utf-8")

    # default target_thickness=30, tolerance=10
    assert resolve_targets(str(ply_path)) == (20, 40)


def test_project_from_job_info_becomes_the_site(tmp_path):
    import json

    from pps.core.filename_parser import parse_filename

    ply = tmp_path / "date4#20261209_080456#cloud_compared_01#SCAN001.ply"
    ply.write_bytes(b"")
    assert parse_filename(str(ply)).value("site") != "test202612"

    (tmp_path / "job_info.json").write_text(json.dumps({"name": "date4", "project": "test202612"}))
    info = parse_filename(str(ply))
    assert info.value("site") == "test202612"
    assert info.value("segment") == "1"
    assert "Site" not in info.missing_fields()


def test_blank_or_broken_job_info_keeps_the_folder_site(tmp_path):
    from pps.core.filename_parser import parse_filename

    job = tmp_path / "Tunnel A" / "J1"
    job.mkdir(parents=True)
    ply = job / "J1#20261209_080456#SCAN002.ply"
    ply.write_bytes(b"")
    (job / "job_info.json").write_text('{"project": "  "}')
    assert parse_filename(str(ply)).value("site") == "Tunnel A"
    (job / "job_info.json").write_text("not json")
    assert parse_filename(str(ply)).value("site") == "Tunnel A"
