from django.db import models
from .models import Brand


class ContentPlan(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name='content_plans')
    title = models.CharField(max_length=255)
    platform = models.CharField(max_length=20)
    pillar = models.CharField(max_length=100, blank=True)
    brief = models.TextField(blank=True)
    content = models.TextField(blank=True)
    scheduled_at = models.DateTimeField()
    timezone = models.CharField(max_length=100, default='Africa/Lagos')
    status = models.CharField(max_length=20, default='draft')
    revision = models.PositiveIntegerField(default=1)
    published_url = models.URLField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['scheduled_at', 'id']
        indexes = [models.Index(fields=['brand', 'scheduled_at'], name='plan_brand_date_idx')]


class WritingExample(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name='writing_examples')
    instruction = models.CharField(max_length=1000)
    response = models.TextField()
    platform = models.CharField(max_length=20)
    consent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
