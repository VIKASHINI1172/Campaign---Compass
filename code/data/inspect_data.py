"""Run with python3 code/data/inspect_data.py. Inventory includes all dates."""
from collections import Counter

if __package__:
    from .data_loader import DATA, load_csvs, load_briefs
    from .database import databases
else:
    from data_loader import DATA, load_csvs, load_briefs
    from database import databases


def inspect():
    tables, briefs = load_csvs(), load_briefs()
    errors, details = [], []
    rows = {}

    def profile(name, fields, records, key, source):
        rows[name] = records
        ids = [tuple(r[k] for k in key) for r in records]
        duplicates = len(ids) - len(set(ids))
        if duplicates or any(not all(i) for i in ids):
            errors.append(name + " invalid key")
        details.extend([f"\n### {source} · {name} ({len(records)} rows)\n",
                        f"Key: {', '.join(key)}. Duplicate keys: {duplicates}.\n",
                        "| Column | Type | NULL | Blank | Repeated ID rows |",
                        "|---|---|---:|---:|---:|"])
        for col, dtype in fields:
            values = [r[col] for r in records]
            present = [v for v in values if v not in (None, "")]
            repeats = len(present) - len(set(present)) if col.endswith("_id") else "—"
            details.append(f"| {col} | {dtype} | {values.count(None)} | {values.count('')} | {repeats} |")

    for name, (columns, records) in tables.items():
        profile(name, [(c, "text") for c in columns], records, ["case_id"], "CSV")
    with databases() as dbs:
        for file, db in dbs.items():
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                errors.append(file)
            for name, ddl in db.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"):
                cols = list(db.execute("SELECT * FROM pragma_table_info(?)", (name,)))
                key = [c["name"] for c in sorted(cols, key=lambda c: c["pk"]) if c["pk"]]
                profile(name, [(c["name"], c["type"]) for c in cols],
                        list(db.execute(f'SELECT * FROM "{name}"')), key, file + ".sqlite")
                details.extend(["\n<details><summary>Constraints and schema</summary>\n",
                                "```sql", ddl, "```", "</details>"])

    scored, samples, plans = (rows[n] for n in
                             ("marketing_requests", "sample_marketing_requests", "sample_output"))
    actual = (len(scored), len(samples), len(plans), len(briefs), len(dbs))
    if actual != (500, 37, 37, 30, 8) or len(tables) != 4 or rows["output"]:
        errors.append("Unexpected input counts")
    requests = scored + samples
    cases = {r["case_id"]: r["campaign_id"] for r in requests}
    if len(cases) != len(requests) or {r["case_id"] for r in samples} != {r["case_id"] for r in plans}:
        errors.append("Case coverage mismatch")
    media = {p.relative_to(DATA).as_posix() for p in (DATA / "media").rglob("*") if p.is_file()}
    refs = {p for r in rows["ads"] for p in r["media_path"].splitlines()}
    report = ["# Campaign Compass · Data dictionary", "",
              "Inventory across all dates. Counts include peer records and future snapshots.",
              "CSV keys are logical. SQLite keys are declared. No SQL foreign keys are declared.",
              "Repeated ID rows count nonempty occurrences after the first, normal for shared references and composite keys.",
              "Blank means an empty string. Zero is a measured value. output.csv contains only the header.", "",
              f"Scored / samples / worked plans / briefs / databases: {actual}", "",
              "## Logical joins", "", "| From | To | Unmatched nonempty rows |", "|---|---|---:|"]

    def link(source, column, target, valid):
        missing = sum(r[column] not in valid for r in rows[source] if r[column])
        report.append(f"| {source}.{column} | {target} | {missing} |")
        if missing:
            errors.append(source + "." + column)

    rows["requests"] = requests
    link("requests", "campaign_id", "brief Campaign ID", briefs)
    link("sample_output", "case_id", "sample_marketing_requests.case_id", {r["case_id"] for r in samples})
    link("case_scopes", "case_id", "requests.case_id", cases)
    link("ads", "campaign_id", "brief Campaign ID", briefs)
    link("ads", "media_path", "dataset-relative files (one per line)",
         {r["media_path"] for r in rows["ads"] if set(r["media_path"].splitlines()) <= media})
    for child, parent, col in [
        ("delivery_report", "case_scopes", "scope_id"), ("delivery_report", "ads", "ad_id"),
        ("ad_limits", "case_scopes", "scope_id"), ("ad_limits", "ads", "ad_id"),
        *((n, "delivery_report", "delivery_id") for n in
          ("outcome_reports", "secondary_reports", "ab_tests", "video_segment_metrics"))]:
        link(child, col, parent + "." + col, {r[col] for r in rows[parent]})
    report.extend(["", "Requests combine both request CSVs. A case can have several scopes. "
                   "Scopes without case IDs have no client eligibility. Use ads.ad_source to distinguish peers.",
                   "", "A scope can have many deliveries. Check the ad campaign against the request. "
                   "Match limits on both scope_id and ad_id, retaining effective and publication dates. "
                   "Scope caps apply across ads. Remaining capacity is separate from USD.",
                   "", "Each delivery can have many outcome and secondary snapshots. Match the requested event "
                   "and stage or metric and window before aggregating. Joining raw snapshots together multiplies rows. "
                   "Keep reported_on separate from settles_on.",
                   "", "Group comparison assignments by comparison_id and arm_id, retaining every delivery. "
                   "Video segment bounds are milliseconds from the original media start. "
                   "Blank media paths have no linked file.", "", "## Media", "",
                   f"{len(media)} files by extension, {len(refs)} distinct referenced paths, "
                   f"{len(media - refs)} unreferenced files.", ""])
    for ext, count in sorted(Counter(p.suffix.lower() for p in (DATA / 'media').rglob('*') if p.is_file()).items()):
        report.append(f"- {ext} · {count}")
    report.extend(["", "## Briefs", ""] + [f"- {k} → {v}" for k, v in sorted(briefs.items())])
    dest = DATA.parent / "code/docs/data_dictionary.md"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text("\n".join(report + ["", "## Tables"] + details) + "\n", encoding="utf-8")
    print("\n".join(report[:26]))
    if errors:
        raise ValueError(errors)
    print("PASS", dest)


if __name__ == "__main__":
    inspect()
