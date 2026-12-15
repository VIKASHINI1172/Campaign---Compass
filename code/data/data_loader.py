"""Read kickoff files relative to the checkout, independent of working directory."""
import csv
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "dataset"


def load_csvs():
    tables = {}
    for path in sorted(DATA.glob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = reader.fieldnames
            rows = list(reader)
            if not columns or len(set(columns)) != len(columns) or any(
                None in row or None in row.values() for row in rows
            ):
                raise ValueError(f"Malformed CSV: {path}")
            tables[path.stem] = columns, rows
    return tables


def load_briefs():
    briefs = {}
    for path in sorted((DATA / "campaign_briefs").glob("*.md")):
        body = path.read_text(encoding="utf-8")
        campaign, = set(re.findall(r"\bcampaign_\d+\b", body))
        if campaign in briefs:
            raise ValueError(f"Duplicate brief for {campaign}")
        briefs[campaign] = path.name
    return briefs
