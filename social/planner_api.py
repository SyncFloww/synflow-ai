"""Editorial calendar. Planning never silently publishes or claims a provider receipt."""
import json
from datetime import datetime, timedelta, time as wall_time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlsplit
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers
from rest_framework.exceptions import ValidationError, APIException
from rest_framework.response import Response
from rest_framework.views import APIView
from .meta_api import brand_for
from .models import ContentPlan, WritingExample
from ai_agents.services.configured_llm import generate_text, AIUnavailable
from ai_agents.services.prompt_manager import PromptManager
from ai_agents.services.job_service import AIJobService

PLATFORMS = ['facebook', 'instagram', 'tiktok', 'linkedin', 'reddit', 'x', 'youtube', 'threads', 'bluesky']
DOMAINS = {'facebook': ['facebook.com', 'fb.com'], 'instagram': ['instagram.com'], 'tiktok': ['tiktok.com'],
    'linkedin': ['linkedin.com'], 'reddit': ['reddit.com', 'redd.it'], 'x': ['x.com', 'twitter.com'],
    'youtube': ['youtube.com', 'youtu.be'], 'threads': ['threads.net', 'threads.com'], 'bluesky': ['bsky.app']}


def validate_zone(value):
    try: ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError): raise serializers.ValidationError('Choose a valid IANA timezone, for example Africa/Lagos.')
    return value


class PlanInput(serializers.ModelSerializer):
    platform = serializers.ChoiceField(choices=PLATFORMS)
    brief = serializers.CharField(max_length=5000, allow_blank=True, required=False)
    content = serializers.CharField(max_length=15000, allow_blank=True, required=False)
    timezone = serializers.CharField(max_length=100, validators=[validate_zone])
    class Meta:
        model = ContentPlan
        fields = ['id', 'title', 'platform', 'pillar', 'brief', 'content', 'scheduled_at', 'timezone', 'status', 'revision', 'published_url', 'updated_at']
        read_only_fields = ['id', 'status', 'revision', 'published_url', 'updated_at']


class RevisionInput(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)


def revision_check(item, data):
    value = RevisionInput(data=data)
    value.is_valid(raise_exception=True)
    if item.revision != value.validated_data['revision']:
        exc = APIException('This draft changed. Refresh and review the latest version.')
        exc.status_code = 409
        raise exc


class BatchInput(serializers.Serializer):
    start = serializers.DateField()
    time = serializers.TimeField(default=wall_time(9, 0))
    timezone = serializers.CharField(default='Africa/Lagos', validators=[validate_zone])
    days = serializers.IntegerField(min_value=1, max_value=31, default=7)
    platforms = serializers.ListField(child=serializers.ChoiceField(choices=PLATFORMS), min_length=1, max_length=9)
    pillars = serializers.ListField(child=serializers.CharField(max_length=100), min_length=1, max_length=10)
    brief = serializers.CharField(max_length=5000, default='', allow_blank=True)


def slots(values):
    """Reject ambiguous or nonexistent wall times rather than silently shifting a plan."""
    zone = ZoneInfo(values['timezone'])
    for day in range(values['days']):
        naive = datetime.combine(values['start'] + timedelta(days=day), values['time'])
        when = naive.replace(tzinfo=zone)
        if when.utcoffset() != naive.replace(tzinfo=zone, fold=1).utcoffset():
            raise ValidationError('A selected time falls in a daylight-saving transition. Choose another time.')
        for platform in dict.fromkeys(values['platforms']):
            yield when, platform, values['pillars'][day % len(values['pillars'])]


