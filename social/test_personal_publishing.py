import json
import os
from unittest.mock import patch, Mock
from datetime import timedelta
from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient
from cryptography.fernet import Fernet
from social.models import Brand, ContentPlan, WritingExample, MetaConnection, MetaPublication
from workspaces.models import Workspace, WorkspaceMember
from ai_agents.providers.base import GenerationResult
from ai_agents.services.configured_llm import generate_text, AIUnavailable
from social.planner_api import BatchInput, slots, fold_line


class EditorialFixture(TestCase):
    def setUp(self):
        self.user=User.objects.create_user(username='owner')
        self.other=User.objects.create_user(username='stranger')
        self.workspace=Workspace.objects.create(owner=self.user,name='Personal')
        WorkspaceMember.objects.create(workspace=self.workspace,user=self.user,role='OWNER',status='ACTIVE')
        self.brand=Brand.objects.create(workspace=self.workspace,name='Frank')
        self.client=APIClient(); self.client.force_authenticate(self.user)
        self.base=f'/api/social/planner/{self.brand.id}/'
        self.payload={'title':'A build lesson','platform':'linkedin','brief':'A factual lesson','content':'Here is what I learned.',
            'scheduled_at':(timezone.now()+timedelta(days=1)).isoformat(),'timezone':'Africa/Lagos'}
    def create(self):
        response=self.client.post(self.base,self.payload,format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data


class EditorialTests(EditorialFixture):
    def test_tenant_and_inactive_workspace(self):
        item=self.create();self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.base).status_code,403)
        self.assertEqual(self.client.patch(self.base+str(item['id'])+'/',{'revision':1,'title':'stolen'},format='json').status_code,403)
        self.client.force_authenticate(self.user);self.workspace.is_active=False;self.workspace.save()
        self.assertEqual(self.client.get(self.base).status_code,404)
    def test_revision_and_approval_clear(self):
        item=self.create();url=self.base+str(item['id'])+'/'
        approved=self.client.post(url+'approve/',{'revision':1},format='json')
        self.assertEqual(approved.status_code,200);self.assertEqual(approved.data['revision'],2)
        self.assertEqual(self.client.patch(url,{'revision':1,'title':'old'},format='json').status_code,409)
        edited=self.client.patch(url,{'revision':2,'title':'new'},format='json')
        self.assertEqual(edited.data['status'],'draft');self.assertEqual(edited.data['revision'],3)
    def test_manual_receipt_domain_and_approval(self):
        item=self.create();url=self.base+str(item['id'])+'/'
        self.assertEqual(self.client.post(url+'published/',{'revision':1,'published_url':'https://linkedin.com/feed/update/123','confirm':True},format='json').status_code,400)
        self.client.post(url+'approve/',{'revision':1},format='json')
        for invalid in ['https://linkedin.com.evil.test/post','http://linkedin.com/post']:
            self.assertEqual(self.client.post(url+'published/',{'revision':2,'published_url':invalid,'confirm':True},format='json').status_code,400)
        result=self.client.post(url+'published/',{'revision':2,'published_url':'https://www.linkedin.com/feed/update/123','confirm':True},format='json')
        self.assertEqual(result.data['status'],'published')
        self.assertEqual(self.client.patch(url,{'revision':3,'content':'changed'},format='json').status_code,400)
    def test_batch_is_idempotent_and_dst_rejected(self):
        payload={'start':'2026-12-01','time':'09:00','days':7,'platforms':['linkedin','tiktok'],'pillars':['Build','Learn'],'timezone':'Africa/Lagos'}
        result=self.client.post(self.base+'batch/',payload,format='json');self.assertEqual(result.status_code,201,result.data);self.assertEqual(result.data['created'],14)
        self.assertEqual(self.client.post(self.base+'batch/',payload,format='json').data['created'],0)
        self.assertEqual(ContentPlan.objects.first().scheduled_at.hour,8)
        data=BatchInput(data={**payload,'start':'2027-03-14','time':'02:30','timezone':'America/New_York'})
        data.is_valid(raise_exception=True)
        with self.assertRaises(Exception): list(slots(data.validated_data))
    def test_batch_default_time(self):
        result=self.client.post(self.base+'batch/',{'start':'2026-12-01','platforms':['linkedin'],'pillars':['Build']},format='json')
        self.assertEqual(result.status_code,201,result.data)
        self.assertEqual(ContentPlan.objects.first().scheduled_at.hour,8)
    def test_local_month_boundary(self):
        self.payload['scheduled_at']='2026-11-30T23:30:00Z';self.create()
        response=self.client.get(self.base,{'start':'2026-12-01','end':'2027-01-01','timezone':'Africa/Lagos'})
        self.assertEqual(len(response.data['items']),1)
        self.assertEqual(self.client.get(self.base,{'start':'2026-12-01','end':'2027-01-01','timezone':'not/a-zone'}).status_code,400)
    def test_ics_escapes_and_folds_unicode(self):
        self.payload['title']='Hello\nBEGIN:VEVENT';self.create()
        data=self.client.get(self.base+'export/').content.decode()
        self.assertIn('Hello\\nBEGIN:VEVENT',data)
        self.assertEqual(data.count('\r\nBEGIN:VEVENT\r\n'),1)
        self.assertTrue(all(len(line.encode())<=75 for line in fold_line('😀'*100).split('\r\n')))
    def test_example_consent_and_export(self):
        data={'instruction':'Explain a lesson','response':'My own words','platform':'linkedin','consent':False}
        self.assertEqual(self.client.post(self.base+'examples/',data,format='json').status_code,400)
        data['consent']=True;self.assertEqual(self.client.post(self.base+'examples/',data,format='json').status_code,201)
        export=self.client.get(self.base+'examples/?download=jsonl')
        self.assertEqual(export.status_code,200);self.assertEqual(json.loads(export.content)['messages'][-1]['content'],'My own words')
        self.client.force_authenticate(self.other);self.assertEqual(self.client.get(self.base+'examples/?download=jsonl').status_code,403)
    @patch('social.planner_api.generate_text')
    def test_generation_does_not_overwrite_concurrent_edit(self,generate):
        item=self.create();url=self.base+str(item['id'])+'/'
        def concurrent(*args,**kwargs):
            ContentPlan.objects.filter(pk=item['id']).update(revision=2,content='My newer edit')
            return GenerationResult(text='Outdated AI response')
        generate.side_effect=concurrent
        self.assertEqual(self.client.post(url+'generate/',{'revision':1},format='json').status_code,409)
        self.assertEqual(ContentPlan.objects.get(pk=item['id']).content,'My newer edit')
    @patch('social.planner_api.generate_text',side_effect=AIUnavailable('Quota exceeded'))
    def test_failed_generation_preserves_draft(self,generate):
        item=self.create();self.assertEqual(self.client.post(self.base+str(item['id'])+'/generate/',{'revision':1},format='json').status_code,503)
        self.assertEqual(ContentPlan.objects.get(pk=item['id']).content,self.payload['content'])


