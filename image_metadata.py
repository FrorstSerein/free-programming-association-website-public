"""Read ordered attachment metadata for a list without loading the image blobs."""


_PARENT_COLUMNS = {"entry_images": "entry_id", "site_content_images": "content_id"}
IMAGE_BATCH_SIZE = 500


def images_by_parent(db, table, parent_ids):
    # Identifiers come from this fixed schema. Only the IDs are query parameters.
    parent = _PARENT_COLUMNS[table]
    result = {}
    for offset in range(0, len(parent_ids), IMAGE_BATCH_SIZE):
        batch = parent_ids[offset:offset + IMAGE_BATCH_SIZE]
        placeholders = ",".join("?" for _ in batch)
        rows = db.execute(f"""
            SELECT {parent}, position, filename FROM {table}
            WHERE {parent} IN ({placeholders}) ORDER BY {parent}, position
        """, batch)
        for row in rows:
            result.setdefault(row[parent], []).append(row)
    return result
