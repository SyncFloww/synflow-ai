"""LinkedIn member text publishing using official OAuth and UGC endpoints."""
import os
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit
import requests
from cryptography.fernet import Fernet, InvalidToken
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from .meta_api import brand_for, public_connection
from .models import MetaConnection, MetaPublication, MetaSession


class LinkedInUnavailable(APIException):
    status_code = 503
    default_detail = 'LinkedIn could not complete this request. Check app products, permissions and account connection.'


def configuration():
    key = os.getenv('LINKEDIN_CLIENT_ID', '').strip()
    secret = os.getenv('LINKEDIN_CLIENT_SECRET', '').strip()
    redirect = os.getenv('LINKEDIN_REDIRECT_URI', '').strip()
    parsed = urlsplit(redirect)
    if not key or not secret or parsed.scheme != 'https' or not parsed.hostname or parsed.query or parsed.fragment or parsed.username:
        raise LinkedInUnavailable('Set LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET and LINKEDIN_REDIRECT_URI in the backend.')
    try: cipher = Fernet(os.getenv('SOCIAL_TOKEN_ENCRYPTION_KEY', '').encode())
    except (ValueError, TypeError): raise LinkedInUnavailable('Set a valid SOCIAL_TOKEN_ENCRYPTION_KEY.') from None
    return key, secret, redirect, cipher


def call(method, path, token='', payload=None):
    # Paths are constants from this module; never accept an arbitrary destination URL.
    urls = {'token':'https://www.linkedin.com/oauth/v2/accessToken', 'userinfo':'https://api.linkedin.com/v2/userinfo', 'posts':'https://api.linkedin.com/v2/ugcPosts'}
    try:
        response = requests.request(method, urls[path], timeout=(5,35),
            headers={'Authorization':'Bearer '+token, 'X-Restli-Protocol-Version':'2.0.0'} if token else {},
            data=payload if path=='token' else None, json=payload if path!='token' else None)
        if response.status_code >= 400: raise LinkedInUnavailable()
        data = response.json() if response.content else {}
        if not isinstance(data, dict): raise LinkedInUnavailable()
        return data, response.headers
    except (requests.RequestException, ValueError): raise LinkedInUnavailable() from None


def account_for(request, account_id):
    account = get_object_or_404(MetaConnection, pk=account_id, platform='linkedin', active=True)
    brand_for(request, account.brand_id)
    return account


def access_token(account):
    if not account.active or not account.token_expires_at or account.token_expires_at <= timezone.now()+timedelta(minutes=1):
        raise LinkedInUnavailable('LinkedIn access expired or was disconnected. Reconnect the account before publishing.')
    try: return configuration()[3].decrypt(account.encrypted_token.encode()).decode()
    except InvalidToken: raise LinkedInUnavailable('The stored LinkedIn token cannot be read. Reconnect this account.') from None


class LinkedInAccounts(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request, brand_id):
        brand = brand_for(request, brand_id)
        return Response([{**public_connection(c), 'expires_at':c.token_expires_at} for c in MetaConnection.objects.filter(brand=brand,platform='linkedin',active=True)])
    def post(self, request, brand_id):
        brand = brand_for(request, brand_id)
        key, _, redirect, _ = configuration()
        nonce = secrets.token_hex(32)
        MetaSession.objects.create(user=request.user, brand=brand, nonce=nonce, expires_at=timezone.now()+timedelta(minutes=15))
        state = signing.dumps({'nonce':nonce}, key=os.environ['SOCIAL_TOKEN_ENCRYPTION_KEY'], salt='linkedin-connect')
        return Response({'url':'https://www.linkedin.com/oauth/v2/authorization?'+urlencode({'response_type':'code','client_id':key,'redirect_uri':redirect,'state':state,'scope':'openid profile w_member_social'})})


