"""Worker wiring for receipts: extraction and image retention (C2-B)."""

from cookcircle_api.receipts.service import JOB_KIND, delete_images_job, extract_job, retention_job

JOB_HANDLERS = {
    JOB_KIND: extract_job,
    "receipts.retention": retention_job,
    "receipts.delete_images": delete_images_job,
}
SCHEDULE = [("receipts.retention", 24 * 3600)]
