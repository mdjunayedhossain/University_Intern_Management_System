"""Shared form helpers: Bootstrap classes on every widget (CONVENTIONS §5)."""

import os

from django import forms


class UIMSFileInput(forms.ClearableFileInput):
    """File picker that shows only the current file name (never a raw media path) and a "Remove" option."""

    template_name = 'core/widgets/file_input.html'

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context['widget']['filename'] = os.path.basename(getattr(value, 'name', '') or '')
        return context


class StyledFormMixin:
    """Adds Bootstrap classes and marks invalid fields. Set ``col_classes`` to lay fields out in columns."""

    col_classes = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput,)):
                css = 'form-check-input'
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = 'form-select'
            elif isinstance(widget, forms.CheckboxSelectMultiple):
                css = ''
            else:
                css = 'form-control'
            existing = widget.attrs.get('class', '')
            widget.attrs['class'] = f'{existing} {css}'.strip()
            if name in self.col_classes:
                widget.attrs['col'] = self.col_classes[name]
            if isinstance(widget, forms.Textarea):
                widget.attrs.setdefault('rows', 4)
            if isinstance(widget, forms.FileInput):
                if not isinstance(widget, UIMSFileInput):
                    field.widget = widget = UIMSFileInput(attrs=widget.attrs)
                    widget.is_required = field.required
                if not field.help_text:
                    from .site import site_settings
                    field.help_text = f'Maximum size {site_settings().max_upload_mb} MB.'

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                widget = self.fields[name].widget
                widget.attrs['class'] = f"{widget.attrs.get('class', '')} is-invalid".strip()


class DateInput(forms.DateInput):
    input_type = 'date'

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format='%Y-%m-%d')


class DateTimeInput(forms.DateTimeInput):
    input_type = 'datetime-local'

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format='%Y-%m-%dT%H:%M')


def apply_model_validation(form, exc):
    """Copy a service ``ValidationError`` onto a form (field errors when possible)."""
    if hasattr(exc, 'error_dict'):
        for field, errors in exc.error_dict.items():
            target = field if field in form.fields else None
            for error in errors:
                form.add_error(target, error)
    else:
        for message in exc.messages:
            form.add_error(None, message)


class ContactForm(StyledFormMixin, forms.Form):
    """Public contact form. ``website`` is a honeypot: people leave it empty, simple bots fill it."""

    name = forms.CharField(max_length=100)
    email = forms.EmailField(max_length=200)
    subject = forms.CharField(max_length=150)
    message = forms.CharField(max_length=3000, widget=forms.Textarea(attrs={'rows': 6}))
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={'tabindex': '-1', 'autocomplete': 'off'}))

    col_classes = {'name': 'col-12 col-md-6', 'email': 'col-12 col-md-6'}

    def clean_website(self):
        if self.cleaned_data.get('website'):
            raise forms.ValidationError("Invalid request.")
        return ''
