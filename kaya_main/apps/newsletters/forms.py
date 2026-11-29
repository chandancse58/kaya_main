from django import forms
import os
from ckeditor_uploader.widgets import CKEditorUploadingWidget
from .models import Newsletter


class NewsletterForm(forms.ModelForm):
    class Meta:
        model = Newsletter
        fields = ['title','slug', 'short_description', 'textbox', 'image', 'video', 'status']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter title'}),
            'slug': forms.TextInput(attrs={'class': 'form-control'}), 
            'short_description': CKEditorUploadingWidget(config_name='compact'),
            'textbox': CKEditorUploadingWidget(config_name='default'),
            'image': forms.FileInput(attrs={'class': 'form-control'}),
            'video': forms.FileInput(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-control'}),
        }