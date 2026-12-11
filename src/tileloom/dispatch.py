"""Operation catalog shared by the local desk and its renderer endpoint."""

from .captures import service as captures
from .contracts import check
from .diagnosis import service as diagnosis
from .images import service as images
from .ledger import service as ledger
from .receiver import service as receiver
from .repairs import service as repairs
from .strips import service as strips


READS = {
    'describe': strips.describe,
    'list-strips': strips.list_strips,
    'station-overview': strips.overview,
    'locate': strips.locate,
    'capacities': strips.capacities,
    'observations': captures.list_observations,
    'inspect-upload': captures.inspect_upload,
    'list-uploads': captures.list_uploads,
    'diagnose': diagnosis.report,
    'interaction': diagnosis.interaction_report,
    'interaction-report': diagnosis.interaction_report,
    'interaction-diagnosis': diagnosis.interaction_report,
    'triple-diagnose': diagnosis.interaction_report,
    'three-switch': diagnosis.interaction_report,
    'three-switch-diagnosis': diagnosis.interaction_report,
    'compare-slot': diagnosis.compare_slot,
    'compare-runs': diagnosis.compare_runs,
    'reference-material': diagnosis.baseline_material,
    'reference-at': diagnosis.reference_at,
    'read-image': images.read_image,
    'image-bytes': images.sample_bytes,
    'verify-image': images.verify_image,
    'read-slots': images.read_slots,
    'tile-digests': images.tile_digests,
    'match-material': images.match_material,
    'inspect-plan': repairs.inspect_plan,
    'inspect-ranges': repairs.inspect_ranges,
    'list-work': repairs.list_work,
    'estimate': repairs.estimate,
    'preview': receiver.preview,
    'receipt': receiver.inspect_receipt,
    'render-receipt': receiver.render_receipt,
    'inspect-target': receiver.inspect_target,
    'compare-receipt': receiver.compare_receipt,
    'compare-publication': receiver.compare_publication,
    'timeline': ledger.timeline,
    'check-work': ledger.check_work,
    'publications': ledger.publications,
    'slot-history': ledger.slot_history,
    'inspect-version': ledger.inspect_version,
    'verify-timeline': ledger.verify_timeline,
    'version-totals': ledger.version_totals,
    'inspect-head': ledger.inspect_head,
}
WRITES = {
    'register-strip': strips.register_strip,
    'start-run': captures.start_run,
    'record-capture': captures.record_capture,
    'seal-run': captures.seal_run,
    'mark-reference': diagnosis.authorize,
    'publish-layer': images.publish_layer,
    'prepare': repairs.prepare,
    'prepare-interaction': repairs.prepare_interaction,
    'prepare-threshold': repairs.prepare_interaction,
    'prepare-from-diagnosis': repairs.prepare_interaction,
    'prepare-three-switch': repairs.prepare_interaction,
    'activate': receiver.activate,
}


def apply(desk, action, packet):
    writer = action in WRITES
    handler = (WRITES if writer else READS).get(action)
    check(handler is not None, 'unknown operation', 404)
    with desk.connect(write=writer) as db:
        return handler(db, packet)
