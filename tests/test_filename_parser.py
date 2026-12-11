from pps.core.filename_parser import parse_filename


def test_parse_filename_success(sample_ply_path):
    info = parse_filename(sample_ply_path)
    assert info.parse_success is True
    assert info.job_number == "sample"
    assert info.scan_time == "20260203_093652"
    assert info.segment_name == "cloud_compared_07"
    assert info.formatted_date == "03-Feb-2026"
    assert info.formatted_time == "09:36:52"


def test_parse_filename_fallback():
    info = parse_filename("/some/dir/not_matching_pattern.ply")
    assert info.parse_success is False
    assert info.original_filename == "not_matching_pattern.ply"


def test_segment_number_comes_from_the_scan_number():
    from pps.core.filename_parser import parse_filename

    assert parse_filename("P/J/J#20260203_093652#SCAN001.ply").segment_number == "1"
    assert parse_filename("P/J/J#20260203_093652#scan_012_cloud.ply").segment_number == "12"
    assert parse_filename("P/J/J#20260203_093652#cloud_compared_07.ply").segment_number == "N/A"


def test_date_and_time_on_one_line():
    from pps.core.filename_parser import parse_filename

    info = parse_filename("P/J/J#20260203_093652#SCAN001.ply")
    assert info.formatted_date_time == "03-Feb-2026 09:36:52"
    assert info.source_path.endswith("J#20260203_093652#SCAN001.ply")