class LinkedInCallback(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request):
        key, secret, redirect, cipher = configuration()
        code = serializers.CharField(max_length=4096).run_validation(request.data.get('code'))
        try: state = signing.loads(request.data.get('state',''),key=os.environ['SOCIAL_TOKEN_ENCRYPTION_KEY'],salt='linkedin-connect',max_age=900)
        except (signing.BadSignature, TypeError): raise ValidationError('Connection expired. Start again from LinkedIn publishing.') from None
        with transaction.atomic():
            session = get_object_or_404(MetaSession.objects.select_for_update(),nonce=state.get('nonce'),user=request.user,used=False,expires_at__gt=timezone.now())
            brand = brand_for(request,session.brand_id); session.used=True; session.save(update_fields=['used'])
        data, _ = call('POST','token',payload={'grant_type':'authorization_code','code':code,'redirect_uri':redirect,'client_id':key,'client_secret':secret})
        token = data.get('access_token'); lifetime = data.get('expires_in')
        if not isinstance(token,str) or not token or not isinstance(lifetime,int) or not 0 < lifetime <= 366*86400: raise LinkedInUnavailable()
        user, _ = call('GET','userinfo',token)
        subject = user.get('sub')
        if not isinstance(subject,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',subject): raise LinkedInUnavailable()
        with transaction.atomic():
            # Recheck membership after the provider round trip.
            brand_for(request,brand.id)
            c, _ = MetaConnection.objects.update_or_create(brand=brand,platform='linkedin',remote_id=subject,defaults={
                'name':str(user.get('name') or 'LinkedIn member')[:255],'encrypted_token':cipher.encrypt(token.encode()).decode(),
                'token_expires_at':timezone.now()+timedelta(seconds=lifetime),'active':True,
                'scopes':str(data.get('scope','openid profile w_member_social')).split(), 'auto_reply':False})
        return Response(public_connection(c))


class LinkedInDisconnect(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def delete(self,request,account_id):
        c = account_for(request,account_id)
        with transaction.atomic():
            c.active=False; c.encrypted_token=''; c.save(update_fields=['active','encrypted_token'])
            MetaPublication.objects.filter(connection=c,status='scheduled').update(status='cancelled')
        return Response(status=204)


class PostInput(serializers.Serializer):
    caption = serializers.CharField(max_length=3000)
    visibility = serializers.ChoiceField(choices=['PUBLIC','CONNECTIONS'])
    request_id = serializers.UUIDField()
    confirm = serializers.BooleanField()
    scheduled_at = serializers.DateTimeField(required=False,allow_null=True,default=None)


def send_linkedin(post):
    try:
        post.connection.refresh_from_db()
        token = access_token(post.connection)
    except LinkedInUnavailable:
        post.status='needs_review';post.save(update_fields=['status']);raise
    try:
        data, headers = call('POST','posts',token,payload={
            'author':'urn:li:person:'+post.connection.remote_id,'lifecycleState':'PUBLISHED',
            'specificContent':{'com.linkedin.ugc.ShareContent':{'shareCommentary':{'text':post.caption},'shareMediaCategory':'NONE'}},
            'visibility':{'com.linkedin.ugc.MemberNetworkVisibility':post.post_options['visibility']}})
        receipt = headers.get('x-restli-id') or data.get('id')
        if not isinstance(receipt,str) or not receipt.startswith(('urn:li:share:','urn:li:ugcPost:')): raise LinkedInUnavailable()
        post.remote_id=receipt;post.status='published';post.save(update_fields=['remote_id','status'])
    except LinkedInUnavailable:
        post.status='uncertain';post.save(update_fields=['status'])
        raise LinkedInUnavailable('LinkedIn did not confirm publication. Check your LinkedIn profile before starting another request to avoid duplicates.') from None


class LinkedInPosts(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self,request,account_id):
        c=account_for(request,account_id)
        return Response(list(MetaPublication.objects.filter(connection=c).order_by('-id').values('id','caption','status','remote_id','scheduled_at')[:100]))
    def post(self,request,account_id):
        c=account_for(request,account_id)
        data=PostInput(data=request.data);data.is_valid(raise_exception=True);v=data.validated_data
        if not v['confirm']: raise ValidationError('Confirm the reviewed post and visibility.')
        when=v['scheduled_at']
        if when and when<=timezone.now(): raise ValidationError('Schedule a future time.')
        with transaction.atomic():
            post,created=MetaPublication.objects.get_or_create(request_id=v['request_id'],defaults={'connection':c,'caption':v['caption'],
                'scheduled_at':when,'requested_by':request.user,'status':'scheduled' if when else 'sending','post_options':{'visibility':v['visibility']}})
            if not created:
                if post.connection_id!=c.id or post.caption!=v['caption'] or post.scheduled_at!=when or post.post_options!={'visibility':v['visibility']}:
                    raise ValidationError('This request ID belongs to another payload. Start a new post.')
                return Response({'id':post.id,'status':post.status,'remote_id':post.remote_id})
        if created and not when: send_linkedin(post)
        return Response({'id':post.id,'status':post.status,'remote_id':post.remote_id},status=201)


class LinkedInWorker(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self,request,account_id):
        c=account_for(request,account_id)
        from .meta_automation import run_worker
        return Response(run_worker(c.id))
