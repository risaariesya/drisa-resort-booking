"""Manual core-data exports retained for Phase 2.

PostgreSQL dump/restore scheduling and remote-drive delivery are intentionally
outside the approved Phase 2 core scope.
"""

import base64
import csv
import io
import json
import zipfile
from datetime import date, datetime

from sqlalchemy import select

from drims.extensions import db
from drims.models.mixins import utcnow


def _serialize(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return {"base64": base64.b64encode(value).decode("ascii")}
    return str(value)


def export_database(export_format):
    export_format = export_format.upper()
    if export_format not in {"JSON", "CSV"}:
        raise ValueError("Format export mesti JSON atau CSV.")
    tables = sorted(db.metadata.tables.values(), key=lambda table: table.name)
    output = io.BytesIO()
    stamp = utcnow().strftime("%Y%m%d-%H%M%S")
    if export_format == "JSON":
        payload = {}
        with db.engine.connect() as connection:
            for table in tables:
                rows = connection.execute(select(table)).mappings().all()
                payload[table.name] = [
                    {key: _serialize(value) for key, value in row.items()}
                    for row in rows
                ]
        return (
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            "drims-export-{}.json".format(stamp),
            "application/json",
        )
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        with db.engine.connect() as connection:
            for table in tables:
                rows = connection.execute(select(table)).mappings().all()
                stream = io.StringIO()
                writer = csv.DictWriter(stream, fieldnames=[c.name for c in table.columns])
                writer.writeheader()
                for row in rows:
                    writer.writerow({key: _serialize(value) for key, value in row.items()})
                archive.writestr("{}.csv".format(table.name), stream.getvalue())
    return output.getvalue(), "drims-export-{}.zip".format(stamp), "application/zip"
