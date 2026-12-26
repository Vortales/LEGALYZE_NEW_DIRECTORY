"""Policy helpers for keyboard actions while Documents owns the composer."""


def blocked_by_document_lock(key_id: int, document_active: bool,
                              visibility_key_id: int) -> bool:
    """Only the window hide/show action remains available during Documents."""
    return bool(document_active and int(key_id) != int(visibility_key_id))