class Plans(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request, brand_id):
        brand = brand_for(request, brand_id)
        query = ContentPlan.objects.filter(brand=brand)
        # Bounded date range keeps the calendar usable as history grows.
        try:
            start = datetime.strptime(request.query_params.get('start', timezone.now().date().replace(day=1).isoformat()), '%Y-%m-%d').date()
            end = datetime.strptime(request.query_params.get('end', (start + timedelta(days=42)).isoformat()), '%Y-%m-%d').date()
        except ValueError: raise ValidationError('Use YYYY-MM-DD dates.')
        if not 0 < (end-start).days <= 93: raise ValidationError('Choose a range of 1–93 days.')
        zone_name = request.query_params.get('timezone', 'Africa/Lagos')
        validate_zone(zone_name)
        zone = ZoneInfo(zone_name)
        query = query.filter(scheduled_at__gte=datetime.combine(start, datetime.min.time(), tzinfo=zone), scheduled_at__lt=datetime.combine(end, datetime.min.time(), tzinfo=zone))
        return Response({'items': PlanInput(query[:1000], many=True).data, 'limit': 1000})

    def post(self, request, brand_id):
        brand = brand_for(request, brand_id)
        data = PlanInput(data=request.data)
        data.is_valid(raise_exception=True)
        data.save(brand=brand)
        return Response(data.data, status=201)


class PlanBatch(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request, brand_id):
        brand = brand_for(request, brand_id)
        data = BatchInput(data=request.data); data.is_valid(raise_exception=True)
        values = data.validated_data
        planned = list(slots(values))
        created = 0
        with transaction.atomic():
            # Serialize repeated/concurrent weekly-plan clicks for this brand.
            type(brand).objects.select_for_update().get(pk=brand.pk)
            for when, platform, pillar in planned:
                if ContentPlan.objects.filter(brand=brand, scheduled_at=when, platform=platform).exists(): continue
                ContentPlan.objects.create(brand=brand, title=f'{pillar} · {platform}', platform=platform,
                    pillar=pillar, brief=values['brief'], scheduled_at=when, timezone=values['timezone'])
                created += 1
        return Response({'created': created, 'skipped': len(planned)-created}, status=201)


