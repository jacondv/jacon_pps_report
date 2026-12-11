"""
Parse project information from PLY filename.
Format: .../Projects/{project}/{job}/{job}#{yyyMMdd_hhmmss}#{segment}.ply
"""

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional

# Project-information fields printed on the report (key, label). Their values
# come from the file name; the user can override any of them by hand.
REPORT_FIELDS = (
    ("site", "Site"),
    ("job_name", "Job Name"),
    ("segment", "Segment"),
    ("date_time", "Date & Time"),
)
# What the parser puts in a field it couldn't read from the file name.
MISSING_VALUES = ("", "N/A", "UNKNOWN", "-")


@dataclass
class ProjectInfo:
    """Project information extracted from filename."""
    project_name: str
    job_number: str
    scan_time: str
    segment_name: str
    original_filename: str
    parse_success: bool = True
    source_path: str = ""  # full path of the PLY file
    # Hand-edited report values, by REPORT_FIELDS key; absent = from file name.
    overrides: Dict[str, str] = field(default_factory=dict)

    def parsed_value(self, key: str) -> str:
        """The value read from the file name."""
        return {
            "site": lambda: self.project_name,
            "job_name": lambda: self.job_number,
            "segment": lambda: self.segment_number,
            "date_time": lambda: self.formatted_date_time,
        }[key]()

    def value(self, key: str) -> str:
        """What the report shows: the user's edit, else the parsed value."""
        return self.overrides.get(key) or self.parsed_value(key)

    def is_missing(self, key: str) -> bool:
        return self.value(key).strip().upper() in MISSING_VALUES

    def missing_fields(self) -> list:
        """Labels of the report fields that have no real value."""
        return [label for key, label in REPORT_FIELDS if self.is_missing(key)]

    def is_overridden(self, key: str) -> bool:
        return bool(self.overrides.get(key))

    @property
    def segment_number(self) -> str:
        """Scan number from the file name: SCAN001 -> "1"; "N/A" if absent."""
        match = SCAN_NUMBER_PATTERN.search(self.original_filename)
        return str(int(match.group(1))) if match else "N/A"

    @property
    def formatted_date_time(self) -> str:
        """Date and time on one line, e.g. "03-Feb-2026 09:36:52"."""
        parts = [p for p in (self.formatted_date, self.formatted_time) if p and p != "N/A"]
        return " ".join(parts) or "N/A"
    
    @property
    def formatted_date(self) -> str:
        """Format date as dd-MMM-yyyy."""
        if '_' in self.scan_time:
            date_str = self.scan_time.split('_')[0]
            if len(date_str) == 8:
                try:
                    dt = datetime.strptime(date_str, '%Y%m%d')
                    return dt.strftime('%d-%b-%Y')
                except ValueError:
                    pass
        return "N/A"
    
    @property
    def formatted_time(self) -> str:
        """Format time as HH:MM:SS."""
        if '_' in self.scan_time:
            time_str = self.scan_time.split('_')[1]
            if len(time_str) == 6:
                try:
                    return f"{time_str[:2]}:{time_str[2:4]}:{time_str[4:6]}"
                except ValueError:
                    pass
        elif len(self.scan_time) == 6:
            return f"{self.scan_time[:2]}:{self.scan_time[2:4]}:{self.scan_time[4:6]}"
        return self.scan_time
    
    @property
    def report_date(self) -> str:
        """Get current date for report."""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


SCAN_NUMBER_PATTERN = re.compile(r"SCAN_?(\d+)", re.IGNORECASE)

FILENAME_PATTERN = re.compile(
    r"""
    ^(?P<job>[^#]+)                    # job name
    \#
    (?P<time>\d{8}_\d{6})             # yyyymmdd_hhmmss
    \#
    (?P<segment>.+)                   # segment (có thể chứa #)
    $
    """,
    re.VERBOSE
)


def parse_filename(filepath: str) -> ProjectInfo:
    """
    Parse PLY filename to extract project information.

    Expected format:
    .../Projects/{project}/{job}/{job}#{yyyMMdd_hhmmss}#{segment}.ply

    The `project` field of a job_info.json next to the PLY, when present,
    takes priority over the folder name for the project (Site).
    """
    info = _parse_path(filepath)
    from pps.core.job_info import read_project_name

    job_project = read_project_name(filepath)
    if job_project:
        info.project_name = job_project
    return info


def _parse_path(filepath: str) -> ProjectInfo:

    # ===== Extract path info =====
    dir_path = os.path.dirname(filepath)
    job_dir = os.path.basename(dir_path)
    project_dir = os.path.basename(os.path.dirname(dir_path))

    filename = os.path.basename(filepath)
    name_without_ext, _ = os.path.splitext(filename)

    # ===== Regex parse =====
    match: Optional[re.Match] = FILENAME_PATTERN.match(name_without_ext)

    if match:
        parsed_job = match.group("job")
        scan_time = match.group("time")
        segment_name = match.group("segment")

        # Ưu tiên job từ folder (ổn định hơn)
        job_number = job_dir

        # Nếu project_dir trùng job thì coi như thiếu project
        project_name = project_dir if project_dir != parsed_job else "Unknown"

        return ProjectInfo(
            project_name=project_name,
            job_number=job_number,
            scan_time=scan_time,
            segment_name=segment_name,
            original_filename=filename,
            parse_success=True,
            source_path=os.path.abspath(filepath),
        )

    # ===== Fallback =====
    return ProjectInfo(
        project_name=project_dir,
        job_number=job_dir,
        scan_time="N/A",
        segment_name=name_without_ext,
        original_filename=filename,
        parse_success=False,
        source_path=os.path.abspath(filepath),
    )