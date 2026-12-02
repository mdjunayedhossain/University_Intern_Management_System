"""Shared upload validators (NF3, CONVENTIONS §9)."""

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible


@deconstructible
class MaxFileSizeValidator:
    """Reject files larger than the admin's upload limit (SiteSettings.max_upload_mb)."""

    def __call__(self, file):
        from .site import site_settings
        limit_mb = site_settings().max_upload_mb
        if file and getattr(file, 'size', 0) > limit_mb * 1024 * 1024:
            raise ValidationError(f'The file is too large. The maximum size is {limit_mb} MB.')

    def __eq__(self, other):
        return isinstance(other, MaxFileSizeValidator)


validate_file_size = MaxFileSizeValidator()


AVATAR_MAX_BYTES = 2 * 1024 * 1024
IMAGE_SIGNATURES = (bytes.fromhex('89504e470d0a1a0a'), bytes.fromhex('ffd8ff'))  # PNG, JPEG


def validate_image_file(file):
    """Profile pictures: real JPG/PNG/WebP content (checked by file signature, no Pillow needed), max 2 MB."""
    if not file:
        return
    if getattr(file, 'size', 0) > AVATAR_MAX_BYTES:
        raise ValidationError('The picture is too large. The maximum size is 2 MB.')
    position = file.tell() if hasattr(file, 'tell') else 0
    file.seek(0)
    head = file.read(12)
    file.seek(position)
    is_webp = head[:4] == b'RIFF' and head[8:12] == b'WEBP'
    if not (is_webp or any(head.startswith(sig) for sig in IMAGE_SIGNATURES)):
        raise ValidationError('This file is not a JPG, PNG or WebP image.')