class PlanDetail(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def patch(self, request, brand_id, plan_id):
        brand = brand_for(request, brand_id)
        with transaction.atomic():
            item = get_object_or_404(ContentPlan.objects.select_for_update(), pk=plan_id, brand=brand)
            revision_check(item, request.data)
            if item.status == 'published': raise ValidationError('Published records are immutable. Create a new draft.')
            data = PlanInput(item, data=request.data, partial=True); data.is_valid(raise_exception=True)
            data.save(status='draft', revision=item.revision+1)
            return Response(data.data)

    def delete(self, request, brand_id, plan_id):
        brand = brand_for(request, brand_id)
        with transaction.atomic():
            item = get_object_or_404(ContentPlan.objects.select_for_update(), pk=plan_id, brand=brand)
            revision_check(item, request.data)
            item.delete()
        return Response(status=204)


class PlanAction(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request, brand_id, plan_id, action):
        brand = brand_for(request, brand_id)
        if action not in ['approve', 'published', 'generate']: raise ValidationError('Unknown action.')
        item = get_object_or_404(ContentPlan, pk=plan_id, brand=brand)
        revision_check(item, request.data)
        if item.status == 'published': raise ValidationError('This item is already recorded as published.')
        if action == 'generate':
            job = AIJobService.create_job(brand.workspace, request.user, 'calendar_draft', {'plan_id': item.id}, brand=brand)
            try:
                result = generate_text(
                    'Write one ready-to-review social post or video script. Do not invent personal experiences, '
                    'statistics, achievements or current news. Mark factual claims needing verification. '
                    'Do not claim guaranteed growth. For Reddit: useful discussion, no promotional spam. '
                    f'Platform: {item.platform}. Title: {item.title}. Pillar: {item.pillar}. Brief: {item.brief}',
                    PromptManager().build_system_prompt(brand=brand, platform=item.platform))
                if len(result.text) > 15000: raise AIUnavailable('Draft was too long. Shorten the brief and try again.')
                with transaction.atomic():
                    item = get_object_or_404(ContentPlan.objects.select_for_update(), pk=plan_id, brand=brand)
                    revision_check(item, request.data)
                    item.content = result.text; item.status = 'draft'; item.revision += 1; item.save()
                    job.status = 'COMPLETED'; job.completed_at = timezone.now(); job.save(update_fields=['status','completed_at'])
                return Response(PlanInput(item).data)
            except Exception:
                job.status = 'FAILED'; job.error = 'Calendar generation failed.'; job.completed_at = timezone.now()
                job.save(update_fields=['status','error','completed_at']); raise
        with transaction.atomic():
            item = get_object_or_404(ContentPlan.objects.select_for_update(), pk=plan_id, brand=brand)
            revision_check(item, request.data)
            if action == 'approve':
                if not item.content.strip(): raise ValidationError('Add content before approval.')
                item.status = 'approved'
            else:
                if item.status != 'approved': raise ValidationError('Review and approve this draft first.')
                url = serializers.URLField(max_length=2000).run_validation(request.data.get('published_url'))
                host = (urlsplit(url).hostname or '').lower()
                if urlsplit(url).scheme != 'https' or not any(host == d or host.endswith('.'+d) for d in DOMAINS[item.platform]):
                    raise ValidationError('Enter an HTTPS post link from the selected platform.')
                if request.data.get('confirm') is not True: raise ValidationError('Confirm that you published this post yourself.')
                item.status = 'published'; item.published_url = url
            item.revision += 1; item.save()
        return Response(PlanInput(item).data)


def ics_escape(value):
    return value.replace('\\', '\\\\').replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n').replace(';', '\\;').replace(',', '\\,')


def fold_line(value):
    parts, line = [], ''
    for char in value:
        if len((line+char).encode('utf-8')) > 73:
            parts.append(line); line = ' '
        line += char
    return '\r\n'.join(parts+[line])


class PlanExport(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request, brand_id):
        brand = brand_for(request, brand_id)
        items = ContentPlan.objects.filter(brand=brand).order_by('-scheduled_at')[:1000]
        lines = ['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Syncfloww//Editorial calendar//EN','CALSCALE:GREGORIAN']
        for item in items:
            lines += ['BEGIN:VEVENT', f'UID:plan-{item.id}@syncfloww.com', 'DTSTAMP:'+timezone.now().strftime('%Y%m%dT%H%M%SZ'),
                'DTSTART:'+item.scheduled_at.astimezone(ZoneInfo('UTC')).strftime('%Y%m%dT%H%M%SZ'),
                'SUMMARY:'+ics_escape(f'[{item.platform}] {item.title}'),
                'DESCRIPTION:'+ics_escape(f'{item.status}. Editorial reminder; does not auto-publish.\n{item.content or item.brief}'), 'END:VEVENT']
        lines += ['END:VCALENDAR']
        response = HttpResponse('\r\n'.join(fold_line(line) for line in lines)+'\r\n', content_type='text/calendar; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="syncfloww-calendar.ics"'
        return response


class ExampleInput(serializers.ModelSerializer):
    response = serializers.CharField(max_length=6000)
    platform = serializers.ChoiceField(choices=PLATFORMS)
    consent = serializers.BooleanField(required=True)
    def validate_consent(self, value):
        if not value: raise serializers.ValidationError('Confirm you own or have permission to use this writing for AI personalization and dataset export.')
        return value
    class Meta:
        model = WritingExample
        fields = ['id', 'instruction', 'response', 'platform', 'consent']
        read_only_fields = ['id']


class Examples(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request, brand_id):
        brand = brand_for(request, brand_id)
        examples = brand.writing_examples.filter(consent=True).order_by('-id')[:200]
        if request.query_params.get('download') == 'jsonl':
            rows = [json.dumps({'messages': [{'role':'system','content':f'Write for {e.platform}. Use only supported facts.'},
                {'role':'user','content':e.instruction}, {'role':'assistant','content':e.response}]}, ensure_ascii=False) for e in examples]
            response = HttpResponse('\n'.join(rows)+'\n', content_type='application/x-ndjson')
            response['Content-Disposition'] = 'attachment; filename="syncfloww-writing-examples.jsonl"'
            return response
        return Response(ExampleInput(examples, many=True).data)
    def post(self, request, brand_id):
        brand = brand_for(request, brand_id)
        data = ExampleInput(data=request.data); data.is_valid(raise_exception=True); data.save(brand=brand)
        return Response(data.data, status=201)
    def delete(self, request, brand_id):
        brand = brand_for(request, brand_id)
        item = get_object_or_404(WritingExample, brand=brand, pk=serializers.IntegerField(min_value=1).run_validation(request.data.get('id')))
        item.delete(); return Response(status=204)
