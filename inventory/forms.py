from django import forms

from .models import Instrument

# The same look as the other form fields on the site.
FIELD_CLASSES = "w-full rounded-field border-[1.5px] border-line-strong bg-white px-3.5 py-3 text-[15px] text-ink"


class PhotoInput(forms.ClearableFileInput):
    """Shows a thumbnail of the current photo and a "Remove photo" box."""

    template_name = "inventory/widgets/photo_input.html"


class InstrumentForm(forms.ModelForm):
    """Add or edit an instrument.

    A ModelForm also runs Instrument.clean(), so "available" can never be saved
    as more than "total".
    """

    class Meta:
        model = Instrument
        fields = [
            "name",
            "category",
            "description",
            "image",
            "status",
            "quantity_total",
            "quantity_available",
            "is_bookable",
        ]
        labels = {
            "quantity_total": "Total units",
            "quantity_available": "Units available now",
            "is_bookable": "Shared resource (booked by time slot, not issued)",
        }
        help_texts = {"image": "Optional. JPG, PNG or WebP, up to 2 MB."}
        widgets = {"description": forms.Textarea(attrs={"rows": 4}), "image": PhotoInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name == "is_bookable":
                field.widget.attrs["class"] = "size-5 accent-accent"
            else:
                field.widget.attrs["class"] = FIELD_CLASSES
        # Only offer image files in the file picker (the model still checks them).
        self.fields["image"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp"