class LinkedInTests(EditorialFixture):
    def setUp(self):
        super().setUp();self.key=Fernet.generate_key()
        self.env=patch.dict(os.environ,{'LINKEDIN_CLIENT_ID':'test','LINKEDIN_CLIENT_SECRET':'secret','LINKEDIN_REDIRECT_URI':'https://www.syncfloww.com/social/linkedin/callback','SOCIAL_TOKEN_ENCRYPTION_KEY':self.key.decode()})
        self.env.start();self.addCleanup(self.env.stop)
        self.account=MetaConnection.objects.create(brand=self.brand,platform='linkedin',remote_id='member123',name='Test',encrypted_token=Fernet(self.key).encrypt(b'token').decode(),token_expires_at=timezone.now()+timedelta(days=30))
        self.posts=f'/api/social/linkedin/accounts/{self.account.id}/posts/'
    @patch('social.linkedin_api.call')
    def test_oauth_state_user_binding_and_one_use(self,call):
        from urllib.parse import urlsplit, parse_qs
        result=self.client.post(f'/api/social/linkedin/brands/{self.brand.id}/accounts/')
        state=parse_qs(urlsplit(result.data['url']).query)['state'][0]
        call.side_effect=[({'access_token':'oauth-secret','expires_in':3600},{}),({'sub':'newmember','name':'Frank'}, {})]
        payload={'code':'code','state':state}
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post('/api/social/linkedin/callback/',payload,format='json').status_code,404)
        self.assertFalse(call.called)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post('/api/social/linkedin/callback/',payload,format='json').status_code,200)
        c=MetaConnection.objects.get(remote_id='newmember')
        self.assertNotEqual(c.encrypted_token,'oauth-secret')
        self.assertEqual(Fernet(self.key).decrypt(c.encrypted_token.encode()),b'oauth-secret')
        self.assertEqual(self.client.post('/api/social/linkedin/callback/',payload,format='json').status_code,404)
        self.assertEqual(call.call_count,2)
    @patch('social.linkedin_api.call')
    def test_publish_deduplicates_and_preserves_visibility(self,call):
        call.return_value=({}, {'x-restli-id':'urn:li:share:123'})
        payload={'caption':'A real lesson','visibility':'CONNECTIONS','request_id':'20b29d19-381c-47cf-8b0f-e56332cb1dba','confirm':True}
        first=self.client.post(self.posts,payload,format='json');self.assertEqual(first.status_code,201,first.data)
        self.assertEqual(first.data['status'],'published')
        self.assertEqual(self.client.post(self.posts,payload,format='json').status_code,200);self.assertEqual(call.call_count,1)
        self.assertEqual(call.call_args.kwargs['payload']['visibility']['com.linkedin.ugc.MemberNetworkVisibility'],'CONNECTIONS')
        self.assertEqual(self.client.post(self.posts,{**payload,'caption':'Changed'},format='json').status_code,400)
    @patch('social.linkedin_api.call',side_effect=AIUnavailable())
    def test_expired_token_blocks_before_send(self,call):
        self.account.token_expires_at=timezone.now();self.account.save()
        response=self.client.post(self.posts,{'caption':'Test','visibility':'PUBLIC','request_id':'20b29d19-381c-47cf-8b0f-e56332cb1dba','confirm':True},format='json')
        self.assertEqual(response.status_code,503);self.assertFalse(call.called)
        self.assertEqual(MetaPublication.objects.get(connection=self.account).status,'needs_review')
    @patch('social.linkedin_api.call')
    def test_uncertain_send_is_not_retried(self,call):
        from social.linkedin_api import LinkedInUnavailable
        call.side_effect=LinkedInUnavailable()
        payload={'caption':'Test','visibility':'PUBLIC','request_id':'20b29d19-381c-47cf-8b0f-e56332cb1dba','confirm':True}
        self.assertEqual(self.client.post(self.posts,payload,format='json').status_code,503)
        result=self.client.post(self.posts,payload,format='json');self.assertEqual(result.data['status'],'uncertain');self.assertEqual(call.call_count,1)
    def test_platform_routes_cannot_mix_tokens(self):
        self.assertEqual(self.client.get(f'/api/social/meta/accounts/{self.account.id}/posts/').status_code,404)
        self.assertEqual(self.client.get(f'/api/social/tiktok/accounts/{self.account.id}/posts/').status_code,404)


