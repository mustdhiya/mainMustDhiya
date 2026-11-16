from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import RevisionLog


@receiver(post_save, sender=RevisionLog)
def sync_revision_metrics(sender, instance: RevisionLog, created: bool, **kwargs):
    """
    Sinkronisasi otomatis saat RevisionLog baru ditambahkan:
    - Update revision_count pada InstructionTicket
    - Tandai Change Order jika melebihi batas SOP Maksimal 2x Revisi Minor
    - Update tracker revisi bulanan pada UsageQuota tenant terkait
    """
    if not created:
        return

    ticket = instance.ticket
    total_revisions = ticket.revisions.count()
    ticket.revision_count = total_revisions

    is_over_limit = total_revisions > ticket.max_allowed_revisions
    if is_over_limit:
        ticket.is_change_order = True
        if not instance.triggered_change_order:
            RevisionLog.objects.filter(pk=instance.pk).update(triggered_change_order=True)

    # Kembalikan status tiket ke IN_PROGRESS jika direvisi dari tahap review/approval
    if ticket.status in ('INTERNAL_REVIEW', 'CLIENT_APPROVAL'):
        ticket.status = 'IN_PROGRESS'

    ticket.save()

    quota = ticket.tenant.current_quota
    if quota:
        quota.total_minor_revisions_used += 1
        if is_over_limit:
            quota.change_order_count = ticket.tenant.tickets.filter(is_change_order=True).count()
        quota.save()
