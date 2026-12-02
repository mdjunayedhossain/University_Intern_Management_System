"""Access to the admin-editable system settings (SiteSettings, one row)."""


def site_settings():
    """Current SiteSettings (one indexed primary-key query; created with .env defaults on first use)."""
    from .models import SiteSettings
    return SiteSettings.load()