class ProviderTests(TestCase):
    @patch.dict(os.environ,{'AI_PROVIDER':'groq','GROQ_API_KEY':'private','AI_MODEL':'openai/gpt-oss-120b'})
    @patch('ai_agents.services.configured_llm.requests.post')
    def test_groq_requests_real_provider_and_json(self,post):
        response=Mock();response.json.return_value={'choices':[{'message':{'content':'{"ideas": ["one"]}'},'finish_reason':'stop'}]};post.return_value=response
        result=generate_text('Topic','Brand rules',True)
        self.assertEqual(result.structured_data,{'ideas':['one']})
        self.assertEqual(post.call_args.args[0],'https://api.groq.com/openai/v1/chat/completions')
        self.assertEqual(post.call_args.kwargs['json']['response_format'],{'type':'json_object'})
        self.assertNotIn('private',str(result.raw_response))


class DatasetTests(TestCase):
    def test_deterministic_split_and_dedup(self):
        from tools.prepare_training_data import split_records
        rows=[json.dumps({'messages':[{'role':'system','content':'Rules'}, {'role':'user','content':f'Prompt {i}'}, {'role':'assistant','content':f'Answer {i}'}]}) for i in range(10)]
        train,holdout=split_records(rows+[rows[0]])
        self.assertEqual((len(train),len(holdout)),(8,2))
        self.assertEqual((train,holdout),split_records(reversed(rows)))
        with self.assertRaises(ValueError): split_records(rows[:3])
